import { describe, expect, it } from 'vitest'

import {
  DESKTOP_UNSUPPORTED_TEXT,
  allowLiveSwitchText,
  channelGateLabel,
  channelLiveAllowedText,
  channelPregateLabel,
  channelReadyLabel,
  channelReadyTone,
} from '@/utils/channel-labels'

const fqgateLoggedOut = {
  planned: false,
  pregateStatus: 'login_required',
  ready: false,
  liveAllowed: false,
}

describe('渠道卡片的三个标签', () => {
  it('桌面端没接入时，三个位置说的是同一句话', () => {
    const qmt = { planned: true, pregateStatus: 'not_available' }
    expect(channelReadyLabel(qmt)).toBe(DESKTOP_UNSUPPORTED_TEXT)
    expect(channelPregateLabel(qmt)).toBe(DESKTOP_UNSUPPORTED_TEXT)
    expect(channelReadyTone(qmt)).toBe('info')
  })

  it('桌面端没接入不再说「不可用」或「未实现」', () => {
    for (const status of ['not_available', 'login_required', 'query_blocked', '']) {
      const label = channelReadyLabel({ planned: true, pregateStatus: status })
      expect(label).not.toContain('不可用')
      expect(label).not.toContain('未实现')
      expect(channelPregateLabel({ planned: true, pregateStatus: status })).not.toContain('未实现')
    }
  })

  it('接入了的通道照旧：就绪 / 可预演 / 不可用 三档分明', () => {
    expect(channelReadyLabel({ planned: false, ready: true, liveAllowed: true })).toBe('可启动实盘')
    expect(channelReadyTone({ planned: false, ready: true })).toBe('success')

    expect(channelReadyLabel({ planned: false, ready: false, liveAllowed: true })).toBe('可预演')
    expect(channelReadyTone({ planned: false, ready: false, liveAllowed: true })).toBe('warning')

    expect(channelReadyLabel({ planned: false, ready: false, liveAllowed: false })).toBe('不可用')
    expect(channelReadyTone({ planned: false, ready: false, liveAllowed: false })).toBe('danger')
  })

  it('PreGate 状态用用户语言，「未实现 / 不可用」不再出现', () => {
    expect(channelPregateLabel({ planned: false, pregateStatus: 'not_available' })).toBe('还没接上')
    expect(channelPregateLabel({ planned: false, pregateStatus: 'ready' })).toBe('就绪')
    expect(channelPregateLabel(fqgateLoggedOut)).toBe('需登录交易端')
    expect(channelPregateLabel({ planned: false, pregateStatus: 'blocked' })).toBe('被阻断')
    expect(channelPregateLabel({ planned: false })).toBe('未知')
  })

  it('引擎给了没见过的状态码就原样显示，不吞掉信息', () => {
    expect(channelPregateLabel({ planned: false, pregateStatus: 'host_limited' })).toBe('host_limited')
  })
})

describe('「实盘发包 已开启」与「实盘放行：否」不能并排打脸', () => {
  const fqgate = { planned: false, pregateStatus: 'login_required', liveAllowed: false }

  it('放行与否要说清卡在哪，不能只写一个「否」', () => {
    expect(channelLiveAllowedText({ ...fqgate, liveAllowed: true })).toBe('是')
    expect(channelLiveAllowedText(fqgate)).toBe('否（卡在 PreGate：需登录交易端）')
    expect(channelLiveAllowedText({ planned: true })).toBe('否（桌面端未接入）')
  })

  it('开关开着但放行不了时，明说现在仍不会发真实委托', () => {
    expect(allowLiveSwitchText({ ...fqgate, enabled: false })).toBe('已关闭：只预演，不向券商发真实委托')
    expect(allowLiveSwitchText({ ...fqgate, enabled: true, liveAllowed: true })).toBe(
      '已开启：下单请求会提交真实委托',
    )
    const capped = allowLiveSwitchText({ ...fqgate, enabled: true })
    expect(capped).toContain('已开启')
    expect(capped).toContain('仍不会发真实委托')
    expect(capped).toContain('需登录交易端')
  })

  it('桌面端没接入的通道即使开关开着也不承诺能下单', () => {
    const text = allowLiveSwitchText({ planned: true, enabled: true })
    expect(text).toContain('桌面端未接入')
    expect(text).not.toContain('会提交真实委托')
  })
})

describe('「契约闸门」这一格不能给没接入的通道画饼', () => {
  it('桌面端未接入的通道没有闸门，这一格留空', () => {
    expect(channelGateLabel({ planned: true, gateEnforced: false })).toBe('')
    expect(channelGateLabel({ planned: true, gateEnforced: true })).toBe('')
  })

  it('已接入的通道照旧：开了强校验说强校验，没开说待启用', () => {
    expect(channelGateLabel({ planned: false, gateEnforced: true })).toBe('强校验')
    expect(channelGateLabel({ planned: false, gateEnforced: false })).toBe('待启用')
  })
})
