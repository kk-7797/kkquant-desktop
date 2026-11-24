import { renewRunLease, releaseRunLease, type RunLeaseView } from '@/api/modules/run-lease'

/**
 * 运行租约续租器（客户端侧）。
 *
 * 为什么需要它：本机跑策略时，云端随时可能接管——租约一旦停止续期（30s 心跳丢了、
 * 用户把窗口关了、进程被杀），TTL 到点就变无主，50 秒后另一方就能启动同一策略，
 * 于是两个撮合源各自记账。所以只要本机还有一个运行中的策略持有租约，就必须持续续期。
 *
 * 规则：
 *  - 以「本机 runId」为键（一个 run 一份租约），key 与续租对象解耦，页面切走后仍能续；
 *  - 续租失败（409=被接管 / 网络失败）不静默：调用方可注册 onLeaseLost 弹告警；
 *    409 直接停止续租（再续只会一直报错），网络失败保留条目下个周期重试；
 *  - release 幂等，停止运行 / 退出时调用；调用方负责判断"是否在线模式"。
 */

const RENEW_INTERVAL_MS = 30_000

interface TrackedLease {
  strategyId: number
  lease: RunLeaseView
  /** 已被接管/失效：不再续期，只等释放 */
  lost?: boolean
}

const tracked = new Map<string, TrackedLease>()
let timer: ReturnType<typeof setInterval> | null = null

type LeaseLostHandler = (info: { key: string; strategyId: number; reason: string }) => void
const lostHandlers: LeaseLostHandler[] = []

/** 注册"租约丢失"回调（被他人接管 / 续租失败），由 UI 层挂一次即可。 */
export function onRunLeaseLost(handler: LeaseLostHandler): () => void {
  lostHandlers.push(handler)
  return () => {
    const i = lostHandlers.indexOf(handler)
    if (i >= 0) lostHandlers.splice(i, 1)
  }
}

function emitLost(key: string, strategyId: number, reason: string) {
  for (const h of lostHandlers) {
    try {
      h({ key, strategyId, reason })
    } catch {
      /* 回调异常不能影响续租循环 */
    }
  }
}

/** 开始追踪一份租约（启动成功后调用）。 */
export function trackRunLease(key: string, strategyId: number, lease: RunLeaseView) {
  tracked.set(key, { strategyId, lease, lost: false })
  ensureTimer()
}

/** 是否正持有租约（用于停止时判断要不要 release）。 */
export function hasRunLease(key: string): boolean {
  return tracked.has(key)
}

/**
 * 停止追踪并（默认）释放。
 * @param release 是否调用后端释放；本机 run 正常停止传 true，进程崩溃场景不需要
 */
export async function untrackRunLease(key: string, release = true): Promise<void> {
  const item = tracked.get(key)
  tracked.delete(key)
  if (tracked.size === 0) stopTimer()
  if (!item || !release || item.lost) return
  try {
    await releaseRunLease(item.lease.leaseId)
  } catch {
    // 释放失败不影响用户操作：TTL 到点自然失效，最多空窗一个 TTL
  }
}

/** 一次性释放全部（退出客户端前调用）。 */
export async function releaseAllRunLeases(): Promise<void> {
  const items = Array.from(tracked.keys())
  await Promise.all(items.map((k) => untrackRunLease(k, true)))
}

function ensureTimer() {
  if (timer) return
  timer = setInterval(() => {
    void renewAll()
  }, RENEW_INTERVAL_MS)
}

function stopTimer() {
  if (!timer) return
  clearInterval(timer)
  timer = null
}

async function renewAll() {
  for (const [key, item] of tracked) {
    if (item.lost) continue
    try {
      const fresh = await renewRunLease(item.lease.leaseId)
      item.lease = fresh
    } catch (e) {
      const code = (e as { code?: number | string }).code
      const msg = (e as Error)?.message || '续租失败'
      if (code === 409 || code === 401) {
        // 被接管 / 登录失效：继续续期没有意义，标记失效并通知
        item.lost = true
        emitLost(key, item.strategyId, msg)
      }
      // 网络失败：保留条目，下个周期再试（单次抖动不该让运行权丢掉）
    }
  }
}

/** 测试/登出用：清空状态，不调用后端。 */
export function resetRunLeases() {
  tracked.clear()
  stopTimer()
}
