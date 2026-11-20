/**
 * 界面模式偏好（FR-A4：简易 / 专业 双视图）
 *
 * 与"能力标签（角色，后端权限，普通/专业）"是两个独立维度：
 * - 能力标签（UserCapability）决定【可见性】：普通用户看不到专业功能入口；
 * - 界面模式（UiMode）决定【信息密度】：同账号在桌面端可选专业、在 App 上可选简易。
 *
 * 后端以 sys_user_settings 的 'ui.mode' 键持久化，跨端共享、以最后一次写入为准。
 */

export type UiMode = 'STANDARD' | 'PRO'

export const DEFAULT_UI_MODE: UiMode = 'STANDARD'

/** 本地兜底缓存键（secureStorage） */
export const UI_MODE_STORAGE_KEY = 'kk_ui_mode'

/** 后端 sys_user_settings 持久化键 */
export const UI_MODE_SETTING_KEY = 'ui.mode'

export function isUiMode(v: unknown): v is UiMode {
  return v === 'STANDARD' || v === 'PRO'
}
