//! 离线许可（license.json）：Ed25519 签名 + 设备指纹绑定。
//!
//! 文件结构：
//! ```json
//! { "format": "kkquant-license-file-v1",
//!   "payload": "<base64 原始字节>",
//!   "sig":     "<base64 Ed25519 签名>" }
//! ```
//!
//! 签名对象就是 `payload` 解码后的**原始字节**——签发脚本一次 `json.dumps` 定稿，
//! 验签端直接对这些字节验签，不做 JSON 规范化，避免键顺序/空格导致"签了但对不上"。
//!
//! 私钥只在发布者机器上（`D:\IdeaProjects\.security\`，不入库）；客户端只内置公钥。
//! 本模块只做"验签 + 绑定 + 到期"判定，不负责 UI 拦截：调用方拿 `authorized`
//! 自己决定是降级提示还是阻断实盘/云端动作。

use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use base64::Engine;
use serde::{Deserialize, Serialize};

/// 发布者公钥（base64 raw 32 字节）。换密钥 = 所有旧许可失效，发布后不要动。
const PUBLIC_KEY_B64: &str = "2aBVXnx0xewZaiA2vTTH9vzzYE6zZbTRB2V8uDc4noc=";
const LICENSE_FORMAT: &str = "kkquant-license-v1";
const LICENSE_FILE_FORMAT: &str = "kkquant-license-file-v1";
const LICENSE_FILE_ENV: &str = "KKQUANT_LICENSE_FILE";
const APP_DATA_DIR: &str = "com.kk.desktop";
const LICENSE_FILE_NAME: &str = "license.json";
/// 允许客户端时钟比签发时间慢两天（时区/时间同步误差），超过才判"签发时间在未来"。
const CLOCK_SKEW_SECS: u64 = 2 * 86_400;

#[derive(Debug, Clone, Deserialize)]
struct LicenseFile {
    format: String,
    payload: String,
    sig: String,
}

/// 许可正文（签发脚本写入 payload 的字段）。
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LicensePayload {
    pub format: String,
    pub license_id: String,
    pub fingerprint: String,
    pub licensee: String,
    pub edition: String,
    pub features: Vec<String>,
    pub issued_epoch: u64,
    #[serde(default)]
    pub issued_at: Option<String>,
    #[serde(default)]
    pub expires_epoch: Option<u64>,
    #[serde(default)]
    pub expires_at: Option<String>,
}

/// 前端/界面用的许可状态。`reason` 为 `ok` 以外的机器码，`detail` 是给人看的原因。
#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
#[serde(rename_all = "camelCase")]
pub struct LicenseStatus {
    pub authorized: bool,
    pub reason: String,
    pub detail: String,
    pub licensee: Option<String>,
    pub edition: Option<String>,
    pub features: Vec<String>,
    pub expires_at: Option<String>,
    pub days_left: Option<i64>,
    pub license_id: Option<String>,
    /// 本机设备指纹（便于用户和签发侧对照）
    pub fingerprint: String,
    pub weak_binding: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LicenseErrorCode {
    FileMissing,
    BadFormat,
    BadSignature,
    FingerprintUnavailable,
}

impl LicenseErrorCode {
    fn as_str(self) -> &'static str {
        match self {
            Self::FileMissing => "no_license",
            Self::BadFormat => "bad_format",
            Self::BadSignature => "bad_signature",
            Self::FingerprintUnavailable => "fingerprint_unavailable",
        }
    }
}

#[derive(Debug)]
pub struct LicenseError {
    pub code: LicenseErrorCode,
    pub message: String,
}

impl LicenseError {
    fn new(code: LicenseErrorCode, message: impl Into<String>) -> Self {
        Self {
            code,
            message: message.into(),
        }
    }
}

/// 许可文件位置：默认 `%APPDATA%\com.kk.desktop\license.json`，
/// 环境变量 `KKQUANT_LICENSE_FILE` 可覆盖（运维/自动化测试用）。
pub fn license_path() -> Option<PathBuf> {
    if let Ok(custom) = std::env::var(LICENSE_FILE_ENV) {
        let trimmed = custom.trim();
        if !trimmed.is_empty() {
            return Some(PathBuf::from(trimmed));
        }
    }
    dirs::data_dir().map(|dir| dir.join(APP_DATA_DIR).join(LICENSE_FILE_NAME))
}

fn now_epoch() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

fn b64_decode(raw: &str) -> Result<Vec<u8>, LicenseError> {
    base64::engine::general_purpose::STANDARD
        .decode(raw.trim())
        .map_err(|_| LicenseError::new(LicenseErrorCode::BadFormat, "许可字段不是合法的 base64"))
}

/// 对许可文件字节做验签 + 解析。测试和"用临时文件自检"都走这里。
pub fn verify_license_bytes(bytes: &[u8]) -> Result<LicensePayload, LicenseError> {
    let doc: LicenseFile = serde_json::from_slice(bytes)
        .map_err(|e| LicenseError::new(LicenseErrorCode::BadFormat, format!("许可文件解析失败：{e}")))?;
    if doc.format != LICENSE_FILE_FORMAT {
        return Err(LicenseError::new(
            LicenseErrorCode::BadFormat,
            format!("许可文件格式不支持：{}", doc.format),
        ));
    }

    let payload_bytes = b64_decode(&doc.payload)?;
    let sig = b64_decode(&doc.sig)?;
    let pubkey = b64_decode(PUBLIC_KEY_B64)?;

    let verifier = ring::signature::UnparsedPublicKey::new(&ring::signature::ED25519, pubkey);
    verifier.verify(&payload_bytes, &sig).map_err(|_| {
        LicenseError::new(
            LicenseErrorCode::BadSignature,
            "许可签名校验失败（文件被改动过，或不是本产品签发的许可）",
        )
    })?;

    let payload: LicensePayload = serde_json::from_slice(&payload_bytes)
        .map_err(|e| LicenseError::new(LicenseErrorCode::BadFormat, format!("许可内容解析失败：{e}")))?;
    if payload.format != LICENSE_FORMAT {
        return Err(LicenseError::new(
            LicenseErrorCode::BadFormat,
            format!("许可内容格式不支持：{}", payload.format),
        ));
    }
    Ok(payload)
}

/// 读文件并验签。
pub fn verify_license_file(path: &Path) -> Result<LicensePayload, LicenseError> {
    if !path.exists() {
        return Err(LicenseError::new(
            LicenseErrorCode::FileMissing,
            format!("未找到许可文件：{}", path.display()),
        ));
    }
    let bytes = std::fs::read(path).map_err(|e| {
        LicenseError::new(LicenseErrorCode::BadFormat, format!("许可文件读取失败：{e}"))
    })?;
    verify_license_bytes(&bytes)
}

fn normalize_fingerprint(value: &str) -> String {
    value
        .chars()
        .filter(|c| !c.is_whitespace() && *c != '-')
        .collect::<String>()
        .to_ascii_uppercase()
}

fn same_fingerprint(a: &str, b: &str) -> bool {
    let na = normalize_fingerprint(a);
    !na.is_empty() && na == normalize_fingerprint(b)
}

/// 纯判定：把已验签的正文和本机指纹、当前时间对照，得出状态。
/// 不读文件、不碰时钟，单测可以固定 `now_epoch` 覆盖到期/签发时间在未来的分支。
pub fn evaluate(
    payload: LicensePayload,
    local: &crate::fingerprint::DeviceFingerprint,
    now_epoch: u64,
) -> LicenseStatus {
    let mut status = LicenseStatus {
        authorized: false,
        reason: "ok".to_string(),
        detail: String::new(),
        licensee: Some(payload.licensee.clone()),
        edition: Some(payload.edition.clone()),
        features: payload.features.clone(),
        expires_at: payload.expires_at.clone(),
        days_left: payload
            .expires_epoch
            .map(|exp| (exp as i64 - now_epoch as i64) / 86_400),
        license_id: Some(payload.license_id.clone()),
        fingerprint: local.fingerprint.clone(),
        weak_binding: local.weak,
    };

    if !same_fingerprint(&payload.fingerprint, &local.fingerprint) {
        status.reason = "fingerprint_mismatch".into();
        status.detail = "许可绑定的设备与本机不一致（换机 / 重装系统 / 改过机器信息）".into();
        return status;
    }

    if payload.issued_epoch > now_epoch.saturating_add(CLOCK_SKEW_SECS) {
        status.reason = "not_yet_valid".into();
        status.detail = "签发时间晚于本机时间，请校准系统时钟后重试".into();
        return status;
    }

    if let Some(expires) = payload.expires_epoch {
        if now_epoch > expires {
            status.reason = "expired".into();
            status.detail = format!(
                "许可已于 {} 到期",
                payload.expires_at.as_deref().unwrap_or("未知时间")
            );
            return status;
        }
    }

    status.authorized = true;
    status.detail = match payload.expires_epoch {
        Some(_) => "已授权".to_string(),
        None => "已授权（永久）".to_string(),
    };
    status
}

/// 导入许可：验签 + 绑定 + 到期全部通过后才写入本机许可位置。
///
/// 任何一步失败都不落盘（避免把坏文件写进去后每次启动都撞验签失败），
/// 失败原因直接返回给人看。
pub fn install_license_from_path(src: &Path) -> Result<LicenseStatus, String> {
    let bytes = std::fs::read(src)
        .map_err(|e| format!("许可文件读取失败：{}（{e}）", src.display()))?;
    let payload = verify_license_bytes(&bytes).map_err(|e| e.message)?;

    let local = crate::fingerprint::device_fingerprint()
        .map_err(|e| format!("读不到设备指纹，无法绑定许可：{e}"))?;
    let status = evaluate(payload, &local, now_epoch());
    if !status.authorized {
        return Err(format!("许可不可用于本机：{}", status.detail));
    }

    let dest = license_path().ok_or("无法确定许可文件位置")?;
    if let Some(parent) = dest.parent() {
        std::fs::create_dir_all(parent)
            .map_err(|e| format!("创建许可目录失败：{e}"))?;
    }
    std::fs::write(&dest, &bytes)
        .map_err(|e| format!("写入许可失败（{}）：{e}", dest.display()))?;

    Ok(license_status())
}

/// 本机当前许可状态（界面 / 拦截点用）。任何失败都返回结构化原因，不抛异常。
pub fn license_status() -> LicenseStatus {
    let local = match crate::fingerprint::device_fingerprint() {
        Ok(fp) => fp,
        Err(err) => {
            return LicenseStatus {
                authorized: false,
                reason: "fingerprint_unavailable".into(),
                detail: format!("读不到设备指纹，无法校验许可：{err}"),
                licensee: None,
                edition: None,
                features: Vec::new(),
                expires_at: None,
                days_left: None,
                license_id: None,
                fingerprint: String::new(),
                weak_binding: true,
            };
        }
    };

    let Some(path) = license_path() else {
        return LicenseStatus {
            authorized: false,
            reason: "no_license".into(),
            detail: "无法确定许可文件位置".into(),
            licensee: None,
            edition: None,
            features: Vec::new(),
            expires_at: None,
            days_left: None,
            license_id: None,
            fingerprint: local.fingerprint,
            weak_binding: local.weak,
        };
    };

    match verify_license_file(&path) {
        Ok(payload) => evaluate(payload, &local, now_epoch()),
        Err(err) => LicenseStatus {
            authorized: false,
            reason: err.code.as_str().into(),
            detail: err.message,
            licensee: None,
            edition: None,
            features: Vec::new(),
            expires_at: None,
            days_left: None,
            license_id: None,
            fingerprint: local.fingerprint,
            weak_binding: local.weak,
        },
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// 由发布密钥签发、仅用于单测的样例许可（指纹 TEST-…，2030-12-31 到期）。
    const FIXTURE_PAYLOAD: &str = "eyJlZGl0aW9uIjoicHJvIiwiZXhwaXJlc19hdCI6IjIwMzAtMTItMzFUMjM6NTk6NTkrMDg6MDAiLCJleHBpcmVzX2Vwb2NoIjoxOTI0OTYzMTk5LCJmZWF0dXJlcyI6WyJzaW0iLCJjbG91ZCJdLCJmaW5nZXJwcmludCI6IlRFU1QtMDAwMC0xMTExLTIyMjItMzMzMy00NDQ0LTU1NTUtNjY2NiIsImZvcm1hdCI6ImtrcXVhbnQtbGljZW5zZS12MSIsImlzc3VlZF9hdCI6IjIwMjYtMTItMDVUMjA6NTU6MjQrMDg6MDAiLCJpc3N1ZWRfZXBvY2giOjE3OTY0NzUzMjQsImxpY2Vuc2VfaWQiOiJmaXh0dXJlLXJ1c3QtdGVzdHMiLCJsaWNlbnNlZSI6IlJ1c3Qg5Y2V5rWLIn0=";
    const FIXTURE_SIG: &str = "RuzJJqFzeqyAa8kZJdjA6Mk/81p7igNAz6BsxdljeFDj2rM8r+p+epdu9xAv2I17KcvbZCqFcDNqmP76GKhnAg==";
    const FIXTURE_FP: &str = "TEST-0000-1111-2222-3333-4444-5555-6666";
    /// 2027-01 附近的固定时间：晚于签发（2026-12）、早于到期（2030-12）。
    const NOW: u64 = 1_800_000_000;

    fn fixture_doc(payload: &str, sig: &str) -> Vec<u8> {
        format!(
            r#"{{"format":"{LICENSE_FILE_FORMAT}","payload":"{payload}","sig":"{sig}"}}"#
        )
        .into_bytes()
    }

    fn local_fp() -> crate::fingerprint::DeviceFingerprint {
        crate::fingerprint::DeviceFingerprint {
            fingerprint: FIXTURE_FP.into(),
            components: 3,
            weak: false,
        }
    }

    #[test]
    fn verifies_fixture_and_authorizes() {
        let payload = verify_license_bytes(&fixture_doc(FIXTURE_PAYLOAD, FIXTURE_SIG)).unwrap();
        assert_eq!(payload.licensee, "Rust 单测");
        assert_eq!(payload.license_id, "fixture-rust-tests");
        let status = evaluate(payload, &local_fp(), NOW);
        assert!(status.authorized);
        assert_eq!(status.reason, "ok");
        assert_eq!(status.edition.as_deref(), Some("pro"));
        assert!(status.features.contains(&"sim".to_string()));
        assert!(status.days_left.unwrap() > 0);
    }

    #[test]
    fn tampered_payload_is_rejected() {
        let mut tampered = FIXTURE_PAYLOAD.to_string();
        tampered.pop();
        tampered.push(if FIXTURE_PAYLOAD.ends_with('A') { 'B' } else { 'A' });
        let err = verify_license_bytes(&fixture_doc(&tampered, FIXTURE_SIG)).unwrap_err();
        assert_eq!(err.code, LicenseErrorCode::BadSignature);
    }

    #[test]
    fn wrong_fingerprint_is_rejected() {
        let payload = verify_license_bytes(&fixture_doc(FIXTURE_PAYLOAD, FIXTURE_SIG)).unwrap();
        let other = crate::fingerprint::DeviceFingerprint {
            fingerprint: "2CA1-8C57-57D1-C98D-B398-5339-E6DD-48CD".into(),
            components: 3,
            weak: false,
        };
        let status = evaluate(payload, &other, NOW);
        assert!(!status.authorized);
        assert_eq!(status.reason, "fingerprint_mismatch");
    }

    #[test]
    fn expired_license_is_rejected() {
        let payload = verify_license_bytes(&fixture_doc(FIXTURE_PAYLOAD, FIXTURE_SIG)).unwrap();
        let status = evaluate(payload, &local_fp(), 1_930_000_000);
        assert!(!status.authorized);
        assert_eq!(status.reason, "expired");
        assert!(status.days_left.unwrap() < 0);
    }

    #[test]
    fn future_issue_time_is_rejected() {
        let payload = verify_license_bytes(&fixture_doc(FIXTURE_PAYLOAD, FIXTURE_SIG)).unwrap();
        let status = evaluate(payload, &local_fp(), 1_700_000_000);
        assert!(!status.authorized);
        assert_eq!(status.reason, "not_yet_valid");
    }

    #[test]
    fn missing_file_is_reported_as_no_license() {
        let err = verify_license_file(Path::new(r"Z:\definitely-not-here\license.json")).unwrap_err();
        assert_eq!(err.code, LicenseErrorCode::FileMissing);
    }

    #[test]
    fn fingerprint_comparison_ignores_case_and_dashes() {
        assert!(same_fingerprint(
            "test-0000111122223333444455556666",
            "TEST-0000-1111-2222-3333-4444-5555-6666"
        ));
        assert!(!same_fingerprint("", ""));
    }

    #[test]
    fn public_key_constant_is_decodable() {
        let raw = b64_decode(PUBLIC_KEY_B64).unwrap();
        assert_eq!(raw.len(), 32, "Ed25519 公钥应为 32 字节");
    }
}
