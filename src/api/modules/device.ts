/**
 * 设备指纹（许可绑定用）。
 *
 * 只读取 Rust 侧算好的哈希值与组件数：原始硬件标识（MachineGuid、卷序列号、
 * SMBIOS UUID）从不进入前端，也不会被日志或云端请求带走。浏览器调试环境没有
 * 这条命令，返回 null 由界面显示"仅桌面客户端可用"。
 */
import { invoke } from '@tauri-apps/api/core'

export interface DeviceFingerprint {
  /** 8 组 4 位十六进制（形如 A1B2-C3D4-…），供用户复制给发布方签发许可 */
  fingerprint: string
  /** 实际参与计算的组件数：1=弱绑定，2 及以上=正常 */
  components: number
  weak: boolean
}

export async function getDeviceFingerprint(): Promise<DeviceFingerprint | null> {
  try {
    const res = await invoke<DeviceFingerprint>('get_device_fingerprint')
    return res && typeof res.fingerprint === 'string' && res.fingerprint ? res : null
  } catch {
    return null
  }
}
