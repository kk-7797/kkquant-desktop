use serde::{Deserialize, Serialize};
use tauri::Manager;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct WindowState {
    pub x: i32,
    pub y: i32,
    pub width: u32,
    pub height: u32,
    pub maximized: bool,
}

#[tauri::command]
pub async fn save_window_state(state: WindowState) -> Result<(), String> {
    let path = get_window_state_path()?;
    let json = serde_json::to_string(&state).map_err(|e| e.to_string())?;
    std::fs::write(&path, json).map_err(|e| e.to_string())?;
    Ok(())
}

#[tauri::command]
pub async fn get_window_state() -> Result<Option<WindowState>, String> {
    let path = get_window_state_path()?;
    if !path.exists() {
        return Ok(None);
    }
    let json = std::fs::read_to_string(&path).map_err(|e| e.to_string())?;
    let state: WindowState = serde_json::from_str(&json).map_err(|e| e.to_string())?;
    Ok(Some(state))
}

#[tauri::command]
pub async fn check_window_visible(app: tauri::AppHandle) -> Result<bool, String> {
    match app.get_webview_window("main") {
        Some(window) => Ok(window.is_visible().unwrap_or(false)),
        None => Ok(false),
    }
}

#[tauri::command]
pub async fn create_preview_window(
    app: tauri::AppHandle,
    url: String,
    title: String,
) -> Result<(), String> {
    let mut hash: u64 = 0;
    for b in url.bytes() {
        hash = hash.wrapping_mul(31).wrapping_add(b as u64);
    }
    let label = format!("preview-{hash}");
    if let Some(existing) = app.get_webview_window(&label) {
        existing.set_focus().map_err(|e| e.to_string())?;
        return Ok(());
    }
    let webview_url = tauri::WebviewUrl::External(
        tauri::Url::parse(&url).map_err(|e| e.to_string())?
    );
    tauri::WebviewWindowBuilder::new(&app, &label, webview_url)
        .title(&title)
        .inner_size(900.0, 600.0)
        .min_inner_size(600.0, 400.0)
        .center()
        .build()
        .map_err(|e| e.to_string())?;
    Ok(())
}

fn get_window_state_path() -> Result<std::path::PathBuf, String> {
    let app_data = dirs::data_dir().ok_or("无法获取应用数据目录")?;
    let dir = app_data.join("com.kk.desktop");
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    Ok(dir.join("window-state.json"))
}