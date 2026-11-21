use std::collections::HashSet;
use std::path::{Path, PathBuf};

const ERR_NULL_BYTE: &str = "null_byte_detected";
const ERR_TRAVERSAL: &str = "path_traversal_detected";

pub fn check_null_bytes(path: &str) -> Result<(), String> {
    if path.as_bytes().contains(&0u8) {
        return Err(ERR_NULL_BYTE.to_string());
    }
    Ok(())
}

pub fn reject_path_traversal(path: &str) -> Result<(), String> {
    for component in Path::new(path).components() {
        if matches!(component, std::path::Component::ParentDir) {
            return Err(ERR_TRAVERSAL.to_string());
        }
    }
    Ok(())
}

#[cfg(windows)]
fn strip_verbatim_prefix(path: PathBuf) -> PathBuf {
    use std::os::windows::ffi::{OsStrExt, OsStringExt};
    let s = path.as_os_str().encode_wide().collect::<Vec<u16>>();
    if s.len() >= 4 && s[0] == b'\\' as u16 && s[1] == b'?' as u16 && s[2] == b'\\' as u16 {
        PathBuf::from(std::ffi::OsString::from_wide(&s[3..]))
    } else {
        path
    }
}

#[cfg(not(windows))]
fn strip_verbatim_prefix(path: PathBuf) -> PathBuf {
    path
}

pub fn canonicalize_path(path: &str) -> Result<PathBuf, String> {
    let p = Path::new(path);
    if let Ok(canon) = std::fs::canonicalize(p) {
        return Ok(strip_verbatim_prefix(canon));
    }
    let parent = p.parent().ok_or_else(|| "无法获取父目录".to_string())?;
    let file_name = p.file_name().ok_or_else(|| "无法获取文件名".to_string())?;
    if parent.as_os_str().is_empty() {
        return Ok(std::env::current_dir()
            .map_err(|e| e.to_string())?
            .join(file_name));
    }
    let canon_parent = std::fs::canonicalize(parent)
        .map_err(|e| format!("父目录规范化失败: {}", e))?;
    Ok(strip_verbatim_prefix(canon_parent).join(file_name))
}

#[allow(dead_code)]
pub fn validate_write_path(
    path: &str,
    registry: &HashSet<PathBuf>,
) -> Result<PathBuf, String> {
    check_null_bytes(path)?;
    reject_path_traversal(path)?;
    let canon = canonicalize_path(path)?;
    if registry.contains(&canon) {
        return Ok(canon);
    }
    if let Some(parent) = canon.parent() {
        if registry.contains(parent) {
            return Ok(canon);
        }
    }
    Err(format!("path_not_from_dialog: {}", path))
}

/// 读取白名单校验（当前读文件改走对话框注册表，见 `file.rs::read_file`；
/// 保留给"后台/无对话框但限定目录"的场景，并有独立单测，别删）
#[allow(dead_code)]
pub fn validate_read_path(
    path: &str,
    whitelist: &[PathBuf],
) -> Result<PathBuf, String> {
    check_null_bytes(path)?;
    reject_path_traversal(path)?;
    let canon = canonicalize_path(path)?;
    for prefix in whitelist {
        if canon.starts_with(prefix) {
            return Ok(canon);
        }
    }
    Err(format!("path_not_in_whitelist: {}", path))
}

#[allow(dead_code)]
pub fn validate_within_root(
    path: &str,
    root: &Path,
) -> Result<PathBuf, String> {
    check_null_bytes(path)?;
    reject_path_traversal(path)?;
    let canon = canonicalize_path(path)?;
    let canon_root = std::fs::canonicalize(root)
        .map_err(|e| format!("根目录规范化失败: {}", e))?;
    if canon.starts_with(&canon_root) {
        Ok(canon)
    } else {
        Err(format!("path_escape_root: {}", path))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;

    fn temp_dir() -> PathBuf {
        let dir = std::env::temp_dir().join(format!(
            "path_guard_test_{}_{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn check_null_bytes_rejects_null() {
        let path = "valid\0path";
        assert_eq!(check_null_bytes(path), Err(ERR_NULL_BYTE.to_string()));
    }

    #[test]
    fn check_null_bytes_accepts_clean() {
        assert!(check_null_bytes("/tmp/clean.txt").is_ok());
    }

    #[test]
    fn reject_traversal_parent_dir() {
        assert_eq!(
            reject_path_traversal("../etc/passwd"),
            Err(ERR_TRAVERSAL.to_string())
        );
        assert_eq!(
            reject_path_traversal("/tmp/../etc/passwd"),
            Err(ERR_TRAVERSAL.to_string())
        );
    }

    #[test]
    fn reject_traversal_accepts_normal() {
        assert!(reject_path_traversal("/tmp/cache/key.json").is_ok());
        assert!(reject_path_traversal("key.json").is_ok());
    }

    #[test]
    fn canonicalize_resolves_dotdot() {
        let dir = temp_dir();
        let real = dir.join("real");
        std::fs::create_dir_all(&real).unwrap();
        let fake = dir.join("fake/../real");
        let canon = canonicalize_path(&fake.to_string_lossy()).unwrap();
        assert_eq!(canon, std::fs::canonicalize(&real).unwrap());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn canonicalize_handles_nonexistent_file() {
        let dir = temp_dir();
        let target = dir.join("not_exist.txt");
        let canon = canonicalize_path(&target.to_string_lossy()).unwrap();
        let expected = canonicalize_path(&dir.to_string_lossy())
            .unwrap()
            .join("not_exist.txt");
        assert_eq!(canon, expected);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn validate_write_accepts_registered() {
        let dir = temp_dir();
        let target = dir.join("export.csv");
        let canon_target = canonicalize_path(&target.to_string_lossy()).unwrap();
        let mut registry = HashSet::new();
        registry.insert(canon_target);
        let res = validate_write_path(&target.to_string_lossy(), &registry);
        assert!(res.is_ok());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn validate_write_rejects_unregistered() {
        let dir = temp_dir();
        let target = dir.join("sneaky.txt");
        let registry = HashSet::new();
        let res = validate_write_path(&target.to_string_lossy(), &registry);
        assert!(res.is_err());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn validate_write_rejects_traversal() {
        let registry = HashSet::new();
        let res = validate_write_path("../etc/passwd", &registry);
        assert_eq!(res, Err(ERR_TRAVERSAL.to_string()));
    }

    #[test]
    fn validate_read_accepts_whitelist() {
        let dir = temp_dir();
        let file = dir.join("doc.txt");
        let mut f = std::fs::File::create(&file).unwrap();
        f.write_all(b"hi").unwrap();
        let canon_dir = canonicalize_path(&dir.to_string_lossy()).unwrap();
        let whitelist = vec![canon_dir];
        let res = validate_read_path(&file.to_string_lossy(), &whitelist);
        assert!(res.is_ok());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn validate_read_rejects_outside_whitelist() {
        let dir = temp_dir();
        let other = temp_dir();
        let file = other.join("secret.txt");
        std::fs::write(&file, "x").unwrap();
        let whitelist = vec![dir.clone()];
        let res = validate_read_path(&file.to_string_lossy(), &whitelist);
        assert!(res.is_err());
        let _ = std::fs::remove_dir_all(&dir);
        let _ = std::fs::remove_dir_all(&other);
    }

    #[test]
    fn validate_within_root_rejects_escape() {
        let root = temp_dir();
        let outside = temp_dir();
        let file = outside.join("escape.txt");
        std::fs::write(&file, "x").unwrap();
        let res = validate_within_root(&file.to_string_lossy(), &root);
        assert!(res.is_err());
        let _ = std::fs::remove_dir_all(&root);
        let _ = std::fs::remove_dir_all(&outside);
    }

    #[test]
    fn validate_within_root_accepts_inside() {
        let root = temp_dir();
        let file = root.join("inside.txt");
        std::fs::write(&file, "x").unwrap();
        let res = validate_within_root(&file.to_string_lossy(), &root);
        assert!(res.is_ok());
        let _ = std::fs::remove_dir_all(&root);
    }
}