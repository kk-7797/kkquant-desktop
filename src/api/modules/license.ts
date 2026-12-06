/**
 * 离线许可状态（Ed25519 签名 + 设备指纹绑定，校验在 Rust 侧完成）。
 *
 * 前端只读结论，不参与验签：即使有人改了这里的 JS，也拿不到"已授权"以外的
 * 事实——真正的判定在 `src-tauri/src/license.rs`。
 */
import { invoke } from '@tauri-apps/api/core'

export interface LicenseStatus {
  authorized: boolean
  /** ok / no_license / bad_format / bad_signature / fingerprint_mismatch / expired / not_yet_valid / fingerprint_unavailable */
  reason: string
  detail: string
  licensee?: string | null
  edition?: string | null
  features: string[]
  expiresAt?: string | null
  daysLeft?: number | null
  licenseId?: string | null
  fingerprint: string
  weakBinding: boolean
}

export async function getLicenseStatus(): Promise<LicenseStatus | null> {
  try {
    const res = await invoke<LicenseStatus>('get_license_status')
    return res && typeof res.authorized === 'boolean' ? res : null
  } catch {
    return null
  }
}

/**
 * 导入许可文件：Rust 侧先验签 + 校验绑定指纹 + 到期，通过后才写入本机。
 * 失败会抛错（原因可直接展示），且不会留下半写的坏文件。
 */
export async function installLicense(path: string): Promise<LicenseStatus> {
  return await invoke<LicenseStatus>('install_license', { path })
}
