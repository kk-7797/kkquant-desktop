use serde::Serialize;
use tauri::{AppHandle, Emitter, Manager};
use tauri_plugin_notification::NotificationExt;

#[tauri::command]
pub async fn send_notification(app: AppHandle, title: String, body: String) -> Result<(), String> {
    app.notification()
        .builder()
        .title(&title)
        .body(&body)
        .show()
        .map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn update_tray_status(app: AppHandle, connected: bool) -> Result<(), String> {
    if let Some(tray) = app.tray_by_id("main-tray") {
        let tooltip = if connected { "量化交易工作台 · 已连接" } else { "量化交易工作台 · 未连接" };
        tray.set_tooltip(Some(tooltip)).map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
pub async fn send_tray_notification(app: AppHandle, title: String, body: String) -> Result<(), String> {
    send_notification(app, title, body).await
}

#[derive(Serialize, Clone)]
pub struct TrayStatusPayload {
    pub realtime_connected: bool,
    pub offline: bool,
    pub update_available: bool,
    pub update_version: String,
}

#[tauri::command]
pub async fn emit_tray_status(
    app: AppHandle,
    realtime_connected: bool,
    offline: bool,
    update_available: bool,
    update_version: String,
) -> Result<(), String> {
    if app.get_webview_window("tray-popover").is_some() {
        let payload = TrayStatusPayload {
            realtime_connected,
            offline,
            update_available,
            update_version: update_version.clone(),
        };
        app.emit_to("tray-popover", "tray-status", payload)
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}
