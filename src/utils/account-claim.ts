/**
 * P0-2 账户唯一键映射：本机 slot ↔ 云端 quant_account.id
 *
 * 为什么要有这层缓存：
 *   云端账户台账是唯一权威，本机引擎的 slot 只是执行句柄。同一个券商账号
 *   (broker + account_no + slot) 在云端只应该有一行，客户端需要记住"本机 slot 2
 *   对应云端账户 ACC-LIVE-…（id=7）"，否则每次展示都要重新 ensure，也没法在
 *   成交补传时告诉云端"这笔是哪个账户的"。
 *
 * 为什么不存云端：本机 slot 是设备本地概念（换机器就没有 slot 2 了），
 * 存云端反而制造第二真源。这里只是本机索引，丢了可以随时重新 ensure 拿回来。
 */
import type { EnsureAccountResult } from '@/api/modules/quantAccount'

const STORAGE_KEY = 'kk.account.slotCloudMap'

export interface SlotCloudLink {
  cloudAccountId: number
  /** 云端内部账户编号（ACC-…），用于展示与对账 */
  accountNo?: string
  /** 券商账号掩码 ****后4位 */
  masked?: string
  brokerSlot?: string
  name?: string
  at: number
}

type SlotCloudMap = Record<string, SlotCloudLink>

export function readSlotCloudMap(): SlotCloudMap {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw) as SlotCloudMap
    return parsed && typeof parsed === 'object' ? parsed : {}
  } catch {
    return {}
  }
}

export function writeSlotCloudMap(map: SlotCloudMap): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(map))
  } catch {
    // localStorage 满了/被禁用：映射只是本机索引，丢了可以重新 ensure，不阻断业务
  }
}

/** 某个本机 slot 已映射到哪个云端账户 */
export function linkOfSlot(slot: number | string | undefined): SlotCloudLink | null {
  if (slot === undefined || slot === null || slot === '') return null
  return readSlotCloudMap()[String(slot)] ?? null
}

/** 删掉某个本机 slot 的映射：本机账户删掉后，云端那行不应再显示这个 slot 徽标 */
export function dropSlotLink(slot: number | string): void {
  const map = readSlotCloudMap()
  if (map[String(slot)]) {
    delete map[String(slot)]
    writeSlotCloudMap(map)
  }
}

/** 某个云端账户对应本机哪个 slot（反查，用于表格展示） */export function slotOfCloudAccount(cloudAccountId: number | undefined): SlotCloudLink & { slot: number } | null {
  if (!cloudAccountId) return null
  const map = readSlotCloudMap()
  for (const [slot, link] of Object.entries(map)) {
    if (link?.cloudAccountId === cloudAccountId) return { ...link, slot: Number(slot) }
  }
  return null
}

function remember(slot: number | string, result: EnsureAccountResult, fallbackName?: string): SlotCloudLink {
  const link: SlotCloudLink = {
    cloudAccountId: result.accountId,
    accountNo: result.accountNo,
    masked: result.brokerAccountMasked,
    brokerSlot: result.brokerSlot,
    name: result.accountName || fallbackName,
    at: Date.now()
  }
  const map = readSlotCloudMap()
  map[String(slot)] = link
  writeSlotCloudMap(map)
  return link
}

/**
 * 把一个本机账户认领到云端（ensure）。
 *
 * 没有券商账号时直接跳过——没有身份就没有唯一键，硬建户只会再造一个"两边各建户"。
 */
export async function claimLocalAccountToCloud(local: {
  slot: number
  name?: string
  broker?: string
  account_no?: string
  capital?: number
}, opts?: { accountType?: 'SIM' | 'LIVE'; originClientId?: string }): Promise<SlotCloudLink | null> {
  const broker = (local.broker || '').trim()
  const accountNo = (local.account_no || '').trim()
  if (!broker || !accountNo) return null

  // 本机 capital 是"预算额度"，不是真实入金：作为首次建账期初资金入账一次，
  // 之后金额以云端台账/对账为准，客户端不再逐笔改云端余额。
  const capital = Number(local.capital ?? 0)
  // 按需加载云端请求层：本模块会被单机补传链路（local.ts）引用，
  // 静态 import 会把网关 axios 拖进单机模式的导入图，破坏"单机零出网"的约束。
  const { quantAccountApi } = await import('@/api/modules/quantAccount')
  const result = await quantAccountApi.ensure({
    broker,
    accountNo,
    slot: String(local.slot),
    accountName: local.name,
    // 本机真正下单用的是券商通道，台账按实盘账户记；模拟账户由云端 SIM 账户承载
    accountType: opts?.accountType ?? 'LIVE',
    channel: broker,
    initialCapital: capital > 0 ? capital : undefined,
    originKind: 'LOCAL',
    originClientId: opts?.originClientId
  })
  return remember(local.slot, result, local.name)
}

/**
 * 批量认领：并发跑，单条失败不影响其他条（返回成功的 slot 列表）。
 * 用于账户页打开时把本机已有账户一次性对齐到云端台账。
 */
export async function claimAllLocalAccounts(
  accounts: Array<{ slot: number; name?: string; broker?: string; account_no?: string; capital?: number }>,
  opts?: { accountType?: 'SIM' | 'LIVE'; originClientId?: string }
): Promise<{ claimed: number[]; failed: number[] }> {
  const claimed: number[] = []
  const failed: number[] = []
  await Promise.all(
    accounts.map(async (a) => {
      try {
        const link = await claimLocalAccountToCloud(a, opts)
        if (link) claimed.push(a.slot)
      } catch {
        failed.push(a.slot)
      }
    })
  )
  return { claimed, failed }
}
