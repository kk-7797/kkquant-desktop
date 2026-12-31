import { describe, expect, it } from 'vitest'
import { channelLabel, channelLabelText } from '../channel-label'

describe('channelLabel 渠道人话映射', () => {
  it('历史 relay 别名统一归为 KKTrade 本机网关，语义色 ok', () => {
    const relay = channelLabel('relay')
    expect(relay.label).toContain('KKTrade')
    expect(relay.tone).toBe('ok')
  })

  it('历史 guling 别名统一归为 KKTrade 本机网关，语义色 ok', () => {
    const meta = channelLabel('guling')
    expect(meta.label).toContain('KKTrade')
    expect(meta.tone).toBe('ok')
  })

  it('quantdesk-kktrade / kktrade 归为 KKTrade 本机网关，语义色 ok', () => {
    for (const name of ['quantdesk-kktrade', 'kktrade']) {
      const meta = channelLabel(name)
      expect(meta.label).toContain('KKTrade')
      expect(meta.tone).toBe('ok')
    }
  })

  it('空值 / null / undefined 显示「未指定」，不回退 relay', () => {
    for (const name of ['', '   ', null, undefined]) {
      const meta = channelLabel(name)
      expect(meta.label).toBe('未指定')
      expect(meta.tone).toBe('muted')
    }
  })

  it('未知注册名原样回退，不编造中文名', () => {
    const meta = channelLabel('some-unknown-adapter')
    expect(meta.label).toBe('some-unknown-adapter')
  })

  it('channelLabelText 只返回中文名', () => {
    expect(channelLabelText('relay')).toBe(channelLabel('relay').label)
    expect(channelLabelText(undefined)).toBe('未指定')
  })
})
