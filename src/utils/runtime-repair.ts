/**
 * 本机引擎「缺回测组件」的判定与统一文案。
 *
 * 后端（quant-desk）在 backtrader / pandas 加载不了时会拒绝回测；老版本的文案是
 * `回测需要可选依赖：pip install -e ".[backtest]"`，在桌面客户端里等于把用户丢进终端。
 * 客户端能做的只有一件事：认出这类错误，改走「一键修复」（Rust 侧重装运行时），
 * 所以判定条件必须比一句原文更宽——文案会改，错误类型不会。
 */
const DEP_ERROR_PATTERNS: RegExp[] = [
  /回测组件/,
  /可选依赖/,
  /backtrader/i,
  /pip install/i,
]

/** 这条错误是不是"本机引擎缺依赖"这一类（而不是策略写错、标的填错、行情取不到） */
export function isRuntimeDependencyError(message: string | null | undefined): boolean {
  const text = String(message ?? '')
  if (!text) return false
  return DEP_ERROR_PATTERNS.some((re) => re.test(text))
}

export const RUNTIME_REPAIR_TITLE = '本机引擎缺少回测组件'

export const RUNTIME_REPAIR_TEXT =
  'backtrader / pandas 没能加载，可以自动补齐，不必手工装依赖。\n' +
  '修复期间请不要关闭客户端；装好后回到这一页，重新点一次回测即可，历史记录不受影响。'

export const RUNTIME_REPAIR_CONFIRM = '一键修复'

export const RUNTIME_REPAIR_CANCEL = '稍后再说'
