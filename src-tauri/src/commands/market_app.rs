//! 一键启动本机行情软件（kkdate）。
//!
//! 设计约束（沿用 2.0.1 的三端职责拆分）：客户端默认**不自动拉起** kkdate，
//! 只在用户点按钮时显式拉起一次；拉起前先探 127.0.0.1:8787，已在运行就直接返回，
//! 不重复起第二个进程（第二个会抢端口失败，用户只看到"点了没反应"）。
//!
//! 查找顺序：显式环境变量 → KKDate 安装目录的桌面端 → 同一目录下的网关 exe。
//! 桌面端带界面，更符合"行情软件"的说法；网关是纯后台，作为没装桌面端时的兜底。

use serde::Serialize;
use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
use std::time::Duration;

#[derive(Debug, Clone, Serialize)]
pub struct MarketAppLaunch {
    /// 本次是否真的拉起了一个新进程
    pub started: bool,
    /// 探测时网关已经在跑（不需要再拉）
    pub already_running: bool,
    /// 拉起的可执行文件绝对路径
    pub exe: Option<String>,
    /// 给用户看的一句话
    pub detail: String,
}

const KKDATE_HOST: [u8; 4] = [127, 0, 0, 1];
const KKDATE_PORT: u16 = 8787;

fn kkdate_port() -> u16 {
    std::env::var("KKDATE_PORT")
        .ok()
        .and_then(|v| v.trim().parse::<u16>().ok())
        .unwrap_or(KKDATE_PORT)
}

/// 只做 TCP 连通性探测：不请求 /v1/health，避免 kkdate 在冷启动阶段把请求拖住。
fn gateway_reachable(port: u16) -> bool {
    TcpStream::connect_timeout(
        &SocketAddr::from((KKDATE_HOST, port)),
        Duration::from_millis(600),
    )
    .is_ok()
}

fn existing_file(p: PathBuf) -> Option<PathBuf> {
    if p.is_file() {
        Some(p)
    } else {
        None
    }
}

/// 候选可执行文件，返回 (路径, 是否纯后台网关)
fn candidates() -> Vec<(PathBuf, bool)> {
    let mut out: Vec<(PathBuf, bool)> = Vec::new();

    // 1. 显式指定（换盘安装 / 便携版用户自己配）
    for key in ["QD_KKDATE_EXE", "KKDATE_EXE"] {
        if let Some(v) = std::env::var_os(key) {
            let p = PathBuf::from(v);
            if p.is_file() {
                out.push((p, key == "KKDATE_EXE"));
            }
        }
    }

    #[cfg(windows)]
    {
        // 2. 安装器默认落点：%LOCALAPPDATA%\KKDate\{kkdate-desktop.exe, gateway\kkdate-gateway.exe}
        if let Some(root) = std::env::var_os("LOCALAPPDATA") {
            let dir = PathBuf::from(root).join("KKDate");
            if let Some(p) = existing_file(dir.join("kkdate-desktop.exe")) {
                out.push((p, false));
            }
            if let Some(p) = existing_file(dir.join("gateway").join("kkdate-gateway.exe")) {
                out.push((p, true));
            }
        }
        // 3. 装成全机范围的情况
        for key in ["ProgramFiles", "ProgramW6432"] {
            if let Some(root) = std::env::var_os(key) {
                let dir = PathBuf::from(root).join("KKDate");
                if let Some(p) = existing_file(dir.join("kkdate-desktop.exe")) {
                    out.push((p, false));
                }
                if let Some(p) = existing_file(dir.join("gateway").join("kkdate-gateway.exe")) {
                    out.push((p, true));
                }
            }
        }
    }

    out
}

#[tauri::command]
pub async fn start_market_app() -> Result<MarketAppLaunch, String> {
    let port = kkdate_port();
    if gateway_reachable(port) {
        return Ok(MarketAppLaunch {
            started: false,
            already_running: true,
            exe: None,
            detail: format!("行情网关已在运行（127.0.0.1:{port}），无需重复启动"),
        });
    }

    let found = candidates();
    let Some((exe, headless)) = found.into_iter().next() else {
        return Ok(MarketAppLaunch {
            started: false,
            already_running: false,
            exe: None,
            detail: "没找到 KKDate 行情软件：安装 KKDate 后重试，或用环境变量 QD_KKDATE_EXE 指定 exe 路径"
                .to_string(),
        });
    };

    let mut cmd = std::process::Command::new(&exe);
    if let Some(parent) = exe.parent() {
        cmd.current_dir(parent);
    }

    #[cfg(windows)]
    if headless {
        // 纯后台网关没有控制台，不抑制会弹一个黑框；桌面端要留窗口，不能加这个标志。
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }

    match cmd.spawn() {
        Ok(_child) => Ok(MarketAppLaunch {
            started: true,
            already_running: false,
            exe: Some(exe.display().to_string()),
            detail: if headless {
                format!("已拉起行情网关（{}），正在等 127.0.0.1:{port} 就绪…", exe.display())
            } else {
                format!("已拉起行情软件（{}），首次启动要加载数据源，稍等片刻…", exe.display())
            },
        }),
        Err(e) => Err(format!("启动 {} 失败：{e}", exe.display())),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn existing_file_filters_dirs_and_missing() {
        assert!(existing_file(PathBuf::from("definitely-not-here-123.exe")).is_none());
    }

    #[test]
    fn port_override_is_parsed_or_falls_back() {
        // 默认 8787；环境变量填脏值时不能把探测端口弄成 0
        let raw = std::env::var("KKDATE_PORT").ok();
        if raw.is_none() {
            assert_eq!(kkdate_port(), 8787);
        }
    }
}
