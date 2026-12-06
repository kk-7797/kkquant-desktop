/**
 * 许可准入闸门（实盘/云端动作前调用）。
 *
 * 口径（2026-12-05 与产品裁决对齐）：
 * - **普通用户安装即可用**：默认不强制（见 `policy.ts`），模拟/回测/数据/实盘都不锁；
 * - 只有受控发行版（`LICENSE_ENFORCEMENT_DEFAULT = true` 或本机调试开关）才要求
 *   实盘前有有效许可，避免"拿到安装包就能拿真钱跑"；
 * - 浏览器调试环境（非 Tauri）始终放行。
 *
 * 注意：这是前端准入层，挡不住把整包拆开的研究者；真正的价值在服务端鉴权
 * （kkdate/kktrade token）与发布签名，别把安全指望放在这一层。
 */
import { isTauriEnv } from '@/config/server'
import { getLicenseStatus, type LicenseStatus } from '@/api/modules/license'
import { isLicenseEnforcementEnabled } from './policy'

export type LicenseFeature = 'live' | 'cloud'

export interface LicenseGateResult {
  ok: boolean
  reason?: string
}

const REASON_TEXT: Record<string, string> = {
  no_license: '未导入许可文件',
  bad_signature: '许可签名校验失败（文件被改动或非本产品签发）',
  bad_format: '许可文件格式不支持',
  fingerprint_mismatch: '许可与本机设备指纹不匹配',
  fingerprint_unavailable: '读不到本机设备指纹，无法校验许可',
  not_yet_valid: '许可签发时间晚于本机时间，请校准系统时钟',
}

/** 把 LicenseStatus 翻成一句能直接弹给用户的话。 */
export function describeLicenseStatus(status: LicenseStatus): string {
  if (status.authorized) {
    const expiry = status.expiresAt ? `，有效期至 ${status.expiresAt.slice(0, 10)}` : '（永久）'
    return `已授权（${status.edition || '标准版'}${expiry}）`
  }
  return REASON_TEXT[status.reason] || status.detail || '未授权'
}

const FEATURE_TEXT: Record<LicenseFeature, string> = {
  live: '实盘交易',
  cloud: '云端能力',
}

/** 判断当前许可是否允许某个能力；默认不强制（普通用户安装即用）。 */
export async function ensureLicenseFeature(
  feature: LicenseFeature
): Promise<LicenseGateResult> {
  if (!isLicenseEnforcementEnabled()) return { ok: true }
  if (!isTauriEnv()) return { ok: true }

  const status = await getLicenseStatus()
  if (!status) {
    return { ok: false, reason: '读不到许可状态：本机许可服务不可用，实盘入口已关闭' }
  }
  if (!status.authorized) {
    return { ok: false, reason: `实盘需要有效许可：${describeLicenseStatus(status)}` }
  }
  if (!status.features.includes(feature)) {
    return { ok: false, reason: `当前许可未包含「${FEATURE_TEXT[feature]}」权限` }
  }
  return { ok: true }
}
