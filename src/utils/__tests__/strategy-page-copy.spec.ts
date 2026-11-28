/**
 * 在线模式页头口径：不能再出现"只展示云端 / 本机草稿请切到单机"这类与页面事实相反的说明。
 */
import { describe, expect, it } from 'vitest'

import { ONLINE_STRATEGY_NOTE, onlineHeaderSummary } from '@/utils/strategy-page-copy'

describe('策略开发页在线口径', () => {
  it('页头同时给出本机与云端两组数字', () => {
    const text = onlineHeaderSummary(10, 1, 0)
    expect(text).toContain('本机 10 份')
    expect(text).toContain('已转存云端 1 份')
    expect(text).toContain('云端 0 份')
    expect(text).toContain('策略管理')
  })

  it('说明条不再声称"只展示云端"或让人切单机', () => {
    expect(ONLINE_STRATEGY_NOTE).not.toContain('只展示云端')
    expect(ONLINE_STRATEGY_NOTE).not.toContain('切到单机')
    expect(ONLINE_STRATEGY_NOTE).toContain('本机策略照常')
    expect(ONLINE_STRATEGY_NOTE).toContain('网页端')
  })
})
