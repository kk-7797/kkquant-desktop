/**
 * 量化交易实时流 SSE 连接管理
 *
 * fetch-based SSE（替代 EventSource）：
 * - Tauri 环境走 Rust 侧 HTTP（tauri-plugin-http），无 CORS 限制，
 *   生产构建可直连用户配置的网关地址
 * - Token 通过标准 Authorization header 传递（Sa-Token is-read-header=true），
 *   不再拼进 URL query，避免 token 泄露到网关/代理访问日志
 *
 * 使用方式：
 *   import { useQuantStream } from '@/composables/useQuantStream'
 *   const stream = useQuantStream()
 *   stream.connect()
 *   stream.onBacktestProgress(taskId, (payload) => { ... })
 *   stream.onRealtimeSignal(instanceId, (payload) => { ... })
 *   stream.onInstanceStatus(instanceId, (payload) => { ... })
 *   // 组件卸载时
 *   stream.destroy()
 */

import { useUserStore } from '@/stores/user'
import { secureStorage } from '@/utils/storage'
import { getApiBaseUrl, platformStreamFetch } from '@/config/server'
import {
  QUANT_EVENT_TYPES,
  type QuantStreamStatus,
  type BacktestProgressPayload,
  type BacktestSignalPayload,
  type BacktestCompletePayload,
  type RealtimeSignalPayload,
  type InstanceStatusPayload,
  type InstanceHeartbeatPayload,
  type OrderFilledPayload,
  type MarketBarPayload,
  type DataSourceHealthPayload,
  type QuantStreamErrorPayload,
} from '@/types/quant-stream'

import type { SignalTrace } from '@/api/modules/quant'

// ==================== 内部状态 ====================

/** 当前连接的 AbortController（fetch-based SSE） */
let controller: AbortController | null = null

/** 连接状态 */
let streamStatus: QuantStreamStatus = 'idle'

/** 重连相关（M3 T3-2：指数退避） */
let reconnectTimer: ReturnType<typeof setTimeout> | null = null
const MAX_RECONNECT_ATTEMPTS = 8
let reconnectAttempts = 0

/** M3 T3-2：消息序号（后端为每条 JSON 消息注入 seq，用于丢弃重复/乱序消息） */
let lastSeq = 0

/** M3 T3-2：最后一次收到任何消息的时间戳（含心跳），用于断流看门狗 */
let lastAnyMsgTs = 0

/** M3 T3-2：心跳看门狗定时器 */
let hbWatchdogTimer: ReturnType<typeof setInterval> | null = null

/** M3 T3-2：SSE 连接级心跳超时（45s 无任何消息强制重连） */
const HEARTBEAT_TIMEOUT_MS = 45_000

/** M3 T3-2：指数退避延迟（1s → 2s → 4s → ... 上限 30s） */
function reconnectDelayMs(): number {
  return Math.min(1000 * 2 ** reconnectAttempts, 30_000)
}

/** M3 T3-2：消息序号守卫 —— 返回 true 表示应丢弃（重复/乱序） */
function isStaleEvent(data: unknown): boolean {
  if (data && typeof data === 'object' && typeof (data as { seq?: unknown }).seq === 'number') {
    const seq = (data as { seq: number }).seq
    if (seq <= lastSeq) {
      console.warn(`[QuantSSE] 丢弃乱序/重复消息 seq=${seq} (last=${lastSeq})`)
      return true
    }
    lastSeq = seq
  }
  lastAnyMsgTs = Date.now()
  return false
}

/** M3 T3-2：断流看门狗 —— 连接正常但长时间无消息则强制重连 */
function startWatchdog() {
  stopWatchdog()
  hbWatchdogTimer = setInterval(() => {
    if (streamStatus !== 'connected') return
    if (lastAnyMsgTs > 0 && Date.now() - lastAnyMsgTs > HEARTBEAT_TIMEOUT_MS) {
      console.warn(`[QuantSSE] 已 ${HEARTBEAT_TIMEOUT_MS / 1000}s 无任何消息，判定断流，强制重连`)
      lastAnyMsgTs = 0
      scheduleReconnect()
    }
  }, 15_000)
}

function stopWatchdog() {
  if (hbWatchdogTimer) {
    clearInterval(hbWatchdogTimer)
    hbWatchdogTimer = null
  }
}

/** M3 T3-2：统一重连调度（指数退避，到达上限转 error） */
function scheduleReconnect() {
  if (streamStatus === 'closed') return
  if (reconnectTimer) clearTimeout(reconnectTimer)
  reconnectAttempts++
  if (reconnectAttempts >= MAX_RECONNECT_ATTEMPTS) {
    console.error('[QuantSSE] 重连次数已达上限，停止重连')
    setStatus('error')
    return
  }
  setStatus('reconnecting')
  const delay = reconnectDelayMs()
  console.warn(`[QuantSSE] 连接异常，${(delay / 1000).toFixed(1)}s 后重连...（第 ${reconnectAttempts} 次）`)
  reconnectTimer = setTimeout(() => {
    controller?.abort()
    controller = null
    doConnect()
  }, delay)
}

// ==================== 回调注册表 ====================

type ProgressHandler = BacktestProgressPayload & { taskId: number }
type SignalHandler = BacktestSignalPayload & { taskId: number }
type RealtimeSignalHdr = RealtimeSignalPayload & { instanceId: string }
type InstanceStatusHdr = InstanceStatusPayload & { instanceId: string }
type InstanceHeartbeatHdr = InstanceHeartbeatPayload & { instanceId: string }
type OrderFilledHdr = OrderFilledPayload & { signalId: string }

type GenericHandler = (payload: unknown) => void

let _subTokenSeq = 0
function nextSubToken(): number { return ++_subTokenSeq }

// 回测进度：taskId -> handler[]
const progressHandlers = new Map<number, Set<(p: BacktestProgressPayload) => void>>()
// 回测信号：taskId -> handler[]
const backtestSignalHandlers = new Map<number, Set<(p: BacktestSignalPayload) => void>>()
// 实盘信号：instanceId -> handler[]
const realtimeSignalHandlers = new Map<string, Set<(p: RealtimeSignalPayload) => void>>()
// 实例状态：instanceId -> handler[]
const instanceStatusHandlers = new Map<string, Set<(p: InstanceStatusPayload) => void>>()
// 实例心跳：instanceId -> handler[]
const heartbeatHandlers = new Map<string, Set<(p: InstanceHeartbeatPayload) => void>>()
// 成交回报：signalId -> handler[]
const orderFilledHandlers = new Map<string, Set<(p: OrderFilledPayload) => void>>()
// 行情 bar：instanceId -> handler[]
const marketBarHandlers = new Map<string, Set<(p: MarketBarPayload) => void>>()
// 数据源健康状态（全局广播）
const datasourceHealthHandlers = new Set<(p: DataSourceHealthPayload) => void>()
// 信号追踪：instanceId -> handler[]
const traceHandlers = new Map<string, Set<(p: SignalTrace) => void>>()
const testStatusHandlers = new Map<string, Map<number, (status: Record<string, unknown>) => void>>()
// 回测完成：taskId -> handler[]
const completeHandlers = new Map<number, Set<(p: BacktestCompletePayload) => void>>()
// 全局错误
const errorHandlers = new Set<(p: QuantStreamErrorPayload) => void>()
// 全局连接状态变更
const statusChangeHandlers = new Set<(s: QuantStreamStatus) => void>()

// ==================== Token ====================

function getToken(): string | null {
  try {
    return useUserStore().token || null
  } catch {
    // pinia 尚未激活时兜底直读（key 与 user store 写入一致）
    return secureStorage.get('token') || null
  }
}

function buildConnectUrl(): string {
  return `${getApiBaseUrl()}/quant/stream/connect`
}

// ==================== 状态通知 ====================

function setStatus(s: QuantStreamStatus) {
  streamStatus = s
  statusChangeHandlers.forEach(cb => cb(s))
}

// ==================== 事件分发 ====================

function dispatchProgress(data: BacktestProgressPayload & { taskId?: number }) {
  const {taskId} = data
  if (!taskId) return
  progressHandlers.get(taskId)?.forEach(cb => cb(data))
}

function dispatchBacktestSignal(data: BacktestSignalPayload & { taskId?: number }) {
  const {taskId} = data
  if (!taskId) return
  backtestSignalHandlers.get(taskId)?.forEach(cb => cb(data))
}

function dispatchRealtimeSignal(data: RealtimeSignalPayload & { instanceId?: string }) {
  const {instanceId} = data
  if (!instanceId) return
  realtimeSignalHandlers.get(instanceId)?.forEach(cb => cb(data))
}

function dispatchRealtimeTrace(data: SignalTrace & { instanceId?: string }) {
  const {instanceId} = data
  if (!instanceId) return
  traceHandlers.get(instanceId)?.forEach(cb => cb(data))
}

function dispatchInstanceStatus(data: InstanceStatusPayload & { instanceId?: string }) {
  const {instanceId} = data
  if (!instanceId) return
  instanceStatusHandlers.get(instanceId)?.forEach(cb => cb(data))
}

function dispatchRealtimeTestStatus(testId: string, data: Record<string, unknown>) {
  if (!testId) return
  testStatusHandlers.get(testId)?.forEach(cb => cb(data))
}

function dispatchHeartbeat(data: InstanceHeartbeatPayload & { instanceId?: string }) {
  const {instanceId} = data
  if (!instanceId) return
  heartbeatHandlers.get(instanceId)?.forEach(cb => cb(data))
}

function dispatchOrderFilled(data: OrderFilledPayload & { signalId?: string }) {
  const {signalId} = data
  if (!signalId) return
  orderFilledHandlers.get(signalId)?.forEach(cb => cb(data))
}

function dispatchMarketBar(data: MarketBarPayload & { instanceId?: string }) {
  const {instanceId} = data
  if (!instanceId) return
  marketBarHandlers.get(instanceId)?.forEach(cb => cb(data))
}

function dispatchDatasourceHealth(data: DataSourceHealthPayload) {
  datasourceHealthHandlers.forEach(cb => cb(data))
}

function dispatchComplete(data: BacktestCompletePayload & { taskId?: number }) {
  const {taskId} = data
  if (!taskId) return
  completeHandlers.get(taskId)?.forEach(cb => cb(data))
}

// ==================== SSE 连接建立 ====================

async function doConnect(): Promise<void> {
  if (controller) {
    controller.abort()
    controller = null
  }

  // 单机模式零出网：实时流走云端网关，这里直接不建连。
  // 只靠下面的"无 token 不连"兜底不够——刚从在线切到单机时 token 可能还没
  // 被清干净，重连定时器也会沿用它继续打云端。
  if (useUserStore().isStandalone) {
    console.info('[QuantSSE] 单机模式不连接云端实时流（零出网）')
    setStatus('closed')
    return
  }

  setStatus('connecting')

  const token = getToken()
  if (!token) {
    console.warn('[QuantSSE] 未登录，无 Token，无法建立 SSE 连接')
    setStatus('error')
    return
  }

  const conn = new AbortController()
  controller = conn

  try {
    // fetch-based SSE：Authorization 走标准 header（Sa-Token is-read-header=true）
    // 非回环网关在桌面端会走 Rust 受控流式命令（platformStreamFetch 内部决定）
    const resp = await platformStreamFetch(buildConnectUrl(), {
      method: 'GET',
      headers: {
        Authorization: `Bearer ${token}`,
        'X-Client-Type': 'desktop'
      },
      signal: conn.signal
    })

    if (resp.status === 401 || resp.status === 403) {
      // token 过期/无权限：这条流不退避重连，否则每 30s 撞一次 401 而界面永远"连接中"。
      // 交给统一登出流程（与 axios 侧 401 同一套 expireLogin），重新登录后重新建流。
      console.warn('[QuantSSE] 鉴权失败，停止重连并标记登录失效')
      setStatus('error')
      stopWatchdog()
      useUserStore().expireLogin()
      return
    }

    if (!resp.ok || !resp.body) {
      throw new Error(`SSE 连接失败：HTTP ${resp.status}`)
    }

    await readSseStream(resp.body, conn)
  } catch (e) {
    if (conn.signal.aborted) return // 主动关闭，不重连
    console.warn('[QuantSSE] 连接中断：', e)
    stopWatchdog()
    scheduleReconnect()
  }
}

/**
 * 消费 SSE 响应流，按空行分帧后分发事件
 */
async function readSseStream(body: ReadableStream<Uint8Array>, conn: AbortController): Promise<void> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      let sep: number
      while ((sep = buffer.indexOf('\n\n')) >= 0) {
        const frame = buffer.slice(0, sep)
        buffer = buffer.slice(sep + 2)
        handleSseFrame(frame)
      }
    }
    // 服务端正常关闭流 → 触发重连
    if (!conn.signal.aborted && streamStatus !== 'closed') {
      stopWatchdog()
      scheduleReconnect()
    }
  } finally {
    try { reader.releaseLock() } catch { /* 已释放则忽略 */ }
  }
}

/**
 * 解析单帧 SSE（event: / data: 字段）并分发
 */
function handleSseFrame(frame: string): void {
  let eventName = ''
  let data = ''
  for (const line of frame.split('\n')) {
    if (line.startsWith('event:')) eventName = line.slice(6).trim()
    else if (line.startsWith('data:')) data += line.slice(5).replace(/^ /, '')
  }
  if (!eventName) return
  const handler = SSE_EVENT_HANDLERS[eventName]
  if (!handler) return
  let payload: unknown = {}
  if (data) {
    try {
      payload = JSON.parse(data)
    } catch (err) {
      console.warn(`[QuantSSE] 解析 ${eventName} 事件失败:`, err)
      return
    }
  }
  try {
    handler(payload)
  } catch (err) {
    console.warn(`[QuantSSE] 处理 ${eventName} 事件失败:`, err)
  }
}

// ==================== SSE 事件分发表 ====================

/**
 * 事件名 → 处理函数（与后端 SSE 事件、前端 QUANT_EVENT_TYPES 契约一致）
 */
const SSE_EVENT_HANDLERS: Record<string, (data: any) => void> = {
  [QUANT_EVENT_TYPES.CONNECTED]: () => {
    reconnectAttempts = 0
    lastSeq = 0
    lastAnyMsgTs = Date.now()
    setStatus('connected')
    startWatchdog()
  },

  [QUANT_EVENT_TYPES.BACKTEST_PROGRESS]: (data) => {
    if (isStaleEvent(data)) return
    dispatchProgress(data)
  },

  [QUANT_EVENT_TYPES.BACKTEST_SIGNAL]: (data) => {
    if (isStaleEvent(data)) return
    dispatchBacktestSignal(data)
    // 同时广播给全局（用于信号监控页）
    realtimeSignalHandlers.get('__global__')?.forEach(cb => cb(data as unknown as RealtimeSignalPayload))
  },

  [QUANT_EVENT_TYPES.BACKTEST_COMPLETE]: (data) => {
    if (isStaleEvent(data)) return
    dispatchComplete(data)
  },

  [QUANT_EVENT_TYPES.BACKTEST_ERROR]: (data) => {
    if (isStaleEvent(data)) return
    errorHandlers.forEach(cb => cb(data))
    const { taskId } = (data as { taskId?: number })
    if (taskId) {
      progressHandlers.get(taskId)?.forEach(cb =>
        cb({ taskId, status: 'FAILED', processed: 0, total: 0, progress: 0, message: data.message } as unknown as BacktestProgressPayload)
      )
    }
  },

  [QUANT_EVENT_TYPES.REALTIME_SIGNAL]: (data) => {
    if (isStaleEvent(data)) return
    dispatchRealtimeSignal(data)
  },

  [QUANT_EVENT_TYPES.INSTANCE_STATUS]: (data) => {
    if (isStaleEvent(data)) return
    dispatchInstanceStatus(data)
  },

  [QUANT_EVENT_TYPES.INSTANCE_HEARTBEAT]: (data) => {
    if (isStaleEvent(data)) return
    dispatchHeartbeat(data)
  },

  [QUANT_EVENT_TYPES.REALTIMETEST_STATUS]: (data) => {
    dispatchRealtimeTestStatus(data.testId || data.instanceId || '', data)
  },

  [QUANT_EVENT_TYPES.REALTIME_TRACE]: (data) => {
    dispatchRealtimeTrace(data)
  },

  [QUANT_EVENT_TYPES.ORDER_FILLED]: (data) => {
    if (isStaleEvent(data)) return
    dispatchOrderFilled(data)
  },

  [QUANT_EVENT_TYPES.ORDER_REJECTED]: (data) => {
    if (isStaleEvent(data)) return
    dispatchOrderFilled(data)
  },

  [QUANT_EVENT_TYPES.MARKET_BAR]: (data) => {
    if (isStaleEvent(data)) return
    dispatchMarketBar(data)
  },

  [QUANT_EVENT_TYPES.DATASOURCE_HEALTH]: (data) => {
    if (isStaleEvent(data)) return
    dispatchDatasourceHealth(data)
  },

  [QUANT_EVENT_TYPES.ERROR]: (data) => {
    if (isStaleEvent(data)) return
    errorHandlers.forEach(cb => cb(data))
  },

  [QUANT_EVENT_TYPES.HEARTBEAT]: (data) => {
    isStaleEvent(data) // 心跳也计入序号与活性
  }
}

// ==================== 公开 API ====================

/**
 * 建立量化 SSE 连接（幂等：已连接/连接中则直接返回）
 */
export function quantSseConnect(): void {
  if (streamStatus === 'connected' || streamStatus === 'connecting') {
    return
  }
  // 主动连接（含租户切换后的重建）必须重置退避预算：
  // quantSseDisconnect() 会把 reconnectAttempts 钉到上限以阻止自动重连，
  // 若不在这里清零，下一次主动连接的首次失败会立刻进入 error 且不再重试。
  if (reconnectTimer) {
    clearTimeout(reconnectTimer)
    reconnectTimer = null
  }
  reconnectAttempts = 0
  doConnect()
}

/**
 * 主动关闭 SSE 连接
 */
export function quantSseDisconnect() {
  if (reconnectTimer) {
    clearTimeout(reconnectTimer)
    reconnectTimer = null
  }
  stopWatchdog()
  reconnectAttempts = MAX_RECONNECT_ATTEMPTS  // 阻止自动重连
  controller?.abort()
  controller = null
  lastSeq = 0
  lastAnyMsgTs = 0
  setStatus('closed')
}

/**
 * 获取当前连接状态
 */
export function getQuantStreamStatus(): QuantStreamStatus {
  return streamStatus
}

// ==================== 事件注册 / 注销 ====================

/**
 * 监听指定回测任务的进度更新
 */
export function onBacktestProgress(taskId: number, handler: (p: BacktestProgressPayload) => void) {
  if (!progressHandlers.has(taskId)) {
    progressHandlers.set(taskId, new Set())
  }
  progressHandlers.get(taskId)!.add(handler)
  return () => progressHandlers.get(taskId)?.delete(handler)  // 返回注销函数
}

/**
 * 监听指定回测任务的实时信号
 */
export function onBacktestSignal(taskId: number, handler: (p: BacktestSignalPayload) => void) {
  if (!backtestSignalHandlers.has(taskId)) {
    backtestSignalHandlers.set(taskId, new Set())
  }
  backtestSignalHandlers.get(taskId)!.add(handler)
  return () => backtestSignalHandlers.get(taskId)?.delete(handler)
}

/**
 * 监听指定回测任务的完成事件
 */
export function onBacktestComplete(taskId: number, handler: (p: BacktestCompletePayload) => void) {
  if (!completeHandlers.has(taskId)) {
    completeHandlers.set(taskId, new Set())
  }
  completeHandlers.get(taskId)!.add(handler)
  return () => completeHandlers.get(taskId)?.delete(handler)
}

/**
 * 监听指定实盘实例的信号
 * instanceId='__global__' 监听所有实盘信号（用于信号监控页）
 */
export function onRealtimeSignal(instanceId: string, handler: (p: RealtimeSignalPayload) => void) {
  if (!realtimeSignalHandlers.has(instanceId)) {
    realtimeSignalHandlers.set(instanceId, new Set())
  }
  realtimeSignalHandlers.get(instanceId)!.add(handler)
  return () => realtimeSignalHandlers.get(instanceId)?.delete(handler)
}

/**
 * 监听指定实盘实例的信号追踪事件
 */
export function subscribeRealtimeTrace(instanceId: string, handler: (p: SignalTrace) => void) {
  if (!traceHandlers.has(instanceId)) {
    traceHandlers.set(instanceId, new Set())
  }
  traceHandlers.get(instanceId)!.add(handler)
  return () => traceHandlers.get(instanceId)?.delete(handler)
}

/**
 * 监听指定实盘实例的状态变更
 */
export function onInstanceStatus(instanceId: string, handler: (p: InstanceStatusPayload) => void) {
  if (!instanceStatusHandlers.has(instanceId)) {
    instanceStatusHandlers.set(instanceId, new Set())
  }
  instanceStatusHandlers.get(instanceId)!.add(handler)
  return () => instanceStatusHandlers.get(instanceId)?.delete(handler)
}

/**
 * 监听指定实盘实例的心跳
 */
export function onInstanceHeartbeat(instanceId: string, handler: (p: InstanceHeartbeatPayload) => void) {
  if (!heartbeatHandlers.has(instanceId)) {
    heartbeatHandlers.set(instanceId, new Set())
  }
  heartbeatHandlers.get(instanceId)!.add(handler)
  return () => heartbeatHandlers.get(instanceId)?.delete(handler)
}

/**
 * 监听指定信号的成交回报（幂等去重展示用）
 */
export function onOrderFilled(signalId: string, handler: (p: OrderFilledPayload) => void) {
  if (!orderFilledHandlers.has(signalId)) {
    orderFilledHandlers.set(signalId, new Set())
  }
  orderFilledHandlers.get(signalId)!.add(handler)
  return () => orderFilledHandlers.get(signalId)?.delete(handler)
}

/**
 * 监听指定实例的行情 bar 推送（增量更新 K 线）
 */
export function onMarketBar(instanceId: string, handler: (p: MarketBarPayload) => void) {
  if (!marketBarHandlers.has(instanceId)) {
    marketBarHandlers.set(instanceId, new Set())
  }
  marketBarHandlers.get(instanceId)!.add(handler)
  return () => marketBarHandlers.get(instanceId)?.delete(handler)
}

/**
 * 监听数据源健康状态变更（全局广播）
 */
export function onDatasourceHealth(handler: (p: DataSourceHealthPayload) => void) {
  datasourceHealthHandlers.add(handler)
  return () => datasourceHealthHandlers.delete(handler)
}

/**
 * 全局错误监听
 */
export function onQuantStreamError(handler: (p: QuantStreamErrorPayload) => void) {
  errorHandlers.add(handler)
  return () => errorHandlers.delete(handler)
}

/**
 * 连接状态变更监听
 */
export function onQuantStreamStatusChange(handler: (s: QuantStreamStatus) => void) {
  statusChangeHandlers.add(handler)
  // 立即通知当前状态
  handler(streamStatus)
  return () => statusChangeHandlers.delete(handler)
}

// ==================== 清除所有处理器 ====================

/**
 * 清空所有已注册的处理函数（用于全局清理）
 */

/** 订阅实盘测试会话状态变化 */
export function subscribeRealtimeTestStatus(testId: string, handler: (status: Record<string, unknown>) => void): () => void {
  if (!testId) return () => {}
  let map = testStatusHandlers.get(testId)
  if (!map) {
    map = new Map()
    testStatusHandlers.set(testId, map)
  }
  const token = nextSubToken()
  map.set(token, handler)
  quantSseConnect()
  return () => map!.delete(token)
}

export function clearAllQuantHandlers() {
  progressHandlers.forEach(s => s.clear())
  backtestSignalHandlers.forEach(s => s.clear())
  completeHandlers.forEach(s => s.clear())
  realtimeSignalHandlers.forEach(s => s.clear())
  instanceStatusHandlers.forEach(s => s.clear())
  heartbeatHandlers.forEach(s => s.clear())
  orderFilledHandlers.forEach(s => s.clear())
  traceHandlers.forEach(s => s.clear())
  testStatusHandlers.forEach(s => s.clear())
  marketBarHandlers.forEach(s => s.clear())

  datasourceHealthHandlers.clear()
  errorHandlers.clear()
  // 保留 statusChangeHandlers（全局状态监听）
}
