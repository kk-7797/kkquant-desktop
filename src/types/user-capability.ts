/**
 * 用户能力标签类型定义（角色分层：普通/专业双模式）
 * 对应 PRD-TerminalRoleLayering V1.1 §4.1 模块 A
 *
 * 与 kk-vue / kk-app 保持同名同值，确保四端一致（NFR-4）。
 */

/**
 * 能力标签类型
 * STANDARD=普通模式 / PROFESSIONAL=专业模式
 */
export type UserCapability = 'STANDARD' | 'PROFESSIONAL'

/**
 * 本地缓存键名（走 secureStorage）
 */
export const USER_CAPABILITY_STORAGE_KEY = 'user-capability'

/**
 * 默认能力标签（新用户零配置开箱即用）
 */
export const DEFAULT_USER_CAPABILITY: UserCapability = 'STANDARD'

/**
 * 类型守卫：后端返回值不可信，落库前必须校验
 */
export const isUserCapability = (value: unknown): value is UserCapability =>
  value === 'STANDARD' || value === 'PROFESSIONAL'
