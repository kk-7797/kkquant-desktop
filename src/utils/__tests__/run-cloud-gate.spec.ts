import { describe, expect, it } from 'vitest'
import { cloudBlockedText, cloudStrategyIdOf } from '../run-cloud-gate'

describe('RunsView 云端闸门判断', () => {
  it('准入未通过时优先返回准入原因与兜底文案', () => {
    expect(cloudBlockedText({ ok: false, reason: '需要在线模式' }, true, '')).toBe('需要在线模式')
    expect(cloudBlockedText({ ok: false }, true, '')).toBe('云端运行暂不可用')
  })

  it('准入通过后按探测状态给出原因', () => {
    expect(cloudBlockedText({ ok: true }, null, '')).toBe('正在检测云端执行通道…')
    expect(cloudBlockedText({ ok: true }, false, '超时')).toBe('云端执行通道不可达：超时（可先在本机运行）')
    expect(cloudBlockedText({ ok: true }, false, '')).toBe('云端执行通道不可达：云端实例接口无响应（可先在本机运行）')
    expect(cloudBlockedText({ ok: true }, true, '')).toBe('')
  })

  it('云端策略 id 仅接受正数', () => {
    expect(cloudStrategyIdOf('123')).toBe(123)
    expect(cloudStrategyIdOf(45)).toBe(45)
    expect(cloudStrategyIdOf('')).toBeNull()
    expect(cloudStrategyIdOf('abc')).toBeNull()
    expect(cloudStrategyIdOf('0')).toBeNull()
    expect(cloudStrategyIdOf(null)).toBeNull()
  })
})