/**
 * 策略库空表文案：本机真有 9 份策略、只是筛选卡住时，不能显示"还没有策略"。
 */
import { describe, expect, it } from 'vitest'

import { strategyEmptyView } from '@/utils/strategy-list-empty'

describe('策略库空态', () => {
  it('本机一份都没有：给新建出口', () => {
    const view = strategyEmptyView(0, [])
    expect(view.action).toBe('create')
    expect(view.actionText).toBe('一句话生成策略')
    expect(view.title).toBe('还没有策略')
  })

  it('筛空的：说清是哪个条件筛的，并给清除筛选', () => {
    const view = strategyEmptyView(9, ['搜索「均线」', '只看重名'])
    expect(view.action).toBe('clear')
    expect(view.actionText).toBe('清除筛选')
    expect(view.title).toBe('没有符合条件的策略')
    expect(view.description).toContain('搜索「均线」')
    expect(view.description).toContain('只看重名')
    expect(view.description).toContain('9')
    // 不能再说"还没有策略"、也不能劝人重新生成
    expect(view.title).not.toContain('还没有')
    expect(view.actionText).not.toContain('生成')
  })

  it('有数据但没筛选条件：退化成一句中性说明，不误导', () => {
    const view = strategyEmptyView(3, [])
    expect(view.action).toBe('clear')
    expect(view.description).toContain('3')
    expect(view.description).not.toContain('筛选：')
  })
})
