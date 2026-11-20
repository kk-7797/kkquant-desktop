use std::collections::HashMap;

use super::path_guard;

#[tauri::command]
pub async fn set_cache(key: String, value: String) -> Result<(), String> {
    let path = get_cache_path(&key)?;
    std::fs::write(&path, value).map_err(|e| e.to_string())?;
    Ok(())
}

#[tauri::command]
pub async fn get_cache(key: String) -> Result<Option<String>, String> {
    let path = get_cache_path(&key)?;
    if !path.exists() {
        return Ok(None);
    }
    let value = std::fs::read_to_string(&path).map_err(|e| e.to_string())?;
    Ok(Some(value))
}

#[tauri::command]
pub async fn delete_cache(key: String) -> Result<(), String> {
    let path = get_cache_path(&key)?;
    if path.exists() {
        std::fs::remove_file(&path).map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
pub async fn set_cache_batch(items: HashMap<String, String>) -> Result<(), String> {
    for (key, value) in items {
        let path = get_cache_path(&key)?;
        std::fs::write(&path, value).map_err(|e| e.to_string())?;
    }
    Ok(())
}

fn get_cache_root() -> Result<std::path::PathBuf, String> {
    let app_data = dirs::data_dir().ok_or("无法获取应用数据目录")?;
    let dir = app_data.join("com.kk.desktop").join("cache");
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    Ok(dir)
}

fn get_cache_path(key: &str) -> Result<std::path::PathBuf, String> {
    path_guard::check_null_bytes(key)?;
    path_guard::reject_path_traversal(key)?;

    let dir = get_cache_root()?;
    let safe_key = key.replace('/', "_").replace('\\', "_");
    let target = dir.join(format!("{}.json", safe_key));

    if target.exists() {
        let canon = path_guard::canonicalize_path(&target.to_string_lossy())?;
        let canon_root = path_guard::canonicalize_path(&dir.to_string_lossy())?;
        if !canon.starts_with(&canon_root) {
            return Err(format!("path_escape_cache_root: {}", key));
        }
        return Ok(canon);
    }
    Ok(target)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_traversal_key() {
        let res = get_cache_path("../escape");
        assert!(res.is_err());
        assert_eq!(res.unwrap_err(), "path_traversal_detected");
    }

    #[test]
    fn rejects_null_byte_key() {
        let res = get_cache_path("bad\0key");
        assert!(res.is_err());
        assert_eq!(res.unwrap_err(), "null_byte_detected");
    }

    #[test]
    fn accepts_normal_key() {
        let res = get_cache_path("normal_key");
        assert!(res.is_ok());
        let path = res.unwrap();
        assert!(path.to_string_lossy().ends_with("normal_key.json"));
    }

    #[test]
    fn accepts_sanitized_slash_key() {
        let res = get_cache_path("ns/child");
        assert!(res.is_ok());
        let path = res.unwrap();
        assert!(path.to_string_lossy().ends_with("ns_child.json"));
    }
}