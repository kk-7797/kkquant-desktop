/**
 * 本机策略状态上报代理。
 *
 * 手机配对远程启停功能已移除。这里只保留两条只读上报，维持 App 端
 * 「本机运行策略」列表与桌面在线状态的展示：
 * - 每 30 秒上报一次心跳（云端 90 秒无心跳判离线）；
 * - 每 60 秒上报一次本机策略快照（App 端 runtime=LOCAL 条目来源）。
 *
 * 不再拉取/执行任何远程启停意图，也不再做 Ed25519 验签。
 */
import {
  fetchLocalStrategySnapshotItems,
  reportDevicePresence,
  reportHeartbeat,
  reportStrategySnapshot,
} from '@/api/modules/mobile-control'

const HEARTBEAT_INTERVAL_MS = 30_000
const SNAPSHOT_INTERVAL_MS = 60_000

let running = false
let heartbeatTimer: ReturnType<typeof setInterval> | null = null
let snapshotTimer: ReturnType<typeof setInterval> | null = null

export function isMobileControlAgentRunning(): boolean {
  return running
}

export function startMobileControlAgent(): void {
  if (running) return
  running = true
  void beat()
  void reportSnapshot()
  heartbeatTimer = setInterval(() => void beat(), HEARTBEAT_INTERVAL_MS)
  snapshotTimer = setInterval(() => void reportSnapshot(), SNAPSHOT_INTERVAL_MS)
}

export function stopMobileControlAgent(): void {
  running = false
  if (heartbeatTimer) {
    clearInterval(heartbeatTimer)
    heartbeatTimer = null
  }
  if (snapshotTimer) {
    clearInterval(snapshotTimer)
    snapshotTimer = null
  }
}

async function beat(): Promise<void> {
  if (!running) return
  // 两条上报互相独立：任何一条失败都不影响另一条，下一周期各自重试
  await Promise.allSettled([
    reportHeartbeat().catch(() => undefined),
    // 在场心跳：让管理端「在线客户端」与实盘启动的客户端下拉看得到这台机器
    reportDevicePresence().catch(() => undefined),
  ])
}

/** 上报本机策略清单（App 端 runtime=LOCAL 条目来源）。失败不影响心跳。 */
async function reportSnapshot(): Promise<void> {
  if (!running) return
  try {
    const items = await fetchLocalStrategySnapshotItems()
    await reportStrategySnapshot(items)
  } catch {
    /* 快照上报失败下一周期重试 */
  }
}
