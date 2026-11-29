use std::sync::Mutex;

use tauri::{AppHandle, Emitter, Manager};
use tauri_plugin_updater::UpdaterExt;

#[derive(Debug, serde::Serialize)]
pub struct UpdateInfo {
    pub available: bool,
    pub version: String,
    pub notes: String,
}

#[derive(Debug, Clone, serde::Serialize)]
pub struct ProgressPayload {
    pub downloaded: u64,
    pub total: u64,
    pub percent: f64,
}

pub struct UpdateCache {
    inner: Mutex<Option<tauri_plugin_updater::Update>>,
}

impl UpdateCache {
    pub fn new() -> Self {
        Self {
            inner: Mutex::new(None),
        }
    }

    pub fn set(&self, update: tauri_plugin_updater::Update) -> Result<(), String> {
        let mut guard = self.inner.lock().map_err(|e| e.to_string())?;
        *guard = Some(update);
        Ok(())
    }

    pub fn take(&self) -> Result<Option<tauri_plugin_updater::Update>, String> {
        let mut guard = self.inner.lock().map_err(|e| e.to_string())?;
        Ok(guard.take())
    }
}

impl Default for UpdateCache {
    fn default() -> Self {
        Self::new()
    }
}

#[tauri::command]
pub async fn check_update(app: AppHandle) -> Result<UpdateInfo, String> {
    let updater = app.updater().map_err(|e| e.to_string())?;
    match updater.check().await {
        Ok(Some(update)) => {
            let info = UpdateInfo {
                available: true,
                version: update.version.clone(),
                notes: update.body.clone().unwrap_or_default(),
            };
            if let Some(cache) = app.try_state::<UpdateCache>() {
                let _ = cache.set(update);
            }
            Ok(info)
        }
        Ok(None) => Ok(UpdateInfo {
            available: false,
            version: String::new(),
            notes: String::new(),
        }),
        Err(e) => Err(e.to_string()),
    }
}

#[tauri::command]
#[allow(unreachable_code)]
pub async fn download_and_install(app: AppHandle) -> Result<(), String> {    let update = if let Some(cache) = app.try_state::<UpdateCache>() {
        cache.take()?.or_else(|| None)
    } else {
        None
    };

    let update = match update {
        Some(u) => u,
        None => {
            let updater = app.updater().map_err(|e| e.to_string())?;
            updater
                .check()
                .await
                .map_err(|e| e.to_string())?
                .ok_or("没有可用更新")?
        }
    };

    let app_for_progress = app.clone();
    update
        .download_and_install(
            move |downloaded, total| {
                let downloaded = downloaded as u64;
                let total = total.unwrap_or(0);
                if total == 0 {
                    return;
                }
                let percent = (downloaded as f64 / total as f64 * 100.0 * 10.0).round() / 10.0;
                let _ = app_for_progress.emit(
                    "update:progress",
                    ProgressPayload {
                        downloaded,
                        total,
                        percent,
                    },
                );
            },
            || {},
        )
        .await
        .map_err(|e| e.to_string())?;
    app.restart();
    Ok(())
}

/// 手动下载入口：自动更新服务没部署时，至少让用户能真的拿到新包。
///
/// 地址写死、命令不接受参数——渲染层即便被注入，也只可能打开发布页，
/// 不会被当成"任意 URL 打开器"滥用。
const RELEASE_PAGE: &str = "https://gitee.com/qink3636/kkquant-desktop/releases";

#[tauri::command]
pub async fn open_release_page() -> Result<(), String> {
    open_in_system_browser(RELEASE_PAGE)
}

#[cfg(windows)]
fn open_in_system_browser(url: &str) -> Result<(), String> {
    // 走 explorer.exe：不经过 cmd 的引号与元字符解析，参数不会被二次解释
    std::process::Command::new("explorer.exe")
        .arg(url)
        .spawn()
        .map(|_| ())
        .map_err(|e| e.to_string())
}

#[cfg(not(windows))]
fn open_in_system_browser(url: &str) -> Result<(), String> {
    let opener = if cfg!(target_os = "macos") { "open" } else { "xdg-open" };
    std::process::Command::new(opener)
        .arg(url)
        .spawn()
        .map(|_| ())
        .map_err(|e| e.to_string())
}
