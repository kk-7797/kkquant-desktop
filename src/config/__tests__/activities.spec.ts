import { describe, expect, it } from 'vitest'
import {
  PERSONAL_ACTIVITY_CONFIGS,
  SIMPLE_ACTIVITY_IDS,
  ACTIVITY_MAP
} from '@/config/activities'

describe('一级导航容量', () => {
  it('个人端业务入口不超过 7 项（打赏属非业务入口，单列）', () => {
    const business = PERSONAL_ACTIVITY_CONFIGS.filter((c) => c.id !== 'donate')
    expect(business.length).toBeLessThanOrEqual(7)
  })

  it('每个入口都有可达的默认路由', () => {
    for (const config of PERSONAL_ACTIVITY_CONFIGS) {
      expect(config.defaultRoute.startsWith('/')).toBe(true)
    }
  })

  it('简洁模式入口是个人端子集（通知为底栏固定项）', () => {
    const ids = new Set(PERSONAL_ACTIVITY_CONFIGS.map((c) => c.id))
    const bottomFixed = new Set(['notice'])
    for (const id of SIMPLE_ACTIVITY_IDS) {
      expect(ids.has(id) || bottomFixed.has(id)).toBe(true)
    }
  })

  it('活动 id 不重复', () => {
    const ids = PERSONAL_ACTIVITY_CONFIGS.map((c) => c.id)
    expect(new Set(ids).size).toBe(ids.length)
  })

  it('活动映射覆盖个人端全部入口', () => {
    for (const config of PERSONAL_ACTIVITY_CONFIGS) {
      expect(ACTIVITY_MAP[config.id]).toBeTruthy()
    }
  })
})