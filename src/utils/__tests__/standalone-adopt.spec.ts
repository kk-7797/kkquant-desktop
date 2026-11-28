import { describe, expect, it } from 'vitest'

import { adoptEntryDesc, adoptProbeFeedback } from '@/utils/standalone-adopt'

describe('设置页单机数据入口', () => {
  it('ready 时不额外弹提示（弹窗自己会开）', () => {
    expect(adoptProbeFeedback('ready')).toBeNull()
  })

  it('三种查不到的情况各自给出原因', () => {
    expect(adoptProbeFeedback('empty')?.text).toContain('没有可导入')
    expect(adoptProbeFeedback('adopted')?.text).toContain('已经导入过')
    expect(adoptProbeFeedback('failed')?.text).toContain('本机引擎')
    expect(adoptProbeFeedback('failed')?.type).toBe('warning')
  })

  it('入口说明写清导入是复制、不会覆盖，且控制在一行能排下的长度', () => {
    expect(adoptEntryDesc(true)).toContain('复制一份')
    expect(adoptEntryDesc(true)).toContain('不被覆盖')
    expect(adoptEntryDesc(true).length).toBeLessThanOrEqual(32)
  })

  it('单机模式也显示入口，但说明改成"登录后可用"', () => {
    expect(adoptEntryDesc(false)).toContain('登录在线模式后')
    expect(adoptEntryDesc(false)).not.toContain('当前账号')
    expect(adoptEntryDesc(false).length).toBeLessThanOrEqual(32)
  })
})
