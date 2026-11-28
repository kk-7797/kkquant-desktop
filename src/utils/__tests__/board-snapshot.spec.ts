/**
 * 看板快照：先出数再校准（2026-11-28 走查修复）。
 * 重点守三件事：超时不用、坏数据不用、时钟回拨不认。
 */
import { describe, expect, it } from 'vitest'
import {
  BOARD_SNAPSHOT_TTL_MS,
  parseBoardSnapshot,
  serializeBoardSnapshot,
  snapshotClock
} from '../board-snapshot'

describe('看板快照', () => {
  it('5 分钟内的快照能读回来', () => {
    const now = 1_700_000_000_000
    const raw = serializeBoardSnapshot({ cash: 829_949 }, now - 60_000)
    const snap = parseBoardSnapshot<{ cash: number }>(raw, now)
    expect(snap?.at).toBe(now - 60_000)
    expect(snap?.data.cash).toBe(829_949)
  })

  it('超过 TTL 的快照不复用', () => {
    const now = 1_700_000_000_000
    const raw = serializeBoardSnapshot({ cash: 1 }, now - BOARD_SNAPSHOT_TTL_MS - 1)
    expect(parseBoardSnapshot(raw, now)).toBeNull()
  })

  it('坏 JSON / 缺时间戳一律当没有', () => {
    expect(parseBoardSnapshot('{', 0)).toBeNull()
    expect(parseBoardSnapshot('{}', 0)).toBeNull()
    expect(parseBoardSnapshot(JSON.stringify({ at: 'now', data: 1 }), 0)).toBeNull()
    expect(parseBoardSnapshot(null)).toBeNull()
  })

  it('系统时间被改早（快照来自未来）也不认', () => {
    const now = 1_700_000_000_000
    const raw = serializeBoardSnapshot({ cash: 1 }, now + 10 * 60_000)
    expect(parseBoardSnapshot(raw, now)).toBeNull()
  })

  it('时间显示成 HH:mm', () => {
    const at = new Date(2026, 10, 28, 14, 32, 0).getTime()
    expect(snapshotClock(at)).toBe('14:32')
    expect(snapshotClock(null)).toBe('')
  })
})
