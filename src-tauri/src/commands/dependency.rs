//! 托盘小窗口（tray-popover）的「依赖在线状态」快照。
//!
//! 为什么用 Rust 命令而不是让 popover 自己 fetch：
//! 1) tray-popover 是一个独立 webview，没有 capability，plugin-http 在它那边会被 ACL 拒掉；
//! 2) 小窗口要回答的是「外部依赖在不在线」，判断口径必须和主窗口完全一致 ——
//!    即 quant-desk 的 `/api/health`（只有它真的去探 FQGate(17281) 与 guling 受控端）。
//!    若让小窗自己拼一套"端口能连上就算在线"，就会出现"FQGate 根本没启动却显示已连接"
//!    这种和主界面互相打架的状态；
//! 3) 该端点在行情上游没起时要 2.5s 左右才返回，在 Rust 侧带超时探，比前端
//!    AbortController 更可控，也不会因为一次慢请求把小窗口卡住。
//!
//! 语义约定：`null` = 未知（引擎都没连上，谈不上上游），不是 false。

use serde::Serialize;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use tauri::State;

use crate::runtime::LocalRuntime;

/// 探活超时：/api/health 在 FQGate 不可达时实测 2.5–2.8s（服务端已 5s 缓存），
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
    /// 行情软件（FQGate）健康端点是否可达；未知时为 None
    pub online: Option<bool>,
    pub base_url: String,
    pub error: Option<String>,
    /// 网关进程/端口活着（≠ 行情真的连上）
    pub gateway_reachable: bool,
    /// FQGate 自己回报的行情连接状态：/v1/market/health 的 data.connected 或 main_market_connected
    pub quotes_connected: Option<bool>,
    /// 网关当前用的行情账号（如 thsguest_****3cfa），用于说明"是哪个通道在供数"
    pub account: Option<String>,
}

#[derive(Serialize)]
pub struct TraderPart {
    /// 下单软件（guling-trader）受控端是否在线；未知时为 None
    pub online: Option<bool>,
    pub sessions: usize,
}

#[derive(Serialize)]
pub struct LocalTraderPart {
    /// 本机交易端进程是否在跑（在线但没进程 / 有进程但没连上 都能区分开）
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

/// 探 FQGate 自己的行情健康：返回（行情是否真的连着，当前行情账号）。
///
/// 为什么要单独探一次：quant-desk 的 health 只把 `/v1/market/health` 的
/// HTTP 状态码当判据，网关进程活着但行情上游没登录/断线时它仍判"在线"。
/// 小窗口是给人看"外部依赖到底在不在线"的，必须读网关自己回报的 connected。
async fn probe_gateway(base_url: &str) -> Result<(Option<bool>, Option<String>), String> {
    let client = tauri_plugin_http::reqwest::Client::builder()
        .timeout(Duration::from_millis(1500))
        .build()
        .map_err(|e| e.to_string())?;
    let url = format!("{}/v1/market/health", base_url.trim_end_matches('/'));
    let resp = client.get(&url).send().await.map_err(|e| e.to_string())?;
    if !resp.status().is_success() {
        return Err(format!("HTTP {}", resp.status().as_u16()));
    }
    let body = resp.text().await.map_err(|e| e.to_string())?;
    let json: serde_json::Value = serde_json::from_str(&body).map_err(|e| e.to_string())?;
    let data = json.get("data").unwrap_or(&json);

    // 主行情那条链路才是报价/下单实际依赖的：connected 与 main_market_connected
    // 都有就要求同时为真，只有一个就以那个为准，都没有就交给调用方按"未知"处理。
    let connected = data.get("connected").and_then(|v| v.as_bool());
    let main_connected = data.get("main_market_connected").and_then(|v| v.as_bool());
    let quotes = match (connected, main_connected) {
        (Some(c), Some(m)) => Some(c && m),
        (Some(c), None) => Some(c),
        (None, Some(m)) => Some(m),
        _ => None,
    };
    let account = data
        .get("account")
        .and_then(|v| v.as_str())
        .map(|s| s.to_string());
    Ok((quotes, account))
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
            trader.sessions = json
                .get("trader")
                .and_then(|t| t.get("sessions"))
                .and_then(|v| v.as_array())
                .map(|a| a.len())
                .unwrap_or(0);
            local_trader.process_running = json
                .get("local_trader")
                .and_then(|l| l.get("process_running"))
                .and_then(|v| v.as_bool());

            // 引擎说"行情在线"只代表它探 FQGate 没报错（quant-desk 的 health 只看
            // HTTP 状态码）。网关在跑但行情上游没连上时，这里必须能看出来，
            // 否则就是"我 FQGate 明明没登录行情，客户端却绿着"。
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
