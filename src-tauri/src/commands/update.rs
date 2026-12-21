use std::path::{Path, PathBuf};
use std::sync::Mutex;

use tauri::{AppHandle, Emitter, Manager};
use tauri_plugin_updater::UpdaterExt;

#[derive(Debug, serde::Serialize)]
pub struct UpdateInfo {
    pub available: bool,
    pub version: String,
    pub notes: String,
}

/// 更新前置检查结果：把本地数据目录和安装目录都带回前端，出问题时能说清楚。
#[derive(Debug, serde::Serialize)]
pub struct UpdatePreflight {
    pub data_dir: String,
    pub install_dir: String,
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

fn local_data_dir() -> Result<PathBuf, String> {
    if let Some(raw) = std::env::var_os("QD_DATA_DIR") {
        let path = PathBuf::from(raw);
        return if path.is_absolute() {
            Ok(path)
        } else {
            std::env::current_dir()
                .map(|cwd| cwd.join(path))
                .map_err(|e| format!("无法解析 QD_DATA_DIR：{e}"))
        };
    }
    dirs::home_dir()
        .map(|home| home.join(".quant-desk"))
        .ok_or_else(|| "无法获取用户目录，无法确认本地数据位置".to_string())
}

fn normalize_path(path: &Path) -> String {
    path.to_string_lossy()
        .replace('/', "\\")
        .trim_end_matches('\\')
        .to_lowercase()
}

/// 判断 child 是否等于 parent 或位于 parent 之下（Windows 路径按大小写不敏感处理）。
fn is_path_within(child: &Path, parent: &Path) -> bool {
    let child = normalize_path(child);
    let parent = normalize_path(parent);
    if child.is_empty() || parent.is_empty() {
        return false;
    }
    child == parent || child.starts_with(&format!("{parent}\\"))
}

/// 更新前确认本地数据目录不在安装目录内。
///
/// 安装包只替换程序文件，用户数据默认在 `~/.quant-desk`。如果用户把
/// `QD_DATA_DIR` 指到了安装目录，升级安装可能覆盖数据，此时必须拒绝更新，
/// 让用户先移走数据，而不是"先升了再说"。
#[tauri::command]
pub fn update_preflight() -> Result<UpdatePreflight, String> {
    let data_dir = local_data_dir()?;
    let exe = std::env::current_exe().map_err(|e| format!("无法获取程序路径：{e}"))?;
    let install_dir = exe
        .parent()
        .ok_or_else(|| "无法获取安装目录".to_string())?
        .to_path_buf();

    if is_path_within(&data_dir, &install_dir) {
        return Err(format!(
            "本地数据目录 {} 位于安装目录 {} 内，升级可能覆盖策略与账本；请先把 QD_DATA_DIR 移到用户目录后再更新",
            data_dir.display(),
            install_dir.display()
        ));
    }

    Ok(UpdatePreflight {
        data_dir: data_dir.display().to_string(),
        install_dir: install_dir.display().to_string(),
    })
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
pub async fn download_and_install(app: AppHandle) -> Result<(), String> {
    // 前端点按钮前会先调一次做提示；这里再校验一次，防止绕过渲染层直接调用命令。
    update_preflight()?;

    let update = if let Some(cache) = app.try_state::<UpdateCache>() {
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
const RELEASE_PAGE: &str = "https://gitee.com/qink3636/kkquant-releases/releases";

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

#[cfg(test)]
mod tests {
    use super::is_path_within;
    use std::path::Path;

    #[test]
    fn data_dir_outside_install_dir_is_safe() {
        assert!(!is_path_within(
            Path::new(r"C:\Users\kk\.quant-desk"),
            Path::new(r"C:\Program Files\KKQuant")
        ));
    }

    #[test]
    fn data_dir_inside_install_dir_is_rejected() {
        assert!(is_path_within(
            Path::new(r"C:\Program Files\KKQuant\data"),
            Path::new(r"C:\Program Files\KKQuant")
        ));
    }

    #[test]
    fn path_compare_is_case_insensitive_on_windows() {
        assert!(is_path_within(
            Path::new(r"c:\program files\kkquant\data"),
            Path::new(r"C:\Program Files\KKQuant")
        ));
    }
}
