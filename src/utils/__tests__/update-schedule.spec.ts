import { describe, it, expect } from 'vitest'
import {
  UPDATE_CHECK_DATE_KEY,
  localDateKey,
  hasCheckedUpdateToday,
  markUpdateCheckedToday
} from '@/utils/update-schedule'

function memoryStorage(initial: Record<string, string> = {}) {
  const data = { ...initial }
  return {
    getItem: (key: string) => data[key] ?? null,
    setItem: (key: string, value: string) => {
      data[key] = value
    },
    data
  }
}

describe('update-schedule', () => {
  it('按本地日期生成 key，跨月/跨日补零', () => {
    expect(localDateKey(new Date(2026, 0, 2, 23, 59))).toBe('2026-01-02')
    expect(localDateKey(new Date(2026, 11, 31, 0, 1))).toBe('2026-12-31')
  })

  it('同一天已检查返回 true，昨天返回 false', () => {
    const now = new Date(2026, 11, 1, 9, 0)
    const storage = memoryStorage({ [UPDATE_CHECK_DATE_KEY]: '2026-12-01' })
    expect(hasCheckedUpdateToday(now, storage)).toBe(true)

    const yesterday = memoryStorage({ [UPDATE_CHECK_DATE_KEY]: '2026-11-30' })
    expect(hasCheckedUpdateToday(now, yesterday)).toBe(false)
  })

  it('写入后当天判定为已检查', () => {
    const now = new Date(2026, 11, 1, 9, 0)
    const storage = memoryStorage()
    markUpdateCheckedToday(now, storage)
    expect(storage.data[UPDATE_CHECK_DATE_KEY]).toBe('2026-12-01')
    expect(hasCheckedUpdateToday(now, storage)).toBe(true)
  })

  it('存储抛错时按未检查处理，不阻塞更新流程', () => {
    const broken = {
      getItem: () => {
        throw new Error('denied')
      },
      setItem: () => {
        throw new Error('denied')
      }
    }
    expect(hasCheckedUpdateToday(new Date(), broken)).toBe(false)
    expect(() => markUpdateCheckedToday(new Date(), broken)).not.toThrow()
  })
})
