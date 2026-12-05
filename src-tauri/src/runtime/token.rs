//! 本机回环 token 与引擎通道令牌的生成/持久化（P2 拆分：从 runtime.rs 搬出）。
//!
//! 只依赖 std，组内单向调用：`channel_token → gen_token → {fill_random, base64_encode}`。
//! 零行为变更：token 形状、熵源、环境变量覆盖、文件持久化路径均与原实现一致。

use std::path::Path;

/// 引擎通道令牌（QD_CHANNEL_TOKEN）：Java 后端程序化下单时以 X-Channel-Token
/// 头携带。持久化在 %APPDATA%/KK/runtime/channel-token——内容固定不变，Java 侧
/// （quant.broker.quant-desk.channel-token）配一次即可，不必随引擎重启轮换。
/// 用户显式设置了同名环境变量时以环境变量为准（运维可覆盖）。
pub(crate) fn channel_token(runtime_dir: &Path) -> Result<String, String> {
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

// --- 轻量 base64 / 随机，避免额外 crate 依赖 -------------------------------

pub(crate) fn gen_token() -> String {
    let mut buf = [0u8; 22];
    fill_random(&mut buf);
    base64_encode(&buf)
}

pub(crate) fn base64_encode(input: &[u8]) -> String {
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

pub(crate) fn fill_random(buf: &mut [u8]) {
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
