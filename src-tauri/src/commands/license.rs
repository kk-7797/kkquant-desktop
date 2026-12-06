use crate::license::LicenseStatus;

/// 本机许可状态：验签 + 指纹绑定 + 到期判定。
/// 不抛错——未授权也返回结构化原因，界面按 reason 决定提示文案。
/// 强制拦截（实盘下单 / 云端同步）由调用方读取 `authorized` 决定，这里只负责事实。
#[tauri::command]
pub async fn get_license_status() -> LicenseStatus {
    crate::license::license_status()
}

/// 导入许可：先验签/绑定/到期，全部通过才落盘到 `%APPDATA%\com.kk.desktop\license.json`。
/// 失败不会写坏文件，直接把原因抛给界面提示。
#[tauri::command]
pub async fn install_license(path: String) -> Result<LicenseStatus, String> {
    crate::license::install_license_from_path(std::path::Path::new(&path))
}
