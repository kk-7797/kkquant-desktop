import { describe, it, expect } from 'vitest'
import { resolveLiveChannel, DEFAULT_LIVE_CHANNEL } from '../live-channel'
import type { LocalRun } from '@/api/modules/local'

function run(patch: Partial<LocalRun>): LocalRun {
  return { id: 'r', mode: 'sim', status: 'running', ...patch } as LocalRun
}

describe('resolveLiveChannel', () => {
  it('优先取正在跑的实盘 run 通道（guling 也认）', () => {
    const runs = [run({ id: 'a', mode: 'live', status: 'running', channel: 'guling' })]
    expect(resolveLiveChannel(runs)).toBe('guling')
  })

  it('运行中的实盘 run 优先于已停止的实盘 run', () => {
    const runs = [
      run({ id: 'stopped', mode: 'live', status: 'stopped', channel: 'guling' }),
      run({ id: 'live', mode: 'live', status: 'running', channel: 'kktrade' }),
    ]
    expect(resolveLiveChannel(runs)).toBe('kktrade')
  })

  it('没有运行中的实盘时回落最近一条实盘 run', () => {
    const runs = [run({ id: 'x', mode: 'live', status: 'stopped', channel: 'guling' })]
    expect(resolveLiveChannel(runs)).toBe('guling')
  })

  it('只有模拟 run 时用默认 fqgate，不拿模拟通道充实盘', () => {
    const runs = [run({ id: 'sim', mode: 'sim', status: 'running', channel: 'guling' })]
    expect(resolveLiveChannel(runs)).toBe(DEFAULT_LIVE_CHANNEL)
  })

  it('空列表 / undefined 也回落默认通道', () => {
    expect(resolveLiveChannel([])).toBe(DEFAULT_LIVE_CHANNEL)
    expect(resolveLiveChannel(undefined)).toBe(DEFAULT_LIVE_CHANNEL)
  })

  it('大小写与空白归一成小写代码', () => {
    const runs = [run({ id: 'g', mode: 'live', status: 'running', channel: ' GULING ' })]
    expect(resolveLiveChannel(runs)).toBe('guling')
  })
})
