/**
 * 数据域判定单测（单机 / 在线数据隔离方案 · 一期）。
 *
 * 覆盖三条口径：
 * 1. 策略是否转存 = 数据域的唯一边界（旧数据只有 cloud_id 时也要认）；
 * 2. 单机模式恒读不到云端（零出网）；
 * 3. 补传门控：未转存 / 无归属的回执一律只留本机，绝不进云端批次。
 */
import { describe, expect, it } from 'vitest'
import {
  canReadCloud,
  cloudSyncState,
  dataSourceOf,
  gateOutboxByStrategy,
  isStrategyCloudLinked,
  linkedStrategyIds,
  partitionBySource,
  strategyStorageState
} from '@/config/dataDomain'

describe('策略存储状态', () => {
  it('storage_state=cloud_linked 视为已转存', () => {
    expect(isStrategyCloudLinked({ storage_state: 'cloud_linked' })).toBe(true)
    expect(strategyStorageState({ storage_state: 'cloud_linked' })).toBe('cloud_linked')
  })

  it('旧数据只有 cloud_id 时也认已转存（避免升级后判成仅本机）', () => {
    expect(isStrategyCloudLinked({ cloud_id: '9001' })).toBe(true)
  })

  it('缺字段 / 空对象 → 安全默认 local_only', () => {
    expect(isStrategyCloudLinked({})).toBe(false)
    expect(isStrategyCloudLinked(null)).toBe(false)
    expect(strategyStorageState(undefined)).toBe('local_only')
  })

  it('数据来源跟着存储状态，不跟着会话模式', () => {
    expect(dataSourceOf({ storage_state: 'cloud_linked' })).toBe('cloud')
    expect(dataSourceOf({ storage_state: 'local_only' })).toBe('local')
  })
})

describe('云端可见性', () => {
  it('只有在线模式能看到云端', () => {
    expect(canReadCloud('ONLINE')).toBe(true)
    expect(canReadCloud('STANDALONE')).toBe(false)
    expect(canReadCloud(null)).toBe(false)
  })
})

describe('白名单与分组', () => {
  it('只收集已转存策略的 id', () => {
    const ids = linkedStrategyIds([
      { id: 's1', storage_state: 'cloud_linked' },
      { id: 's2', storage_state: 'local_only' },
      { id: 's3', cloud_id: 'c-3' },
      { id: '', storage_state: 'cloud_linked' } as any
    ])
    expect(ids).toEqual(['s1', 's3'])
  })

  it('非数组 / null 不抛错', () => {
    expect(linkedStrategyIds(null)).toEqual([])
    expect(linkedStrategyIds(undefined)).toEqual([])
  })

  it('按来源切分，不混列', () => {
    const rows = [
      { id: 'a', source: 'local' as const },
      { id: 'b', source: 'cloud' as const },
      { id: 'c', source: 'local' as const }
    ]
    const { local, cloud } = partitionBySource(rows, (r) => r.source)
    expect(local.map((r) => r.id)).toEqual(['a', 'c'])
    expect(cloud.map((r) => r.id)).toEqual(['b'])
  })
})

describe('补传门控', () => {  const items = [
    { id: 'e1', strategy_id: 's-linked' },
    { id: 'e2', strategy_id: 's-local' },
    { id: 'e3', strategy_id: '' },
    { id: 'e4' }
  ]

  it('只有已转存策略的回执可以上云', () => {
    const { pushable, localOnly } = gateOutboxByStrategy(items, ['s-linked'])
    expect(pushable.map((i) => i.id)).toEqual(['e1'])
    expect(localOnly.map((i) => i.id)).toEqual(['e2', 'e3', 'e4'])
  })

  it('白名单为空时一条都不上传（硬边界）', () => {
    const { pushable, localOnly } = gateOutboxByStrategy(items, [])
    expect(pushable).toEqual([])
    expect(localOnly).toHaveLength(items.length)
  })

  it('空队列返回两堆空数组', () => {
    expect(gateOutboxByStrategy([], ['s-linked'])).toEqual({ pushable: [], localOnly: [] })
    expect(gateOutboxByStrategy(null, ['s-linked'])).toEqual({ pushable: [], localOnly: [] })
  })
})

describe('云端同步态（版本冲突的展示面）', () => {
  it('未转存 → local_only', () => {
    expect(cloudSyncState({ storage_state: 'local_only', version: 3 })).toBe('local_only')
    expect(cloudSyncState(null)).toBe('local_only')
  })

  it('已转存且本机版本等于转存版本 → 已同步', () => {
    expect(cloudSyncState({ storage_state: 'cloud_linked', rev: 2, version: 2 })).toBe('linked_synced')
  })

  it('本机改过但没再转存 → 有未同步更新', () => {
    expect(cloudSyncState({ storage_state: 'cloud_linked', rev: 2, version: 5 })).toBe('linked_dirty')
    expect(cloudSyncState({ cloud_id: 'c-1', rev: 1, version: 4 })).toBe('linked_dirty')
  })

  it('老数据缺 rev/version 不误报冲突', () => {
    expect(cloudSyncState({ cloud_id: 'c-1' })).toBe('linked_synced')
    expect(cloudSyncState({ storage_state: 'cloud_linked', rev: 0, version: 9 })).toBe('linked_synced')
  })
})
