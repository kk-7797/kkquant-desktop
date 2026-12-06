//! 受控出网代理（批次 B · 零出网收口）。
//!
//! 背景：渲染层 `http:default` 当前全量放开（`http://*:*` / `https://*:*`），
//! 与「默认单机零出网」的对外承诺冲突；而用户自建网关是动态内网 IP，无法用静态
//! urlpattern 覆盖（见 `capabilities/main.json` 注释里 1.0.46/1.0.47 的复现）。
//!
//! 方向：本机回环流量继续走 `plugin-http`（localhost scope 可精确收窄），
//! 云端 / 自建网关流量改由本模块的受控命令承接，host 白名单在 Rust 侧校验。
//!
//! 白名单来源必须是**可信输入**：本机回环硬编码，官方域名后缀与用户网关 host
//! 从 `%APPDATA%/KK/runtime/gateway_allow.json` 读取，**不接受前端随请求传入**，
//! 否则攻击者只要多传一个 host 参数就能绕过。

use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;
use tauri::ipc::Channel;

/// 官方云端域名默认后缀；配置文件里写了就以配置为准（避免代码与部署域名脱节）。
pub const DEFAULT_OFFICIAL_SUFFIXES: &[&str] = &["kkquant.com"];

/// 受控 HTTP 请求。
#[derive(Debug, Clone, Deserialize)]
pub struct NetRequest {
    pub url: String,
    pub method: Option<String>,
    pub headers: Option<HashMap<String, String>>,
    /// 文本请求体（JSON / 表单字符串）
    pub body: Option<String>,
    /// 二进制请求体（FormData / Blob / ArrayBuffer）：前端序列化后 base64
    pub body_base64: Option<String>,
    pub timeout_ms: Option<u64>,
}

/// 受控 HTTP 响应。
#[derive(Debug, Serialize)]
pub struct NetResponse {
    pub status: u16,
    pub headers: HashMap<String, String>,
    pub body: String,
}

/// 出网白名单配置（持久化在用户数据目录，重启后仍生效）。
#[derive(Debug, Clone, Default, Deserialize, Serialize)]
pub struct GatewayAllow {
    /// 用户配置的网关 host（精确匹配，如 `100.64.1.20`）
    #[serde(default)]
    pub hosts: Vec<String>,
    /// 官方云端域名后缀（带不带前导点都可，如 `kkquant.com`）
    #[serde(default)]
    pub official_suffixes: Vec<String>,
}

/// 流式事件：先 `Start` 给出状态码/响应头，再逐块 `Chunk`，最后 `Done`。
/// 这样前端能在拿到首块前就构造带正确 status 的 Response（SSE 的 401 分支依赖它）。
#[derive(Debug, Clone, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum NetStreamEvent {
    Start {
        status: u16,
        headers: HashMap<String, String>,
    },
    Chunk {
        data: Vec<u8>,
    },
    Done,
    Error {
        message: String,
    },
}

/// 进行中的流式请求：按前端传入的 id 记录中止标志。
#[derive(Default)]
pub struct NetRuntime {
    aborts: Mutex<HashMap<String, Arc<AtomicBool>>>,
}

impl NetRuntime {
    fn register(&self, id: &str) -> Arc<AtomicBool> {
        let flag = Arc::new(AtomicBool::new(false));
        if let Ok(mut map) = self.aborts.lock() {
            map.insert(id.to_string(), flag.clone());
        }
        flag
    }

    fn unregister(&self, id: &str) {
        if let Ok(mut map) = self.aborts.lock() {
            map.remove(id);
        }
    }

    fn abort(&self, id: &str) {
        if let Ok(map) = self.aborts.lock() {
            if let Some(flag) = map.get(id) {
                flag.store(true, Ordering::SeqCst);
            }
        }
    }
}

/// 白名单配置文件路径：与 `runtime.rs` 的 venv/锁文件同一目录，便于一起清理。
fn allow_path() -> Option<PathBuf> {
    dirs::data_dir().map(|d| d.join("KK").join("runtime").join("gateway_allow.json"))
}

/// 白名单的内存缓存：白名单只在启动与用户改网关时变化，没必要每个请求都读盘。
/// 写入时同步刷新缓存，保证「改完立即生效」。
static ALLOW_CACHE: Mutex<Option<GatewayAllow>> = Mutex::new(None);

/// 读取白名单；缓存优先，文件缺失或损坏时退化为「仅本机 + 默认官方后缀」，不阻断使用。
pub fn read_allow() -> GatewayAllow {
    if let Ok(guard) = ALLOW_CACHE.lock() {
        if let Some(cached) = guard.as_ref() {
            return cached.clone();
        }
    }
    let cfg = load_allow_from_disk();
    if let Ok(mut guard) = ALLOW_CACHE.lock() {
        *guard = Some(cfg.clone());
    }
    cfg
}

fn load_allow_from_disk() -> GatewayAllow {
    let Some(path) = allow_path() else {
        return GatewayAllow::default();
    };
    let Ok(text) = std::fs::read_to_string(&path) else {
        return GatewayAllow::default();
    };
    serde_json::from_str(&text).unwrap_or_default()
}

pub fn write_allow(cfg: &GatewayAllow) -> Result<(), String> {
    let path = allow_path().ok_or("无法定位用户数据目录（%APPDATA%）")?;
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir).map_err(|e| format!("创建配置目录失败：{e}"))?;
    }
    let text = serde_json::to_string_pretty(cfg).map_err(|e| format!("序列化白名单失败：{e}"))?;
    std::fs::write(&path, text).map_err(|e| format!("写入白名单失败：{e}"))?;
    if let Ok(mut guard) = ALLOW_CACHE.lock() {
        *guard = Some(cfg.clone());
    }
    Ok(())
}

/// 判断目标 host 是否在白名单内。
///
/// 1. 本机回环（`localhost` / `127.0.0.1` / `::1`）：单机模式全部流量落在这里；
/// 2. 官方云端域名：按**后缀**匹配，推导带前导点，避免 `evil-kkquant.com` 命中；
/// 3. 用户配置的网关 host：**精确匹配**。
pub fn host_allowed(host: &str, official_suffixes: &[&str], user_gateway_hosts: &[String]) -> bool {
    let h = host.trim().to_ascii_lowercase();
    if h.is_empty() {
        return false;
    }
    if h == "localhost" || h == "127.0.0.1" || h == "[::1]" || h == "::1" {
        return true;
    }
    if official_suffixes.iter().any(|s| {
        let s = s.trim().trim_start_matches('.');
        !s.is_empty() && (h == s || h.ends_with(&format!(".{s}")))
    }) {
        return true;
    }
    user_gateway_hosts.iter().any(|u| u.eq_ignore_ascii_case(&h))
}

fn effective_suffixes(cfg: &GatewayAllow) -> Vec<String> {
    if cfg.official_suffixes.is_empty() {
        DEFAULT_OFFICIAL_SUFFIXES.iter().map(|s| s.to_string()).collect()
    } else {
        cfg.official_suffixes.clone()
    }
}

/// 校验并解析目标地址；scheme 只允许 http/https，host 必须命中白名单。
fn parse_allowed(url: &str) -> Result<reqwest::Url, String> {
    let parsed = reqwest::Url::parse(url).map_err(|e| format!("无效的请求地址：{e}"))?;
    match parsed.scheme() {
        "http" | "https" => {}
        other => return Err(format!("不支持的协议：{other}")),
    }
    let host = parsed.host_str().unwrap_or("");
    let cfg = read_allow();
    let suffixes = effective_suffixes(&cfg);
    let refs: Vec<&str> = suffixes.iter().map(|s| s.as_str()).collect();
    if !host_allowed(host, &refs, &cfg.hosts) {
        return Err(format!(
            "目标主机不在允许清单：{host}。请在「设置 → 模型设置」中重新保存该配置，或在「设置 → 网关地址」中填写该主机。"
        ));
    }
    Ok(parsed)
}

fn build_client(timeout_ms: Option<u64>, streaming: bool) -> Result<reqwest::Client, String> {
    let mut builder = reqwest::Client::builder();
    if streaming {
        // 流式不能用总超时：SSE 长连接会被整体 timeout 掐断。只限制建连。
        builder = builder.connect_timeout(Duration::from_secs(10));
    } else if let Some(ms) = timeout_ms {
        builder = builder.timeout(Duration::from_millis(ms));
    }
    builder.build().map_err(|e| format!("创建 HTTP 客户端失败：{e}"))
}

fn header_map(src: &Option<HashMap<String, String>>) -> Result<reqwest::header::HeaderMap, String> {
    let mut headers = reqwest::header::HeaderMap::new();
    if let Some(items) = src {
        for (k, v) in items {
            let name = reqwest::header::HeaderName::from_bytes(k.as_bytes())
                .map_err(|e| format!("非法请求头 {k}：{e}"))?;
            let value = reqwest::header::HeaderValue::from_str(v)
                .map_err(|e| format!("非法请求头值：{e}"))?;
            headers.insert(name, value);
        }
    }
    Ok(headers)
}

fn collect_headers(headers: &reqwest::header::HeaderMap) -> HashMap<String, String> {
    headers
        .iter()
        .map(|(k, v)| (k.to_string(), String::from_utf8_lossy(v.as_bytes()).to_string()))
        .collect()
}

/// 把请求体挂到 builder 上：二进制（FormData/Blob）走 base64，文本直接透传。
/// 上传接口的 Content-Type（含 multipart boundary）由前端原样放进 headers，
/// 这里不做二次编码，否则 boundary 会对不上、后端解析失败。
fn attach_body(
    mut builder: reqwest::RequestBuilder,
    req: &NetRequest,
) -> Result<reqwest::RequestBuilder, String> {
    if let Some(b64) = req.body_base64.as_deref() {
        use base64::{engine::general_purpose::STANDARD, Engine};
        let bytes = STANDARD.decode(b64).map_err(|e| format!("请求体解码失败：{e}"))?;
        builder = builder.body(bytes);
    } else if let Some(body) = req.body.as_deref() {
        builder = builder.body(body.to_string());
    }
    Ok(builder)
}

/// 普通 REST（一次性响应）。
#[tauri::command]
pub async fn net_request(req: NetRequest) -> Result<NetResponse, String> {
    let url = parse_allowed(&req.url)?;
    let client = build_client(req.timeout_ms, false)?;
    let method = req
        .method
        .as_deref()
        .unwrap_or("GET")
        // HTTP 方法大小写敏感：小写会被当作扩展方法原样发出，网关直接 400 且无响应体
        .to_ascii_uppercase()
        .parse::<reqwest::Method>()
        .map_err(|e| format!("非法请求方法：{e}"))?;

    let builder = client.request(method, url).headers(header_map(&req.headers)?);
    let resp = attach_body(builder, &req)?
        .send()
        .await
        .map_err(|e| format!("网络请求失败：{e}"))?;
    let status = resp.status().as_u16();
    let headers = collect_headers(resp.headers());
    let text = resp.text().await.map_err(|e| format!("读取响应失败：{e}"))?;
    Ok(NetResponse { status, headers, body: text })
}

/// 流式请求（SSE / 长连接）。前端用 `id` 调 `net_abort` 中止。
#[tauri::command]
pub async fn net_stream(
    id: String,
    req: NetRequest,
    on_event: Channel<NetStreamEvent>,
    state: tauri::State<'_, NetRuntime>,
) -> Result<(), String> {
    let url = parse_allowed(&req.url)?;
    let client = build_client(req.timeout_ms, true)?;
    let method = req
        .method
        .as_deref()
        .unwrap_or("GET")
        .to_ascii_uppercase()
        .parse::<reqwest::Method>()
        .map_err(|e| format!("非法请求方法：{e}"))?;

    let flag = state.register(&id);

    let builder = client.request(method, url).headers(header_map(&req.headers)?);
    let mut resp = match attach_body(builder, &req)?.send().await {
        Ok(r) => r,
        Err(e) => {
            let msg = format!("网络请求失败：{e}");
            let _ = on_event.send(NetStreamEvent::Error { message: msg.clone() });
            state.unregister(&id);
            return Err(msg);
        }
    };

    let _ = on_event.send(NetStreamEvent::Start {
        status: resp.status().as_u16(),
        headers: collect_headers(resp.headers()),
    });

    loop {
        if flag.load(Ordering::SeqCst) {
            break;
        }
        match resp.chunk().await {
            Ok(Some(chunk)) => {
                if on_event
                    .send(NetStreamEvent::Chunk { data: chunk.to_vec() })
                    .is_err()
                {
                    break;
                }
            }
            Ok(None) => break,
            Err(e) => {
                let _ = on_event.send(NetStreamEvent::Error { message: format!("读取流失败：{e}") });
                state.unregister(&id);
                return Err(format!("读取流失败：{e}"));
            }
        }
    }

    let _ = on_event.send(NetStreamEvent::Done);
    state.unregister(&id);
    Ok(())
}

/// 中止指定流式请求；未知 id 视为已结束，不报错。
#[tauri::command]
pub fn net_abort(id: String, state: tauri::State<'_, NetRuntime>) -> Result<(), String> {
    state.abort(&id);
    Ok(())
}

/// 读取当前白名单（设置页用于展示/编辑）。
#[tauri::command]
pub fn get_gateway_allow() -> GatewayAllow {
    read_allow()
}

/// 覆盖写入白名单（前端在用户保存网关地址时调用）。
#[tauri::command]
pub fn set_gateway_allow(cfg: GatewayAllow) -> Result<(), String> {
    write_allow(&cfg)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn allows_loopback() {
        let s: &[&str] = &[".kkquant.com"];
        assert!(host_allowed("127.0.0.1", s, &[]));
        assert!(host_allowed("localhost", s, &[]));
        assert!(host_allowed("[::1]", s, &[]));
        assert!(host_allowed("::1", s, &[]));
    }

    #[test]
    fn allows_official_domain_only_exact_suffix() {
        let s: &[&str] = &[".kkquant.com"];
        assert!(host_allowed("api.kkquant.com", s, &[]));
        assert!(host_allowed("kkquant.com", s, &[]));
        assert!(host_allowed("A.kkQuant.com", s, &[]));
        // 仿冒域名不能命中
        assert!(!host_allowed("evil-kkquant.com", s, &[]));
        assert!(!host_allowed("kkquant.com.evil.cn", s, &[]));
    }

    #[test]
    fn allows_user_gateway_exact_host() {
        let s: &[&str] = &[];
        let gw = vec!["100.64.1.20".to_string()];
        assert!(host_allowed("100.64.1.20", s, &gw));
        assert!(!host_allowed("100.64.1.21", s, &gw));
        assert!(!host_allowed("example.com", s, &gw));
    }

    #[test]
    fn rejects_empty_and_unknown() {
        let s: &[&str] = &[".kkquant.com"];
        assert!(!host_allowed("", s, &[]));
        assert!(!host_allowed("   ", s, &[]));
        assert!(!host_allowed("example.com", s, &[]));
    }

    #[test]
    fn effective_suffixes_falls_back_to_default() {
        let cfg = GatewayAllow::default();
        assert_eq!(effective_suffixes(&cfg), vec!["kkquant.com".to_string()]);
        let custom = GatewayAllow {
            official_suffixes: vec!["example.cn".to_string()],
            ..Default::default()
        };
        assert_eq!(effective_suffixes(&custom), vec!["example.cn".to_string()]);
    }

    #[test]
    fn runtime_abort_flags_registered_stream() {
        let rt = NetRuntime::default();
        let flag = rt.register("conn-1");
        assert!(!flag.load(Ordering::SeqCst));
        rt.abort("conn-1");
        assert!(flag.load(Ordering::SeqCst));
        rt.unregister("conn-1");
        // 注销后再次 abort 不应 panic
        rt.abort("conn-1");
    }
}