/**
 * 量化交易运行模式偏好（实盘 / 模拟）
 *
 * 模式只驱动「交易运行」菜单的互斥展示与默认入口，不作为服务端校验依据：
 * 实盘接口始终执行 7 项体检 + 硬风控，模拟接口始终执行 3 项宽松体检。
 *
 * 后端以 sys_user_settings 的 'quant.trading_mode' 键持久化，跨端共享。
 */

export type TradingMode = 'LIVE' | 'SIM'

export const DEFAULT_TRADING_MODE: TradingMode = 'SIM'

/** 本地兜底缓存键（secureStorage 会自动加 kk_ 前缀） */
export const TRADING_MODE_STORAGE_KEY = 'quant_trading_mode'

/** 后端 sys_user_settings 持久化键 */
export const TRADING_MODE_SETTING_KEY = 'quant.trading_mode'

export function isTradingMode(v: unknown): v is TradingMode {
  return v === 'LIVE' || v === 'SIM'
}
