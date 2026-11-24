import request from '../base'
import { getDesktopId } from './mobile-control'

/**
 * 策略运行租约（P0：同一策略同一时刻只允许一个运行方）。
 *
 * 云端后端 `/quant/run-lease`：一个策略一行，唯一索引裁决并发；acquire 对「同一持有者」
 * 幂等（重复调用=续租），release 幂等；被他人正当持有时后端返回 code=409 + 中文原因
 * （`base.ts` 的响应拦截器会把它抛成带 code 的 BusinessError，直接展示 message 即可）。
 *
 * 这里不做"本地兜底"：抢不到租约就是不允许启动——两处同时跑会变成两个撮合源各自记账，
 * 那不是"降级体验"，是账本被写坏。
 */

export type LeaseHolderKind = 'LOCAL' | 'CLOUD'

export interface RunLeaseView {
  leaseId: string
  strategyId: number
  holderKind: LeaseHolderKind | string
  holderDeviceId?: string | null
  state: 'ACTIVE' | 'RELEASED' | string
  acquiredAt?: string | null
  renewedAt?: string | null
  expiresAt?: string | null
  /** 是否仍正当有效（ACTIVE 且未过期） */
  active: boolean
  /** 距被接管还剩多少秒（服务端时钟算出） */
  remainSeconds: number
}

const ROOT = '/quant/run-lease'

/** 默认租期：桌面每 30s 续一次，90s 宽限能容忍两次丢包 */
const DEFAULT_TTL_SECONDS = 90

function unwrap<T>(resp: { data?: { data?: T } }): T {
  return (resp?.data?.data ?? null) as T
}

/** 抢运行权。成功=拿到（或续上）租约；被占用会 reject，错误信息可直接展示。 */
export async function acquireRunLease(
  strategyId: number,
  options: { holderKind?: LeaseHolderKind; deviceId?: string; ttlSeconds?: number } = {}
): Promise<RunLeaseView> {
  const holderKind = options.holderKind ?? 'LOCAL'
  const resp = await request.post(`${ROOT}/acquire`, {
    strategyId,
    holderKind,
    // 本机必须能说清是哪台机器；云端 runner 不要求
    deviceId: holderKind === 'LOCAL' ? options.deviceId || getDesktopId() : undefined,
    ttlSeconds: options.ttlSeconds ?? DEFAULT_TTL_SECONDS
  })
  return unwrap<RunLeaseView>(resp)
}

/** 续租：leaseId 必须是当前句柄，旧句柄会被 409 拒绝（避免旧进程解掉新持有者的租约）。 */
export async function renewRunLease(leaseId: string, ttlSeconds = DEFAULT_TTL_SECONDS): Promise<RunLeaseView> {
  const resp = await request.post(`${ROOT}/${encodeURIComponent(leaseId)}/renew`, { ttlSeconds })
  return unwrap<RunLeaseView>(resp)
}

/** 释放：停止运行 / 退出客户端时调用；幂等，不会因为"已经释放过"而报错。 */
export async function releaseRunLease(leaseId: string): Promise<RunLeaseView | null> {
  const resp = await request.post(`${ROOT}/${encodeURIComponent(leaseId)}/release`)
  return unwrap<RunLeaseView | null>(resp)
}

/** 查询当前归属（谁在跑、还剩多久）；无租约返回 null。 */
export async function getRunLeaseStatus(strategyId: number): Promise<RunLeaseView | null> {
  const resp = await request.get(`${ROOT}/status`, { params: { strategyId } })
  return unwrap<RunLeaseView | null>(resp)
}

/** 持有方展示名：给用户看"这个策略现在在哪儿跑"。 */
export function holderLabel(lease: RunLeaseView | null): string {
  if (!lease || !lease.active) return '无运行方'
  if (String(lease.holderKind).toUpperCase() === 'CLOUD') return '云端 runner'
  const id = lease.holderDeviceId || ''
  return id ? `本机（设备 ${id.slice(0, 8)}）` : '本机'
}
