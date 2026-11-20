use std::collections::HashSet;
use std::path::PathBuf;
use std::sync::Mutex;

use tauri::{AppHandle, Manager};
use tauri_plugin_dialog::DialogExt;

use super::path_guard;

pub struct DialogPathRegistry {
    paths: Mutex<HashSet<PathBuf>>,
}

impl DialogPathRegistry {
    pub fn new() -> Self {
        Self {
            paths: Mutex::new(HashSet::new()),
        }
    }

    pub fn register(&self, path: &str) -> Result<(), String> {
        let canon = path_guard::canonicalize_path(path)?;
        self.paths
            .lock()
            .map_err(|e| e.to_string())?
            .insert(canon);
        Ok(())
    }

    pub fn validate(&self, path: &str) -> Result<PathBuf, String> {
        path_guard::check_null_bytes(path)?;
        path_guard::reject_path_traversal(path)?;
        let canon = path_guard::canonicalize_path(path)?;
        let guard = self.paths.lock().map_err(|e| e.to_string())?;
        if guard.contains(&canon) {
            return Ok(canon);
        }
        if let Some(parent) = canon.parent() {
            if guard.contains(parent) {
                return Ok(canon);
            }
        }
        Err(format!("path_not_from_dialog: {}", path))
    }
}

impl Default for DialogPathRegistry {
    fn default() -> Self {
        Self::new()
    }
}

fn read_whitelist() -> Result<Vec<PathBuf>, String> {
    let mut whitelist = Vec::new();
    if let Some(app_data) = dirs::data_dir() {
        whitelist.push(app_data.join("com.kk.desktop"));
    }
    if let Some(docs) = dirs::document_dir() {
        whitelist.push(docs);
    }
    if whitelist.is_empty() {
        return Err("无法构建读取白名单".to_string());
    }
    Ok(whitelist
        .into_iter()
        .filter_map(|p| std::fs::canonicalize(&p).ok())
        .collect())
}

#[tauri::command]
pub async fn open_dialog(
    app: AppHandle,
    mode: String,
    filters: Option<Vec<Vec<String>>>,
) -> Result<Option<String>, String> {
    let mut builder = if mode == "save" {
        app.dialog().file().set_file_name("untitled")
    } else {
        app.dialog().file()
    };

    if let Some(filter_list) = filters {
        for f in filter_list {
            if f.len() >= 2 {
                let name = &f[0];
                let extensions: Vec<&str> = f[1..].iter().map(|s| s.as_str()).collect();
                builder = builder.add_filter(name, &extensions);
            }
        }
    }

    let result = if mode == "save" {
        builder.blocking_save_file()
    } else {
        builder.blocking_pick_file()
    };

    match result {
        Some(path) => {
            let path_str = path.to_string();
            if let Some(registry) = app.try_state::<DialogPathRegistry>() {
                let _ = registry.register(&path_str);
            }
            Ok(Some(path_str))
        }
        None => Ok(None),
    }
}

#[tauri::command]
pub async fn write_file(
    app: AppHandle,
    path: String,
    content: String,
) -> Result<(), String> {
    let registry = app.state::<DialogPathRegistry>();
    let canon = registry.validate(&path)?;
    std::fs::write(&canon, content).map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn write_binary_file(
    app: AppHandle,
    path: String,
    data: Vec<u8>,
) -> Result<(), String> {
    let registry = app.state::<DialogPathRegistry>();
    let canon = registry.validate(&path)?;
    std::fs::write(&canon, data).map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn read_file(path: String) -> Result<String, String> {
    let whitelist = read_whitelist()?;
    let canon = path_guard::validate_read_path(&path, &whitelist)?;
    std::fs::read_to_string(&canon).map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn registry_register_and_validate() {
        let dir = std::env::temp_dir().join(format!(
            "dlg_reg_test_{}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        let target = dir.join("export.csv");
        let registry = DialogPathRegistry::new();
        assert!(registry.register(&target.to_string_lossy()).is_ok());
        assert!(registry.validate(&target.to_string_lossy()).is_ok());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn registry_rejects_unregistered() {
        let dir = std::env::temp_dir().join(format!(
            "dlg_reg_test2_{}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        let target = dir.join("sneaky.txt");
        let registry = DialogPathRegistry::new();
        assert!(registry.validate(&target.to_string_lossy()).is_err());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn registry_rejects_traversal() {
        let registry = DialogPathRegistry::new();
        let res = registry.validate("../etc/passwd");
        assert_eq!(res.unwrap_err(), "path_traversal_detected");
    }
}
