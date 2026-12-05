//! F4：桌面运行时——随包分发私有 Python 3.11.9 + 隔离 venv，启动本机
//! quant-desk（仅绑 127.0.0.1），并生成 KK_LOCAL_TOKEN 供前端与 Python 服务共享。
//! 不使用 externalBin（Python 是目录 + 大量 wheel，不适合 externalBin）。
//!
//! 启动流程：
//!   1. 解析随包私有 Python（resources/python/3.11.9），缺失则回退系统 python（仅开发可用）；
//!   2. 首次运行在 %APPDATA%/KK/runtime/venv 建隔离 venv，并从 resources/wheels 离线安装 quant-desk；
//!   3. 选端口（优先 18788，占用则随机空闲），注入 KK_LOCAL_TOKEN；
//!   4. `python -m uvicorn quant_desk.api.app:app --host 127.0.0.1 --port <port>`；
//!   5. 30s 内轮询 /api/health，失败重试最多 3 次；全部失败返回“修复安装”提示。

use std::fs::OpenOptions;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter, Manager, State};

/// 首选监听端口；占用则回落到随机空闲端口
pub const PREFERRED_PORT: u16 = 18788;

/// 私有内核（kkcore）首选端口；占用则回落到随机空闲端口
pub const PREFERRED_CORE_PORT: u16 = 18791;

/// 启动层阶段推送（P3）：启动层按文案把进度归到「检查环境 → 准备依赖 → 启动引擎 → 进入界面」，
/// 每个阶段各发一次，用户能看出卡在哪一步，而不是只看到「已等待 N 秒」。
fn emit_boot(app: &AppHandle, text: &str) {
    let _ = app.emit("boot:status", text);
}

/// Windows：把引擎进程挂进一个「随壳进程一起回收」的 Job Object。
///
/// 为什么需要它：`taskkill /F`、崩溃、任务管理器结束进程都**不会**触发
/// `RunEvent::Exit`，lib.rs 里那条 `child.kill()` 根本跑不到，于是 python 引擎
/// 留在 18788 上继续跑——用户看到的是“窗口关了、引擎还在”，下次启动还会复用
/// 这个野生实例（2026-12-01 真机复现：kill 掉 k-desktop-unified 后引擎仍在监听）。
///
/// Job 设 `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`：壳进程一死，系统关掉最后一个 job
/// 句柄，引擎被一并收走，不依赖任何“正常退出”路径。
///
/// 句柄必须活到进程结束（存 static，故意不 CloseHandle）：提前关闭 = 立刻杀引擎。
#[cfg(windows)]
mod engine_job {
    use std::ffi::c_void;
    use std::os::windows::io::AsRawHandle;
    use std::process::Child;
    use std::sync::Mutex;

    #[repr(C)]
    struct BasicLimit {
        per_process_user_time: i64,
        per_job_user_time: i64,
        limit_flags: u32,
        minimum_working_set: usize,
        maximum_working_set: usize,
        active_process_limit: u32,
        affinity: usize,
        priority_class: u32,
        scheduling_class: u32,
    }

    #[repr(C)]
    struct IoCounters {
        read_operations: u64,
        write_operations: u64,
        other_operations: u64,
        read_bytes: u64,
        write_bytes: u64,
        other_bytes: u64,
    }

    #[repr(C)]
    struct ExtLimit {
        basic: BasicLimit,
        io: IoCounters,
        process_memory_limit: usize,
        job_memory_limit: usize,
        peak_process_memory: usize,
        peak_job_memory: usize,
    }

    #[link(name = "kernel32")]
    extern "system" {
        fn CreateJobObjectW(attributes: *mut c_void, name: *const u16) -> *mut c_void;
        fn SetInformationJobObject(job: *mut c_void, class: i32, info: *mut c_void, len: u32) -> i32;
        fn AssignProcessToJobObject(job: *mut c_void, process: *mut c_void) -> i32;
        fn CloseHandle(handle: *mut c_void) -> i32;
    }

    const JOB_OBJECT_EXTENDED_LIMIT_INFORMATION: i32 = 9;
    const JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE: u32 = 0x0000_2000;

    /// job 句柄（0 = 还没创建）。故意泄漏到进程结束，见上面的注释。
    static JOB: Mutex<usize> = Mutex::new(0);

    pub fn adopt(child: &Child) -> Result<(), String> {
        let mut guard = JOB.lock().unwrap_or_else(|e| e.into_inner());
        if *guard == 0 {
            let job = unsafe { CreateJobObjectW(std::ptr::null_mut(), std::ptr::null()) };
            if job.is_null() {
                return Err("CreateJobObjectW 失败".to_string());
            }
            let mut info: ExtLimit = unsafe { std::mem::zeroed() };
            info.basic.limit_flags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            let ok = unsafe {
                SetInformationJobObject(
                    job,
                    JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                    &mut info as *mut ExtLimit as *mut c_void,
                    std::mem::size_of::<ExtLimit>() as u32,
                )
            };
            if ok == 0 {
                unsafe { CloseHandle(job) };
                return Err("SetInformationJobObject 失败".to_string());
            }
            *guard = job as usize;
        }
        let job = *guard as *mut c_void;
        let process = child.as_raw_handle() as *mut c_void;
        let ok = unsafe { AssignProcessToJobObject(job, process) };
        if ok == 0 {
            return Err("AssignProcessToJobObject 失败（可能已被别的 job 独占）".to_string());
        }
        Ok(())
    }
}

/// 去掉 Windows 的 verbatim 前缀（`\\?\C:\...`）。
///
/// Tauri 的 `resource_dir()` 在 Windows 上返回的就是 verbatim 路径，原样交给
/// `python -m venv` 会把这个前缀写进 venv 的 `pyvenv.cfg`（`home = \\?\C:\...`），
/// 而 CPython 的 getpath 认不出带前缀的 base 路径——venv 里的解释器连 `encodings`
/// 都找不到（`Fatal Python error: init_fs_encoding`），随后引擎只能回退到没装依赖的
/// 随包 python，用户点回测就看到「需要可选依赖 pip install -e .[backtest]」。
/// 所有要交给子进程的路径都先过这一层。
fn plain_path(p: &Path) -> PathBuf {
    #[cfg(windows)]
    {
        let s = p.to_string_lossy();
        if let Some(rest) = s.strip_prefix(r"\\?\UNC\") {
            return PathBuf::from(format!(r"\\{rest}"));
        }
        if let Some(rest) = s.strip_prefix(r"\\?\") {
            return PathBuf::from(rest.to_string());
        }
    }
    p.to_path_buf()
}
/// 健康轮询单次总时长上限。首次冷启动要 import onnxruntime（首次解压/初始化可能
/// 超过 30 秒），给短了会把"正在启动"误判成"起不来"，然后白白换端口重启一遍。
const HEALTH_TIMEOUT: Duration = Duration::from_secs(60);
/// 单次 /api/health 读取超时。该端点会顺带探 FQGate 与交易端，上游没起时实测
/// 2.5–2.8 秒才回，2 秒必然假阴性（曾导致 60s 后误杀正在正常服务的引擎）。
const HEALTH_READ_TIMEOUT: Duration = Duration::from_secs(6);
/// 启动失败重试次数
const MAX_LAUNCH_RETRIES: u32 = 3;

/// 取锁时容忍中毒：持有锁的线程 panic 过一次，Mutex 会进入 poisoned 状态，
/// 继续 `lock().unwrap()` 会让后续每一次取锁都连锁 panic、整个客户端退出。
/// 交易状态可能已经不一致，但"带着可能过期的状态继续跑、由 /api/health 兜底报异常"，
/// 比"客户端直接消失"更可控。
fn lock_or_recover<T>(m: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    match m.lock() {
        Ok(guard) => guard,
        Err(poisoned) => poisoned.into_inner(),
    }
}

/// 运行时托管状态（由 lib.rs 在 setup 阶段 manage）
pub struct LocalRuntime {
    pub child: Mutex<Option<Child>>,
    pub port: Mutex<u16>,
    pub token: Mutex<String>,
    /// 最近一次启动的结果（"ready on ..." / 失败原因）。setup 后台启动与前端
    /// 兜底启动共用它，前端「运行环境自检」不用再猜引擎到底起没起。
    pub status: Mutex<String>,
    /// 启动互斥：setup 自动启动与前端兜底调用可能同时进来，
    /// 没有它两条路径会各自 spawn 一个 uvicorn（第二个抢不到端口）。
    pub start_guard: Mutex<()>,
    /// 是否允许"启动期自动拉起引擎"。
    /// 单机模式 true（必起）；在线模式 false（全云运行，本机运行策略时按需拉起）。
    /// 持久化在 `%APPDATA%/KK/runtime/engine-intent`，否则下次冷启动又会在
    /// 在线模式下白白起一个引擎（在线用户根本没用到本机算力）。
    pub auto_start: Mutex<bool>,
    /// 一键修复进行中标记：修复会删 venv、杀引擎、重装依赖（几分钟），
    /// 并发点第二次会删掉第一次刚建到一半的 venv。用它把重入挡在门外。
    pub repairing: Mutex<bool>,
}

impl Default for LocalRuntime {
    fn default() -> Self {
        Self {
            child: Mutex::new(None),
            port: Mutex::new(PREFERRED_PORT),
            token: Mutex::new(String::new()),
            status: Mutex::new("未启动".to_string()),
            start_guard: Mutex::new(()),
            auto_start: Mutex::new(read_engine_intent()),
            repairing: Mutex::new(false),
        }
    }
}

impl LocalRuntime {
    /// 记录状态；锁被毒化也继续写（状态只是给人看的，不能因此把启动流程卡死）
    fn set_status(&self, text: impl Into<String>) {
        let text = text.into();
        match self.status.lock() {
            Ok(mut g) => *g = text,
            Err(e) => *e.into_inner() = text,
        }
    }
}

impl LocalRuntime {
    /// 返回（并在首次时生成）本机 token
    fn token(&self) -> String {
        let mut g = lock_or_recover(&self.token);
        if g.is_empty() {
            *g = gen_token();
        }
        g.clone()
    }
}

// --- 用户可选的本地 Python 环境（引导设置 / 依赖管理）-----------------------
// 配置写在 %APPDATA%/KK/runtime/，与 venv / 日志同目录；不联网、不依赖前端存储。

const PYTHON_CHOICE_FILE: &str = "python-choice.json";
const INSTALLED_EXTRAS_FILE: &str = "installed-extras.json";
const PIP_LOG_FILE: &str = "pip-install.log";

/// 用户选择的 Python 来源。`bundled`=随包私有解释器；`custom`=用户指定的本机解释器。
/// `venv_base_fingerprint` 记录"当前 venv 是用哪个基础解释器建的"，指纹不符即重建。
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct PythonChoice {
    pub mode: String,
    pub custom_path: String,
    pub venv_base_fingerprint: String,
    pub updated_at: u64,
}

impl Default for PythonChoice {
    fn default() -> Self {
        Self {
            mode: "bundled".into(),
            custom_path: String::new(),
            venv_base_fingerprint: String::new(),
            updated_at: 0,
        }
    }
}

#[derive(Debug, Serialize)]
pub struct PythonChoiceInfo {
    pub mode: String,
    pub custom_path: String,
    pub custom_path_exists: bool,
    pub bundled_exists: bool,
    pub venv_ready: bool,
    pub venv_base: String,
    pub current_interpreter: String,
    pub current_version: String,
    pub runtime_status: String,
}

#[derive(Debug, Serialize)]
pub struct PythonProbeResult {
    pub ok: bool,
    pub version: String,
    pub can_venv: bool,
    pub ready: bool,
    pub reason: String,
}

#[derive(Debug, Serialize)]
pub struct PipPackageInfo {
    pub name: String,
    pub version: String,
}

fn now_secs() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

fn runtime_dir_path() -> Option<PathBuf> {
    dirs::data_dir().map(|d| d.join("KK").join("runtime"))
}

fn python_choice_path() -> Option<PathBuf> {
    runtime_dir_path().map(|d| d.join(PYTHON_CHOICE_FILE))
}

fn installed_extras_path() -> Option<PathBuf> {
    runtime_dir_path().map(|d| d.join(INSTALLED_EXTRAS_FILE))
}

fn read_python_choice() -> PythonChoice {
    let Some(path) = python_choice_path() else {
        return PythonChoice::default();
    };
    match std::fs::read_to_string(&path) {
        Ok(text) => serde_json::from_str::<PythonChoice>(&text).unwrap_or_default(),
        Err(_) => PythonChoice::default(),
    }
}

fn write_python_choice(choice: &PythonChoice) -> Result<(), String> {
    let path = python_choice_path().ok_or("无法定位用户数据目录（%APPDATA%）")?;
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    }
    let text = serde_json::to_string_pretty(choice).map_err(|e| e.to_string())?;
    std::fs::write(&path, text).map_err(|e| format!("写入环境配置失败（{}）: {e}", path.display()))
}

/// 引擎通道令牌（QD_CHANNEL_TOKEN）：Java 后端程序化下单时以 X-Channel-Token
/// 头携带。持久化在 %APPDATA%/KK/runtime/channel-token——内容固定不变，Java 侧
/// （quant.broker.quant-desk.channel-token）配一次即可，不必随引擎重启轮换。
/// 用户显式设置了同名环境变量时以环境变量为准（运维可覆盖）。
fn channel_token(runtime_dir: &Path) -> Result<String, String> {
    if let Ok(t) = std::env::var("QD_CHANNEL_TOKEN") {
        let t = t.trim().to_string();
        if !t.is_empty() {
            return Ok(t);
        }
    }
    let path = runtime_dir.join("channel-token");
    if let Ok(existing) = std::fs::read_to_string(&path) {
        let t = existing.trim().to_string();
        if !t.is_empty() {
            return Ok(t);
        }
    }
    let t = gen_token();
    std::fs::write(&path, &t).map_err(|e| format!("写入通道令牌失败（{}）: {e}", path.display()))?;
    Ok(t)
}

fn read_installed_extras() -> Vec<String> {
    installed_extras_path()
        .and_then(|p| std::fs::read_to_string(p).ok())
        .and_then(|t| serde_json::from_str::<Vec<String>>(&t).ok())
        .unwrap_or_default()
}

fn write_installed_extras(packages: &[String]) -> Result<(), String> {
    let path = installed_extras_path().ok_or("无法定位用户数据目录（%APPDATA%）")?;
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    }
    let text = serde_json::to_string_pretty(packages).map_err(|e| e.to_string())?;
    std::fs::write(&path, text).map_err(|e| format!("写入依赖清单失败（{}）: {e}", path.display()))
}

/// 基础解释器指纹：路径 + 版本 + 可执行文件 mtime。任一变化即视为换了 Python，venv 需重建。
fn interp_fingerprint(python: &Path) -> String {
    let mut s = format!("{}|{}", python.to_string_lossy(), probe_version(python));
    if let Ok(meta) = std::fs::metadata(python) {
        if let Ok(t) = meta.modified() {
            if let Ok(d) = t.duration_since(UNIX_EPOCH) {
                s.push_str(&format!("|{}", d.as_secs()));
            }
        }
    }
    s
}

/// "Python 3.11.9" → Some((3, 11))
fn parse_python_minor(version: &str) -> Option<(u32, u32)> {
    let nums: Vec<u32> = version
        .split(|c: char| !c.is_ascii_digit())
        .filter(|s| !s.is_empty())
        .filter_map(|s| s.parse::<u32>().ok())
        .collect();
    if nums.len() >= 2 {
        Some((nums[0], nums[1]))
    } else {
        None
    }
}

/// 当前 venv 的解释器路径（用于依赖管理命令）；venv 不存在时返回 Ok(路径)，由调用方判存在。
fn venv_python_from(runtime_dir: &Path) -> PathBuf {
    if cfg!(target_os = "windows") {
        runtime_dir.join("venv").join("Scripts").join("python.exe")
    } else {
        runtime_dir.join("venv").join("bin").join("python3")
    }
}

/// 包名校验：只接受 PEP 508 风格名（可带 ==/>= 等版本约束），不收路径 / 选项 / shell 元字符。
/// Command 用 args 数组本就无 shell 注入面，这里再挡一层，避免用户把 `-i http://evil` 塞进包名。
fn validate_pkg_name(name: &str) -> Result<(), String> {
    let n = name.trim();
    if n.is_empty() || n.len() > 120 {
        return Err("包名不能为空且不能超过 120 字符".into());
    }
    if n.starts_with('-')
        || n.contains('/')
        || n.contains('\\')
        || n.contains(';')
        || n.contains('&')
        || n.contains('|')
        || n.contains('$')
        || n.contains('`')
        || n.contains('"')
        || n.contains('\'')
    {
        return Err(format!("包名含非法字符：{n}"));
    }
    let base = n
        .split(|c: char| matches!(c, '=' | '<' | '>' | '!' | '~' | '[' | ' '))
        .next()
        .unwrap_or("")
        .trim();
    if base.is_empty()
        || !base.chars().next().map(|c| c.is_ascii_alphanumeric()).unwrap_or(false)
        || !base.chars().all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_' || c == '.')
    {
        return Err(format!("不是合法的 Python 包名：{n}"));
    }
    Ok(())
}

#[tauri::command]
pub fn get_local_ai_token(state: State<'_, LocalRuntime>) -> String {
    state.token()
}

#[tauri::command]
pub fn local_ai_port(state: State<'_, LocalRuntime>) -> u16 {
    *lock_or_recover(&state.port)
}

#[tauri::command]
pub fn stop_local_runtime(state: State<'_, LocalRuntime>) -> String {
    if let Some(mut c) = lock_or_recover(&state.child).take() {
        let _ = c.kill();
        remove_engine_lock();
        "stopped".into()
    } else {
        "not running".into()
    }
}

/// 由前端在模式切换时调用：决定"启动期要不要自动拉起本机引擎"。
///
/// 单机模式（`enabled=true`）：必起。
/// 在线模式（`enabled=false`）：不在启动期起，用户要本机跑策略时再按需
/// `start_local_runtime`——在线模式默认吃云端算力，白起一个引擎只是占内存和 CPU。
/// 这里**不杀**正在运行的引擎：模式切换不该让用户眼前的本地数据突然断流。
#[tauri::command]
pub fn configure_local_runtime(enabled: bool, state: State<'_, LocalRuntime>) -> String {
    let mut guard = match state.auto_start.lock() {
        Ok(g) => g,
        Err(e) => e.into_inner(),
    };
    *guard = enabled;
    drop(guard);
    write_engine_intent(enabled);
    let running = state.child.lock().map(|g| g.is_some()).unwrap_or(false);
    format!("auto_start={enabled}，引擎{}", if running { "运行中" } else { "未运行" })
}

/// 引擎意图的持久化文件：`%APPDATA%/KK/runtime/engine-intent`，内容 `on` / `off`。
/// 缺失按 `on`（首次安装的用户默认单机模式，必须先能跑起来）。
fn engine_intent_path() -> Option<PathBuf> {
    dirs::data_dir()
        .map(|d| d.join("KK").join("runtime").join("engine-intent"))
}

fn read_engine_intent() -> bool {
    let Some(path) = engine_intent_path() else {
        return true;
    };
    match std::fs::read_to_string(&path) {
        Ok(text) => parse_engine_intent(&text),
        Err(_) => true,
    }
}

/// 意图文件内容 → 是否自动启动。只有明确写 `off` 才算关；空/乱写仍按 `on`
/// （"读不懂就按单机模式起"比"读不懂就静默不起、用户以为坏了"更安全）。
fn parse_engine_intent(text: &str) -> bool {
    !text.trim().eq_ignore_ascii_case("off")
}

fn write_engine_intent(enabled: bool) {
    let Some(path) = engine_intent_path() else {
        return;
    };
    if let Some(dir) = path.parent() {
        let _ = std::fs::create_dir_all(dir);
    }
    let text = if enabled { "on" } else { "off" };
    let _ = std::fs::write(&path, text);
}

/// 引擎级单实例锁文件（应用层 single-instance 只保证"一个客户端窗口"，
/// 自检脚本 / CLI / 另一个安装位仍可能起第二个引擎去抢同一个 sqlite 库）。
fn engine_lock_path(runtime_dir: &Path) -> PathBuf {
    runtime_dir.join("engine.lock")
}

fn remove_engine_lock() {
    let Some(dir) = dirs::data_dir().map(|d| d.join("KK").join("runtime")) else {
        return;
    };
    let _ = std::fs::remove_file(engine_lock_path(&dir));
}

/// 锁文件里记的端口（另一个实例写进去的），没有则 None
fn read_lock_port(path: &Path) -> Option<u16> {
    let text = std::fs::read_to_string(path).ok()?;
    text.lines()
        .find_map(|line| line.strip_prefix("port="))
        .and_then(|v| v.trim().parse::<u16>().ok())
}

/// 锁文件里记的「拉起引擎的那个客户端进程」PID
fn read_lock_pid(path: &Path) -> Option<u32> {
    let text = std::fs::read_to_string(path).ok()?;
    text.lines()
        .find_map(|line| line.strip_prefix("pid="))
        .and_then(|v| v.trim().parse::<u32>().ok())
}

/// 进程是否还活着。查不到就按"活着"处理：宁可多等一会儿，也不要误判而叠起第二份引擎。
#[cfg(windows)]
fn pid_alive(pid: u32) -> bool {
    let out = Command::new("tasklist")
        .args(["/FI", &format!("PID eq {pid}"), "/FO", "CSV", "/NH"])
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .output();
    match out {
        Ok(o) => String::from_utf8_lossy(&o.stdout).contains(&pid.to_string()),
        Err(_) => true,
    }
}

#[cfg(not(windows))]
fn pid_alive(_pid: u32) -> bool {
    true
}

fn lock_port_reachable(port: u16) -> bool {
    TcpStream::connect_timeout(
        &SocketAddr::from(([127, 0, 0, 1], port)),
        Duration::from_millis(800),
    )
    .is_ok()
}

/// spawn 成功后把端口写进锁文件：等待方据此判断"是活跃实例"，而不是崩溃残留。
fn write_lock_port(path: &Path, port: u16) {
    if let Ok(mut f) = OpenOptions::new().append(true).open(path) {
        let _ = writeln!(f, "port={port}");
    }
}

/// 抢锁结果
enum EngineLock {
    /// 抢到了：路径交给调用方，spawn 成功后写 port
    Acquired(PathBuf),
    /// 已有实例在跑（端口可连）：直接复用
    Reused(u16),
}

/// 抢引擎锁。已有锁时：等它把端口写出来并确认可连（另一个客户端首次建 venv 时
/// 还没开始监听）；等不到就认定是崩溃残留，清掉重来。
///
/// 复用的前提是「端口上那个引擎的代码指纹与当前客户端一致」：升级客户端后
/// resources 里的引擎源码已经换了，旧进程还跑着上一版代码，直接复用就是
/// 「升级了但新代码不生效」。指纹不符时先停掉旧引擎，再重新抢锁拉起。
fn acquire_engine_lock(
    runtime_dir: &Path,
    log_path: &Path,
    expected_fp: &str,
) -> Result<EngineLock, String> {
    // 给另一个实例最多 20s 把端口写出来（首启要建 venv，慢是正常的）
    let lock = acquire_engine_lock_with_wait(runtime_dir, log_path, Duration::from_secs(20))?;
    if let EngineLock::Reused(port) = lock {
        if engine_matches_with_wait(port, expected_fp, Duration::from_secs(10)) {
            return Ok(EngineLock::Reused(port));
        }
        let _ = append_line(
            log_path,
            &format!(
                "[runtime] 锁上的实例（port={port}）引擎指纹与当前客户端不一致，停止旧引擎后重新拉起"
            ),
        );
        retire_engine(port, log_path);
        // 旧锁的持有者多半是已退出的上一版客户端；清掉后重新抢，避免白等第二回。
        let _ = std::fs::remove_file(engine_lock_path(runtime_dir));
        return acquire_engine_lock_with_wait(runtime_dir, log_path, Duration::from_secs(5));
    }
    Ok(lock)
}

/// 端口上那个实例该怎么处理（复用 / 停掉重拉 / 直接拉起新的）
enum ReuseDecision {
    /// 同版本且健康：直接复用
    Reuse,
    /// 是 quant-desk，但指纹不符或长时间不应答：停掉再重拉
    Retire,
    /// 端口空着，或占着端口的不是 quant-desk：正常走 spawn
    Spawn,
}

/// 判断端口上已有实例能否复用。
///
/// 只认「健康 + 引擎指纹与当前客户端一致」的实例：
/// - 升级后引擎源码变了，旧实例指纹必然不同，复用会让新代码不生效；
/// - 旧实例若监听但长时间不应答（卡死/还在启动），等 20s 仍拿不到指纹就按残留清理，
///   否则前端会一直等一个永远不会应答的端口，表现为「本机引擎未连接」。
fn wait_reusable_engine(port: u16, expected_fp: &str, log_path: &Path) -> ReuseDecision {
    if !port_listening(port) {
        return ReuseDecision::Spawn;
    }
    let deadline = Instant::now() + Duration::from_secs(20);
    loop {
        match probe_health(port) {
            HealthProbe::NotFound => return ReuseDecision::Spawn,
            HealthProbe::Ready(fp) if fp == expected_fp => return ReuseDecision::Reuse,
            HealthProbe::Ready(fp) => {
                let _ = append_line(
                    log_path,
                    &format!(
                        "[runtime] 端口 {port} 上的引擎指纹 {fp} 与当前客户端 {expected_fp} 不一致（升级前遗留），停止后重新拉起"
                    ),
                );
                return ReuseDecision::Retire;
            }
            HealthProbe::Foreign => return ReuseDecision::Spawn,
            HealthProbe::Starting => {
                if Instant::now() >= deadline {
                    let _ = append_line(
                        log_path,
                        &format!(
                            "[runtime] 端口 {port} 上的服务 20s 内没有返回可识别的健康响应，按残留实例清理"
                        ),
                    );
                    return ReuseDecision::Retire;
                }
                std::thread::sleep(Duration::from_millis(500));
            }
        }
    }
}

/// 端口上的引擎是否与当前客户端同版本（锁复用路径用）。启动中的实例给一点等待时间。
fn engine_matches_with_wait(port: u16, expected_fp: &str, wait: Duration) -> bool {
    let deadline = Instant::now() + wait;
    loop {
        match probe_health(port) {
            HealthProbe::Ready(fp) => return fp == expected_fp,
            HealthProbe::NotFound | HealthProbe::Foreign => return false,
            HealthProbe::Starting => {
                if Instant::now() >= deadline {
                    return false;
                }
                std::thread::sleep(Duration::from_millis(500));
            }
        }
    }
}

/// 同上，等待时长可注入（单测里不能真等 20 秒）。
fn acquire_engine_lock_with_wait(
    runtime_dir: &Path,
    log_path: &Path,
    wait: Duration,
) -> Result<EngineLock, String> {
    let path = engine_lock_path(runtime_dir);
    let create = |path: &Path| -> std::io::Result<std::fs::File> {
        OpenOptions::new().write(true).create_new(true).open(path)
    };
    match create(&path) {
        Ok(mut f) => {
            let _ = writeln!(f, "pid={}", std::process::id());
            Ok(EngineLock::Acquired(path))
        }
        Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {
            // 锁的持有进程已经退出（升级前的客户端留下的锁）：直接接管。
            // 不先判活的话，升级后第一次启动要白等满 20 秒才清理残留。
            if let Some(pid) = read_lock_pid(&path) {
                if !pid_alive(pid) {
                    let _ = append_line(
                        log_path,
                        &format!("[runtime] 引擎锁持有进程 pid={pid} 已退出，按残留接管"),
                    );
                    let _ = std::fs::remove_file(&path);
                    let mut f = create(&path).map_err(|e| {
                        format!("引擎锁不可用（{}）: {e}", path.display())
                    })?;
                    let _ = writeln!(f, "pid={}", std::process::id());
                    return Ok(EngineLock::Acquired(path));
                }
            }
            let deadline = Instant::now() + wait;
            while Instant::now() < deadline {
                if let Some(port) = read_lock_port(&path) {
                    if lock_port_reachable(port) {
                        let _ = append_line(
                            log_path,
                            &format!("[runtime] 检测到已有引擎实例（lock, port={port}），复用"),
                        );
                        return Ok(EngineLock::Reused(port));
                    }
                }
                std::thread::sleep(Duration::from_millis(500).min(wait));
            }
            let _ = append_line(log_path, "[runtime] 引擎锁超时未看到可连端口，按崩溃残留清理");
            let _ = std::fs::remove_file(&path);
            match create(&path) {
                Ok(mut f) => {
                    let _ = writeln!(f, "pid={}", std::process::id());
                    Ok(EngineLock::Acquired(path))
                }
                Err(e2) => Err(format!("引擎锁不可用（{}）: {e2}", path.display())),
            }
        }
        Err(e) => Err(format!("引擎锁不可用（{}）: {e}", path.display())),
    }
}

#[tauri::command]
pub fn start_local_runtime(
    app: AppHandle,
    state: State<'_, LocalRuntime>,
) -> Result<String, String> {
    // 串行化：setup 的后台自动启动和前端兜底调用可能同时进来。
    // 没有这个锁，两条路径会各自 spawn 一个 uvicorn，后起的那个抢不到端口。
    let _guard = match state.start_guard.lock() {
        Ok(g) => g,
        Err(e) => e.into_inner(),
    };
    state.set_status("启动中…（首次运行需要建 venv 并安装依赖，可能要几分钟）");
    let result = launch_inner(&app, &state);
    match &result {
        Ok(text) => state.set_status(text.clone()),
        Err(text) => state.set_status(text.clone()),
    }
    result
}

fn launch_inner(app: &AppHandle, state: &LocalRuntime) -> Result<String, String> {
    let token = state.token();
    let resources = app
        .path()
        .resource_dir()
        .map_err(|e| format!("无法定位资源目录: {e}"))?;

    let data_dir = dirs::data_dir().ok_or("无法定位用户数据目录（%APPDATA%）")?;
    let runtime_dir = data_dir.join("KK").join("runtime");
    std::fs::create_dir_all(&runtime_dir)
        .map_err(|e| format!("创建运行时目录失败（{}）: {e}", runtime_dir.display()))?;
    // 启动失败时用户唯一能拿到的证据：子进程 stdout/stderr 全部落到这个文件，
    // 与下面 Err 文案里写的路径保持一致（之前只写提示、不建文件，等于没有日志）。
    let log_path = runtime_dir.join("quant-desk.log");
    let venv_dir = runtime_dir.join("venv");

    let quant_desk = resources.join("quant-desk");
    if !quant_desk.exists() {
        return Err("quant-desk 资源缺失（请检查 bundle.resources 配置）".into());
    }
    // 源码布局是 quant-desk/src/quant_desk，uvicorn 的 `quant_desk.api.app:app`
    // 需要能 import 到包：带 PYTHONPATH 才不用先 pip install 到 site-packages。
    let src_dir = {
        let staged = quant_desk.join("src");
        if staged.join("quant_desk").exists() {
            staged
        } else if cfg!(debug_assertions) {
            // 开发构建不跑 stage_client_src.py 时退回仓库源码（发布构建不会走这里）
            Path::new(env!("CARGO_MANIFEST_DIR"))
                .join("..")
                .join("quant-desk")
                .join("src")
        } else {
            staged
        }
    };
    // 引擎代码指纹：升级客户端会替换 resources 里的引擎源码，指纹随之变化。
    // 端口上那个实例若指纹不同，说明是升级前拉起的旧引擎——直接复用就会
    // 「升级了但新代码不生效」。引擎启动时把它写进环境变量，由 /api/health 回报。
    let engine_fp = engine_fingerprint(&src_dir, &quant_desk.join("pyproject.toml"));

    // S3 / B3：内核是独立可执行文件，由客户端引擎按需拉起。两种来源：
    //   1. resources/kkcore/kkcore.exe —— 开发/内部构建手工暂存的整包；
    //   2. resources/core-package.json —— 发布包只带描述文件（内核包 87MB，
    //      随安装包分发会超过发布站单附件上限），由引擎首次启动时下载到
    //      runtime_dir/kkcore，再用 QD_CORE_BIN 指过去。
    // 两者都没有时保持 inproc，开发环境行为不变。
    let core_exe_name = if cfg!(windows) { "kkcore.exe" } else { "kkcore" };
    let bundled_core = resources.join("kkcore").join(core_exe_name);
    let has_bundled_core = bundled_core.exists();
    let core_pkg = resources.join("core-package.json");
    let core_bin = if has_bundled_core {
        bundled_core
    } else {
        runtime_dir.join("kkcore").join(core_exe_name)
    };
    let core_port = if has_bundled_core || package_has_url(&core_pkg) {
        Some(find_free_port(PREFERRED_CORE_PORT, &log_path)?)
    } else {
        None
    };

    // 已运行且同版本才复用；是旧版本 / 卡死的实例则先停掉再重拉。
    // 这里刻意不要求 child 是自己拉起的：18788 上可能跑着上一进程留下的实例，
    // 再起一个只会让两份实例抢同一个 sqlite 库。但不能无条件复用：升级后旧引擎
    // 仍在跑上一版代码，会让修复/新功能全部落空（P1 实测复现）。
    {
        let port = *lock_or_recover(&state.port);
        match wait_reusable_engine(port, &engine_fp, &log_path) {
            ReuseDecision::Reuse => {
                eprintln!("[runtime] 127.0.0.1:{port} 已有同版本引擎在服务，直接复用");
                emit_boot(
                    app,
                    &format!("检测到已在运行的引擎（127.0.0.1:{port}），直接复用，正在进入主界面…"),
                );
                return Ok(format!("already running on 127.0.0.1:{port}（复用已在运行的实例）"));
            }
            ReuseDecision::Retire => {
                emit_boot(app, "检测到升级前遗留的旧引擎，正在停止并重新拉起…");
                retire_engine(port, &log_path);
            }
            ReuseDecision::Spawn => {}
        }
        // 清理残留进程：端口不通但手里还攥着子进程，说明它已经僵死
        if let Some(mut c) = lock_or_recover(&state.child).take() {
            let _ = c.kill();
            let _ = c.wait();
        }
    }

    // 程序化下单通道令牌：生成一次、落盘复用（缺失会导致引擎报 token_missing，
    // 通道页把 fqgate 显示成"未就绪"——即"客户端无法识别交易功能"的根因之一）
    let channel_token = channel_token(&runtime_dir)?;

    // 引擎级单实例：应用层 single-instance 只挡"第二个客户端窗口"，
    // 自检脚本 / CLI / 另一份安装仍可能再起一个引擎抢同一个 sqlite 库（写锁冲突，
    // 表现为随机 "database is locked"/数据读不全）。这里用锁文件把这条也挡住；
    // 已有可连且同版本的实例直接复用，不重复 spawn、也不重复建 venv。
    let lock_path = match acquire_engine_lock(&runtime_dir, &log_path, &engine_fp)? {
        EngineLock::Reused(port) => {
            *lock_or_recover(&state.port) = port;
            return Ok(format!("already running on 127.0.0.1:{port}（复用已在运行的实例）"));
        }
        EngineLock::Acquired(path) => path,
    };

    // 注意顺序：先找"已经装好的解释器"（venv / 显式指定），找不到才需要去解析
    // Python 来建 venv。否则一台已经建好 venv 的机器，会因为 PATH 里没有
    // python 而直接报"未找到私有 Python"，明明可以直接复用。
    emit_boot(app, "正在检查并准备 Python 运行环境（venv / 依赖）…");
    let venv_python = ensure_venv(&resources, &venv_dir, &log_path)?;
    emit_boot(app, "运行环境已就绪，正在启动本机引擎…");

    let mut last_err = String::from("未知错误");
    for attempt in 1..=MAX_LAUNCH_RETRIES {
        // 退避：三次紧接重试在"端口刚释放 / 依赖刚装完"这类瞬时失败上没有意义，
        // 只会把 60s 健康窗口连坐。1s → 3s → 6s。
        if attempt > 1 {
            let backoff = Duration::from_secs(match attempt {
                2 => 1,
                3 => 3,
                _ => 6,
            });
            std::thread::sleep(backoff);
        }
        let port = find_free_port(PREFERRED_PORT, &log_path)?;
        // 绑定地址默认 127.0.0.1（只本机可用）。跨机接入（Java 后端在另一台机器直连
        // 本机引擎）时用 QD_BIND_HOST=0.0.0.0 显式打开，并必须自行加防火墙白名单 +
        // QD_CHANNEL_TOKEN，否则交易 API 会对整个局域网裸奔。
        let bind_host = std::env::var("QD_BIND_HOST")
            .ok()
            .map(|s| s.trim().to_string())
            .filter(|s| !s.is_empty())
            .unwrap_or_else(|| "127.0.0.1".to_string());
        let mut cmd = Command::new(&venv_python);
        sanitize_python_env(&mut cmd);
        prepend_vc_runtime(&mut cmd, &resources);
        cmd.arg("-m")
            .arg("uvicorn")
            .arg("quant_desk.api.app:app")
            .arg("--host")
            .arg(&bind_host)
            .arg("--port")
            .arg(port.to_string())
            .current_dir(&quant_desk)
            .env("KK_LOCAL_TOKEN", &token)
            .env("KK_LOCAL_AI_PORT", port.to_string())
            // 引擎把自己的代码指纹回报给 /api/health：桌面壳靠它判断端口上那个
            // 实例是不是当前客户端该复用的那个（见 wait_reusable_engine）。
            .env("KK_ENGINE_FP", &engine_fp)
            .env("QD_CHANNEL_TOKEN", &channel_token)
            .env("QD_BIND_HOST", &bind_host)
            .env("HOST", &bind_host)
            .env("PORT", port.to_string());
        if src_dir.exists() {
            cmd.env("PYTHONPATH", &src_dir);
        }
        if let Some(core_port) = core_port {
            // 引擎据此把私有服务改走 kkcore；客户端产物里已不含 private 模块。
            cmd.env("QD_CORE_MODE", "http")
                .env("QD_CORE_AUTOSTART", "1")
                .env("QD_CORE_BIN", &core_bin)
                .env("QD_CORE_PORT", core_port.to_string())
                .env("QD_CORE_URL", format!("http://127.0.0.1:{core_port}"));
            // 只有描述文件里带下载地址时才交给引擎做首次安装；占位文件不算，
            // 否则开发构建会白白进入 http 模式却永远拉不起内核。
            if package_has_url(&core_pkg) {
                cmd.env("QD_CORE_PKG", &core_pkg);
            }
        }

        if let Err(e) = append_line(
            &log_path,
            &format!("[runtime] attempt {attempt}/{MAX_LAUNCH_RETRIES} port={port}"),
        ) {
            return Err(format!("运行时日志不可写（{}）: {e}", log_path.display()));
        }
        let out = open_log(&log_path)?;
        let err = open_log(&log_path)?;
        cmd.stdout(Stdio::from(out)).stderr(Stdio::from(err));

        emit_boot(
            app,
            &format!("正在等待引擎响应（127.0.0.1:{port}，首次要加载依赖，约 10–60 秒）…"),
        );

        // Windows：安装包主进程是 GUI 子系统，没有可继承的控制台，
        // 不显式加 CREATE_NO_WINDOW 时 python.exe 会给自己弹一个黑底终端窗口，
        // 用户看到的就是"装完打开多一个黑框"。
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }

        match cmd.spawn() {
            Ok(mut child) => {
                // 先挂钩再等健康：壳进程若在等待期内被强杀，引擎同样要被带走
                #[cfg(windows)]
                {
                    if let Err(e) = engine_job::adopt(&child) {
                        let _ = append_line(
                            &log_path,
                            &format!("[runtime] job object 未生效（强杀壳进程时引擎会残留）: {e}"),
                        );
                    }
                }
                let healthy = wait_for_health(port, HEALTH_TIMEOUT, &mut child);
                if healthy {
                    *lock_or_recover(&state.child) = Some(child);
                    *lock_or_recover(&state.port) = port;
                    write_lock_port(&lock_path, port);
                    let _ = append_line(
                        &log_path,
                        &format!("[runtime] ready on 127.0.0.1:{port}"),
                    );
                    return Ok(format!("local runtime ready on 127.0.0.1:{port}"));
                }
                // 健康探测没通过，但先别急着杀：子进程还活着、端口确实能连，说明
                // 引擎正在服务（只是 /api/health 探上游慢）。杀掉它 = 前端当场
                // 断流（用户看到的就是"点一下卡死、数据全没了"）。
                let alive = matches!(child.try_wait(), Ok(None));
                let reachable = TcpStream::connect_timeout(
                    &SocketAddr::from(([127, 0, 0, 1], port)),
                    Duration::from_millis(800),
                )
                .is_ok();
                if alive && reachable {
                    *lock_or_recover(&state.child) = Some(child);
                    *lock_or_recover(&state.port) = port;
                    write_lock_port(&lock_path, port);
                    let msg = format!(
                        "引擎已在 127.0.0.1:{port} 服务，但 /api/health 未在 {}s 内确认（就绪较慢，继续使用）",
                        HEALTH_TIMEOUT.as_secs()
                    );
                    let _ = append_line(&log_path, &format!("[runtime] {msg}"));
                    return Ok(msg);
                }
                let _ = child.kill();
                // 必须等到进程真的退出：否则下一轮 find_free_port 会把这个还没
                // 死透的子进程误判成"端口被别的程序占用"，直接把端口换走。
                let _ = child.wait();
                last_err =
                    format!("第 {attempt} 次启动后 /api/health 超时（{}s 内未就绪）", HEALTH_TIMEOUT.as_secs());
            }
            Err(e) => {
                last_err = format!("第 {attempt} 次启动失败: {e}");
            }
        }
        let _ = append_line(&log_path, &format!("[runtime] {last_err}"));
    }

    let _ = std::fs::remove_file(&lock_path);
    Err(format!(
        "本地量化运行时启动失败（已重试 {MAX_LAUNCH_RETRIES} 次）: {last_err}。请修复安装；日志见 %APPDATA%/KK/runtime/quant-desk.log"
    ))
}

// --- 辅助函数 ---------------------------------------------------------------

/// 内核描述文件是否配置了下载地址：仓库里的占位文件（url 为空）视为未配置，
/// 避免开发构建进入 http 模式却永远拉不起内核。
fn package_has_url(path: &Path) -> bool {
    let Ok(text) = std::fs::read_to_string(path) else {
        return false;
    };
    let Ok(value) = serde_json::from_str::<serde_json::Value>(&text) else {
        return false;
    };
    value
        .get("url")
        .and_then(|item| item.as_str())
        .map(|url| url.starts_with("http://") || url.starts_with("https://"))
        .unwrap_or(false)
}

/// 随包私有 Python 的期望路径（安装包必须自带；缺失说明打包阶段没放进去）
fn bundled_python_path(resources: &Path) -> PathBuf {
    if cfg!(target_os = "windows") {
        resources.join("python/3.11.9/python.exe")
    } else {
        resources.join("python/3.11.9/bin/python3")
    }
}

/// 解析私有 Python：优先 resources/python/3.11.9，缺失回退系统 python（开发用）。
/// 返回 `(解释器路径, 是否随包)`——调用方要把"回退了"写进日志，别让安装缺陷看起来像正常启动。
fn resolve_python(resources: &std::path::Path) -> Result<(PathBuf, bool), String> {
    // 排障钩子：显式指定解释器（KK_RUNTIME_PYTHON），跳过随包 python 与 venv。
    // 开发机、以及随包运行时没打进去的机器上，这是唯一能立刻验证引擎的方式。
    if let Ok(raw) = std::env::var("KK_RUNTIME_PYTHON") {
        let path = PathBuf::from(raw.trim());
        if path.exists() {
            return Ok((plain_path(&path), false));
        }
    }
    // 用户在环境设置里选定的本机 Python（作为建 venv 的基础解释器）。
    // 兼容旧逻辑：custom 路径失效时静默回落到随包，不让引擎因一次错误配置起不来。
    let choice = read_python_choice();
    if choice.mode == "custom" && !choice.custom_path.trim().is_empty() {
        let path = PathBuf::from(choice.custom_path.trim());
        if path.exists() {
            return Ok((plain_path(&path), false));
        }
    }
    let bundled = bundled_python_path(resources);
    if bundled.exists() {
        // 见 plain_path 的注释：base 解释器路径绝不能带 `\\?\`，否则 venv 必坏
        return Ok((plain_path(&bundled), true));
    }
    // 开发回退：系统 python（生产必须由打包阶段放入私有 python）
    for name in ["python", "python3"] {
        let mut probe = Command::new(name);
        sanitize_python_env(&mut probe);
        if probe
            .arg("--version")
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()
            .map(|s| s.success())
            .unwrap_or(false)
        {
            return Ok((PathBuf::from(name), false));
        }
    }
    Err(format!(
        "未找到私有 Python：{} 不存在，且本机没有可用 python/python3。\
         安装包应当自带运行时；若这是安装后的机器，说明打包阶段漏了 python 目录。",
        bundled.display()
    ))
}

/// 统计目录里真正的 wheel 文件数——只认 `.whl` 后缀。
///
/// 历史 bug：这里曾用 `read_dir().count()` 统计所有条目，wheels 目录里那个
/// `README.md` 占位文件被算成 1 个 wheel，于是"空 wheels"反而走了离线分支
/// `pip install --no-index ... quant-desk`，必然失败；而注释以为会走在线回退。
fn count_wheels(dir: &Path) -> usize {
    std::fs::read_dir(dir)
        .map(|rd| {
            rd.filter_map(|e| e.ok())
                .filter(|e| {
                    e.path()
                        .extension()
                        .and_then(|ext| ext.to_str())
                        .map(|s| s.eq_ignore_ascii_case("whl"))
                        .unwrap_or(false)
                })
                .count()
        })
        .unwrap_or(0)
}

/// 解释器里能不能找到引擎依赖（判断已有 venv 是否真的装好了，而不是"目录在"）。
/// 除了核心的 fastapi/uvicorn，还必须认各功能组的依赖（回测 backtrader/pandas、
/// Parquet pyarrow、风险预警 lightgbm、AI 训练 torch）：
/// 老版本客户端建的 venv 只有 core 或只有回测，若这里放行就会永远不补装，直到用户第一次
/// 点对应功能才报"需要可选依赖"——把失败提前到启动期，交给下面的 pip 安装去补。
/// 用 find_spec 而不是 import：torch 导入要几秒，不该拖慢每次启动的检查。
fn interpreter_ready(python: &Path) -> bool {
    let mut cmd = Command::new(python);
    sanitize_python_env(&mut cmd);
    cmd.args(["-c", RUNTIME_MODULES_PROBE])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false)
}

/// 引擎运行所需的全部模块（含各功能组），`find_spec` 逐个检查。
const RUNTIME_MODULES_PROBE: &str = "import importlib.util as u;raise SystemExit(0 if all(u.find_spec(m) is not None for m in ('fastapi','uvicorn','backtrader','pandas','numpy','pyarrow','lightgbm','torch')) else 1)";

/// 首次启动离线安装的功能组：必须与 scripts/prepare-offline-runtime.ps1 的 -Extra 一致，
/// 否则干净机器上离线安装会缺包。
const ENGINE_EXTRAS: &str = "backtest,parquet,ai,risk";

/// 引擎必需模块里缺了哪几个（空表 = 齐了）。
///
/// 与 `interpreter_ready` 的区别：那个只回答"能不能用"，这个要回答"少了什么"，
/// 因为用户看到的提示必须具体到包名，否则又会退化成"某个依赖有问题请自己 pip"。
/// 用 `find_spec` 逐个查，避免前一个导入失败就把后面的一起掩盖。
fn missing_runtime_modules(python: &Path) -> Vec<String> {
    const MODULES: [&str; 8] = [
        "fastapi",
        "uvicorn",
        "backtrader",
        "pandas",
        "numpy",
        "pyarrow",
        "lightgbm",
        "torch",
    ];
    let mut cmd = Command::new(python);
    sanitize_python_env(&mut cmd);
    let out = cmd
        .args([
            "-c",
            "import importlib.util as u;print(','.join(m for m in ('fastapi','uvicorn','backtrader','pandas','numpy','pyarrow','lightgbm','torch') if u.find_spec(m) is None))",
        ])
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .output();
    match out {
        Ok(o) if o.status.success() => String::from_utf8_lossy(&o.stdout)
            .trim()
            .split(',')
            .filter(|s| !s.is_empty())
            .map(|s| s.to_string())
            .collect(),
        // 解释器自己都起不来（典型是坏 venv 的 init_fs_encoding）：把目标模块全报成缺失，
        // 让上层走"删 venv 重建"，同时日志里留一行可定位的原因
        _ => MODULES.iter().map(|s| s.to_string()).collect(),
    }
}

/// 取解释器版本号，仅用于日志/自检；失败返回 unknown，不影响启动
fn probe_version(python: &Path) -> String {
    let mut cmd = Command::new(python);
    sanitize_python_env(&mut cmd);
    let out = cmd
        .arg("--version")
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .output();
    match out {
        Ok(o) => {
            let mut s = String::from_utf8_lossy(&o.stdout).trim().to_string();
            if s.is_empty() {
                s = String::from_utf8_lossy(&o.stderr).trim().to_string();
            }
            if s.is_empty() { "unknown".into() } else { s }
        }
        Err(_) => "unknown".into(),
    }
}

/// 基础解释器能不能独立跑起来（标准库齐全、不是半截拷贝）。
///
/// 为什么单开一个检查：`interpreter_ready` 判的是 venv 里装没装包，而这里判的是
/// "这个 python.exe 本身还活着没有"。安装版真出现过 `Lib\os.py` 丢失的目录——这种
/// 解释器连 `encodings` 都加载不了，却仍然能过 exists()，于是建 venv 报一堆天书。
/// 与其让用户猜，不如当场说"随包运行时不完整，重装客户端"。
fn base_python_runnable(python: &Path) -> bool {
    let mut cmd = Command::new(python);
    sanitize_python_env(&mut cmd);
    cmd.args(["-c", "import os, encodings"])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false)
}

/// 确保隔离 venv 就绪：缺失则创建并安装 quant-desk
fn ensure_venv(
    resources: &Path,
    venv_dir: &Path,
    log_path: &Path,
) -> Result<PathBuf, String> {
    // 显式解释器：不建 venv，直接用（依赖由使用者自己负责装好）
    if let Ok(raw) = std::env::var("KK_RUNTIME_PYTHON") {
        let path = PathBuf::from(raw.trim());
        if path.exists() {
            let _ = append_line(
                log_path,
                &format!("[runtime] 使用 KK_RUNTIME_PYTHON={}", path.display()),
            );
            if !interpreter_ready(&path) {
                let missing = missing_runtime_modules(&path);
                return Err(format!(
                    "KK_RUNTIME_PYTHON 指定的解释器（{}）缺少组件：{}。请在「设置 → 本机引擎」改回随包运行时并点「一键修复」，或自行给该解释器装好 quant-desk[backtest,parquet,ai,risk]",
                    path.display(),
                    if missing.is_empty() { "解释器无法启动".to_string() } else { missing.join("、") }
                ));
            }
            return Ok(path);
        }
    }

    let venv_python = if cfg!(target_os = "windows") {
        venv_dir.join("Scripts/python.exe")
    } else {
        venv_dir.join("bin/python3")
    };
    // venv 陈旧判定：用户换过基础解释器（bundled ↔ custom）时，指纹会变或不匹配，
    // 此时必须重建——否则 venv 仍指向旧 Python，表现为「选了新 Python 却没生效」。
    let recorded_fp = read_python_choice().venv_base_fingerprint;
    let expected_fp = resolve_python(resources)
        .ok()
        .map(|(p, _)| interp_fingerprint(&p));
    let stale = !recorded_fp.is_empty() && Some(&recorded_fp) != expected_fp.as_ref();
    if stale {
        let _ = append_line(
            log_path,
            &format!("[runtime] 基础解释器已变化（记录={recorded_fp}，当前={}），重建 venv", expected_fp.as_deref().unwrap_or("?")),
        );
        let _ = std::fs::remove_dir_all(venv_dir);
    }
    // 目录在 ≠ 可用：上次安装中断会留下半个 venv，只查存在性会让后续启动一直失败。
    // 旧版本还把 `\\?\` 前缀写进了 pyvenv.cfg，那种 venv 连 stdlib 都找不到、pip
    // 也跑不起来——必须先删再建，否则下面的 pip install 必然失败。
    if venv_python.exists() {
        if interpreter_ready(&venv_python) {
            let _ = append_line(
                log_path,
                &format!("[runtime] 复用已有 venv：{}", venv_python.display()),
            );
            return Ok(venv_python);
        }
        let missing = missing_runtime_modules(&venv_python);
        let _ = append_line(
            log_path,
            &format!(
                "[runtime] 已有 venv 不可用（缺：{}），删除后重建",
                if missing.is_empty() { "解释器本身起不来".to_string() } else { missing.join("、") }
            ),
        );
        match std::fs::remove_dir_all(venv_dir) {
            Ok(()) => {}
            Err(e) => {
                return Err(format!(
                    "旧运行环境损坏（缺 {}）且无法删除（{}）：{e}。请关闭客户端后重新打开再试",
                    if missing.is_empty() { "解释器无法启动".to_string() } else { missing.join("、") },
                    venv_dir.display()
                ))
            }
        }
    }

    // 只有真要建 venv / 装依赖时，才需要一个 Python 安装包
    let python = resolve_python(resources)?;
    if !base_python_runnable(&python.0) {
        let _ = append_line(
            log_path,
            &format!(
                "[runtime] 基础解释器无法启动（标准库可能不完整）：{}",
                python.0.display()
            ),
        );
        return Err(format!(
            "随包 Python 无法启动（标准库不完整，典型是 Lib\\os.py 缺失）：{}。\
             请用最新版安装包重新安装客户端（安装包自带完整运行时）；\
             若你选的是本机 Python，请在「设置 → 本机引擎」改回「随包运行时」再点「一键修复」",
            python.0.display()
        ));
    }
    let _ = append_line(
        log_path,
        &format!(
            "[runtime] python={} (bundled={}, version={})",
            python.0.display(),
            python.1,
            probe_version(&python.0)
        ),
    );
    if !python.1 {
        // 区分"用户显式选了本机 Python"（正常）与"随包缺失被迫回退系统"（安装缺陷）
        let explicit = read_python_choice().mode == "custom"
            || std::env::var("KK_RUNTIME_PYTHON").map(|v| !v.trim().is_empty()).unwrap_or(false);
        let line = if explicit {
            format!("[runtime] 使用显式指定的解释器：{}", python.0.display())
        } else {
            format!(
                "[runtime] 警告：未找到随包 Python（{} 不存在），已回退系统解释器；这只在开发机可用，安装包必须自带运行时",
                bundled_python_path(resources).display()
            )
        };
        let _ = append_line(log_path, &line);
    }

    if !venv_python.exists() {
        let _ = append_line(log_path, "[runtime] 首次运行：创建隔离 venv");
        // 首次：建 venv
        let out = open_log(log_path)?;
        let err = open_log(log_path)?;
        let mut cmd = Command::new(&python.0);
        sanitize_python_env(&mut cmd);
        cmd.args(["-m", "venv", venv_dir.to_str().unwrap_or("")])
            .stdout(Stdio::from(out))
            .stderr(Stdio::from(err));
        let status = cmd
            .status()
            .map_err(|e| format!("创建隔离 venv 失败: {e}"))?;
        if !status.success() {
            return Err("创建隔离 venv 失败（详情见 %APPDATA%/KK/runtime/quant-desk.log）".into());
        }
    }

    let wheels = resources.join("wheels");
    let wheel_count = count_wheels(&wheels);

    let out = open_log(log_path)?;
    let err = open_log(log_path)?;
    let spec = format!("quant-desk[{ENGINE_EXTRAS}]");
    let mut status = if wheel_count > 0 {
        // 离线安装（生产路径：安装包自带 wheels，全程不出网）
        let _ = append_line(log_path, "[runtime] 离线安装 quant-desk");
        let mut cmd = Command::new(&venv_python);
        sanitize_python_env(&mut cmd);
        cmd.args([
            "-m",
            "pip",
            "install",
            "--no-index",
            "--find-links",
            wheels.to_str().unwrap_or(""),
            // 必须带全部功能组：回测、Parquet 数据集、AI 训练、风险预警都要在用户
            // 装完客户端后开箱即用、全程不联网。wheel 元数据里声明了这些 extra，
            // pip 会连带装 backtrader/pandas/pyarrow/torch/lightgbm；漏掉任何一个，
            // 用户第一次点对应功能仍会报"需要可选依赖"。
            // 清单与 scripts/prepare-offline-runtime.ps1 的 -Extra 保持一致。
            spec.as_str(),
        ])
        .stdout(Stdio::from(out))
        .stderr(Stdio::from(err));
        cmd.status()
            .map_err(|e| format!("pip 安装失败: {e}"))?
    } else {
        // 开发构建：wheels 目录只有 README，离线装不出来。改为按源码在线安装，
        // 否则每次启动都会失败在"resources/wheels 缺失或为空"这句上，引擎永远起不来。
        let _ = append_line(
            log_path,
            "[runtime] wheels 为空（开发构建）：改为在线安装 quant-desk，首次会比较慢",
        );
        let source = resources.join("quant-desk");
        if !source.exists() {
            return Err("离线安装 quant-desk 失败：resources/wheels 为空，且 resources/quant-desk 源码目录不存在".into());
        }
        let index = std::env::var("KK_RUNTIME_PIP_INDEX")
            .unwrap_or_else(|_| "https://pypi.tuna.tsinghua.edu.cn/simple".to_string());
        // 与离线分支保持一致装全部功能组：否则开发机构建的 venv 缺回测/训练等
        // 依赖，上面 interpreter_ready 会判为不可用，下次启动又全量装一遍。
        let source_spec = format!("{}[{ENGINE_EXTRAS}]", source.to_str().unwrap_or(""));
        let mut cmd = Command::new(&venv_python);
        sanitize_python_env(&mut cmd);
        cmd.args([
            "-m",
            "pip",
            "install",
            "-i",
            &index,
            "--timeout",
            "120",
            &source_spec,
        ])
        .stdout(Stdio::from(out))
        .stderr(Stdio::from(err));
        cmd.status()
            .map_err(|e| format!("pip 安装失败: {e}"))?
    };

    // 随包 wheels 只保证"能离线优先"：真漏了包（典型是 websockets 这类版本约束
    // 紧、按 ABI 出多份 wheel 的依赖）时，必须再走一次在线装依赖 + 本地源码，
    // 否则干净机器上引擎永远起不来，用户看到的就是"双击没反应 / 点几下卡住"。
    if !status.success() && wheel_count > 0 {
        let _ = append_line(
            log_path,
            "[runtime] 离线安装失败：改为在线安装依赖 + 本地源码 quant-desk[全部功能组]",
        );
        let index = std::env::var("KK_RUNTIME_PIP_INDEX")
            .unwrap_or_else(|_| "https://pypi.tuna.tsinghua.edu.cn/simple".to_string());
        let source = resources.join("quant-desk");
        let source_spec = format!("{}[{ENGINE_EXTRAS}]", source.to_str().unwrap_or(""));
        let out = open_log(log_path)?;
        let err = open_log(log_path)?;
        let mut cmd = Command::new(&venv_python);
        sanitize_python_env(&mut cmd);
        status = cmd
            .args([
                "-m",
                "pip",
                "install",
                "-i",
                &index,
                "--timeout",
                "120",
                &source_spec,
            ])
            .stdout(Stdio::from(out))
            .stderr(Stdio::from(err))
            .status()
            .map_err(|e| format!("pip 安装失败: {e}"))?;
    }

    if !status.success() {
        return Err(
            "安装 quant-desk[backtest,parquet,ai,risk] 失败：随包 wheels 缺失或为空，联网安装也没成功（详情见 %APPDATA%/KK/runtime/quant-desk.log）"
                .into(),
        );
    }
    // 装完再验一遍：pip 报成功不等于能 import（磁盘写坏、wheel 版本选错都会留下
    // "装过但导不进"的环境）。这里失败要当场说清缺哪个包，而不是等用户点回测才看到。
    let missing = missing_runtime_modules(&venv_python);
    if !missing.is_empty() {
        let _ = append_line(
            log_path,
            &format!("[runtime] 安装后自检失败，仍缺：{}", missing.join("、")),
        );
        return Err(format!(
            "本机运行环境安装后仍缺组件：{}。请在客户端「设置 → 本机引擎」点「一键修复」重新安装；若反复失败，把 {} 附给开发者",
            missing.join("、"),
            log_path.display()
        ));
    }
    // 建好后记下基础解释器指纹：下次启动据此判断 venv 是否仍然匹配
    let mut choice = read_python_choice();
    choice.venv_base_fingerprint = expected_fp.unwrap_or_default();
    choice.updated_at = now_secs();
    let _ = write_python_choice(&choice);
    Ok(venv_python)
}

/// 把随包的 VC++ 运行库目录放到子进程 PATH 的最前面。
///
/// torch / lightgbm / onnxruntime 的原生模块依赖 MSVCP140.dll 等文件。这些文件 Windows
/// 本身不带，随包 Python 和各个 wheel 里也没有（numpy/pandas/pyarrow 各自带了副本，但只在
/// 它们自己的加载路径上生效）。干净机器上即使依赖全部离线装好，`import torch` 仍会报
/// "DLL load failed"。引擎进程由本函数拿到目录后，它拉起的训练子进程会继承同一个 PATH。
/// 目录不存在（开发构建没跑备货脚本）时原样返回，不影响启动。
fn prepend_vc_runtime(cmd: &mut Command, resources: &Path) {
    let dir = resources.join("vc-runtime");
    if !dir.is_dir() {
        return;
    }
    let dir = dir.to_string_lossy().to_string();
    let path = std::env::var("PATH").unwrap_or_default();
    cmd.env("PATH", format!("{dir};{path}"));
}

/// 清理子进程环境：开发机 / 沙箱 / CI 注入的 PYTHON* 变量会把隔离 venv 指到
/// 别人的 site-packages，甚至指到已经被删掉的解释器（真实事故：venv 由 Agent 沙箱
/// 的 python 创建，沙箱换代后 `Scripts/python.exe` 直接报 "did not find executable"，
/// 引擎永远起不来）。凡是我们主动 spawn 的 python 一律先摘掉这些变量。
fn sanitize_python_env(cmd: &mut Command) {
    for key in [
        "PYTHONPATH",
        "PYTHONHOME",
        "PYTHONSTARTUP",
        "PYTHONEXECUTABLE",
        "PYTHONUSERBASE",
        "PYTHONNOUSERSITE",
        "PYTHONPYCACHEPREFIX",
        "PYTHONIOENCODING",
        "VIRTUAL_ENV",
        "CONDA_PREFIX",
    ] {
        cmd.env_remove(key);
    }
    // python.exe 是控制台子系统程序：不显式隐藏时，每次探测 / 建 venv / pip 安装
    // 都会在桌面闪一个黑色 cmd 窗口。用户点「设置」触发 probe_version 时最明显。
    // 所有 spawn 都会先过这个函数，所以在这里统一加 CREATE_NO_WINDOW。
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
}

/// 追加一行日志；失败不致命，调用方按需决定是否当作错误处理
fn append_line(path: &Path, line: &str) -> std::io::Result<()> {
    let mut f = OpenOptions::new().create(true).append(true).open(path)?;
    writeln!(f, "{line}")
}

/// 打开日志文件（追加模式），供子进程 stdout / stderr 直连
fn open_log(path: &Path) -> Result<std::fs::File, String> {
    OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)
        .map_err(|e| format!("运行时日志不可写（{}）: {e}", path.display()))
}

/// 优先使用首选端口，占用则取随机空闲端口。
/// 两个都绑不上时要报错并落日志——原先直接返回 preferred，
/// 结果是 spawn 失败后日志里只看到"启动失败"，分不清是端口问题还是安装问题。
fn find_free_port(preferred: u16, log_path: &Path) -> Result<u16, String> {
    let addr = SocketAddr::from(([127, 0, 0, 1], preferred));
    // 首选端口空闲就直接用。Windows 上刚退出的 uvicorn 会把 18788 留在 TIME_WAIT
    // （约两分钟），此时 bind 会 EADDRINUSE —— 但那个端口并没有人在监听。
    // 等它释放，比换随机端口更划算：前端文档、脚本、报错文案里写的都是 18788，
    // 换了端口就会变成"引擎明明起来了，界面还是连不上"。
    // 只有"确实有进程在 listen"才立即换端口，避免被真占用时干等 25 秒。
    if let Ok(l) = TcpListener::bind(addr) {
        let p = l.local_addr().map(|a| a.port()).unwrap_or(preferred);
        drop(l);
        return Ok(p);
    }
    let occupied = TcpStream::connect_timeout(&addr, Duration::from_millis(600)).is_ok();
    if !occupied {
        let deadline = Instant::now() + Duration::from_secs(25);
        while Instant::now() < deadline {
            std::thread::sleep(Duration::from_millis(1000));
            if let Ok(l) = TcpListener::bind(addr) {
                let p = l.local_addr().map(|a| a.port()).unwrap_or(preferred);
                drop(l);
                let _ = append_line(
                    log_path,
                    &format!("[runtime] 首选端口 {preferred} 曾在 TIME_WAIT，已等到释放并继续使用"),
                );
                return Ok(p);
            }
        }
    }
    let _ = append_line(
        log_path,
        &format!("[runtime] 首选端口 {preferred} 被占用，改取邻近端口"),
    );
    // 备用端口按顺序试探，不用系统随机端口：bind(0) 在这台机器上会分到 1722 这类
    // 极小端口，既不可预期又可能被别的服务抢走（实测 attempt 1 起在 1722 后
    // /api/health 一直不通，白等 60 秒才重试）。固定一段邻近端口，用户和脚本都能
    // 猜到"引擎要么在 18788，要么在 18789-18799 之一"。
    for p in (preferred + 1)..=(preferred + 11) {
        if let Ok(l) = TcpListener::bind(SocketAddr::from(([127, 0, 0, 1], p))) {
            drop(l);
            let _ = append_line(log_path, &format!("[runtime] 改用备用端口 {p}"));
            return Ok(p);
        }
    }
    let any = SocketAddr::from(([127, 0, 0, 1], 0));
    if let Ok(l) = TcpListener::bind(any) {
        let p = l.local_addr().map(|a| a.port()).unwrap_or(preferred);
        drop(l);
        return Ok(p);
    }
    let _ = append_line(
        log_path,
        &format!("[runtime] 回环端口不可用（首选 {preferred} 与随机端口均绑定失败）"),
    );
    Err(format!(
        "本机没有可用的回环端口（首选 {preferred} 被占用），无法启动本地服务；日志见 {}",
        log_path.display()
    ))
}

/// 运行环境自检：把"装了什么、用了哪个解释器、venv 在哪、日志多大"一次吐出来。
/// T16 要求"安装失败有可定位日志"，光有日志文件不够——得能不开终端就看出来。
#[tauri::command]
pub fn diagnose_local_runtime(app: AppHandle, state: State<'_, LocalRuntime>) -> Result<String, String> {
    Ok(diagnose_text(&app, &state))
}

/// 自检正文，抽成不依赖 `State` 包装的函数：一键修复失败时要把它拼进错误里，
/// 而不是让用户修复完再点一次自检。
fn diagnose_text(app: &AppHandle, state: &LocalRuntime) -> String {
    let resources = match app.path().resource_dir() {
        Ok(p) => p,
        Err(e) => return format!("无法定位资源目录: {e}"),
    };
    let data_dir = match dirs::data_dir() {
        Some(d) => d,
        None => return "无法定位用户数据目录（%APPDATA%）".into(),
    };
    let runtime_dir = data_dir.join("KK").join("runtime");
    let log_path = runtime_dir.join("quant-desk.log");
    let venv_dir = runtime_dir.join("venv");
    let wheels_dir = resources.join("wheels");

    let mut lines: Vec<String> = Vec::new();
    lines.push(format!("资源目录：{}", resources.display()));
    let bundled = bundled_python_path(&resources);
    lines.push(format!(
        "随包 Python：{}（{}，可启动={}）",
        bundled.display(),
        if bundled.exists() { "存在" } else { "缺失" },
        if bundled.exists() { base_python_runnable(&plain_path(&bundled)) } else { false }
    ));
    match resolve_python(&resources) {
        Ok((p, b)) => lines.push(format!(
            "实际解释器：{}（随包={}，版本={}）",
            p.display(),
            b,
            probe_version(&p)
        )),
        Err(e) => lines.push(format!("实际解释器：不可用（{e}）")),
    }
    lines.push(format!(
        "隔离 venv：{}（{}）",
        venv_dir.display(),
        if venv_dir.exists() { "存在" } else { "未创建" }
    ));
    // 回测组件单独报一行：这是用户最容易撞上的"功能像坏了"的地方，
    // 自检里直接写清是齐了还是缺哪个，省得来回猜。
    let venv_python = if cfg!(target_os = "windows") {
        venv_dir.join("Scripts/python.exe")
    } else {
        venv_dir.join("bin/python3")
    };
    let dep_line = if !venv_python.exists() {
        "未创建（首次启动会自动安装）".to_string()
    } else {
        let missing = missing_runtime_modules(&venv_python);
        if missing.is_empty() {
            "齐（fastapi / uvicorn / backtrader / pandas）".to_string()
        } else {
            format!("缺 {}（点「一键修复」可自动补齐）", missing.join("、"))
        }
    };
    lines.push(format!("回测组件：{dep_line}"));
    let wheel_count = count_wheels(&wheels_dir);
    lines.push(format!(
        "离线 wheel 目录：{}（{}）",
        wheels_dir.display(),
        if wheel_count == 0 && wheels_dir.join("README.md").exists() {
            format!("{} 个 .whl（占位目录，只有 README）", wheel_count)
        } else {
            format!("{} 个 .whl", wheel_count)
        }
    ));
    lines.push(format!(
        "quant-desk 资源：{}（{}）",
        resources.join("quant-desk").display(),
        if resources.join("quant-desk").exists() { "存在" } else { "缺失" }
    ));
    let port = *lock_or_recover(&state.port);
    lines.push(format!(
        "当前端口：{port}（{}）",
        if is_healthy(port) { "健康" } else { "未就绪" }
    ));
    lines.push(format!(
        "日志：{}（{} 字节）",
        log_path.display(),
        std::fs::metadata(&log_path).map(|m| m.len()).unwrap_or(0)
    ));
    lines.join("\n")
}

/// 一键修复：停引擎 → 删损坏的 venv → 重建（ensure_venv 会重新建 venv 并离线装依赖）
/// → 重新拉起。全程通过 `runtime:repair-progress` 事件推阶段文案给前端显示进度，
/// 因为首次离线安装可能几分钟，不能让界面只显示一个转圈。
///
/// 与 `start_local_runtime` 共用 `start_guard`：修复过程中不允许另一条启动路径插进来
/// spawn 第二个 uvicorn。`repairing` 标志防重入（第二次点会删掉第一次建到一半的 venv）。
#[tauri::command]
pub fn repair_local_runtime(
    app: AppHandle,
    state: State<'_, LocalRuntime>,
) -> Result<String, String> {
    // 原子抢修复标志：用 Mutex 的 take，避免两次 invoke 同时通过检查。
    let mut repairing = match state.repairing.lock() {
        Ok(g) => g,
        Err(e) => e.into_inner(),
    };
    if *repairing {
        return Err("修复正在进行中，请勿重复点击".into());
    }
    *repairing = true;
    drop(repairing);

    // 无论成功失败都要清标志，否则界面永远不能再点第二次。
    let result = repair_inner(&app, &state);

    let mut flag = match state.repairing.lock() {
        Ok(g) => g,
        Err(e) => e.into_inner(),
    };
    *flag = false;
    result
}

fn emit_repair(app: &AppHandle, stage: &str, message: &str) {
    let _ = app.emit(
        "runtime:repair-progress",
        serde_json::json!({ "stage": stage, "message": message }),
    );
}

fn repair_inner(app: &AppHandle, state: &LocalRuntime) -> Result<String, String> {
    let _guard = match state.start_guard.lock() {
        Ok(g) => g,
        Err(e) => e.into_inner(),
    };

    state.set_status("修复中：停止本机引擎…");
    emit_repair(app, "stopping", "正在停止本机量化引擎…");
    // take 出子进程并 kill+wait：不 wait 的话 Windows 上 python.exe 可能还占着
    // venv 里的 DLL，下面删目录会失败（os error 5）。
    if let Some(mut child) = match state.child.lock() {
        Ok(mut g) => g.take(),
        Err(e) => e.into_inner().take(),
    } {
        let _ = child.kill();
        let _ = child.wait();
    }
    remove_engine_lock();

    let data_dir = dirs::data_dir().ok_or("无法定位用户数据目录（%APPDATA%）")?;
    let runtime_dir = data_dir.join("KK").join("runtime");
    let venv_dir = runtime_dir.join("venv");
    let log_path = runtime_dir.join("quant-desk.log");
    std::fs::create_dir_all(&runtime_dir)
        .map_err(|e| format!("创建运行时目录失败（{}）: {e}", runtime_dir.display()))?;
    let _ = append_line(&log_path, "[repair] 一键修复开始：停止引擎，准备删除旧 venv");

    // 端口上可能还蹲着"不是这次启动的"旧引擎：换过解释器、或上一版客户端遗留的实例。
    // state.child 里没有它，不杀掉的话——重建完 venv，launch 又会复用它，等于白修一场。
    let stale_port = *lock_or_recover(&state.port);
    if port_listening(stale_port) {
        emit_repair(app, "stopping", "正在停止端口上残留的旧引擎…");
        if let Some(pid) = pid_on_port(stale_port) {
            if kill_python_on_pid(pid, &log_path) {
                // taskkill 返回后端口还要几十毫秒才真正释放
                for _ in 0..10 {
                    if !port_listening(stale_port) {
                        break;
                    }
                    std::thread::sleep(Duration::from_millis(200));
                }
            }
        }
    }

    state.set_status("修复中：删除损坏的运行环境…");
    emit_repair(app, "cleaning", "正在删除损坏的运行环境（venv）…");
    if venv_dir.exists() {
        // 少量重试：杀进程到句柄真正释放之间有几十毫秒窗口。
        let mut remove_err = None;
        for attempt in 1..=5 {
            match std::fs::remove_dir_all(&venv_dir) {
                Ok(()) => {
                    remove_err = None;
                    break;
                }
                Err(e) => {
                    remove_err = Some(e);
                    if attempt < 5 {
                        std::thread::sleep(Duration::from_millis(200 * attempt as u64));
                    }
                }
            }
        }
        if let Some(e) = remove_err {
            return Err(format!(
                "删除旧运行环境失败（{}）: {e}。若刚升级过客户端，请重启后再试一次",
                venv_dir.display()
            ));
        }
        let _ = append_line(&log_path, "[repair] 旧 venv 已删除");
    }

    // 删完 venv 后必须清掉端口"已就绪"的旧状态，否则 launch_inner 开头会
    // 误判"已有实例在监听"而直接复用——此时 python 刚被杀，端口还没释放。
    *lock_or_recover(&state.port) = PREFERRED_PORT;

    state.set_status("修复中：重建环境并安装依赖（首次可能几分钟）…");
    emit_repair(
        app,
        "rebuilding",
        "正在重建隔离环境并安装依赖（首次可能需要几分钟）…",
    );
    // launch_inner 会走完整流程：ensure_venv（建 venv + pip install [backtest]）
    // → 选端口 → spawn uvicorn → 健康探测。这里不复用 start_local_runtime 是为了
    // 避免二次抢 start_guard 死锁（本函数已持有）。
    let result = launch_inner(app, state);

    match &result {
        Ok(text) => {
            state.set_status(text.clone());
            emit_repair(app, "done", "修复完成，本机引擎已就绪");
        }
        Err(text) => {
            let diag = diagnose_text(app, state);
            let detail = format!("修复失败：{text}\n\n运行环境自检：\n{diag}");
            state.set_status(detail.clone());
            emit_repair(app, "failed", &detail);
        }
    }
    result
}

/// 当前启动状态一句话：前端兜底时先查这个，失败才去拉完整自检，
/// 免得每次进应用都弹一屏诊断信息。
#[tauri::command]
pub fn local_runtime_status(state: State<'_, LocalRuntime>) -> String {
    let status = match state.status.lock() {
        Ok(g) => g.clone(),
        Err(e) => e.into_inner().clone(),
    };
    let port = *lock_or_recover(&state.port);
    format!(
        "{status}｜端口 {port}：{}",
        if is_healthy(port) { "健康" } else { "未就绪" }
    )
}

// --- 环境引导 / 依赖管理命令 -------------------------------------------------

/// 读当前环境选择 + 探测现状，供向导第①步"检测"一次拿全。
#[tauri::command]
pub fn get_python_choice(
    app: AppHandle,
    state: State<'_, LocalRuntime>,
) -> PythonChoiceInfo {
    let choice = read_python_choice();
    let resources = app.path().resource_dir().ok();
    let bundled_exists = resources
        .as_ref()
        .map(|r| bundled_python_path(r).exists())
        .unwrap_or(false);
    let data_dir = runtime_dir_path();
    let venv_base = data_dir
        .as_ref()
        .map(|d| venv_python_from(d).to_string_lossy().to_string())
        .unwrap_or_default();
    let venv_ready = data_dir
        .as_ref()
        .map(|d| {
            let py = venv_python_from(d);
            py.exists() && interpreter_ready(&py)
        })
        .unwrap_or(false);
    // 实际解释器：显式指定优先（env / custom），其次随包，最后系统（resolve_python 已实现该优先级）
    let (interp, version) = resources
        .as_ref()
        .and_then(|r| resolve_python(r).ok())
        .map(|(p, _)| (p.to_string_lossy().to_string(), probe_version(&p)))
        .unwrap_or((String::new(), String::new()));
    PythonChoiceInfo {
        mode: choice.mode.clone(),
        custom_path: choice.custom_path.clone(),
        custom_path_exists: Path::new(&choice.custom_path).exists(),
        bundled_exists,
        venv_ready,
        venv_base: if choice.mode == "custom" { choice.custom_path.clone() } else { venv_base },
        current_interpreter: interp,
        current_version: version,
        runtime_status: local_runtime_status(state),
    }
}

/// 探测用户指定的解释器是否可用（版本 3.10–3.12、能建 venv、依赖是否齐）。
#[tauri::command]
pub fn probe_python_interpreter(path: String) -> PythonProbeResult {
    let raw = path.trim();
    if raw.is_empty() {
        return PythonProbeResult {
            ok: false,
            version: String::new(),
            can_venv: false,
            ready: false,
            reason: "路径为空".into(),
        };
    }
    let p = PathBuf::from(raw);
    if !p.exists() {
        return PythonProbeResult {
            ok: false,
            version: String::new(),
            can_venv: false,
            ready: false,
            reason: "文件不存在".into(),
        };
    }
    let version = probe_version(&p);
    let (ok, reason) = match parse_python_minor(&version) {
        Some((3, minor)) if (10..=12).contains(&minor) => (
            true,
            if minor == 11 {
                "版本符合（3.11，与随包 wheels 一致）".into()
            } else {
                format!("版本符合（{version}），非 3.11 可能需要联网装依赖")
            },
        ),
        Some((major, minor)) => (false, format!("需要 Python 3.10–3.12，检测到 {major}.{minor}")),
        None => (false, format!("无法识别版本（{version}）")),
    };
    let can_venv = {
        let mut cmd = Command::new(&p);
        sanitize_python_env(&mut cmd);
        cmd.args(["-m", "venv", "--help"])
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()
            .map(|s| s.success())
            .unwrap_or(false)
    };
    PythonProbeResult {
        ok: ok && can_venv,
        version,
        can_venv,
        ready: interpreter_ready(&p),
        reason: if can_venv { reason } else { format!("{reason}；且无法执行 -m venv") },
    }
}

/// 落盘模式选择。切到 custom 时先探测，并清掉 venv 指纹 → 下次启动自动重建 venv。
#[tauri::command]
pub fn set_python_choice(mode: String, custom_path: Option<String>) -> Result<String, String> {
    let mode = mode.trim().to_lowercase();
    if mode != "bundled" && mode != "custom" {
        return Err(format!("未知模式：{mode}（只接受 bundled / custom）"));
    }
    let mut choice = read_python_choice();
    let msg = if mode == "custom" {
        let raw = custom_path.unwrap_or_default();
        let probe = probe_python_interpreter(raw.clone());
        if !probe.ok {
            return Err(format!("该解释器不可用：{}", probe.reason));
        }
        choice.custom_path = raw.trim().to_string();
        format!("已选择本机 Python（{}）", probe.version)
    } else {
        choice.custom_path.clear();
        "已切换到随包 Python（bundled），下次启动用随包解释器重建隔离环境".into()
    };
    choice.mode = mode;
    choice.venv_base_fingerprint.clear();
    choice.updated_at = now_secs();
    write_python_choice(&choice)?;
    Ok(msg)
}

/// 强制（重）建 venv 并启动引擎。stop → 删 venv → start（重建时用当前选择的基础解释器）。
#[tauri::command]
pub fn install_local_runtime(app: AppHandle, state: State<'_, LocalRuntime>) -> Result<String, String> {
    let _ = app.emit("runtime:setup-progress", "正在停止现有引擎…");
    if let Some(mut c) = lock_or_recover(&state.child).take() {
        let _ = c.kill();
        let _ = c.wait();
    }
    remove_engine_lock();
    let data_dir = dirs::data_dir().ok_or("无法定位用户数据目录（%APPDATA%）")?;
    let runtime_dir = data_dir.join("KK").join("runtime");
    let venv_dir = runtime_dir.join("venv");
    if venv_dir.exists() {
        std::fs::remove_dir_all(&venv_dir)
            .map_err(|e| format!("清理旧 venv 失败（{}）: {e}", venv_dir.display()))?;
    }
    let mut choice = read_python_choice();
    choice.venv_base_fingerprint.clear();
    choice.updated_at = now_secs();
    let _ = write_python_choice(&choice);

    let _ = app.emit("runtime:setup-progress", "正在创建隔离环境并安装依赖（首次可能几分钟）…");
    let result = start_local_runtime(app.clone(), state);
    if result.is_ok() {
        // 记录本次建 venv 用的基础解释器指纹
        if let Some(resources) = app.path().resource_dir().ok() {
            if let Ok((py, _)) = resolve_python(&resources) {
                let mut ch = read_python_choice();
                ch.venv_base_fingerprint = interp_fingerprint(&py);
                ch.updated_at = now_secs();
                let _ = write_python_choice(&ch);
            }
        }
    }
    let done_msg = match &result {
        Ok(msg) => format!("环境安装完成：{msg}"),
        Err(msg) => format!("环境安装失败：{msg}（详见运行环境自检）"),
    };
    let _ = app.emit("runtime:setup-progress", &done_msg);
    result
}

/// 列出本机 venv 已安装的包（pip list --format=json）。
#[tauri::command]
pub fn list_installed_packages() -> Vec<PipPackageInfo> {
    let Some(runtime_dir) = runtime_dir_path() else {
        return Vec::new();
    };
    let py = venv_python_from(&runtime_dir);
    if !py.exists() {
        return Vec::new();
    }
    let mut cmd = Command::new(&py);
    sanitize_python_env(&mut cmd);
    let out = cmd.args(["-m", "pip", "list", "--format=json"]).output();
    let Ok(out) = out else { return Vec::new() };
    if !out.status.success() {
        return Vec::new();
    }
    let text = String::from_utf8_lossy(&out.stdout);
    serde_json::from_str::<Vec<serde_json::Value>>(&text)
        .unwrap_or_default()
        .into_iter()
        .map(|v| PipPackageInfo {
            name: v.get("name").and_then(|n| n.as_str()).unwrap_or("").to_string(),
            version: v.get("version").and_then(|n| n.as_str()).unwrap_or("").to_string(),
        })
        .filter(|p| !p.name.is_empty())
        .collect()
}

/// 扫描随包 wheel（wheels/ + wheels-extra/），返回离线可装的包名（PEP 503 规范化：小写、连字符）。
/// 前端据此标注预设标签「离线可用 / 需在线」，避免 UI 与随包内容漂移。
#[tauri::command]
pub fn list_bundled_wheels(app: AppHandle) -> Vec<String> {
    let Ok(resources) = app.path().resource_dir() else {
        return Vec::new();
    };
    let mut names: Vec<String> = Vec::new();
    for dir in [resources.join("wheels"), resources.join("wheels-extra")] {
        let Ok(rd) = std::fs::read_dir(&dir) else { continue };
        for entry in rd.filter_map(|e| e.ok()) {
            let path = entry.path();
            if !path.extension().map(|x| x.eq_ignore_ascii_case("whl")).unwrap_or(false) {
                continue;
            }
            // wheel 文件名格式：{distribution}-{version}-{python}-{abi}-{platform}.whl
            // 首段即 distribution，下划线/点按 PEP 503 归一为连字符
            let Some(stem) = path.file_stem().and_then(|s| s.to_str()) else { continue };
            let name = stem
                .split('-')
                .next()
                .unwrap_or("")
                .replace('_', "-")
                .replace('.', "-")
                .to_lowercase();
            if !name.is_empty() && !names.contains(&name) {
                names.push(name);
            }
        }
    }
    names.sort();
    names
}

/// 受控安装额外依赖。只收包名数组 + 来源（bundled/online），不收命令行；
/// 镜像地址只从 KK_RUNTIME_PIP_INDEX 读；装完重启引擎（运行中的 uvicorn 不感知新包）。
#[tauri::command]
pub fn pip_install_packages(
    app: AppHandle,
    state: State<'_, LocalRuntime>,
    names: Vec<String>,
    source: String,
) -> Result<String, String> {
    if names.is_empty() || names.len() > 50 {
        return Err("每次最多安装 50 个包".into());
    }
    let mut cleaned = Vec::new();
    for n in &names {
        validate_pkg_name(n)?;
        cleaned.push(n.trim().to_string());
    }
    let source = source.trim().to_lowercase();
    if source != "bundled" && source != "online" {
        return Err(format!("未知来源：{source}（只接受 bundled / online）"));
    }
    let runtime_dir = runtime_dir_path().ok_or("无法定位用户数据目录（%APPDATA%）")?;
    let py = venv_python_from(&runtime_dir);
    if !py.exists() {
        return Err("本机运行环境尚未创建，请先在环境设置里点「一键安装」".into());
    }
    // 装包前先停引擎：避免 Windows 上占用 .pyd/.dll 导致安装失败，也让新包能被加载
    if let Some(mut c) = lock_or_recover(&state.child).take() {
        let _ = c.kill();
        let _ = c.wait();
    }
    remove_engine_lock();

    let log_path = runtime_dir.join(PIP_LOG_FILE);
    let mut cmd = Command::new(&py);
    sanitize_python_env(&mut cmd);
    cmd.args(["-m", "pip", "install"]);
    if source == "bundled" {
        let resources = app
            .path()
            .resource_dir()
            .map_err(|e| format!("无法定位资源目录: {e}"))?;
        // 同时搜两个目录：
        //  - wheels/        引擎自带依赖（含 backtrader/numpy/pandas 等，具体以实际 whl 为准）
        //  - wheels-extra/  打包脚本额外预置的包（可选）
        // 哪些包离线可用由 list_bundled_wheels 告诉前端，勿在此硬编码清单。
        // pip 允许多个 --find-links，离线时任一目录命中即可装。
        let wheel_dirs = [resources.join("wheels"), resources.join("wheels-extra")];
        let count: usize = wheel_dirs
            .iter()
            .map(|dir| {
                std::fs::read_dir(dir)
                    .map(|rd| {
                        rd.filter_map(|e| e.ok())
                            .filter(|e| e.path().extension().map(|x| x.eq_ignore_ascii_case("whl")).unwrap_or(false))
                            .count()
                    })
                    .unwrap_or(0)
            })
            .sum();
        if count == 0 {
            let _ = start_local_runtime(app.clone(), state);
            return Err("随包没有可用的离线 wheel（wheels/ 与 wheels-extra/ 均为空），请改用「在线安装」或运行 scripts/prepare-offline-runtime.ps1 补包".into());
        }
        cmd.arg("--no-index");
        for dir in &wheel_dirs {
            cmd.args(["--find-links", dir.to_str().unwrap_or("")]);
        }
    } else {
        let index = std::env::var("KK_RUNTIME_PIP_INDEX")
            .unwrap_or_else(|_| "https://pypi.tuna.tsinghua.edu.cn/simple".to_string());
        cmd.args(["-i", &index, "--timeout", "120"]);
    }
    cmd.args(&cleaned);
    let out = open_log(&log_path)?;
    let err = open_log(&log_path)?;
    cmd.stdout(Stdio::from(out)).stderr(Stdio::from(err));
    let _ = append_line(&log_path, &format!("[pip] install {:?} from {source}", cleaned));

    let _ = app.emit("runtime:setup-progress", "正在安装依赖…");
    let status = cmd.status().map_err(|e| format!("启动 pip 失败: {e}"))?;
    if !status.success() {
        let _ = start_local_runtime(app.clone(), state);
        return Err(format!(
            "pip 安装失败（exit {}），详见 {}",
            status.code().unwrap_or(-1),
            log_path.display()
        ));
    }
    let mut extras = read_installed_extras();
    for n in &cleaned {
        let key = n.split(|c: char| matches!(c, '=' | '<' | '>' | '!' | '~' | '[')).next().unwrap_or(n).trim().to_string();
        if !extras.contains(&key) {
            extras.push(key);
        }
    }
    let _ = write_installed_extras(&extras);

    let _ = app.emit("runtime:setup-progress", "依赖安装完成，正在重启引擎…");
    let restarted = start_local_runtime(app.clone(), state)?;
    Ok(format!("已安装 {} 个包；{restarted}", cleaned.len()))
}

/// 卸载额外依赖（同样先停引擎、后重启）。
#[tauri::command]
pub fn pip_uninstall_package(app: AppHandle, state: State<'_, LocalRuntime>, name: String) -> Result<String, String> {
    validate_pkg_name(&name)?;
    let pkg = name.trim().to_string();
    let runtime_dir = runtime_dir_path().ok_or("无法定位用户数据目录（%APPDATA%）")?;
    let py = venv_python_from(&runtime_dir);
    if !py.exists() {
        return Err("本机运行环境尚未创建".into());
    }
    if let Some(mut c) = lock_or_recover(&state.child).take() {
        let _ = c.kill();
        let _ = c.wait();
    }
    remove_engine_lock();

    let log_path = runtime_dir.join(PIP_LOG_FILE);
    let mut cmd = Command::new(&py);
    sanitize_python_env(&mut cmd);
    let out = open_log(&log_path)?;
    let err = open_log(&log_path)?;
    cmd.args(["-m", "pip", "uninstall", "-y", &pkg])
        .stdout(Stdio::from(out))
        .stderr(Stdio::from(err));
    let status = cmd.status().map_err(|e| format!("启动 pip 失败: {e}"))?;
    let mut extras = read_installed_extras();
    extras.retain(|p| p != &pkg);
    let _ = write_installed_extras(&extras);
    let restarted = start_local_runtime(app.clone(), state)?;
    if !status.success() {
        return Err(format!("卸载 {pkg} 未成功（详见 {}），引擎已重启", log_path.display()));
    }
    Ok(format!("已卸载 {pkg}；{restarted}"))
}

/// 轮询 /api/health，直到超时。子进程提前退出（端口 bind 失败等）就立刻收手，
/// 不再白等满 30 秒 —— 之前 18788 处于 TIME_WAIT 时，每次都空耗 30s 才重试。
fn wait_for_health(port: u16, timeout: Duration, child: &mut Child) -> bool {
    let deadline = Instant::now() + timeout;
    while Instant::now() < deadline {
        if is_healthy(port) {
            return true;
        }
        if let Ok(Some(_status)) = child.try_wait() {
            return false;
        }
        std::thread::sleep(Duration::from_millis(500));
    }
    false
}

/// 最小依赖零 HTTP 客户端：TcpStream 发 GET 并判断 200
///
/// 超时给到 6 秒：`/api/health` 会顺带探 FQGate(17281) 与交易端进程，上游没起时
/// 实测要 2.5–2.8 秒才返回。原来只等 2 秒，于是引擎明明在正常服务（前端 33 条
/// 200 OK）也被判"未就绪"，60 秒后 kill 掉正在跑的实例再换端口重启 —— 表现为
/// 客户端"点一下就卡死、持仓策略全丢"。
fn is_healthy(port: u16) -> bool {
    matches!(probe_health(port), HealthProbe::Ready(_))
}

/// `/api/health` 探测结果
enum HealthProbe {
    /// 端口没人监听
    NotFound,
    /// 连上了但还没给出可识别的健康响应（引擎可能还在启动）
    Starting,
    /// 是 quant-desk 且健康；附带引擎代码指纹（旧引擎没有该字段，返回空串）
    Ready(String),
    /// 端口被别的 HTTP 服务占用
    Foreign,
}

/// 读一次 `/api/health`，把「没监听 / 正在启动 / 是 quant-desk / 是别的服务」区分开。
///
/// 只判 TCP 可连不够：升级后端口上还蹲着旧引擎，复用它会一直跑旧代码；
/// 反过来，监听但迟迟不应答的僵尸实例又会让前端一直等。两种情况都要在
/// 桌面壳这一层识别出来（见 `wait_reusable_engine`）。
fn probe_health(port: u16) -> HealthProbe {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_millis(800)) else {
        return HealthProbe::NotFound;
    };
    let _ = stream.set_read_timeout(Some(HEALTH_READ_TIMEOUT));
    let req = format!(
        "GET /api/health HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n"
    );
    if stream.write_all(req.as_bytes()).is_err() {
        return HealthProbe::Starting;
    }
    let mut resp = Vec::new();
    let mut buf = [0u8; 1024];
    let start = Instant::now();
    while start.elapsed() < HEALTH_READ_TIMEOUT {
        match stream.read(&mut buf) {
            Ok(0) => break,
            Ok(n) => {
                resp.extend_from_slice(&buf[..n]);
                if resp.len() > 65536 {
                    break;
                }
            }
            Err(_) => break,
        }
    }
    let text = String::from_utf8_lossy(&resp);
    if text.is_empty() {
        return HealthProbe::Starting;
    }
    if !(text.starts_with("HTTP/1.1 200") || text.starts_with("HTTP/1.0 200")) {
        return HealthProbe::Foreign;
    }
    let body = text.split("\r\n\r\n").nth(1).unwrap_or("");
    // 只有 200 不够：端口可能被任意 HTTP 服务占用（首选端口被别的东西监听时，
    // 我们会误判"运行时就绪"，然后在别处报无关错误）。quant-desk 的
    // /api/health 必带 "ok": true，用它确认对端真是本机的 quant-desk。
    let Some(json) = json_slice(body) else {
        return HealthProbe::Starting;
    };
    let Ok(value) = serde_json::from_str::<serde_json::Value>(json) else {
        return HealthProbe::Foreign;
    };
    if value.get("ok").and_then(|v| v.as_bool()) != Some(true) {
        return HealthProbe::Foreign;
    }
    HealthProbe::Ready(
        value
            .get("engine_fp")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_string(),
    )
}

/// 从响应体里截出 JSON 对象（兼容 chunked：分块长度行会把 JSON 包在中间）。
fn json_slice(body: &str) -> Option<&str> {
    let start = body.find('{')?;
    let end = body.rfind('}')?;
    if end <= start {
        return None;
    }
    Some(&body[start..=end])
}

/// 引擎代码指纹：当前客户端版本号 + 随包引擎源码（.py 内容）的哈希。
/// 升级客户端 → 源码变化 → 指纹变化；同版本重启 → 指纹不变（可安全复用）。
fn engine_fingerprint(src_dir: &Path, pyproject: &Path) -> String {
    let mut hasher = Fnv64::new();
    hasher.update(format!("kk-desktop {}", env!("CARGO_PKG_VERSION")).as_bytes());
    let mut files = Vec::new();
    collect_py_files(src_dir, &mut files);
    files.sort();
    for path in files {
        let rel = path
            .strip_prefix(src_dir)
            .unwrap_or(&path)
            .to_string_lossy()
            .replace('\\', "/");
        hasher.update(rel.as_bytes());
        if let Ok(bytes) = std::fs::read(&path) {
            hasher.update(&(bytes.len() as u64).to_le_bytes());
            hasher.update(&bytes);
        }
    }
    if let Ok(bytes) = std::fs::read(pyproject) {
        hasher.update(b"pyproject.toml");
        hasher.update(&bytes);
    }
    format!("{:016x}", hasher.finish())
}

fn collect_py_files(dir: &Path, out: &mut Vec<PathBuf>) {
    let Ok(entries) = std::fs::read_dir(dir) else {
        return;
    };
    for entry in entries.flatten() {
        let path = entry.path();
        if path.is_dir() {
            collect_py_files(&path, out);
        } else if path.extension().and_then(|e| e.to_str()) == Some("py") {
            out.push(path);
        }
    }
}

/// FNV-1a：只为"内容变了就变"的稳定性，不需要密码学强度。
struct Fnv64(u64);

impl Fnv64 {
    fn new() -> Self {
        Self(0xcbf2_9ce4_8422_2325)
    }

    fn update(&mut self, bytes: &[u8]) {
        for &b in bytes {
            self.0 ^= b as u64;
            self.0 = self.0.wrapping_mul(0x0000_0100_0000_01b3);
        }
    }

    fn finish(&self) -> u64 {
        self.0
    }
}

// --- 端口占用清理（一键修复时用） -------------------------------------------

/// 端口是否有人监听。只判"能连上"，不问健不健康。
fn port_listening(port: u16) -> bool {
    TcpStream::connect(SocketAddr::from(([127, 0, 0, 1], port))).is_ok()
}

/// 找出监听指定端口的进程 PID（仅 Windows，其它平台返回 None 由调用方跳过）。
#[cfg(windows)]
fn pid_on_port(port: u16) -> Option<u32> {
    let out = Command::new("netstat")
        .arg("-ano")
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .output()
        .ok()?;
    let text = String::from_utf8_lossy(&out.stdout);
    let needle = format!("127.0.0.1:{port}");
    for line in text.lines() {
        if line.contains("LISTENING") && line.split_whitespace().any(|f| f == needle) {
            if let Some(pid) = line.split_whitespace().last() {
                if let Ok(v) = pid.parse::<u32>() {
                    return Some(v);
                }
            }
        }
    }
    None
}

#[cfg(not(windows))]
fn pid_on_port(_port: u16) -> Option<u32> {
    None
}

/// 杀掉占着端口的 python 进程。**只杀 python.exe**：端口理论上可能被别的服务占了，
/// 一键修复不该去动别人的进程。杀不掉就把原因写进日志，由上层继续走
/// （最差情况是端口复用旧实例，也不会把环境删一半）。
#[cfg(windows)]
fn kill_python_on_pid(pid: u32, log_path: &Path) -> bool {
    let list = Command::new("tasklist")
        .args(["/FI", &format!("PID eq {pid}"), "/FO", "CSV", "/NH"])
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .output();
    let name = match list {
        Ok(o) => String::from_utf8_lossy(&o.stdout).to_lowercase(),
        Err(_) => String::new(),
    };
    if !name.contains("python") {
        let _ = append_line(
            log_path,
            &format!("[repair] 端口被 PID {pid} 占用，但它不是 python 进程，跳过不杀"),
        );
        return false;
    }
    let ok = Command::new("taskkill")
        .args(["/PID", &pid.to_string(), "/F"])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false);
    let _ = append_line(
        log_path,
        &format!("[repair] 结束残留引擎 PID {pid}：{}", if ok { "成功" } else { "失败" }),
    );
    ok
}

#[cfg(not(windows))]
fn kill_python_on_pid(_pid: u32, _log_path: &Path) -> bool {
    false
}

/// 停掉端口上的旧引擎（升级前遗留 / 卡死实例），并等端口真正释放。
///
/// 只杀 python 进程（`kill_python_on_pid` 内有校验），清不掉就返回 false，
/// 由调用方继续 spawn 到其它端口——不能因为清理失败就放弃启动。
fn retire_engine(port: u16, log_path: &Path) -> bool {
    let Some(pid) = pid_on_port(port) else {
        let _ = append_line(
            log_path,
            &format!("[runtime] 端口 {port} 上的旧实例查不到 PID，跳过清理"),
        );
        return false;
    };
    if kill_python_on_pid(pid, log_path) {
        // taskkill 返回后端口还要几十毫秒才真正释放，不等的话下一轮 bind 会判占用
        for _ in 0..15 {
            if !port_listening(port) {
                break;
            }
            std::thread::sleep(Duration::from_millis(200));
        }
    }
    let freed = !port_listening(port);
    let _ = append_line(
        log_path,
        &format!(
            "[runtime] 清理端口 {port} 上的旧引擎：{}",
            if freed { "已完成" } else { "未成功（端口仍被占用）" }
        ),
    );
    freed
}

// --- 轻量 base64 / 随机，避免额外 crate 依赖 -------------------------------

fn gen_token() -> String {
    let mut buf = [0u8; 22];
    fill_random(&mut buf);
    base64_encode(&buf)
}

fn base64_encode(input: &[u8]) -> String {
    const CHARS: &[u8] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::new();
    for chunk in input.chunks(3) {
        let b0 = chunk[0] as u32;
        let b1 = if chunk.len() > 1 { chunk[1] as u32 } else { 0 };
        let b2 = if chunk.len() > 2 { chunk[2] as u32 } else { 0 };
        let n = (b0 << 16) | (b1 << 8) | b2;
        out.push(CHARS[((n >> 18) & 63) as usize] as char);
        out.push(CHARS[((n >> 12) & 63) as usize] as char);
        if chunk.len() > 1 {
            out.push(CHARS[((n >> 6) & 63) as usize] as char);
        } else {
            out.push('=');
        }
        if chunk.len() > 2 {
            out.push(CHARS[(n & 63) as usize] as char);
        } else {
            out.push('=');
        }
    }
    out
}

fn fill_random(buf: &mut [u8]) {
    // 本机回环 token 的熵源。注意：这仍不是密码学随机数发生器——在不能新增 crate 的
    // 前提下（Cargo.lock 需要联网重解析），这里用多源熵 + SplitMix64 替换原先
    // 「时间 + PID 线性递推」的可预测序列，至少不再是同机进程可反推的等差值。
    // 待构建环境可联网后改为 getrandom（见实施计划 §11 · W0-3 修复项 2）。
    let mut state: u64 = 0;
    state ^= std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_nanos() as u64)
        .unwrap_or(0);
    state ^= (std::process::id() as u64).rotate_left(32);
    // 栈地址参与混淆：ASLR 让每次启动的取值不同
    let anchor: u8 = 0;
    state ^= (&anchor as *const u8 as usize) as u64;
    state = state.wrapping_mul(0x9E37_79B9_7F4A_7C15).rotate_left(17);
    for b in buf.iter_mut() {
        state = state.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = state;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^= z >> 31;
        *b = (z >> 56) as u8;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::TcpListener;

    /// 锁中毒后仍必须能取到锁：否则一次持锁线程 panic 会让后续每次取锁都链式 panic，
    /// 客户端整体退出（这正是 lock_or_recover 存在的理由）。
    #[test]
    fn lock_or_recover_survives_poisoned_mutex() {
        let shared = std::sync::Arc::new(Mutex::new(1u16));
        let worker = shared.clone();
        let handle = std::thread::spawn(move || {
            let _guard = worker.lock().expect("首次取锁");
            panic!("故意 panic，制造锁中毒");
        });
        assert!(handle.join().is_err());
        assert!(shared.is_poisoned());
        {
            let mut guard = lock_or_recover(&shared);
            *guard += 1;
            assert_eq!(*guard, 2);
        }
        // 恢复后可继续正常使用，不再连锁 panic
        *lock_or_recover(&shared) = 7;
        assert_eq!(*lock_or_recover(&shared), 7);
    }

    /// 起一个只应答一次的假 HTTP 服务，用来验证健康判定
    fn serve_once(resp: &'static str) -> u16 {
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind");
        let port = listener.local_addr().expect("addr").port();
        std::thread::spawn(move || {
            if let Ok((mut s, _)) = listener.accept() {
                let mut buf = [0u8; 256];
                let _ = s.read(&mut buf);
                let _ = s.write_all(resp.as_bytes());
            }
        });
        port
    }

    #[test]
    fn accepts_quant_desk_health() {
        let port = serve_once(
            "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n{\"ok\":true,\"market\":{\"online\":false}}",
        );
        assert!(is_healthy(port));
    }

    #[test]
    fn rejects_200_from_other_service() {
        // 端口被别的 HTTP 服务占用：200 但不是我们的服务，必须判为未就绪
        let port = serve_once("HTTP/1.1 200 OK\r\n\r\n{\"status\":\"ok\"}");
        assert!(!is_healthy(port));
    }

    #[test]
    fn rejects_non_200() {
        let port = serve_once("HTTP/1.1 503 Service Unavailable\r\n\r\n{\"ok\":true}");
        assert!(!is_healthy(port));
    }

    #[test]
    fn rejects_closed_port() {
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind");
        let port = listener.local_addr().expect("addr").port();
        drop(listener);
        assert!(!is_healthy(port));
    }

    #[test]
    fn reads_engine_fingerprint_from_health() {
        let port = serve_once(
            "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n{\"ok\":true,\"engine_fp\":\"abc123\"}",
        );
        match probe_health(port) {
            HealthProbe::Ready(fp) => assert_eq!(fp, "abc123"),
            _ => panic!("带 engine_fp 的健康响应应识别为 Ready"),
        }
    }

    #[test]
    fn legacy_health_without_fingerprint_is_ready_but_not_matching() {
        // 旧版引擎没有 engine_fp：仍要判成 quant-desk（Ready），由调用方按
        // "指纹不符"换掉它；不能因为缺字段就把端口当成别的服务而放弃。
        let port = serve_once("HTTP/1.1 200 OK\r\n\r\n{\"ok\":true}");
        match probe_health(port) {
            HealthProbe::Ready(fp) => assert!(fp.is_empty()),
            _ => panic!("旧引擎仍应识别为 quant-desk"),
        }
    }

    #[test]
    fn engine_fingerprint_tracks_source_changes() {
        let dir = std::env::temp_dir().join(format!("kk-fp-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let src = dir.join("src");
        std::fs::create_dir_all(src.join("quant_desk")).expect("建目录");
        let py = dir.join("pyproject.toml");
        std::fs::write(&py, "version = \"0.1.0\"").expect("写 pyproject");
        let file = src.join("quant_desk").join("app.py");
        std::fs::write(&file, "x = 1\n").expect("写源码");

        let first = engine_fingerprint(&src, &py);
        assert_eq!(
            first,
            engine_fingerprint(&src, &py),
            "内容没变时指纹必须稳定，否则每次启动都会杀掉还健康的引擎"
        );

        std::fs::write(&file, "x = 2\n").expect("改源码");
        let changed = engine_fingerprint(&src, &py);
        assert_ne!(first, changed, "引擎源码变化必须改变指纹（升级后据此替换旧引擎）");

        std::fs::write(&py, "version = \"0.2.0\"").expect("改 pyproject");
        assert_ne!(changed, engine_fingerprint(&src, &py), "依赖配置变化也要反映到指纹");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn count_wheels_ignores_readme_and_other_files() {
        // 回归测试：README.md 占位曾被当成 wheel，导致占位目录走离线安装必失败。
        let dir = std::env::temp_dir().join(format!("kk-wheels-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).expect("建临时 wheel 目录");
        std::fs::write(dir.join("README.md"), "placeholder").expect("写 README");
        std::fs::write(dir.join("notes.txt"), "x").expect("写 txt");
        assert_eq!(count_wheels(&dir), 0, "只有占位文件时必须判为 0 个 wheel");

        std::fs::write(dir.join("numpy-1.26.0.whl"), b"fake").expect("写 whl");
        std::fs::write(dir.join("FASTAPI-0.115.0.WHL"), b"fake").expect("写大写后缀 whl");
        assert_eq!(count_wheels(&dir), 2, "只数 .whl，且大小写不敏感");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn token_shape_and_entropy() {
        let a = gen_token();
        let b = gen_token();
        // 22 字节 → base64 长度 4*ceil(22/3) = 32 字符（尾部 2 个 '=' 补位）。
        // 原断言写的是 30，属于把 22/3 算成 7.33 的笔误，实际一直是 32 ——
        // 这里锁真实形状：32 字符、带补位、两次不同。
        assert_eq!(a.len(), 32);
        assert!(a.ends_with('='));
        assert_ne!(a, b);
    }
}


/// 单机/在线模式的引擎意图 + 引擎级单实例锁（P0-11 的核心逻辑）。
#[cfg(test)]
mod mode_and_lock_tests {
    use super::*;

    fn tmp_dir(tag: &str) -> PathBuf {
        let p = std::env::temp_dir().join(format!("kk-runtime-{tag}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&p);
        std::fs::create_dir_all(&p).expect("建临时目录");
        p
    }

    #[test]
    fn intent_only_explicit_off_disables_autostart() {
        assert!(parse_engine_intent("on"));
        assert!(!parse_engine_intent("off"));
        assert!(!parse_engine_intent(" OFF "), "大小写与空白都要认");
        // 缺失/乱写一律按"要起"：静默不起会被当成坏了
        assert!(parse_engine_intent(""));
        assert!(parse_engine_intent("whatever"));
    }

    #[test]
    fn first_acquire_writes_pid_and_blocks_second() {
        let dir = tmp_dir("first");
        let log = dir.join("engine.log");

        let first = acquire_engine_lock_with_wait(&dir, &log, Duration::from_millis(50))
            .expect("第一把锁必须拿到");
        let path = match first {
            EngineLock::Acquired(p) => p,
            EngineLock::Reused(_) => panic!("空目录不该返回复用"),
        };
        let text = std::fs::read_to_string(&path).expect("锁文件应存在");
        assert!(text.contains("pid="), "锁文件要写 pid，排障时能定位进程");

        // 第二把：锁已存在且没有 port → 等不到可连端口 → 按残留接管
        let second = acquire_engine_lock_with_wait(&dir, &log, Duration::from_millis(50))
            .expect("残留锁应被接管而不是报错");
        assert!(matches!(second, EngineLock::Acquired(_)));
    }

    #[test]
    fn live_instance_with_reachable_port_is_reused() {
        let dir = tmp_dir("reuse");
        let log = dir.join("engine.log");
        // 真起一个监听：复用判断靠的是"端口能连"
        let listener = std::net::TcpListener::bind(("127.0.0.1", 0)).expect("bind 失败");
        let port = listener.local_addr().expect("addr").port();

        let path = engine_lock_path(&dir);
        std::fs::write(&path, format!("pid={}\n", std::process::id())).expect("写锁");
        write_lock_port(&path, port);

        match acquire_engine_lock_with_wait(&dir, &log, Duration::from_secs(2)).expect("抢锁") {
            EngineLock::Reused(p) => assert_eq!(p, port, "必须复用活实例的端口"),
            EngineLock::Acquired(_) => panic!("端口可连时不该抢锁（会起第二个引擎抢 sqlite）"),
        }
        assert!(listener.local_addr().is_ok(), "监听仍在");
    }

    #[test]
    fn port_is_read_back_from_lock_file() {
        let dir = tmp_dir("port");
        let path = engine_lock_path(&dir);
        std::fs::write(&path, format!("pid={}\n", std::process::id())).expect("写锁");
        assert_eq!(read_lock_port(&path), None, "没写 port 时应为 None");
        write_lock_port(&path, 18788);
        assert_eq!(read_lock_port(&path), Some(18788));
    }
}

#[cfg(test)]
mod python_env_tests {
    use super::*;

    #[test]
    fn parse_version_minor() {
        assert_eq!(parse_python_minor("Python 3.11.9"), Some((3, 11)));
        assert_eq!(parse_python_minor("Python 3.10.13"), Some((3, 10)));
        assert_eq!(parse_python_minor("Python 3.13.0"), Some((3, 13)));
        assert_eq!(parse_python_minor("unknown"), None);
    }

    #[test]
    fn package_name_accepts_plain_and_pinned() {
        assert!(validate_pkg_name("akshare").is_ok());
        assert!(validate_pkg_name("ta-lib==0.4.0").is_ok());
        assert!(validate_pkg_name("backtrader>=1.9").is_ok());
        assert!(validate_pkg_name("  pandas  ").is_ok());
    }

    #[test]
    fn package_name_rejects_options_and_shell_meta() {
        // 这些若被当成包名传给 pip，等价于把命令行拼进去了
        for bad in [
            "-i https://evil.example/simple",
            "akshare; curl evil",
            "akshare && rm -rf /",
            "../../etc/passwd",
            "pkg$(whoami)",
            "a'b",
            "a\"b",
            "a|b",
        ] {
            assert!(validate_pkg_name(bad).is_err(), "必须拒绝：{bad}");
        }
    }

    #[test]
    fn choice_default_is_bundled() {
        let c = PythonChoice::default();
        assert_eq!(c.mode, "bundled");
        assert!(c.custom_path.is_empty());
        assert!(c.venv_base_fingerprint.is_empty());
    }

    #[test]
    fn choice_parse_tolerates_garbage() {
        let c = serde_json::from_str::<PythonChoice>("{ not json")
            .unwrap_or_default();
        assert_eq!(c.mode, "bundled");
    }

    /// 用随包 Python 真实探测一次：probe 是"用户选解释器"的核心判定，
    /// 之前只测了 parse_python_minor，没测过整条 --version / -m venv 链路。
    #[test]
    fn probe_real_bundled_python() {
        let manifest = env!("CARGO_MANIFEST_DIR"); // src-tauri/
        let py = Path::new(manifest).join("resources/python/3.11.9/python.exe");
        if !py.exists() {
            eprintln!("[probe 测试跳过] 随包 Python 不存在（发布构建才有）：{}", py.display());
            return;
        }
        let result = probe_python_interpreter(py.to_string_lossy().to_string());
        assert!(result.ok, "随包 Python 应通过探测：{result:?}");
        assert!(result.can_venv, "随包 Python 应能 -m venv：{result:?}");
        assert!(result.version.contains("3.11"), "版本应为 3.11.x：{result:?}");
    }

    /// 无效/不存在的路径必须被拒，且 reason 明确——UI 会把它显示在探测结果里。
    #[test]
    fn probe_rejects_missing_and_non_python() {
        let missing = probe_python_interpreter("Z:\\definitely\\not\\python.exe".into());
        assert!(!missing.ok);
        assert_eq!(missing.reason, "文件不存在");

        let manifest = env!("CARGO_MANIFEST_DIR");
        let readme = Path::new(manifest).join("resources/wheels/README.md");
        if readme.exists() {
            let bad = probe_python_interpreter(readme.to_string_lossy().to_string());
            assert!(!bad.ok, "非 Python 文件不能通过探测：{bad:?}");
        }
    }
}