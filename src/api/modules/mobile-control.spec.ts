/**
 * mobile-control.ts 本机策略快照映射测试：状态归一（live/simulating→RUNNING、stopped→STOPPED、
 * 其余→INIT）、模式判定（live 或停前为 live→LIVE，否则 PAPER）、可控性口径、缺 id 过滤与名称回退。
 * 外部 fetch/store/local/owner 依赖整体替身，仅测纯映射函数。
 */
import { describe, expect, it, vi } from 'vitest'

vi.mock('@/config/server', () => ({ platformFetch: vi.fn(), getApiBaseUrl: vi.fn() }))
vi.mock('@/stores/user', () => ({ useUserStore: vi.fn() }))
vi.mock('./local', () => ({ getLocalBase: vi.fn(), getLocalToken: vi.fn() }))
vi.mock('@/config/ownerContext', () => ({ ownerHeaders: vi.fn(() => ({})) }))

import { mapLocalStrategy } from './mobile-control'

describe('mapLocalStrategy 状态与模式映射', () => {
  it('缺 id 的行过滤为 null', () => {
    expect(mapLocalStrategy({ name: '无名', status: 'draft' })).toBeNull()
    expect(mapLocalStrategy({ id: 123, status: 'draft' })).toBeNull()
  })

  it('live → RUNNING / LIVE / 可控', () => {
    expect(mapLocalStrategy({ id: 's1', name: '趋势', status: 'live' })).toEqual({
      strategyId: 's1', name: '趋势', status: 'RUNNING', mode: 'LIVE',
      controllable: true, lastSignalAt: null, runDays: null,
    })
  })

  it('simulating → RUNNING / PAPER / 可控', () => {
    expect(mapLocalStrategy({ id: 's2', name: '模拟', status: 'simulating' })).toMatchObject({
      status: 'RUNNING', mode: 'PAPER', controllable: true,
    })
  })

  it('stopped 且停前为 live → STOPPED / LIVE / 不可控', () => {
    expect(mapLocalStrategy({ id: 's3', status: 'stopped', status_before_stop: 'live' })).toMatchObject({
      status: 'STOPPED', mode: 'LIVE', controllable: false,
    })
  })

  it('stopped 无前态 → STOPPED / PAPER / 可控', () => {
    expect(mapLocalStrategy({ id: 's4', status: 'stopped' })).toMatchObject({
      status: 'STOPPED', mode: 'PAPER', controllable: true,
    })
  })

  it('draft/verified 等其余状态 → INIT / PAPER / 不可控', () => {
    expect(mapLocalStrategy({ id: 's5', status: 'draft' })).toMatchObject({
      status: 'INIT', mode: 'PAPER', controllable: false,
    })
    expect(mapLocalStrategy({ id: 's6', status: 'verified' })).toMatchObject({ status: 'INIT' })
  })

  it('状态大小写不敏感；名称非字符串时回退 strategyId', () => {
    expect(mapLocalStrategy({ id: 's7', status: 'LIVE' })).toMatchObject({ mode: 'LIVE', name: 's7' })
    expect(mapLocalStrategy({ id: 's8', name: null, status: 'draft' })).toMatchObject({ name: 's8' })
  })
})
