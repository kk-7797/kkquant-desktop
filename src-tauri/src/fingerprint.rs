//! 设备指纹（机器码）——许可绑定与完整性校验的稳定机器标识。
//!
//! 三条约束（改之前先读）：
//! 1. **原始硬件值不出本机**：这里只做内存内归一化 + 哈希，不落日志、不上传，
//!    对外只暴露 32 位十六进制分组值（`DeviceFingerprint::fingerprint`）。
//! 2. **选稳定组件**：MachineGuid、系统盘卷序列号、SMBIOS UUID 三选，换网卡 /
//!    加内存 / 换非系统盘都不影响；重装系统或换主板才会变，这是许可绑定要的语义。
//! 3. **可降级**：任一组件的读取失败不影响其它组件；只有 1 个组件时标 `weak`，
//!    许可侧应当要求至少 2 个组件才允许绑定（否则随便一台机器都能撞上）。
//!
//! 盐不是秘密：它的作用只是防止"拿着指纹表反查机器"，真正的防伪在离线许可签名
//! （Ed25519 私钥在发布者手里，客户端只内置公钥）。

use serde::Serialize;
use sha2::{Digest, Sha256};

/// 指纹盐：换掉会让所有已签发的许可失效，发布后不要再改。
const FINGERPRINT_SALT: &str = "KKQuant/device-fingerprint/v1/2026-12";

/// 从各来源收集到的原始组件（只在内存里存在）。
#[derive(Debug, Clone, Default)]
pub struct FingerprintParts {
    pub machine_guid: Option<String>,
    pub volume_serial: Option<u32>,
    pub smbios_uuid: Option<String>,
}

impl FingerprintParts {
    pub fn component_count(&self) -> u8 {
        u8::from(self.machine_guid.is_some())
            + u8::from(self.volume_serial.is_some())
            + u8::from(self.smbios_uuid.is_some())
    }
}

/// 对外暴露的设备指纹：只有哈希值与"强度"，没有任何原始硬件信息。
#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct DeviceFingerprint {
    /// 8 组 4 位的十六进制，形如 `A1B2-C3D4-...`，供用户复制给发布方签发许可。
    pub fingerprint: String,
    /// 实际参与计算的组件数：1=弱绑定，2 及以上=正常。
    pub components: u8,
    pub weak: bool,
}

/// 归一化单个组件：去空白、去大括号/连字符、转小写。
/// 全 0 或全 F 视为"厂商没写"，返回 None（否则一堆机器会撞同一个指纹）。
pub fn normalize_component(raw: &str) -> Option<String> {
    let cleaned: String = raw
        .trim()
        .trim_matches(|c| c == '{' || c == '}')
        .chars()
        .filter(|c| !c.is_whitespace() && *c != '-')
        .collect::<String>()
        .to_ascii_lowercase();
    if cleaned.is_empty() {
        return None;
    }
    if cleaned.chars().all(|c| c == '0' || c == 'f') {
        return None;
    }
    Some(cleaned)
}

/// 纯函数：由组件算指纹，便于单测覆盖（不碰注册表 / Win32）。
pub fn fingerprint_from_parts(parts: &FingerprintParts) -> Option<DeviceFingerprint> {
    let guid = parts.machine_guid.as_deref().and_then(normalize_component);
    let uuid = parts.smbios_uuid.as_deref().and_then(normalize_component);
    let serial = parts.volume_serial.filter(|v| *v != 0);

    let components = u8::from(guid.is_some()) + u8::from(serial.is_some()) + u8::from(uuid.is_some());
    if components == 0 {
        return None;
    }

    let mut canonical = String::new();
    if let Some(v) = guid {
        canonical.push_str(&format!("machine_guid={v}\n"));
    }
    if let Some(v) = serial {
        canonical.push_str(&format!("volume_serial={v:08x}\n"));
    }
    if let Some(v) = uuid {
        canonical.push_str(&format!("smbios_uuid={v}\n"));
    }

    let mut hasher = Sha256::new();
    hasher.update(FINGERPRINT_SALT.as_bytes());
    hasher.update(b"\n");
    hasher.update(canonical.as_bytes());
    let digest = hasher.finalize();

    // 取前 128 位足够防碰撞，也不会让用户复制一长串。
    let hex = hex::encode_upper(&digest[..16]);
    let grouped = hex
        .as_bytes()
        .chunks(4)
        .map(|c| std::str::from_utf8(c).unwrap_or_default())
        .collect::<Vec<_>>()
        .join("-");

    Some(DeviceFingerprint {
        fingerprint: grouped,
        components,
        weak: components < 2,
    })
}

/// 解析 SMBIOS 原始表（GetSystemFirmwareTable 的 `RSMB` 输出），取 Type 1 的 UUID。
/// 表结构：8 字节头 + 若干结构；每个结构 = 4 字节头（type/length/handle）
/// + 格式化区（length-4 字节）+ 字符串表（以 00 00 结束）。
pub fn parse_smbios_uuid(table: &[u8]) -> Option<String> {
    if table.len() < 12 {
        return None;
    }
    let mut i = 8usize;
    while i + 4 <= table.len() {
        let stype = table[i];
        let len = table[i + 1] as usize;
        if len < 4 || i + len > table.len() {
            return None;
        }
        if stype == 1 && len >= 0x19 {
            let raw = &table[i + 0x08..i + 0x18];
            // 全 0 / 全 FF 是"厂商未写入"，不能当机器码用。
            if raw.iter().all(|b| *b == 0) || raw.iter().all(|b| *b == 0xFF) {
                return None;
            }
            let hexed = hex::encode(raw);
            return Some(format!(
                "{}-{}-{}-{}-{}",
                &hexed[0..8],
                &hexed[8..12],
                &hexed[12..16],
                &hexed[16..20],
                &hexed[20..32]
            ));
        }

        // 跳过字符串表（含结尾的双 0），再到下一个结构。
        let mut j = i + len;
        while j + 1 < table.len() {
            if table[j] == 0 && table[j + 1] == 0 {
                break;
            }
            j += 1;
        }
        i = j + 2;
    }
    None
}

/// 读取本机设备指纹。组件全部读不到时返回 Err（不允许拿空值当指纹）。
pub fn device_fingerprint() -> Result<DeviceFingerprint, String> {
    let parts = collect_parts();
    fingerprint_from_parts(&parts).ok_or_else(|| {
        "读不到可用的设备标识（MachineGuid / 系统盘卷序列号 / SMBIOS UUID 全部缺失）".to_string()
    })
}

#[cfg(windows)]
pub fn collect_parts() -> FingerprintParts {
    FingerprintParts {
        machine_guid: win::machine_guid(),
        volume_serial: win::volume_serial(),
        smbios_uuid: win::smbios_uuid(),
    }
}

#[cfg(not(windows))]
pub fn collect_parts() -> FingerprintParts {
    // 单机版只在 Windows 发布；其它平台留空，由上层报"不支持"。
    FingerprintParts::default()
}

#[cfg(windows)]
mod win {
    use winreg::enums::{HKEY_LOCAL_MACHINE, KEY_READ};
    use winreg::RegKey;

    /// `HKLM\SOFTWARE\Microsoft\Cryptography\MachineGuid`：装系统时生成，
    /// 重装/克隆系统会变，普通硬件更换不变。
    pub fn machine_guid() -> Option<String> {
        let hklm = RegKey::predef(HKEY_LOCAL_MACHINE);
        let key = hklm
            .open_subkey_with_flags(r"SOFTWARE\Microsoft\Cryptography", KEY_READ)
            .ok()?;
        let value: String = key.get_value("MachineGuid").ok()?;
        Some(value)
    }

    /// 系统盘卷序列号（格式化才会变）。用 Win32 而不是读 `vol` 命令输出：
    /// 后者受系统语言影响，解析会随语言环境漂移。
    pub fn volume_serial() -> Option<u32> {
        use windows_sys::Win32::Storage::FileSystem::GetVolumeInformationW;

        let drive = std::env::var("SystemDrive").unwrap_or_else(|_| "C:".to_string());
        let mut root: Vec<u16> = drive.encode_utf16().collect();
        root.push(u16::from(b'\\'));
        root.push(0);

        let mut serial: u32 = 0;
        let mut max_component_len: u32 = 0;
        let mut flags: u32 = 0;
        let ok = unsafe {
            GetVolumeInformationW(
                root.as_ptr(),
                std::ptr::null_mut(),
                0,
                &mut serial,
                &mut max_component_len,
                &mut flags,
                std::ptr::null_mut(),
                0,
            )
        };
        if ok != 0 && serial != 0 {
            Some(serial)
        } else {
            None
        }
    }

    /// SMBIOS Type 1 的 UUID（主板/整机厂商写入）。虚拟机会给出固定 UUID，
    /// 这正是我们要的：同一台虚拟机=同一授权，换宿主机克隆则视为新设备。
    pub fn smbios_uuid() -> Option<String> {
        use windows_sys::Win32::System::SystemInformation::GetSystemFirmwareTable;

        const RSMB: u32 = 0x5253_4D42; // 'RSMB'
        let size = unsafe {
            GetSystemFirmwareTable(
                RSMB,
                0,
                std::ptr::null_mut::<u8>(),
                0,
            )
        };
        if size == 0 {
            return None;
        }
        let mut buf = vec![0u8; size as usize];
        let written = unsafe {
            GetSystemFirmwareTable(
                RSMB,
                0,
                buf.as_mut_ptr(),
                size,
            )
        };
        if written == 0 {
            return None;
        }
        buf.truncate(written as usize);
        super::parse_smbios_uuid(&buf)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn parts() -> FingerprintParts {
        FingerprintParts {
            machine_guid: Some("{4A5B6C7D-1111-2222-3333-444455556666}".into()),
            volume_serial: Some(0x1A2B_3C4D),
            smbios_uuid: Some("03000204-0506-0708-090A-0B0C0D0E0F10".into()),
        }
    }

    #[test]
    fn same_parts_same_fingerprint() {
        let a = fingerprint_from_parts(&parts()).unwrap();
        let b = fingerprint_from_parts(&parts()).unwrap();
        assert_eq!(a, b);
        // 8 组 4 位 + 7 个分隔符
        assert_eq!(a.fingerprint.len(), 39);
        assert_eq!(a.fingerprint.matches('-').count(), 7);
        assert_eq!(a.components, 3);
        assert!(!a.weak);
    }

    #[test]
    fn normalization_ignores_case_braces_and_dashes() {
        let mut other = parts();
        other.machine_guid = Some("4a5b6c7d111122223333444455556666".into());
        other.smbios_uuid = Some("0300020405060708-090a-0b0c0d0e0f10".into());
        assert_eq!(fingerprint_from_parts(&parts()), fingerprint_from_parts(&other));
    }

    #[test]
    fn different_machine_guid_changes_fingerprint() {
        let mut other = parts();
        other.machine_guid = Some("{4A5B6C7D-1111-2222-3333-444455556661}".into());
        assert_ne!(
            fingerprint_from_parts(&parts()).unwrap().fingerprint,
            fingerprint_from_parts(&other).unwrap().fingerprint
        );
    }

    #[test]
    fn single_component_is_marked_weak() {
        let only_guid = FingerprintParts {
            machine_guid: Some("{4A5B6C7D-1111-2222-3333-444455556666}".into()),
            ..Default::default()
        };
        let fp = fingerprint_from_parts(&only_guid).unwrap();
        assert_eq!(fp.components, 1);
        assert!(fp.weak);
    }

    #[test]
    fn placeholder_values_are_ignored() {
        let placeholder = FingerprintParts {
            machine_guid: Some("{00000000-0000-0000-0000-000000000000}".into()),
            volume_serial: Some(0),
            smbios_uuid: Some("FFFFFFFF-FFFF-FFFF-FFFF-FFFFFFFFFFFF".into()),
        };
        assert!(fingerprint_from_parts(&placeholder).is_none());
    }

    #[test]
    fn parses_smbios_type1_uuid() {
        // 8 字节 RSMB 头 + Type1(长度 0x19) + 字符串表终止 00 00
        let mut table = vec![0u8; 8];
        table[0] = 0x00; // used size 低字节（内容不影响解析）
        let mut st = vec![0u8; 0x19];
        st[0] = 1; // type
        st[1] = 0x19; // length
        st[2] = 0;
        st[3] = 0;
        let uuid = [
            0x03, 0x00, 0x02, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E,
            0x0F, 0x10,
        ];
        st[0x08..0x18].copy_from_slice(&uuid);
        table.extend_from_slice(&st);
        table.extend_from_slice(&[0, 0]);
        assert_eq!(
            parse_smbios_uuid(&table).as_deref(),
            Some("03000204-0506-0708-090a-0b0c0d0e0f10")
        );
    }

    #[test]
    fn smbios_all_zero_uuid_is_rejected() {
        let mut table = vec![0u8; 8];
        let mut st = vec![0u8; 0x19];
        st[0] = 1;
        st[1] = 0x19;
        table.extend_from_slice(&st);
        table.extend_from_slice(&[0, 0]);
        assert!(parse_smbios_uuid(&table).is_none());
    }

    /// 真机采集：Windows 上 MachineGuid 必存在，指纹必须是稳定、可复现的。
    /// 只断言"至少一个组件 + 两次一致"，不把具体机器值写进测试。
    #[test]
    fn live_collection_is_stable() {
        if !cfg!(windows) {
            return;
        }
        let parts = collect_parts();
        assert!(
            parts.component_count() >= 1,
            "Windows 上至少应读到 MachineGuid"
        );
        let a = fingerprint_from_parts(&parts).expect("至少一个组件应能算出指纹");
        let b = fingerprint_from_parts(&parts).expect("至少一个组件应能算出指纹");
        assert_eq!(a, b);
        // 便宜的泄漏检查：指纹里不能出现组件原文的片段。
        if let Some(guid) = parts.machine_guid.as_deref() {
            let flat = guid.replace(['{', '}', '-'], "").to_ascii_lowercase();
            assert!(
                !a.fingerprint.replace('-', "").to_ascii_lowercase().contains(&flat),
                "指纹不应包含 MachineGuid 原文"
            );
        }
    }
}
