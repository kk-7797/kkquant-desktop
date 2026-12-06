use serde::Serialize;
use tauri::AppHandle;

#[derive(Debug, Clone, Serialize)]
pub struct SystemInfo {
    pub os_type: String,
    pub os_version: String,
    pub arch: String,
}

#[tauri::command]
pub async fn get_app_version(app: AppHandle) -> Result<String, String> {
    Ok(app.package_info().version.to_string())
}

#[tauri::command]
pub async fn get_system_info() -> Result<SystemInfo, String> {
    let info = os_info::get();
    Ok(SystemInfo {
        os_type: info.os_type().to_string(),
        os_version: info.version().to_string(),
        arch: std::env::consts::ARCH.to_string(),
    })
}

/// 设备指纹（许可绑定用）：只回哈希值 + 组件强度，不返回任何原始硬件标识。
/// 读注册表 / 固件表是一次性的毫秒级调用，放在设置页"关于"卡片按需触发。
#[tauri::command]
pub async fn get_device_fingerprint() -> Result<crate::fingerprint::DeviceFingerprint, String> {
    crate::fingerprint::device_fingerprint()
}