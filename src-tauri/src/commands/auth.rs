use std::sync::{Mutex, OnceLock};

use base64::{engine::general_purpose::STANDARD, Engine};
use iota_stronghold::{KeyProvider, SnapshotPath, Stronghold};


const CLIENT_NAME: &str = "tokens";
const TOKEN_KEY: &str = "access_token";
/// 通用密钥客户端（W5-1）：BYOK 的 API Key 等凭证不再落 JSON/localStorage 明文。
const SECRETS_CLIENT: &str = "secrets";

pub struct StrongholdVault {
    inner: Mutex<Option<Stronghold>>,
    path: SnapshotPath,
    keyprovider: KeyProvider,
}

impl StrongholdVault {
    pub fn new(path: std::path::PathBuf, password: String) -> Result<Self, String> {
        let snapshot_path = SnapshotPath::from_path(&path);
        let stronghold = Stronghold::default();
        let keyprovider =
            KeyProvider::with_passphrase_hashed_blake2b(password.into_bytes())
                .map_err(|e| e.to_string())?;
        if path.exists() {
            let t0 = std::time::Instant::now();
            stronghold
                .load_snapshot(&keyprovider, &snapshot_path)
                .map_err(|e| e.to_string())?;
            eprintln!(
                "[vault] load_snapshot 耗时 {} ms",
                t0.elapsed().as_millis()
            );
            if stronghold.load_client(CLIENT_NAME).is_err() {
                stronghold
                    .create_client(CLIENT_NAME)
                    .map_err(|e| e.to_string())?;
            }
            if stronghold.load_client(SECRETS_CLIENT).is_err() {
                stronghold
                    .create_client(SECRETS_CLIENT)
                    .map_err(|e| e.to_string())?;
            }
        } else {
            stronghold
                .create_client(CLIENT_NAME)
                .map_err(|e| e.to_string())?;
            stronghold
                .create_client(SECRETS_CLIENT)
                .map_err(|e| e.to_string())?;
        }
        Ok(Self {
            inner: Mutex::new(Some(stronghold)),
            path: snapshot_path,
            keyprovider,
        })
    }

    fn with_client<F, R>(&self, client_name: &str, f: F) -> Result<R, String>
    where
        F: FnOnce(&iota_stronghold::Client) -> Result<R, String>,
    {
        let guard = self.inner.lock().map_err(|e| e.to_string())?;
        let stronghold = guard.as_ref().ok_or("stronghold_not_initialized")?;
        let client = stronghold
            .get_client(client_name)
            .map_err(|e| e.to_string())?;
        f(&client)
    }

    pub fn save_token(&self, token: &str) -> Result<(), String> {
        self.with_client(CLIENT_NAME, |client| {
            client
                .store()
                .insert(TOKEN_KEY.as_bytes().to_vec(), token.as_bytes().to_vec(), None)
                .map_err(|e| e.to_string())?;
            Ok(())
        })?;
        self.commit()
    }

    pub fn get_token(&self) -> Result<Option<String>, String> {
        self.with_client(CLIENT_NAME, |client| {
            let data = client
                .store()
                .get(TOKEN_KEY.as_ref())
                .map_err(|e| e.to_string())?;
            match data {
                Some(bytes) => {
                    let token = String::from_utf8(bytes).map_err(|e| e.to_string())?;
                    Ok(Some(token))
                }
                None => Ok(None),
            }
        })
    }

    pub fn clear_token(&self) -> Result<(), String> {
        self.with_client(CLIENT_NAME, |client| {
            let _ = client.store().delete(TOKEN_KEY.as_ref());
            Ok(())
        })?;
        self.commit()
    }

    /// 通用密钥写入（API Key 等）：值只进加密快照，不落 JSON / localStorage。
    pub fn save_secret(&self, key: &str, value: &str) -> Result<(), String> {
        self.with_client(SECRETS_CLIENT, |client| {
            client
                .store()
                .insert(key.as_bytes().to_vec(), value.as_bytes().to_vec(), None)
                .map_err(|e| e.to_string())?;
            Ok(())
        })?;
        self.commit()
    }

    pub fn get_secret(&self, key: &str) -> Result<Option<String>, String> {
        self.with_client(SECRETS_CLIENT, |client| {
            let data = client.store().get(key.as_ref()).map_err(|e| e.to_string())?;
            match data {
                Some(bytes) => Ok(Some(String::from_utf8(bytes).map_err(|e| e.to_string())?)),
                None => Ok(None),
            }
        })
    }

    pub fn delete_secret(&self, key: &str) -> Result<(), String> {
        self.with_client(SECRETS_CLIENT, |client| {
            let _ = client.store().delete(key.as_ref());
            Ok(())
        })?;
        self.commit()
    }

    fn commit(&self) -> Result<(), String> {
        let guard = self.inner.lock().map_err(|e| e.to_string())?;
        let stronghold = guard.as_ref().ok_or("stronghold_not_initialized")?;
        let t0 = std::time::Instant::now();
        stronghold
            .commit_with_keyprovider(&self.path, &self.keyprovider)
            .map_err(|e| e.to_string())?;
        eprintln!("[vault] commit 耗时 {} ms", t0.elapsed().as_millis());
        Ok(())
    }
}

fn get_snapshot_path() -> Result<std::path::PathBuf, String> {
    let app_data = dirs::data_dir().ok_or("无法获取应用数据目录")?;
    let dir = app_data.join("com.kk.desktop");
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    Ok(dir.join("token.vault"))
}

fn get_vault_key_path() -> Result<std::path::PathBuf, String> {
    let app_data = dirs::data_dir().ok_or("无法获取应用数据目录")?;
    let dir = app_data.join("com.kk.desktop");
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    Ok(dir.join("vault-key"))
}

fn get_or_create_vault_key() -> Result<String, String> {
    let path = get_vault_key_path()?;
    if path.exists() {
        let key = std::fs::read_to_string(&path).map_err(|e| e.to_string())?;
        if !key.is_empty() {
            return Ok(key);
        }
    }
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_err(|e| e.to_string())?
        .as_nanos();
    let pid = std::process::id();
    let password = format!("{:x}-{}", nanos, pid);
    std::fs::write(&path, &password).map_err(|e| e.to_string())?;
    Ok(password)
}

fn get_legacy_token_path() -> Result<std::path::PathBuf, String> {
    let app_data = dirs::data_dir().ok_or("无法获取应用数据目录")?;
    Ok(app_data.join("com.kk.desktop").join("token.dat"))
}

fn read_legacy_token() -> Result<Option<String>, String> {
    let path = get_legacy_token_path()?;
    if !path.exists() {
        return Ok(None);
    }
    let encoded = std::fs::read_to_string(&path).map_err(|e| e.to_string())?;
    let bytes = STANDARD.decode(encoded.trim()).map_err(|e| e.to_string())?;
    let token = String::from_utf8(bytes).map_err(|e| e.to_string())?;
    Ok(Some(token))
}

/// 进程级单例密钥库。
///
/// 事故记录：`Stronghold::load_snapshot` 在本机实测约 2 分钟（124–152 s）。此前每个命令都调
/// `open_vault()` 新建实例 → 每次点击「保存模型配置 / 读取 Key」都重新解密一遍整个快照，
/// 前端 await 期间整页无响应，表现为「点一下就卡死」。缓存后只有首次命中该开销。
static VAULT: OnceLock<StrongholdVault> = OnceLock::new();

fn open_vault() -> Result<&'static StrongholdVault, String> {
    if let Some(vault) = VAULT.get() {
        return Ok(vault);
    }
    let path = get_snapshot_path()?;
    let password = get_or_create_vault_key()?;
    let t0 = std::time::Instant::now();
    let vault = StrongholdVault::new(path, password)?;
    eprintln!(
        "[vault] 打开密钥库（含 load_snapshot）耗时 {} ms",
        t0.elapsed().as_millis()
    );
    let _ = VAULT.set(vault);
    VAULT.get().ok_or("vault_not_initialized".to_string())
}

/// Stronghold 是同步 CPU 密集型实现，直接跑在 Tauri 异步运行时上会占死工作线程
/// （连带上一个命令还在等锁时，后续 IPC 全部排队）。统一丢进阻塞线程池。
async fn run_blocking<T, F>(f: F) -> Result<T, String>
where
    T: Send + 'static,
    F: FnOnce() -> Result<T, String> + Send + 'static,
{
    tauri::async_runtime::spawn_blocking(f)
        .await
        .map_err(|e| format!("vault 任务执行失败：{e}"))?
}

#[tauri::command]
pub async fn save_token(token: String) -> Result<(), String> {
    let vault = open_vault()?;
    run_blocking(move || vault.save_token(&token)).await
}

#[tauri::command]
pub async fn get_token() -> Result<Option<String>, String> {
    let vault = match open_vault() {
        Ok(vault) => vault,
        Err(e) => {
            eprintln!("[warn] Stronghold Vault 初始化失败，降级读取: {}", e);
            return read_legacy_token();
        }
    };
    match run_blocking(move || vault.get_token()).await {
        Ok(Some(token)) => Ok(Some(token)),
        Ok(None) => {
            if let Ok(Some(token)) = read_legacy_token() {
                let _ = migrate_legacy_token(&token);
                return Ok(Some(token));
            }
            Ok(None)
        }
        Err(e) => {
            eprintln!("[warn] Stronghold Vault 读取失败，尝试降级: {}", e);
            if let Ok(Some(token)) = read_legacy_token() {
                return Ok(Some(token));
            }
            Err(e)
        }
    }
}

#[tauri::command]
pub async fn clear_token() -> Result<(), String> {
    if let Ok(vault) = open_vault() {
        let _ = run_blocking(move || vault.clear_token()).await;
    }
    if let Ok(path) = get_legacy_token_path() {
        if path.exists() {
            let _ = std::fs::remove_file(&path);
        }
    }
    Ok(())
}

fn secret_key_full(key: &str) -> String {
    format!("agent:apiKey:{}", key)
}

/// 写入一条密钥（Stronghold 加密快照，key 由前端给出 configId）。
#[tauri::command]
pub async fn save_secret(key: String, value: String) -> Result<(), String> {
    let vault = open_vault()?;
    run_blocking(move || vault.save_secret(&secret_key_full(&key), &value)).await
}

#[tauri::command]
pub async fn get_secret(key: String) -> Result<Option<String>, String> {
    let vault = open_vault()?;
    run_blocking(move || vault.get_secret(&secret_key_full(&key))).await
}

#[tauri::command]
pub async fn delete_secret(key: String) -> Result<(), String> {
    let vault = open_vault()?;
    run_blocking(move || vault.delete_secret(&secret_key_full(&key))).await
}

fn migrate_legacy_token(token: &str) -> Result<bool, String> {
    match open_vault() {
        Ok(vault) => match vault.save_token(token) {
            Ok(()) => {
                let path = get_legacy_token_path()?;
                std::fs::remove_file(&path).map_err(|e| e.to_string())?;
                Ok(true)
            }
            Err(e) => {
                eprintln!("[warn] 旧 Token 迁移到 Stronghold 失败，保留旧文件: {}", e);
                Ok(false)
            }
        },
        Err(e) => {
            eprintln!("[warn] Stronghold Vault 初始化失败，跳过迁移: {}", e);
            Ok(false)
        }
    }
}

#[cfg(test)]
mod tests {
    use base64::{engine::general_purpose::STANDARD, Engine};

    #[test]
    fn legacy_token_roundtrip() {
        let original = "test-token-abc-123";
        let encoded = STANDARD.encode(original.as_bytes());
        let decoded = STANDARD.decode(encoded).unwrap();
        let result = String::from_utf8(decoded).unwrap();
        assert_eq!(result, original);
    }

    #[test]
    fn vault_key_path_is_deterministic() {
        let app_data = dirs::data_dir().unwrap();
        let expected = app_data.join("com.kk.desktop").join("vault-key");
        let path = super::get_vault_key_path().unwrap();
        assert_eq!(path, expected);
    }

    #[test]
    fn legacy_path_is_deterministic() {
        let app_data = dirs::data_dir().unwrap();
        let expected = app_data.join("com.kk.desktop").join("token.dat");
        let path = super::get_legacy_token_path().unwrap();
        assert_eq!(path, expected);
    }

    #[test]
    fn snapshot_path_is_deterministic() {
        let app_data = dirs::data_dir().unwrap();
        let expected = app_data.join("com.kk.desktop").join("token.vault");
        let path = super::get_snapshot_path().unwrap();
        assert_eq!(path, expected);
    }

    #[test]
    fn vault_save_and_get_token() {
        let dir = std::env::temp_dir().join(format!(
            "vault_test_{}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("test.vault");
        let password = "test-password-123".to_string();
        let vault = super::StrongholdVault::new(path.clone(), password).unwrap();
        vault.save_token("my-secret-token").unwrap();
        let got = vault.get_token().unwrap();
        assert_eq!(got, Some("my-secret-token".to_string()));
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn vault_clear_token() {
        let dir = std::env::temp_dir().join(format!(
            "vault_test2_{}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("test.vault");
        let password = "test-password-456".to_string();
        let vault = super::StrongholdVault::new(path.clone(), password).unwrap();
        vault.save_token("to-be-cleared").unwrap();
        vault.clear_token().unwrap();
        let got = vault.get_token().unwrap();
        assert_eq!(got, None);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn vault_persists_across_instances() {        let dir = std::env::temp_dir().join(format!(
            "vault_test3_{}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("persist.vault");
        let password = "persist-pwd".to_string();
        {
            let vault = super::StrongholdVault::new(path.clone(), password.clone()).unwrap();
            vault.save_token("persistent-token").unwrap();
        }
        {
            let vault = super::StrongholdVault::new(path.clone(), password).unwrap();
            let got = vault.get_token().unwrap();
            assert_eq!(got, Some("persistent-token".to_string()));
        }
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn vault_secret_roundtrip_and_delete() {
        let dir = std::env::temp_dir().join(format!(
            "vault_secret_{}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("secret.vault");
        let vault = super::StrongholdVault::new(path.clone(), "pwd-secret".to_string()).unwrap();
        vault.save_secret("agent:apiKey:cfg-1", "sk-live-123456").unwrap();
        assert_eq!(
            vault.get_secret("agent:apiKey:cfg-1").unwrap(),
            Some("sk-live-123456".to_string())
        );
        // 原始快照文件里不应出现明文 key
        let raw = std::fs::read(path).unwrap();
        let needle = b"sk-live-123456";
        assert!(
            !raw.windows(needle.len()).any(|w| w == needle),
            "加密快照中出现了明文密钥"
        );
        vault.delete_secret("agent:apiKey:cfg-1").unwrap();
        assert_eq!(vault.get_secret("agent:apiKey:cfg-1").unwrap(), None);
        let _ = std::fs::remove_dir_all(&dir);
    }
}
