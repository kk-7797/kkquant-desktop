//! 托盘小窗口（tray-popover）的「依赖在线状态」快照。
//!
//! 为什么用 Rust 命令而不是让 popover 自己 fetch：
//! 1) tray-popover 是一个独立 webview，没有 capability，plugin-http 在它那边会被 ACL 拒掉；
//! 2) 小窗口要回答的是「外部依赖在不在线」，判断口径必须和主窗口完全一致 ——
//!    即 quant-desk 的 `/api/health`（2.0.1 起它探 kkdate(8787) 与 kktrade(17800)）。
//!    若让小窗自己拼一套"端口能连上就算在线"，就会出现"网关根本没启动却显示已连接"
//!    这种和主界面互相打架的状态；
//! 3) 该端点在行情上游没起时要 2.5s 左右才返回，在 Rust 侧带超时探，比前端
//!    AbortController 更可控，也不会因为一次慢请求把小窗口卡住。
//!
//! 语义约定：`null` = 未知（引擎都没连上，谈不上上游），不是 false。

use serde::Serialize;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use tauri::State;

use crate::runtime::LocalRuntime;

/// 探活超时：/api/health 在两个网关不可达时约 2s（服务端已 5s 缓存），
/// 给到 4s 既够它跑完一次真实探测，也不会让托盘悬停预览等太久。
const PROBE_TIMEOUT: Duration = Duration::from_secs(4);

#[derive(Serialize)]
pub struct EnginePart {
    pub online: bool,
    pub port: u16,
    pub latency_ms: u64,
    pub error: Option<String>,
}

#[derive(Serialize)]
pub struct MarketPart {
    /// 行情网关（kkdate）健康端点是否可达；未知时为 None
    pub online: Option<bool>,
    pub base_url: String,
    pub error: Option<String>,
    /// 网关进程/端口活着
    pub gateway_reachable: bool,
    /// kkdate 没有"行情账号"概念；保留字段给旧前端，恒为 true/None
    pub quotes_connected: Option<bool>,
    pub account: Option<String>,
}

#[derive(Serialize)]
pub struct TraderPart {
    /// 交易网关（kktrade）是否在线；未知时为 None
    pub online: Option<bool>,
    pub sessions: usize,
}

#[derive(Serialize)]
pub struct LocalTraderPart {
    /// 保留兼容字段：2.0.1 起客户端不再拉起 guling-trader
    pub process_running: Option<bool>,
}

#[derive(Serialize)]
pub struct DependencySnapshot {
    pub engine: EnginePart,
    pub market: MarketPart,
    pub trader: TraderPart,
    pub local_trader: LocalTraderPart,
    pub checked_at_ms: u64,
}

fn now_ms() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis() as u64)
        .unwrap_or(0)
}

/// 探 kkdate 自己的健康：返回（是否可用，账号恒为 None）。
async fn probe_gateway(base_url: &str) -> Result<(Option<bool>, Option<String>), String> {
    let client = tauri_plugin_http::reqwest::Client::builder()
        .timeout(Duration::from_millis(1500))
        .build()
        .map_err(|e| e.to_string())?;
    let url = format!("{}/v1/health", base_url.trim_end_matches('/'));
    let resp = client.get(&url).send().await.map_err(|e| e.to_string())?;
    if !resp.status().is_success() {
        return Err(format!("HTTP {}", resp.status().as_u16()));
    }
    let body = resp.text().await.map_err(|e| e.to_string())?;
    let json: serde_json::Value = serde_json::from_str(&body).map_err(|e| e.to_string())?;
    let status = json.get("status").and_then(|v| v.as_str());
    Ok((Some(status == Some("ok")), None))
}

#[tauri::command]
pub async fn dependency_snapshot(state: State<'_, LocalRuntime>) -> Result<DependencySnapshot, String> {
    // 先把锁里的值取出来再 await：MutexGuard 不是 Send，跨 await 会让命令编译不过。
    let (port, token) = {
        let port = match state.port.lock() {
            Ok(g) => *g,
            Err(e) => *e.into_inner(),
        };
        let token = match state.token.lock() {
            Ok(g) => g.clone(),
            Err(e) => e.into_inner().clone(),
        };
        (port, token)
    };

    let engine_part;
    let mut market = MarketPart {
        online: None,
        base_url: String::new(),
        error: None,
        gateway_reachable: false,
        quotes_connected: None,
        account: None,
    };
    let mut trader = TraderPart {
        online: None,
        sessions: 0,
    };
    let mut local_trader = LocalTraderPart { process_running: None };

    let started = Instant::now();
    let result = async {
        let client = tauri_plugin_http::reqwest::Client::builder()
            .timeout(PROBE_TIMEOUT)
            .build()
            .map_err(|e| format!("HTTP 客户端创建失败：{e}"))?;
        let url = format!("http://127.0.0.1:{port}/api/health");
        let mut req = client.get(&url);
        if !token.is_empty() {
            req = req.header("X-KK-Local-Token", token.as_str());
        }
        let resp = req.send().await.map_err(|e| {
            if e.is_connect() {
                format!("本机引擎未启动（127.0.0.1:{port} 连接被拒）")
            } else if e.is_timeout() {
                format!("本机引擎响应超时（{}s）", PROBE_TIMEOUT.as_secs())
            } else {
                format!("本机引擎不可达：{e}")
            }
        })?;
        if !resp.status().is_success() {
            return Err(format!("本机引擎返回 HTTP {}", resp.status().as_u16()));
        }
        let body = resp.text().await.map_err(|e| format!("读取引擎响应失败：{e}"))?;
        let json: serde_json::Value =
            serde_json::from_str(&body).map_err(|e| format!("引擎响应不是合法 JSON：{e}"))?;
        Ok::<serde_json::Value, String>(json)
    }
    .await;

    let latency_ms = started.elapsed().as_millis() as u64;

    match result {
        Ok(json) => {
            engine_part = EnginePart {
                online: true,
                port,
                latency_ms,
                error: None,
            };
            // /api/health 的 market.online 才是"行情软件真的可用"，不是"端口开着"
            market.online = json
                .get("market")
                .and_then(|m| m.get("online"))
                .and_then(|v| v.as_bool());
            market.base_url = json
                .get("market")
                .and_then(|m| m.get("base_url"))
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string();
            market.error = json
                .get("market")
                .and_then(|m| m.get("error"))
                .and_then(|v| v.as_str())
                .map(|s| s.to_string());
            trader.online = json
                .get("trader")
                .and_then(|t| t.get("online"))
                .and_then(|v| v.as_bool());
            // 2.0.1：没有"受控端会话"概念，用通道健康 + 账户就绪折算成 1 个可下单通道
            let channel_ready = json
                .get("trader")
                .and_then(|t| t.get("channel_healthy"))
                .and_then(|v| v.as_bool())
                .unwrap_or(false)
                && json
                    .get("trader")
                    .and_then(|t| t.get("account_ready"))
                    .and_then(|v| v.as_bool())
                    .unwrap_or(false);
            trader.sessions = if trader.online == Some(true) && channel_ready { 1 } else { 0 };
            // 2.0.1 起客户端不再拉起 guling-trader，该字段恒为 false（保留兼容形状）
            local_trader.process_running = Some(false);

            // 引擎说"行情在线"只代表它探 kkdate 没报错。再直接打一次网关健康，
            // 确认进程/端口真的活着，而不是只信引擎缓存。
            if !market.base_url.is_empty() {
                if let Ok(gw) = probe_gateway(&market.base_url).await {
                    market.gateway_reachable = true;
                    if market.online != Some(true) {
                        market.online = Some(true);
                    }
                    market.quotes_connected = gw.0;
                    market.account = gw.1;
                } else if market.online.is_none() {
                    market.online = Some(false);
                }
            }
        }
        Err(err) => {
            engine_part = EnginePart {
                online: false,
                port,
                latency_ms,
                error: Some(err),
            };
        }
    }

    Ok(DependencySnapshot {
        engine: engine_part,
        market,
        trader,
        local_trader,
        checked_at_ms: now_ms(),
    })
}
