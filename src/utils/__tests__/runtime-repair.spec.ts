import { describe, expect, it } from 'vitest'
import { isRuntimeDependencyError } from '@/utils/runtime-repair'

describe('isRuntimeDependencyError', () => {
  it('认出新版引擎的"回测组件不可用"文案', () => {
    expect(
      isRuntimeDependencyError('本机回测组件不可用（缺 backtrader）：backtrader / pandas 没能加载。')
    ).toBe(true)
  })

  it('认出老版本仍可能回给前端的 pip 指令', () => {
    expect(isRuntimeDependencyError('回测需要可选依赖：pip install -e ".[backtest]"')).toBe(true)
    expect(isRuntimeDependencyError('本机引擎缺少可选依赖，请先安装')).toBe(true)
  })

  it('不把策略/标的/行情类错误当成缺依赖', () => {
    expect(isRuntimeDependencyError('策略代码第 12 行语法错误')).toBe(false)
    expect(isRuntimeDependencyError('行情接口返回空数据：600519 近 365 根 K 线没有拿到')).toBe(false)
    expect(isRuntimeDependencyError('')).toBe(false)
    expect(isRuntimeDependencyError(null)).toBe(false)
  })
})
