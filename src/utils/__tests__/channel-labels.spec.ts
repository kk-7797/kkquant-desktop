import { describe, expect, it } from 'vitest'

import {
  DESKTOP_UNSUPPORTED_TEXT,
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
