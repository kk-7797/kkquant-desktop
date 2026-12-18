/**
 * 交易模式主题色（2026-11-22）。
 *
 * 用户要求：实盘 / 模拟切换时给出不同的主题色，让"现在动的是谁的钱"一眼可见。
 * 做法不是在组件里零散改颜色，而是把模式写到 <html data-trading-mode="SIM|LIVE">，
 * 由 styles/tokens.scss 统一覆盖一组变量：
 *   SIM  → 青绿（--kk-mode-accent），行情/仓库仍用原品牌蓝；
 *   LIVE → 警示红：--kk-brand / 极光层 / 高亮边框整体转红，全局控件跟着变。
 *
 * 为什么不直接改品牌蓝：模拟盘保持原来的观感，只有实盘整体变红，
 * 这样"变红"本身就是一个不会误读的信号；切回模拟盘立刻恢复。
 */
import type { TradingMode } from '@/types/trading-mode'

export const TRADING_MODE_ATTR = 'data-trading-mode'

/** 写属性；body 也挂一份，Element Plus 的弹层 teleport 到 body，样式能继承到 */
export function applyTradingModeTheme(mode: TradingMode): void {
  if (typeof document === 'undefined') return
  const root = document.documentElement
  root.setAttribute(TRADING_MODE_ATTR, mode)
  document.body?.setAttribute(TRADING_MODE_ATTR, mode)
}

/** 当前实际挂在 DOM 上的模式（读不到时按 SIM 处理） */
export function readTradingModeTheme(): TradingMode {
  if (typeof document === 'undefined') return 'SIM'
  return document.documentElement.getAttribute(TRADING_MODE_ATTR) === 'LIVE' ? 'LIVE' : 'SIM'
}
/**
 * 红涨绿跌（A 股惯例），与 `styles/tokens.scss` 的 `--finance-up/--finance-down` 同值。
 *
 * ECharts 的配置不认 CSS 变量，图表只能在 JS 侧取色；这里保留唯一一份常量，
 * 避免「卡片是红的、图里是绿的」两套口径。
 */
export const FINANCE_COLORS = {
  up: '#E5484D',
  down: '#2E9E6B'
} as const

/**
 * 把 6 位 hex 转成带透明度的 rgba 字符串。
 * ECharts series 填充需要半透明时统一从这里派生，避免在 option 里再抄一份
 * rgba(229,72,77,0.8) 这类与色板脱节的字面量。
 */
export function hexToRgba(hex: string, alpha = 1): string {
  const v = hex.replace('#', '')
  const r = parseInt(v.slice(0, 2), 16)
  const g = parseInt(v.slice(2, 4), 16)
  const b = parseInt(v.slice(4, 6), 16)
  return `rgba(${r}, ${g}, ${b}, ${alpha})`
}
