mod commands;
pub mod fingerprint;
pub mod license;
mod runtime;

use commands::{
    auth, cache, clipboard, crash_report, dependency, file, license as license_cmd, market_app,
    net, notification, system, update, window
};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use tauri::{
    menu::{Menu, MenuItem, PredefinedMenuItem, Submenu},
    tray::TrayIconBuilder,
    Emitter,
    Manager,
};

/// 探测结果落盘到 `%APPDATA%\com.kk.desktop\gpu-render.txt`。
/// GUI 子系统下 eprintln 进不了任何日志文件，没有这份落盘就无法证明判断真的生效。
#[cfg(windows)]
fn write_render_probe(note: &str) {
    if let Some(dir) = dirs::data_dir() {
        let dir = dir.join("com.kk.desktop");
        if std::fs::create_dir_all(&dir).is_ok() {
            let _ = std::fs::write(dir.join("gpu-render.txt"), note);
        }
    }
}

/// 在注册表里找「虚拟显示适配器」：命中返回适配器名，同时返回探测摘要（写盘用）。
///
/// 为什么看注册表：这类适配器（GameViewer / Parsec / IDD / SpaceDesk 等）只登记在
/// 显卡类键下，用 WMI 或 DXGI 枚举都要额外依赖；`reg query` 一次几十毫秒、零依赖。
#[cfg(windows)]
fn find_virtual_display_adapter() -> (Option<String>, String) {
    const CLASS_KEY: &str =
        r"HKLM\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}";
    const MARKERS: [&str; 10] = [
        "gameviewer",
        "parsec",
        "sunshine",
        "virtual display",
        "idd",
        "spacedesk",
        "usb display",
        "vmware",
        "virtualbox",
        "hyper-v",
    ];

    let mut cmd = std::process::Command::new("reg");
    cmd.args(["query", CLASS_KEY, "/s", "/v", "DriverDesc"]);
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    let out = match cmd.output() {
        Ok(o) => o,
        Err(e) => return (None, format!("reg 启动失败: {e}")),
    };
    let text = String::from_utf8_lossy(&out.stdout).to_lowercase();
    let mut descs: Vec<String> = Vec::new();
    for line in text.lines() {
        if let Some(idx) = line.find("reg_sz") {
            descs.push(line[idx + 6..].trim().to_string());
        }
    }
    let note = format!(
        "reg exit={:?} 适配器=[{}]",
        out.status.code(),
        descs.join(" | ")
    );
    for d in &descs {
        if MARKERS.iter().any(|m| d.contains(m)) {
            return (Some(d.clone()), note);
        }
    }
    (None, note)
}

/// WebView2 GPU 兜底（2026-11-25 真机结论）。
///
/// 在「远程会话」或装了虚拟显示适配器的机器上，WebView2 的 GPU 合成路径拿不到
/// surface，表现为启动后只有壁纸/白屏（1.0.8 在这台机上必现，加 `--disable-gpu`
/// 后立刻正常）。WebView2 创建时会读 `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS`，
/// 所以必须在 Tauri 建窗口之前注入。
///
/// 三条边界：
/// 1. 用户自己设了这个环境变量 → 完全尊重，不做任何改写；
/// 2. `KK_DESKTOP_FORCE_GPU=1` → 跳过检测（万一误判，用户有后门强制回到硬件加速）；
/// 3. 命中才追加，并在日志里写清触发原因，方便以后排障。
#[cfg(windows)]
fn detect_software_rendering() -> Option<String> {
    if std::env::var("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS")
        .map(|v| !v.trim().is_empty())
        .unwrap_or(false)
    {
        write_render_probe("用户已指定 WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS，保持原样");
        return None;
    }
    if std::env::var("KK_DESKTOP_FORCE_GPU").map(|v| v == "1").unwrap_or(false) {
        write_render_probe("KK_DESKTOP_FORCE_GPU=1，跳过软件渲染兜底");
        return None;
    }

    let session = std::env::var("SESSIONNAME").unwrap_or_default();
    let mut reason: Option<String> = None;
    // 远程桌面会话（RDP/远程控制）走软件渲染，硬件加速在会话里常常拿不到 surface
    if !session.is_empty() && !session.eq_ignore_ascii_case("console") {
        reason = Some(format!("远程会话（SESSIONNAME={session}）"));
    }
    let (adapter, adapter_note) = find_virtual_display_adapter();
    let mut note = format!("SESSIONNAME={session}；{adapter_note}；");
    if reason.is_none() {
        if let Some(a) = &adapter {
            reason = Some(format!("虚拟显示适配器（{a}）"));
        }
    }
    match &reason {
        Some(r) => note.push_str(&format!("决定=软件渲染（{r}）")),
        None => note.push_str("决定=硬件加速"),
    }
    write_render_probe(&note);
    reason
}

/// 启动期状态：给前端启动层用的一份可查询快照。
///
/// 之前用「独立透明 splash 窗口 + 双条件门控」显示启动动画，实测在 Windows 上
/// 那个透明窗口的 WebView 一直画不出内容（只剩一条原生菜单栏），而主窗口又在
/// 前端刚 mount 时就露出来 —— 用户看到的还是"直接进登录页 + 点一下卡死"。
///
/// 现在改成：主窗口第一时间显示（窗口底色就是深色），启动动画由前端在主窗口内
/// 以全屏启动层绘制并拦截点击；这里只负责记录「本机运行环境是否就绪」并把状态
/// 推给前端，前端据此决定什么时候撤掉启动层。
#[derive(Default)]
pub struct BootState {
    runtime_ready: AtomicBool,
    failed: AtomicBool,
    status: Mutex<String>,
}

impl BootState {
    fn set_status(&self, text: &str) {
        if let Ok(mut guard) = self.status.lock() {
            *guard = text.to_string();
        }
    }

    fn mark_runtime(&self, ok: bool, text: &str) {
        self.set_status(text);
        self.failed.store(!ok, Ordering::SeqCst);
        self.runtime_ready.store(true, Ordering::SeqCst);
    }
}

/// 启动关键路径留痕：GUI 子系统下 eprintln 没有任何去处，窗口类问题（主窗口没出来、
/// 被最小化）只能靠这份文件判断，路径 `%APPDATA%\com.kk.desktop\startup-trace.log`。
fn trace(msg: &str) {
    if let Some(dir) = dirs::data_dir() {
        let dir = dir.join("com.kk.desktop");
        if std::fs::create_dir_all(&dir).is_ok() {
            if let Ok(mut f) = std::fs::OpenOptions::new()
                .create(true)
                .append(true)
                .open(dir.join("startup-trace.log"))
            {
                use std::io::Write;
                let _ = writeln!(f, "[{}] {msg}", chrono_like_now());
            }
        }
    }
}

/// 只用来给 trace 打时间戳，避免为一个时间格式再拉一个依赖。
fn chrono_like_now() -> String {
    use std::time::{SystemTime, UNIX_EPOCH};
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    let (h, m, s) = ((secs / 3600) % 24, (secs / 60) % 60, secs % 60);
    format!("{h:02}:{m:02}:{s:02}Z")
}

/// 窗口圆角。
///
/// 无边框窗口（decorations: false）在 Windows 上默认是直角，看着像块硬铁皮。
/// 两个平台的现实不一样，所以分两条路：
/// - Windows 11（build ≥ 22000）：DWM 的 `DWMWA_WINDOW_CORNER_PREFERENCE`，
///   系统自己做抗锯齿、最大化时自动取消圆角，效果最正。
/// - Windows 10：没有这个属性（调用返回失败），退回 `SetWindowRgn` 用圆角矩形
///   裁剪窗口区域。硬裁剪、边缘没有抗锯齿，但半径小的时候观感可以接受。
///   代价是窗口尺寸/最大化状态变化后要重算区域，否则会残留旧形状。
#[cfg(windows)]
mod win_corners {
    use std::ffi::c_void;

    #[link(name = "dwmapi")]
    extern "system" {
        fn DwmSetWindowAttribute(hwnd: isize, attr: u32, value: *const c_void, size: u32) -> i32;
    }

    #[link(name = "gdi32")]
    extern "system" {
        fn CreateRoundRectRgn(x1: i32, y1: i32, x2: i32, y2: i32, w: i32, h: i32) -> isize;
        fn CreateRectRgn(x1: i32, y1: i32, x2: i32, y2: i32) -> isize;
        fn DeleteObject(obj: isize) -> i32;
    }

    #[link(name = "user32")]
    extern "system" {
        fn SetWindowRgn(hwnd: isize, rgn: isize, redraw: i32) -> i32;
        fn GetWindowRect(hwnd: isize, rect: *mut Rect) -> i32;
        fn GetClientRect(hwnd: isize, rect: *mut Rect) -> i32;
        fn ClientToScreen(hwnd: isize, point: *mut Point) -> i32;
    }

    #[repr(C)]
    #[derive(Default)]
    struct Rect {
        left: i32,
        top: i32,
        right: i32,
        bottom: i32,
    }

    #[repr(C)]
    #[derive(Default)]
    struct Point {
        x: i32,
        y: i32,
    }

    /// Win11 原生圆角；系统不支持时返回 false。
    pub fn dwm_round(hwnd: isize) -> bool {
        const DWMWA_WINDOW_CORNER_PREFERENCE: u32 = 33;
        const DWMWCP_ROUND: u32 = 2;
        unsafe {
            DwmSetWindowAttribute(
                hwnd,
                DWMWA_WINDOW_CORNER_PREFERENCE,
                &DWMWCP_ROUND as *const u32 as *const c_void,
                4,
            ) == 0
        }
    }

    /// Windows 11 才真正按这个属性画圆角（且半径固定 8 逻辑像素）；
    /// Windows 10 上调用不报错但形状不变，所以这里按版本判断，别指望返回值。
    pub fn is_win11() -> bool {
        #[repr(C)]
        struct OsVersionInfoExW {
            size: u32,
            major: u32,
            minor: u32,
            build: u32,
            platform: u32,
            csd: [u16; 128],
        }
        #[link(name = "ntdll")]
        extern "system" {
            fn RtlGetVersion(info: *mut OsVersionInfoExW) -> i32;
        }
        let mut info = OsVersionInfoExW {
            size: std::mem::size_of::<OsVersionInfoExW>() as u32,
            major: 0,
            minor: 0,
            build: 0,
            platform: 0,
            csd: [0; 128],
        };
        let ok = unsafe { RtlGetVersion(&mut info) } == 0;
        ok && info.build >= 22000
    }

    /// 把窗口区域收缩成「客户区矩形」，不带弧度。
    ///
    /// 2026-11-25 第二轮：窗口改成 `transparent` 后四角弧度交给前端 CSS（WebView 抗锯齿，
    /// 没有 SetWindowRgn 那种阶梯像素），但无边框窗口外侧仍裹着约 8px 的隐形 resize 边框，
    /// 那块区域会透出桌面/浅灰，看起来像又加了一圈边。所以这里只做一件事：
    /// 把 8px 隐形边框裁掉，保留客户区直角矩形；弧度由 `#app` 的 `border-radius` 画。
    pub fn snap_to_client(hwnd: isize) -> bool {
        unsafe {
            let mut r = Rect::default();
            if GetWindowRect(hwnd, &mut r) == 0 {
                return false;
            }
            let mut cr = Rect::default();
            if GetClientRect(hwnd, &mut cr) == 0 {
                return false;
            }
            let (mut p0, mut p1) = (Point::default(), Point::default());
            p1.x = cr.right;
            p1.y = cr.bottom;
            if ClientToScreen(hwnd, &mut p0) == 0 || ClientToScreen(hwnd, &mut p1) == 0 {
                return false;
            }
            let il = (p0.x - r.left).max(0);
            let it = (p0.y - r.top).max(0);
            let w = (p1.x - p0.x).max(1);
            let h = (p1.y - p0.y).max(1);
            // 右/下 +1：Win32 区域边界是开区间
            let rgn = CreateRectRgn(il, it, il + w + 1, it + h + 1);
            if rgn == 0 {
                return false;
            }
            if SetWindowRgn(hwnd, rgn, 1) == 0 {
                let _ = DeleteObject(rgn);
                false
            } else {
                true
            }
        }
    }

    /// 用圆角矩形区域裁剪窗口；`radius <= 0` 或最大化时传 0 表示恢复成整窗。
    ///
    /// 关键一步：不能按 `GetWindowRect` 裁。无边框窗口外面还裹着一圈约 8px 的
    /// 隐形 resize 边框（WS_THICKFRAME 留下的），那块区域系统会画成一条浅灰边，
    /// 直接裁整个矩形的话，窗口四周就一直挂着这条灰边（真机截图 x=300..307 是 180,180,180）。
    /// 这里用 DWM 的「可见边界」把隐形边框的量算出来，在它内侧重画圆角，
    /// 这样窗口的可视边缘就是内容边缘，四角是干净的圆弧。
    pub fn region_round(hwnd: isize, radius: i32) -> bool {
        if radius <= 0 {
            unsafe { SetWindowRgn(hwnd, 0, 1) != 0 }
        } else {
            unsafe {
                let mut r = Rect::default();
                if GetWindowRect(hwnd, &mut r) == 0 {
                    return false;
                }
                let w = r.right - r.left;
                let h = r.bottom - r.top;
                if w <= 0 || h <= 0 {
                    return false;
                }

                // 关键一步：不能用 GetWindowRect 当裁剪范围。
                // 无边框窗口外面还裹着一圈约 8px 的 resize 边框（WS_THICKFRAME 留下的），
                // 那块区域系统会画成一条浅灰边，直接裁整个矩形的话窗口四周就永远挂着这条灰边
                // （真机采样 x=295..302 全是 180,180,180）。DWM 的 EXTENDED_FRAME_BOUNDS
                // 在这台机器上返回值和 GetWindowRect 完全一样，靠不住，
                // 所以改用「客户区 → 屏幕」两条边算真实内容边界，只保留内容矩形并加圆角。
                let mut cr = Rect::default();
                let mut p0 = Point::default();
                let mut p1 = Point::default();
                let (mut il, mut it, mut ir, mut ib) = (0, 0, 0, 0);
                if GetClientRect(hwnd, &mut cr) != 0 {
                    p1.x = cr.right;
                    p1.y = cr.bottom;
                    if ClientToScreen(hwnd, &mut p0) != 0 && ClientToScreen(hwnd, &mut p1) != 0 {
                        il = (p0.x - r.left).max(0);
                        it = (p0.y - r.top).max(0);
                        ir = (r.right - p1.x).max(0);
                        ib = (r.bottom - p1.y).max(0);
                    }
                }
                let inner_w = w - il - ir;
                let inner_h = h - it - ib;
                if inner_w <= 0 || inner_h <= 0 {
                    return false;
                }

                // 圆角直径 = radius * 2；右下角 +1 是因为 CreateRoundRectRgn 的右/下边界是开区间
                let rgn = CreateRoundRectRgn(
                    il,
                    it,
                    il + inner_w + 1,
                    it + inner_h + 1,
                    radius * 2,
                    radius * 2,
                );
                if rgn == 0 {
                    return false;
                }
                if SetWindowRgn(hwnd, rgn, 1) == 0 {
                    // 设置失败时区域所有权还在我们手里，必须自己释放
                    let _ = DeleteObject(rgn);
                    false
                } else {
                    true
                }
            }
        }
    }
}


/// 主窗口圆角半径（物理像素；本机 125% 缩放下 12 ≈ 逻辑 9.6px，跟 Win11 的 8px 接近但更明显）。
#[cfg(windows)]
const MAIN_CORNER_RADIUS: i32 = 12;
/// 托盘弹窗更小，圆角相对大一点才协调。
#[cfg(windows)]
const POPOVER_CORNER_RADIUS: i32 = 12;

/// 对某个 hwnd 处理边缘。
///
/// 2026-11-25 用户放大截图反馈：Win10 的 `SetWindowRgn` 是 1 位掩码，圆弧边缘必然是阶梯像素，
/// 看起来"像素很低"。主窗口因此改成两条路分工：
///   1) 区域裁剪只负责把客户区外侧的 8px 隐形 resize 边框裁掉（否则透明后会透出桌面 = 一圈边）；
///   2) 四角弧度交给前端 CSS（`#app` 的 `border-radius`），由 WebView 合成器做抗锯齿。
/// 托盘弹窗是不透明窗口、没有 CSS 圆角的余地，继续用区域裁剪画圆角。
#[cfg(windows)]
fn round_window(hwnd: isize, maximized: bool, radius: i32, use_region: bool) -> bool {
    if !use_region {
        return win_corners::snap_to_client(hwnd);
    }
    // Win11：交给系统，半径固定 8 逻辑像素、带抗锯齿。
    // Win10：这个属性调用不报错但形状不变（真机验证过），只能自己裁区域。
    if win_corners::is_win11() && win_corners::dwm_round(hwnd) {
        return true;
    }
    win_corners::region_round(hwnd, if maximized { 0 } else { radius })
}

/// 窗口尺寸变化后重算圆角区域。
///
/// 拖动窗口时 `Resized` 是逐帧触发的，直接在里面重建 GDI 区域会拖慢拖动，
/// 所以防抖 200ms：期间只要有新的 resize 就跳过，停下来后再按最终尺寸算一次。
#[cfg(windows)]
fn round_window_debounced(window: tauri::Window, radius: i32) {
    use std::sync::atomic::{AtomicBool, Ordering};
    static PENDING: AtomicBool = AtomicBool::new(false);
    if PENDING.swap(true, Ordering::SeqCst) {
        return;
    }
    std::thread::spawn(move || {
        std::thread::sleep(std::time::Duration::from_millis(200));
        PENDING.store(false, Ordering::SeqCst);
        if let Ok(hwnd) = window.hwnd() {
            let maximized = window.is_maximized().unwrap_or(false);
            let ok = round_window(hwnd.0 as isize, maximized, radius, false);
            trace(&format!(
                "窗口圆角刷新: maximized={maximized} ok={ok}"
            ));
        }
    });
}

/// 确保主窗口「还原 + 显示 + 前置」。
///
/// 2026-11-25 真机复现：二次启动后主窗口会停在「最小化 + 坐标 -32000,-32000」，
/// 任务栏看不见窗口、进程和引擎都在跑，用户视角就是"程序没启动"。
/// 启动流程结束时（以及启动后几秒内）统一做一次状态校正，把窗口从任何残留的
/// minimized / hidden 状态里拉回来；只在启动期做，用户主动最小化后不会被强行顶起。
fn ensure_main_window_visible(app: &tauri::AppHandle, tag: &str) {
    match app.get_webview_window("main") {
        None => trace(&format!("{tag}: 找不到 main 窗口")),
        Some(window) => {
            let minimized = window.is_minimized().unwrap_or(false);
            let visible = window.is_visible().unwrap_or(false);
            trace(&format!("{tag}: main minimized={minimized} visible={visible}"));
            let _ = window.unminimize();
            let _ = window.show();
            let _ = window.set_focus();
        }
    }
}

/// 启动层首帧拉取一次当前状态：事件可能在雪崩式启动阶段先于前端监听发出，
/// 只靠事件会永远等不到"就绪"，所以必须有一条可主动查询的快照接口。
#[derive(serde::Serialize)]
pub struct BootSnapshot {
    runtime_ready: bool,
    failed: bool,
    status: String,
}

#[tauri::command]
fn boot_state(state: tauri::State<'_, Arc<BootState>>) -> BootSnapshot {
    BootSnapshot {
        runtime_ready: state.runtime_ready.load(Ordering::SeqCst),
        failed: state.failed.load(Ordering::SeqCst),
        status: state
            .status
            .lock()
            .map(|guard| guard.clone())
            .unwrap_or_default(),
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _argv, _cwd| {
            let _ = app.get_webview_window("main").and_then(|w| {
                // 窗口可能是「关闭后隐藏到托盘」的状态，先按最小化/隐藏复位再显示，
                // 否则 show() 在最小化状态下不会把窗口带到前台。
                let _ = w.unminimize();
                let _ = w.show();
                let _ = w.set_focus();
                Some(())
            });
        }))
        .plugin(tauri_plugin_http::init())
        .plugin(tauri_plugin_store::Builder::default().build())
        .plugin(tauri_plugin_notification::init())
        .plugin(tauri_plugin_process::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_log::Builder::new()
            .max_file_size(10 * 1024 * 1024)
            .rotation_strategy(tauri_plugin_log::RotationStrategy::KeepSome(7))
            .build())

        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .plugin(tauri_plugin_clipboard_manager::init())


        .menu(|app| {
            let file_menu = Submenu::with_items(app, "文件", true, &[
                &MenuItem::with_id(app, "new-strategy", "新建策略", true, None::<&str>)?,
                &PredefinedMenuItem::separator(app)?,
                &MenuItem::with_id(app, "import", "导入策略...", true, None::<&str>)?,
                &MenuItem::with_id(app, "export", "导出...", true, None::<&str>)?,
                &PredefinedMenuItem::separator(app)?,
                &MenuItem::with_id(app, "quit", "退出", true, None::<&str>)?,
            ])?;

            let view_menu = Submenu::with_items(app, "视图", true, &[
                &MenuItem::with_id(app, "toggle-sidebar", "切换侧边栏", true, None::<&str>)?,
                &MenuItem::with_id(app, "toggle-theme", "切换主题", true, None::<&str>)?,
                &PredefinedMenuItem::separator(app)?,
                &MenuItem::with_id(app, "mode-pro", "专业模式", true, None::<&str>)?,
                &MenuItem::with_id(app, "mode-simple", "简洁模式", true, None::<&str>)?,
            ])?;

            let window_menu = Submenu::with_items(app, "窗口", true, &[
                &MenuItem::with_id(app, "minimize", "最小化", true, None::<&str>)?,
                &MenuItem::with_id(app, "zoom", "缩放", true, None::<&str>)?,
                &PredefinedMenuItem::separator(app)?,
                &MenuItem::with_id(app, "bring-to-front", "前置所有窗口", true, None::<&str>)?,
            ])?;

            let help_menu = Submenu::with_items(app, "帮助", true, &[
                &MenuItem::with_id(app, "check-update", "检查更新...", true, None::<&str>)?,
                &MenuItem::with_id(app, "about", "关于 KKQuant", true, None::<&str>)?,
            ])?;

            Menu::with_items(app, &[&file_menu, &view_menu, &window_menu, &help_menu])
        })
        .on_menu_event(|app, event| match event.id.as_ref() {
            "quit" => app.exit(0),
            "minimize" => {
                eprintln!("[window] 菜单触发最小化");
                let _ = app.get_webview_window("main").and_then(|w| w.minimize().ok());
            }
            "check-update" => {
                let _ = app.emit("menu:check-update", ());
            }
            "toggle-theme" => {
                let _ = app.emit("menu:toggle-theme", ());
            }
            "mode-pro" => {
                let _ = app.emit("menu:ui-mode", "PRO");
            }
            "mode-simple" => {
                let _ = app.emit("menu:ui-mode", "STANDARD");
            }
            _ => {}
        })

        // 关闭主窗口 = 隐藏到托盘，而不是销毁窗口后再让进程变成"僵尸"：
        // 之前的实现里点关闭按钮会把 main 窗口销毁，进程仍在跑但
        // get_webview_window("main") 永远返回 None —— 再点桌面图标既不会退出
        // 也唤不回窗口，只能杀进程。托盘菜单「退出」才是真的退出。
        .on_window_event(|window, event| {
            if window.label() == "main" {
                // 诊断：主窗口被最小化时 Windows 会把尺寸压到 0/1 或 160x28 这类值，
                // 留一条日志，方便下次再出现「窗口不见了」时直接定位是谁压的。
                if let tauri::WindowEvent::Resized(size) = event {
                    if size.width <= 1 || size.height <= 1 {
                        eprintln!("[window] 主窗口被最小化（Resized {}x{}）", size.width, size.height);
                    }
                    // 圆角区域要跟着窗口尺寸走（Win10 走区域裁剪时尤其必要）
                    #[cfg(windows)]
                    round_window_debounced(window.clone(), MAIN_CORNER_RADIUS);
                }
            }
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                if window.label() == "main" {
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        })

        .setup(|app| {
            // 构建指纹（版权哨兵）：台账见 docs/ip-watch/FINGERPRINTS.md。
            // 这里用 println 而不是日志插件：GUI 子系统下没有 stdout，但字符串照样
            // 会落进二进制，事后 `strings k-desktop-unified.exe` 就能扫出来。
            println!("[KK] build KKQ-FP-3F7A91C8-2026 KKQ-FP-SHELL-91C82026");

            // 主窗口仍然由 tauri.conf.json 创建（visible: true），保持 1.0.10 验证过的路径。
            //
            // 2026-11-25 试过两条 GPU 兜底路线，都不成立，已回退：
            // 1) 设 WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS：Tauri v2 自己会传浏览器参数，
            //    WebView2 就不再读该环境变量，装机版命令行里没有 --disable-gpu；
            // 2) 配置 create:false + 在 setup 里程序化建窗口再 additional_browser_args：
            //    编译与 build() 都返回成功，但窗口不进事件循环 —— show() 无效、
    //    IsWindowVisible 一直 false、EnumWindows 里看不到可见主窗口，
    //    等于主界面丢失。结构性改动风险太大，回退。
            // 现在只保留"检测 + 落盘"（gpu-render.txt），供技术支持判断白屏机器。
            #[cfg(windows)]
            {
                std::thread::spawn(move || {
                    std::thread::sleep(std::time::Duration::from_millis(1000));
                    let _ = detect_software_rendering();
                });
            }

            // 圆角：主窗口靠 transparent + CSS（抗锯齿），托盘弹窗靠区域裁剪。
            #[cfg(windows)]
            {
                if let Some(w) = app.get_webview_window("main") {
                    if let Ok(hwnd) = w.hwnd() {
                        let ok = round_window(
                            hwnd.0 as isize,
                            w.is_maximized().unwrap_or(false),
                            MAIN_CORNER_RADIUS,
                            false,
                        );
                        trace(&format!("主窗口圆角: ok={ok}（由 CSS 负责）"));
                    }
                }
                if let Some(p) = app.get_webview_window("tray-popover") {
                    if let Ok(hwnd) = p.hwnd() {
                        let _ = round_window(
                            hwnd.0 as isize,
                            p.is_maximized().unwrap_or(false),
                            POPOVER_CORNER_RADIUS,
                            true,
                        );
                    }
                }
            }

            let show_item = MenuItem::with_id(app, "show", "显示主窗口", true, None::<&str>)?;
            let quit_item = MenuItem::with_id(app, "quit", "退出", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&show_item, &quit_item])?;

            let icon = app.default_window_icon()
                .ok_or("默认窗口图标不存在")?
                .clone();

            app.manage(AtomicBool::new(false));
            app.manage(file::DialogPathRegistry::default());
            app.manage(update::UpdateCache::default());
            app.manage(runtime::LocalRuntime::default());
            app.manage(net::NetRuntime::default());
            app.manage(Arc::new(BootState::default()));
            crash_report::register_panic_hook(app.package_info().version.to_string());

            TrayIconBuilder::with_id("main-tray")
                .icon(icon)
                .tooltip("KKQuant")
                .menu(&menu)
                .on_menu_event(|app, event| match event.id.as_ref() {
                    "show" => {
                        if let Some(window) = app.get_webview_window("main") {
                            // 最小化状态下 show() 不会还原窗口，必须先 unminimize
                            let _ = window.unminimize();
                            let _ = window.show();
                            let _ = window.set_focus();
                        }
                    }
                    "quit" => {
                        app.exit(0);
                    }
                    _ => {}
                })
                .on_tray_icon_event(|tray, event| {
                    let app = tray.app_handle();
                    match event {
                        tauri::tray::TrayIconEvent::Click {
                            button: tauri::tray::MouseButton::Left,
                            button_state: tauri::tray::MouseButtonState::Up,
                            ..
                        } => {
                            if let Some(window) = app.get_webview_window("main") {
                                // 与菜单「显示主窗口」一致：先还原再显示
                                let _ = window.unminimize();
                                let _ = window.show();
                                let _ = window.set_focus();
                            }
                        }
                        tauri::tray::TrayIconEvent::Enter { position, .. } => {
                            if let Some(flag) = app.try_state::<AtomicBool>() {
                                flag.store(false, Ordering::SeqCst);
                            }
                            if let Some(popover) = app.get_webview_window("tray-popover") {
                                // 以前写死 x-320 / y-210：窗口一改尺寸（加了外部依赖区块）
                                // 弹窗就会盖住鼠标或跑到屏幕外。这里按窗口真实尺寸算，
                                // 并把左上角夹到所在显示器工作区内。
                                let size = popover
                                    .outer_size()
                                    .unwrap_or(tauri::PhysicalSize::new(340, 240));
                                let mut x = position.x - size.width as f64;
                                let mut y = position.y - size.height as f64 - 8.0;
                                if let Ok(Some(monitor)) = popover.current_monitor() {
                                    let origin = monitor.position();
                                    x = x.max(origin.x as f64);
                                    y = y.max(origin.y as f64);
                                }
                                let _ = popover.set_position(tauri::PhysicalPosition::new(x, y));
                                let _ = popover.show();
                            }
                        }
                        tauri::tray::TrayIconEvent::Leave { .. } => {
                            if let Some(flag) = app.try_state::<AtomicBool>() {
                                flag.store(true, Ordering::SeqCst);
                                let app_clone = app.clone();
                                std::thread::spawn(move || {
                                    std::thread::sleep(std::time::Duration::from_millis(200));
                                    if let Some(flag) = app_clone.try_state::<AtomicBool>() {
                                        if flag.load(Ordering::SeqCst) {
                                            if let Some(popover) = app_clone.get_webview_window("tray-popover") {
                                                let _ = popover.hide();
                                            }
                                        }
                                    }
                                });
                            }
                        }
                        _ => {}
                    }
                })
                .build(app)?;

            // 主窗口的显示时机交给窗口配置（visible: true，底色深色），
            // 启动动画由前端在主窗口内绘制成全屏启动层：比"独立透明 splash 窗口"
            // 可靠（实测那个透明窗口的 WebView 在 Windows 上画不出内容），也不会
            // 让用户在环境没准备好时点到半初始化的界面。
            //
            // P0（2026-11-25 真机）：二次启动出现过主窗口停在「最小化 + -32000」、
            // 任务栏看不到窗口的情况。窗口建好后先校正一次，避免初始状态就是隐藏/最小化。
            {
                let handle = app.handle().clone();
                std::thread::spawn(move || {
                    std::thread::sleep(std::time::Duration::from_millis(300));
                    ensure_main_window_visible(&handle, "窗口建立后校正");
                });
            }

            // A：启动期就把本机引擎拉起来。
            // 之前 start_local_runtime 只注册成 command、没人调用，引擎永远不起，
            // 前端所有 /api/advice、/api/health 都是"连接被拒"，被包成"本机量化引擎未连接"。
            // 这里放到后台线程：首次运行要建 venv、装依赖，不能卡住窗口显示。
            // 结束（或跳过）时把状态写进 BootState 并广播，前端启动层据此撤掉。
            {
                let boot_handle = app.handle().clone();
                let boot_state = app.state::<Arc<BootState>>().inner().clone();
                std::thread::spawn(move || {
                    let state = boot_handle.state::<runtime::LocalRuntime>();
                    // 在线模式默认吃云端算力：启动期不白起一个本机引擎（省内存/CPU，
                    // 也让"在线全云"这条路真的不起本机进程）。用户要本机跑策略时由
                    // start_local_runtime 按需拉起。单机模式默认 true，照旧必起。
                    let auto = state
                        .auto_start
                        .lock()
                        .map(|g| *g)
                        .unwrap_or(true);
                    if !auto {
                        eprintln!("[runtime] 在线模式：跳过启动期自动拉起引擎（按需再起）");
                        boot_state.mark_runtime(
                            true,
                            "在线模式：本机引擎按需启动，正在进入主界面…",
                        );
                        let _ = boot_handle.emit("boot:status", "在线模式：本机引擎按需启动，正在进入主界面…");
                        let _ = boot_handle.emit("boot:runtime-ready", true);
                        // 启动完成这一刻再校正几次窗口状态：实测窗口会在这个时间点
                        // 变成最小化（-32000），只看窗口建立时的一次校正不够。
                        for _ in 0..4 {
                            std::thread::sleep(std::time::Duration::from_millis(500));
                            ensure_main_window_visible(&boot_handle, "启动完成后校正");
                        }
                        return;
                    }
                    boot_state.set_status("正在启动本机量化引擎（首次运行要建环境、装依赖，可能要几分钟）…");
                    let _ = boot_handle.emit(
                        "boot:status",
                        "正在启动本机量化引擎（首次运行要建环境、装依赖，可能要几分钟）…",
                    );
                    let ok = match runtime::start_local_runtime(boot_handle.clone(), state) {
                        Ok(text) => {
                            eprintln!("[runtime] 自动启动：{text}");
                            true
                        }
                        Err(text) => {
                            eprintln!("[runtime] 自动启动失败：{text}");
                            // 起不来也要放行：界面里能看引擎状态条并就地修复，
                            // 比一直卡在启动动画上更可诊断。
                            false
                        }
                    };
                    let done_text = if ok {
                        "运行环境已就绪，正在进入主界面…"
                    } else {
                        "本机引擎未能启动，先进入界面（可在设置里一键修复运行环境）"
                    };
                    boot_state.mark_runtime(ok, done_text);
                    let _ = boot_handle.emit("boot:status", done_text);
                    let _ = boot_handle.emit("boot:runtime-ready", ok);
                    // P0：启动完成这一刻窗口可能已被压成最小化，连续校正几次拉回来
                    for _ in 0..4 {
                        std::thread::sleep(std::time::Duration::from_millis(500));
                        ensure_main_window_visible(&boot_handle, "启动完成后校正");
                    }
                });
            }

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            boot_state,
            window::save_window_state,
            window::get_window_state,
            window::check_window_visible,
            window::create_preview_window,
            cache::set_cache,
            cache::get_cache,
            cache::delete_cache,
            cache::set_cache_batch,
            auth::save_token,
            auth::get_token,
            auth::clear_token,
            auth::save_secret,
            auth::get_secret,
            auth::delete_secret,
            file::open_dialog,
            file::write_file,
            file::write_binary_file,
            file::read_file,
            notification::send_notification,
            notification::update_tray_status,
            notification::send_tray_notification,
            notification::emit_tray_status,
            dependency::dependency_snapshot,
            clipboard::write_clipboard,
            clipboard::read_clipboard,
            update::check_update,
            update::update_preflight,
            update::download_and_install,
            update::open_release_page,
            system::get_app_version,
            system::get_system_info,
            system::get_device_fingerprint,
            license_cmd::get_license_status,
            license_cmd::install_license,
            market_app::start_market_app,
            runtime::get_local_ai_token,
            runtime::local_ai_port,
            runtime::start_local_runtime,
            runtime::stop_local_runtime,
            runtime::configure_local_runtime,
            runtime::local_runtime_status,
            runtime::diagnose_local_runtime,
            runtime::get_python_choice,
            runtime::probe_python_interpreter,
            runtime::set_python_choice,
            runtime::install_local_runtime,
            runtime::list_installed_packages,
            runtime::list_bundled_wheels,
            runtime::pip_install_packages,
            runtime::pip_uninstall_package,
            runtime::repair_local_runtime,
            net::net_request,
            net::net_stream,
            net::net_abort,
            net::get_gateway_allow,
            net::set_gateway_allow
        ])
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(|app_handle, event| {
            // 真退出（托盘「退出」/ 进程结束）时把自己拉起的 uvicorn 一并收掉，
            // 否则下次启动会撞上"18788 已被占用"，用户只看到引擎连不上。
            if let tauri::RunEvent::Exit = event {
                if let Some(state) = app_handle.try_state::<runtime::LocalRuntime>() {
                    if let Some(mut child) = state.child.lock().unwrap().take() {
                        let _ = child.kill();
                        let _ = child.wait();
                    }
                }
            }
        });
}

/// 启动编排的结构性自检。
///
/// `lib.rs` 是 Tauri 的装配层（窗口、托盘、命令注册、退出清理），真正的行为只能靠真机点，
/// 但它同时守着几条「删了不会报错、只会在用户机器上出事」的不变式：命令漏注册、
/// 托盘被重复创建、渲染层权限被放宽到任意域名。这些用源码与能力文件做静态断言即可锁住。
#[cfg(test)]
mod startup_invariants {
    const LIB_SRC: &str = include_str!("lib.rs");
    const CAPABILITY: &str = include_str!("../capabilities/main.json");

    use crate::chrono_like_now;

    /// 取出 generate_handler![] 里的命令条目（形如 `auth::save_token` 或 `boot_state`）。
    fn registered_commands() -> Vec<String> {
        let start = LIB_SRC
            .find("generate_handler![")
            .expect("lib.rs 里应有 generate_handler! 宏");
        let body_start = start + "generate_handler![".len();
        let body_end = body_start + LIB_SRC[body_start..].find(']').expect("宏应闭合");
        LIB_SRC[body_start..body_end]
            .split(',')
            .map(|s| s.trim())
            .filter(|s| !s.is_empty())
            .map(|s| s.to_string())
            .collect()
    }

    #[test]
    fn trace_timestamp_is_utc_clock_format() {
        let stamp = chrono_like_now();
        assert_eq!(stamp.len(), 9, "应为 HH:MM:SSZ 共 9 个字符，实际 {stamp}");
        assert!(stamp.ends_with('Z'), "启动日志时间戳必须带 Z 后缀，实际 {stamp}");
        assert_eq!(&stamp[2..3], ":", "小时与分钟之间应为冒号，实际 {stamp}");
        assert_eq!(&stamp[5..6], ":", "分钟与秒之间应为冒号，实际 {stamp}");
        assert!(
            stamp[..8].chars().filter(|c| c.is_ascii_digit()).count() == 6,
            "时间戳主体应全为数字，实际 {stamp}"
        );
    }

    #[test]
    fn command_registry_has_no_duplicates() {
        let mut seen = std::collections::HashSet::new();
        for cmd in registered_commands() {
            assert!(seen.insert(cmd.clone()), "命令重复注册：{cmd}");
        }
    }

    #[test]
    fn critical_commands_stay_registered() {
        // 这些一旦漏注册，前端调用会直接 "command not found"，且编译期无感。
        let required = [
            "boot_state",
            "auth::save_token",
            "auth::get_token",
            "license_cmd::get_license_status",
            "runtime::start_local_runtime",
            "runtime::stop_local_runtime",
            "window::create_preview_window",
            "net::net_request",
            "net::set_gateway_allow",
        ];
        let commands = registered_commands();
        for name in required {
            assert!(
                commands.iter().any(|c| c == name),
                "关键命令 {name} 未出现在 generate_handler! 中"
            );
        }
        assert!(
            commands.len() >= 40,
            "注册命令数量骤减（当前 {}），疑似误删整段",
            commands.len()
        );
    }

    #[test]
    fn tray_is_created_exactly_once() {
        // 只统计业务代码：本测试模块自身也在 include_str 里，必须切掉，否则自己数自己。
        let production = LIB_SRC
            .split("#[cfg(test)]")
            .next()
            .expect("lib.rs 应有业务代码段");
        assert_eq!(
            production.matches("TrayIconBuilder::with_id(").count(),
            1,
            "托盘图标只应创建一次，重复创建会在通知区留多个图标"
        );
        assert!(
            production.contains("\"main-tray\""),
            "托盘 id 变更需同步 update_tray_status 等命令"
        );
    }

    #[test]
    fn capability_keeps_renderer_on_loopback() {
        assert!(
            CAPABILITY.contains("\"windows\": [\"main\"]"),
            "能力文件应只挂主窗口，新增窗口需显式扩权"
        );
        // 只查 allow 列表里的真实条目：description 里会举例提到通配写法，不能按全文否定。
        for line in CAPABILITY.lines().map(str::trim).filter(|l| l.contains("\"url\":")) {
            assert!(
                line.contains("localhost") || line.contains("127.0.0.1"),
                "存在非回环允许项：{line}"
            );
            assert!(
                !line.contains("*:*"),
                "allow 列表不允许通配域名，云端与网关必须走 net_request：{line}"
            );
        }
        assert!(
            CAPABILITY.contains("http:default"),
            "缺少 http:default 时本机引擎 18788 将不可达"
        );
    }
}
