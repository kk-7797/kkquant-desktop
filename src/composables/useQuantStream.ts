/**
 * useQuantStream — 量化实时流 Vue 3 Composable
 *
 * 在 Vue 组件 / Pinia Store 中使用，自动管理生命周期：
 * - 组件 mount 时自动连接（可配置 autoConnect）
 * - 组件 unmount 时自动断开（removeListener）
 * - 自动处理 SSE 重连与错误
 *
 * 使用示例：
 *
 * // 基础用法（仅连接）
 * const stream = useQuantStream()
 * stream.connect()
 *
 * // 监听单个回测任务进度
 * const stream = useQuantStream({ taskId: 123 })
 * watch(stream.progress, (p) => { progressBar.value = p.progress })
 *
 * // 监听实盘实例状态
 * const stream = useQuantStream({ instanceId: 'inst-001' })
 * watch(stream.instanceOnline, (online) => { ... })
 *
 * // 主动销毁
 * stream.destroy()
 */
import { ref, shallowRef, watch, onMounted, onUnmounted, type Ref } from 'vue'
import {
  quantSseConnect,
  quantSseDisconnect,
  getQuantStreamStatus,
  onBacktestProgress,
  onBacktestSignal,
  onBacktestComplete,
  onRealtimeSignal,
  subscribeRealtimeTrace,
  subscribeRealtimeTestStatus,
  onInstanceStatus,
  onInstanceHeartbeat,
  onOrderFilled,
  onMarketBar,
  onDatasourceHealth,
  onQuantStreamError,
  onQuantStreamStatusChange,
} from '@/api/modules/quant-sse'
import type {
  QuantStreamStatus,
  BacktestProgressPayload,
  BacktestSignalPayload,
  BacktestCompletePayload,
  RealtimeSignalPayload,
  InstanceStatusPayload,
  InstanceHeartbeatPayload,
  OrderFilledPayload,
  MarketBarPayload,
  DataSourceHealthPayload,
  QuantStreamErrorPayload,
  InstanceStatus,
} from '@/types/quant-stream'
import { secureStorage } from '@/utils/storage'
import type { SignalTrace } from '@/api/modules/quant'

// ==================== options ====================

export interface UseQuantStreamOptions {
  /**
   * 是否在创建时自动建立连接（默认 true）
   */
  autoConnect?: boolean
  /**
   * 监听指定回测任务 ID（可选）
   */
  taskId?: number
  /**
   * 监听指定实盘实例 ID（可选）
   */
  instanceId?: string
  /**
   * 连接成功后的回调
   */
  onConnected?: () => void
  /**
   * 错误回调
   */
  onError?: (err: QuantStreamErrorPayload) => void
  /**
   * SSE 重连恢复回调：连接从断开/重连状态恢复为 connected 时触发，
   * 用于重新拉取断连期间遗漏的数据（信号、K 线等）
   */
  onReconnect?: () => void
}

export interface UseQuantStreamReturn {
  // ── 状态 ──────────────────────────────────────────────
  /** 连接状态（响应式） */
  status: Ref<QuantStreamStatus>
  /** 最近一次回测进度 */
  progress: Ref<BacktestProgressPayload | null>
  /** 最近一次回测信号 */
  lastSignal: Ref<BacktestSignalPayload | null>
  /** 监听任务的信号列表（自动 append） */
  signals: Ref<BacktestSignalPayload[]>
  /** 最近一次回测完成 */
  lastComplete: Ref<BacktestCompletePayload | null>
  /** 最近一次实盘信号 */
  lastRealtimeSignal: Ref<RealtimeSignalPayload | null>
  /** 最近一次实例状态变更 */
  lastInstanceStatus: Ref<InstanceStatusPayload | null>
  /** 最近一次实例心跳 */
  lastHeartbeat: Ref<InstanceHeartbeatPayload | null>
  /** 最近一次成交回报 */
  lastOrderFilled: Ref<OrderFilledPayload | null>
  /** 最近一次行情 bar */
  lastBar: Ref<MarketBarPayload | null>
  /** 最近一次数据源健康状态 */
  lastDatasourceHealth: Ref<DataSourceHealthPayload | null>
  /** 所有错误（append） */
  errors: Ref<QuantStreamErrorPayload[]>
  /** 实例在线状态（从心跳推断） */
  instanceOnline: Ref<boolean>
  /** 自动重连尝试次数（连接成功后归零） */
  reconnectAttempts: Ref<number>
  /** 最近一次收到服务端事件的时间戳（ms），用于判断"数据是否过期" */
  lastEventAt: Ref<number>

  // ── 方法 ──────────────────────────────────────────────
  /** 建立连接 */
  connect: () => void
  /**
   * 业务侧收到事件后调用，刷新"最后更新时间"
   * （手动 subscribe* 的场景必须调用，否则会被误判为数据过期）
   */
  markEvent: () => void
  /** 断开连接 */
  disconnect: () => void
  /** 强制销毁（断开连接 + 清空所有处理器） */
  destroy: () => void
  /**
   * 手动订阅回测进度（用于非固定 taskId 的动态场景）
   * 返回注销函数
   */
  subscribeProgress: (taskId: number, handler: (p: BacktestProgressPayload) => void) => () => void
  /**
   * 手动订阅回测信号
   */
  subscribeSignal: (taskId: number, handler: (p: BacktestSignalPayload) => void) => () => void
  /**
   * 手动订阅回测完成
   */
  subscribeComplete: (taskId: number, handler: (p: BacktestCompletePayload) => void) => () => void
  /**
   * 手动订阅实例信号
   */
  subscribeRealtimeSignal: (instanceId: string, handler: (p: RealtimeSignalPayload) => void) => () => void
  /**
   * 手动订阅实例状态
   */
  subscribeInstanceStatus: (instanceId: string, handler: (p: InstanceStatusPayload) => void) => () => void
  /**
   * 手动订阅实例心跳
   */
  subscribeHeartbeat: (instanceId: string, handler: (p: InstanceHeartbeatPayload) => void) => () => void
  /**
   * 手动订阅行情 bar（增量更新 K 线）
   */
  subscribeBar: (instanceId: string, handler: (p: MarketBarPayload) => void) => () => void
  subscribeRealtimeTrace: (instanceId: string, handler: (p: SignalTrace) => void) => () => void
  subscribeRealtimeTestStatus: (testId: string, handler: (status: Record<string, unknown>) => void) => () => void
}

// ==================== 实现 ====================

/** 全局流是单例，按 composable 实例计数，避免某个实例卸载时误断其他实例的连接 */
const streamOwners = new Set<symbol>()

export function useQuantStream(options: UseQuantStreamOptions = {}): UseQuantStreamReturn {
  const {
    autoConnect = true,
    taskId,
    instanceId,
    onConnected,
    onError,
    onReconnect,
  } = options

  // 每个实例独立持有连接所有权：只有最后一个所有者释放时才真正断开全局流
  const owner = Symbol('quant-stream-owner')
  let ownsConnection = false

  // ── 状态 ref ──────────────────────────────────────────
  const status = ref<QuantStreamStatus>(getQuantStreamStatus())
  const progress = ref<BacktestProgressPayload | null>(null)
  const lastSignal = ref<BacktestSignalPayload | null>(null)
  const signals = ref<BacktestSignalPayload[]>([])
  const lastComplete = ref<BacktestCompletePayload | null>(null)
  const lastRealtimeSignal = ref<RealtimeSignalPayload | null>(null)
  const lastInstanceStatus = ref<InstanceStatusPayload | null>(null)
  const lastHeartbeat = ref<InstanceHeartbeatPayload | null>(null)
  const lastOrderFilled = ref<OrderFilledPayload | null>(null)
  const lastBar = ref<MarketBarPayload | null>(null)
  const lastDatasourceHealth = ref<DataSourceHealthPayload | null>(null)
  const errors = ref<QuantStreamErrorPayload[]>([])
  const instanceOnline = ref(false)
  const reconnectAttempts = ref(0)
  const lastEventAt = ref(0)

  // ── 心跳保活：超过 30s 无心跳则判定离线 ───────────────
  let heartbeatTimer: ReturnType<typeof setInterval> | null = null
  let lastHeartbeatTs = 0

  function startHeartbeatMonitor() {
    heartbeatTimer = setInterval(() => {
      if (lastHeartbeatTs > 0 && Date.now() - lastHeartbeatTs > 30_000) {
        instanceOnline.value = false
      }
    }, 10_000)
  }

  function stopHeartbeatMonitor() {
    if (heartbeatTimer) {
      clearInterval(heartbeatTimer)
      heartbeatTimer = null
    }
  }

  // ── 清理函数列表 ────────────────────────────────────────
  const cleanupFns: Array<() => void> = []

  function registerCleanup(fn: () => void) {
    cleanupFns.push(fn)
    return fn
  }

  // ── 连接状态监听 ──────────────────────────────────────
  let prevStatus: QuantStreamStatus = status.value
  registerCleanup(
    onQuantStreamStatusChange((s) => {
      const wasDisconnected = prevStatus === 'reconnecting' || prevStatus === 'closed' || prevStatus === 'error'
      status.value = s
      if (s === 'connected') {
        reconnectAttempts.value = 0
        lastEventAt.value = Date.now()
        onConnected?.()
        if (wasDisconnected) {
          onReconnect?.()
        }
      } else if (s === 'connecting') {
        reconnectAttempts.value += 1
      }
      prevStatus = s
    })
  )

  // ── 数据源健康状态（全局广播） ──────────────────────
  registerCleanup(
    onDatasourceHealth((h) => {
      lastDatasourceHealth.value = h
    })
  )

  // ── 任务相关监听（固定 taskId 时） ──────────────────
  if (taskId !== undefined) {
    registerCleanup(
      onBacktestProgress(taskId, (p) => {
        if (isCrossTenantEvent(p)) return
        progress.value = p
      })
    )
    registerCleanup(
      onBacktestSignal(taskId, (s) => {
        if (isCrossTenantEvent(s)) return
        lastSignal.value = s
        signals.value = [...signals.value, s]
      })
    )
    registerCleanup(
      onBacktestComplete(taskId, (c) => {
        if (isCrossTenantEvent(c)) return
        lastComplete.value = c
        if (c.status === 'DONE' && progress.value) {
          progress.value = { ...progress.value, status: 'DONE', progress: 100 }
        }
      })
    )
  }

  // ── 实例相关监听（固定 instanceId 时） ──────────────
  if (instanceId !== undefined) {
    registerCleanup(
      onRealtimeSignal(instanceId, (s) => {
        if (isCrossTenantEvent(s)) return
        markEvent()
        lastRealtimeSignal.value = s
      })
    )
    registerCleanup(
      onInstanceStatus(instanceId, (s) => {
        if (isCrossTenantEvent(s)) return
        markEvent()
        lastInstanceStatus.value = s
        if (s.status === 'RUNNING' || s.status === 'INIT') {
          instanceOnline.value = true
          lastHeartbeatTs = Date.now()
        } else if (s.status === 'STOPPED' || s.status === 'ERROR') {
          instanceOnline.value = false
        }
      })
    )
    registerCleanup(
      onInstanceHeartbeat(instanceId, (h) => {
        if (isCrossTenantEvent(h)) return
        markEvent()
        lastHeartbeat.value = h
        lastHeartbeatTs = Date.now()
        instanceOnline.value = true
      })
    )
    registerCleanup(
      onOrderFilled(instanceId, (o) => {
        if (isCrossTenantEvent(o)) return
        markEvent()
        lastOrderFilled.value = o
      })
    )
    // tick 节流：50ms 内合并最新 bar，rAF 批量更新避免高频重渲染
    let pendingBar: MarketBarPayload | null = null
    let barRafScheduled = false
    let lastBarFlush = 0
    const BAR_THROTTLE_MS = 50
    registerCleanup(
      onMarketBar(instanceId, (b) => {
        if (isCrossTenantEvent(b)) return
        markEvent()
        pendingBar = b
        if (barRafScheduled) return
        barRafScheduled = true
        requestAnimationFrame(() => {
          barRafScheduled = false
          const now = Date.now()
          if (now - lastBarFlush >= BAR_THROTTLE_MS) {
            lastBarFlush = now
            lastBar.value = pendingBar
          }
        })
      })
    )
  }

  // ── 全局错误 ────────────────────────────────────────
  registerCleanup(
    onQuantStreamError((e) => {
      errors.value = [...errors.value, e]
      onError?.(e)
    })
  )

  // ── 自动连接 ────────────────────────────────────────
  if (autoConnect) {
    connect()
    startHeartbeatMonitor()
  }

  // ── 主动方法 ────────────────────────────────────────

  function connect() {
    if (!ownsConnection) {
      streamOwners.add(owner)
      ownsConnection = true
    }
    quantSseConnect()
  }

  function disconnect() {
    if (ownsConnection) {
      streamOwners.delete(owner)
      ownsConnection = false
    }
    // 仍有其他使用者时保持全局单例连接，避免误断流的订阅者
    if (streamOwners.size === 0) quantSseDisconnect()
  }

  /** 刷新"最后收到事件"时间戳（供手动 subscribe 场景调用） */
  function markEvent() {
    lastEventAt.value = Date.now()
  }

  function destroy() {
    stopHeartbeatMonitor()
    cleanupFns.forEach(fn => fn())
    cleanupFns.length = 0
    if (ownsConnection) {
      streamOwners.delete(owner)
      ownsConnection = false
      if (streamOwners.size === 0) quantSseDisconnect()
    }
  }

  // ── 动态订阅方法（供外部按需调用）──────────────────
  function subscribeProgress(taskId: number, handler: (p: BacktestProgressPayload) => void) {
    return onBacktestProgress(taskId, handler)
  }

  function subscribeSignal(taskId: number, handler: (p: BacktestSignalPayload) => void) {
    return onBacktestSignal(taskId, handler)
  }

  function subscribeComplete(taskId: number, handler: (p: BacktestCompletePayload) => void) {
    return onBacktestComplete(taskId, handler)
  }

  function subscribeRealtimeSignal(instanceId: string, handler: (p: RealtimeSignalPayload) => void) {
    return onRealtimeSignal(instanceId, handler)
  }

  function subscribeInstanceStatus(instanceId: string, handler: (p: InstanceStatusPayload) => void) {
    return onInstanceStatus(instanceId, handler)
  }

  function subscribeHeartbeat(instanceId: string, handler: (p: InstanceHeartbeatPayload) => void) {
    return onInstanceHeartbeat(instanceId, handler)
  }

  function subscribeBar(instanceId: string, handler: (p: MarketBarPayload) => void) {
    return onMarketBar(instanceId, handler)
  }

  // ── 租户切换：旧连接 close，新连接建立 ──────────────────
  function handleTenantSwitch() {
    // 租户切换必须强制重建全局连接（不能因其他所有者存在而跳过），但所有权不变
    quantSseDisconnect()
    quantSseConnect()
  }

  // ── 跨租户事件防御：payload.tenantId 与本地不一致则丢弃 ───
  function isCrossTenantEvent(payload: unknown): boolean {
    if (!payload || typeof payload !== 'object') return false
    const p = payload as { tenantId?: string }
    if (!p.tenantId) return false
    // 键名必须与 user store 落盘的 'tenant_id' 一致。
    // 原来写成 'tenantId' 永远取不到值，localTenant 恒为 'default'，
    // 于是真实租户（如 t001）推送的所有事件都会被判定成"跨租户"而丢弃。
    const localTenant = secureStorage.get('tenant_id') || 'default'
    return p.tenantId !== localTenant
  }

  onMounted(() => {
    window.addEventListener('tenant:switched', handleTenantSwitch)
  })

  // ── 组件 unmount 自动清理 ───────────────────────────
  onUnmounted(() => {
    window.removeEventListener('tenant:switched', handleTenantSwitch)
    destroy()
  })

  return {
    status,
    progress,
    lastSignal,
    signals,
    lastComplete,
    lastRealtimeSignal,
    lastInstanceStatus,
    lastHeartbeat,
    lastOrderFilled,
    lastBar,
    lastDatasourceHealth,
    errors,
    instanceOnline,
    reconnectAttempts,
    lastEventAt,
    connect,
    disconnect,
    destroy,
    markEvent,
    subscribeProgress,
    subscribeSignal,
    subscribeComplete,
    subscribeRealtimeSignal,
    subscribeRealtimeTrace,
    subscribeRealtimeTestStatus,
    subscribeInstanceStatus,
    subscribeHeartbeat,
    subscribeBar,
  }
}

// ==================== 辅助：状态文本与颜色 ====================

export const INSTANCE_STATUS_TEXT: Record<InstanceStatus, string> = {
  INIT: '初始化',
  RUNNING: '运行中',
  STOPPED: '已停止',
  ERROR: '异常',
  PAUSED: '已暂停',
}

export const INSTANCE_STATUS_TYPE: Record<InstanceStatus, string> = {
  INIT: 'info',
  RUNNING: 'success',
  STOPPED: 'default',
  ERROR: 'danger',
  PAUSED: 'warning',
}
