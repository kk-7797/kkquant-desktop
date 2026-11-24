/**
 * 数据域判定（单机 / 在线数据隔离方案 · 一期）。
 *
 * 三条口径，任何页面都不许自己另写一套：
 *  1. 数据属于哪个域，由**策略的 storage_state** 决定，不由会话模式决定；
 *  2. 会话模式只决定"能不能看见云端镜像"（单机零出网，恒不可见）；
 *  3. 拿不到策略归属的记录（历史行、程序化单未带 id）一律按"仅本机"处理——
 *     宁可不上传，也不能把不知道归属的数据写进云端账本。
 *
 * 纯函数，无副作用、无依赖，便于在 store / 视图 / 补传链路共用并被单测覆盖。
 */

/** 策略存储状态：本机独有 / 云端已有副本 */
export type StrategyStorageState = 'local_only' | 'cloud_linked'

/** 云端同步态（展示用）：只在 / 已转存且已同步 / 已转存但本机有更新 */
export type CloudSyncState = 'local_only' | 'linked_synced' | 'linked_dirty'

/** 数据来源（展示用）：本机库 / 云端镜像 */
export type DataSource = 'local' | 'cloud'

/** 会话模式（与 stores/user.ts 的 SessionMode 对齐，这里只取用到的两个值） */
export type SessionModeLike = 'STANDALONE' | 'ONLINE'

/** 判断一条策略是否已转存到云端。兼容旧数据：有 cloud_id 但没写 storage_state 也算已转存 */
export function isStrategyCloudLinked(strategy: {
  storage_state?: StrategyStorageState | string | null
  cloud_id?: string | null
} | null | undefined): boolean {
  if (!strategy) return false
  if (strategy.storage_state === 'cloud_linked') return true
  return Boolean(strategy.cloud_id)
}

/** 策略归一化后的存储状态：拿不到就按 local_only（安全默认） */
export function strategyStorageState(strategy: {
  storage_state?: StrategyStorageState | string | null
  cloud_id?: string | null
} | null | undefined): StrategyStorageState {
  return isStrategyCloudLinked(strategy) ? 'cloud_linked' : 'local_only'
}

/** 该策略的数据属于哪个来源：已转存 = 云端也有镜像，其余只在本机 */
export function dataSourceOf(strategy: {
  storage_state?: StrategyStorageState | string | null
  cloud_id?: string | null
} | null | undefined): DataSource {
  return isStrategyCloudLinked(strategy) ? 'cloud' : 'local'
}

/**
 * 云端副本的同步态（二期：版本冲突的展示面）。
 *
 * `rev` 是"上一次转存时本机端的版本号"，与当前 `version` 比较即可判断：
 * 本机改过但没再转存 → `linked_dirty`，此时界面应把"转存"变成"更新云端副本"。
 * 拿不到可比数字（老数据 rev=0 / 缺字段）时不报冲突——误报比漏报更伤信任。
 */
export function cloudSyncState(strategy: {
  storage_state?: StrategyStorageState | string | null
  cloud_id?: string | null
  rev?: number | null
  version?: number | null
} | null | undefined): CloudSyncState {
  if (!isStrategyCloudLinked(strategy)) return 'local_only'
  const linkedRev = Number(strategy?.rev ?? 0)
  const currentVersion = Number(strategy?.version ?? 0)
  if (linkedRev > 0 && currentVersion > linkedRev) return 'linked_dirty'
  return 'linked_synced'
}

/**
 * 当前会话能不能读到云端数据。
 * 单机模式零出网：即使这条策略历史转过存，也不展示云端镜像（成交流仍留在本机）。
 */
export function canReadCloud(sessionMode: SessionModeLike | string | null | undefined): boolean {
  return sessionMode === 'ONLINE'
}

/** 一组策略里已转存的 id 集合：补传白名单的唯一来源 */
export function linkedStrategyIds(strategies: Array<{
  id?: string
  storage_state?: StrategyStorageState | string | null
  cloud_id?: string | null
}> | null | undefined): string[] {
  if (!Array.isArray(strategies)) return []
  return strategies
    .filter((s) => Boolean(s?.id) && isStrategyCloudLinked(s))
    .map((s) => String(s.id))
}

/** 按来源切分列表：用于"本机 / 云端"分组展示，默认不合计 */
export function partitionBySource<T>(
  rows: T[] | null | undefined,
  sourceOf: (row: T) => DataSource
): { local: T[]; cloud: T[] } {
  const local: T[] = []
  const cloud: T[] = []
  for (const row of rows || []) {
    if (sourceOf(row) === 'cloud') cloud.push(row)
    else local.push(row)
  }
  return { local, cloud }
}

/** 补传队列里的最小结构：引擎行 + 解析后的策略归属 */
export interface OutboxGateItem {
  strategy_id?: string | null
}

export interface OutboxGateResult<T> {
  /** 可以上云：所属策略已转存 */
  pushable: T[]
  /** 只留本机：策略未转存，或根本查不到归属 */
  localOnly: T[]
}

/**
 * 补传门控：把待补传明细按"所属策略是否已转存"分成两堆。
 *
 * `linkedIds` 为空表示当前没有任何已转存策略——此时所有条目都只留本机，
 * 直接不进云端请求，这是数据域隔离的硬边界。
 */
export function gateOutboxByStrategy<T extends OutboxGateItem>(
  items: T[] | null | undefined,
  linkedIds: string[]
): OutboxGateResult<T> {
  const pushable: T[] = []
  const localOnly: T[] = []
  const linked = new Set((linkedIds || []).map((id) => String(id)))
  for (const item of items || []) {
    const sid = String(item?.strategy_id || '')
    if (sid && linked.has(sid)) pushable.push(item)
    else localOnly.push(item)
  }
  return { pushable, localOnly }
}
