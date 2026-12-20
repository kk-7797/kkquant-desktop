import { ref, shallowReactive, type Ref } from 'vue'
import { useQuantStream } from '@/composables/useQuantStream'
import { onOrderFilled } from '@/api/modules/quant-sse'
import { getInstanceTrace, type SignalTrace } from '@/api/modules/quant'
import type {

  RealtimeSignalPayload,
  OrderFilledPayload,
} from '@/types/quant-stream'
import type { InstanceItemLike } from './useInstanceOps'

export interface DrawerSignalRow {
  signalId: string
  ts: number
  action: string
  symbol: string
  price?: number
  quantity?: number
  reason?: string
  riskDecision?: string
  riskReason?: string
  fillStatus?: string
  relayOrderId?: string
  channelOrderId?: string
  fillPrice?: number
  fillQty?: number
  rejectReason?: string
}

export function fillStatusType(status?: string): 'success' | 'warning' | 'danger' | 'info' {
  switch (status) {
    case 'FILLED': return 'success'
    case 'PENDING': return 'warning'
    case 'REJECTED': return 'danger'
    default: return 'info'
  }
}

export interface UseSignalDrawerReturn {
  signalDrawerVisible: Ref<boolean>
  drawerInstance: Ref<InstanceItemLike | null>
  drawerSignals: DrawerSignalRow[]
  drawerTraces: SignalTrace[]
  drawerTraceError: Ref<string>
  traceActiveTab: Ref<'signals' | 'trace'>
  openSignalDrawer: (inst: InstanceItemLike) => Promise<void>
  reloadDrawerTrace: () => Promise<void>
  closeSignalDrawer: () => void
}

/**
 * 信号记录抽屉：按实例查看信号 + 成交回报 + 信号追踪。
 * 内部维护订阅注销函数，关闭时统一清理。
 */
export function useSignalDrawer(stream: ReturnType<typeof useQuantStream>) {
  const signalDrawerVisible = ref(false)
  const drawerInstance = ref<InstanceItemLike | null>(null)
  const drawerSignals = shallowReactive<DrawerSignalRow[]>([])
  /** 抽屉内 signalId -> 行索引 */
  const drawerSignalIndex = new Map<string, number>()
  /** 抽屉注册的成交回报注销函数 + 信号订阅注销函数 */
  const drawerCleanups: Array<() => void> = []
  /** 抽屉内信号追踪数据 */
  const drawerTraces = shallowReactive<SignalTrace[]>([])
  const drawerTraceError = ref('')
  const traceActiveTab = ref<'signals' | 'trace'>('signals')
  /**
   * 打开代次：每次 open / close 都自增。历史 trace 是异步的，返回时抽屉可能已经切换实例或关闭；
   * 用代次校验丢弃过期结果，避免 A 的 trace 写进 B 的抽屉，也避免关闭后仍注册订阅造成泄漏。
   */
  let openSeq = 0

  async function loadDrawerTrace(instanceId: string, seq: number) {
    drawerTraceError.value = ''
    try {
      const res = await getInstanceTrace(instanceId, 100)
      // 过期：await 期间用户切换了实例或关闭了抽屉，丢弃这份结果
      if (seq !== openSeq) return
      const traces = (res as any)?.data?.data || (res as any)?.data || []
      drawerTraces.splice(0, drawerTraces.length)
      if (Array.isArray(traces)) {
        drawerTraces.push(...traces)
      }
    } catch (e: unknown) {
      if (seq !== openSeq) return
      drawerTraces.splice(0, drawerTraces.length)
      const err = e as { response?: { data?: { msg?: string } }; message?: string } | null
      drawerTraceError.value = err?.response?.data?.msg || err?.message || '读取失败'
    }
  }

  async function reloadDrawerTrace() {
    const inst = drawerInstance.value
    if (!inst?.instanceId) return
    await loadDrawerTrace(inst.instanceId, openSeq)
  }

  async function openSignalDrawer(inst: InstanceItemLike) {
    const seq = ++openSeq
    drawerInstance.value = inst
    drawerSignals.splice(0, drawerSignals.length)
    drawerSignalIndex.clear()
    drawerCleanups.forEach(fn => fn())
    drawerCleanups.length = 0
    signalDrawerVisible.value = true

    if (!inst.instanceId) return
    // 加载历史追踪数据
    drawerTraces.splice(0, drawerTraces.length)
    drawerTraceError.value = ''
    await loadDrawerTrace(inst.instanceId, seq)
    // await 期间可能已 close（close 会自增 openSeq 并清空 drawerCleanups），此时不能再注册订阅，
    // 否则订阅句柄无人注销、事件仍写入已关闭的抽屉 —— 内存泄漏 + 幽灵数据
    if (seq !== openSeq) return
    // 订阅实时追踪事件
    const unsubTrace = stream.subscribeRealtimeTrace?.(inst.instanceId, (trace: SignalTrace) => {
      drawerTraces.unshift(trace)
      if (drawerTraces.length > 500) drawerTraces.pop()
    })
    if (unsubTrace) drawerCleanups.push(unsubTrace)
    // 订阅该实例的实盘信号
    const unsubSignal = stream.subscribeRealtimeSignal(inst.instanceId, (sig: RealtimeSignalPayload) => {
      const row: DrawerSignalRow = {
        signalId: sig.signalId,
        ts: sig.ts || 0,
        action: sig.action || '',
        symbol: sig.symbol || '',
        price: sig.price,
        quantity: sig.quantity,
        reason: sig.reason,
        riskDecision: sig.riskDecision,
        riskReason: sig.riskReason,
        fillStatus: sig.action === 'HOLD' ? 'HOLD'
          : sig.riskDecision === 'REJECT' ? 'REJECTED'
          : sig.riskDecision === 'MANUAL' ? 'PENDING'
          : undefined,
        rejectReason: sig.riskDecision === 'REJECT' ? sig.riskReason : undefined,
      }
      drawerSignals.unshift(row)
      if (drawerSignals.length > 200) drawerSignals.pop()
      drawerSignalIndex.clear()
      drawerSignals.forEach((s, i) => drawerSignalIndex.set(s.signalId, i))
      // 注册该信号的成交回报监听
      if (sig.action !== 'HOLD') {
        const unsubOrder = onOrderFilled(sig.signalId, (fill: OrderFilledPayload) => {
          const idx = drawerSignalIndex.get(sig.signalId)
          if (idx === undefined) return
          const target = drawerSignals[idx]
          if (target) {
            target.fillStatus = fill.status
            target.relayOrderId = fill.channelOrderId || fill.relayOrderId
            target.fillPrice = fill.fillPrice
            target.fillQty = fill.fillQty
            target.rejectReason = fill.rejectReason ?? target.rejectReason
          }
        })
        drawerCleanups.push(unsubOrder)
      }
    })
    drawerCleanups.push(unsubSignal)
  }

  function closeSignalDrawer() {
    // 自增代次，令正在 await 的 openSignalDrawer 失效（它返回后会自行放弃写入与订阅）
    openSeq++
    drawerCleanups.forEach(fn => fn())
    drawerCleanups.length = 0
    drawerSignalIndex.clear()
    drawerSignals.splice(0, drawerSignals.length)
    drawerTraces.splice(0, drawerTraces.length)
    drawerTraceError.value = ''
    drawerInstance.value = null
  }

  return {
    signalDrawerVisible,
    drawerInstance,
    drawerSignals,
    drawerTraces,
    drawerTraceError,
    traceActiveTab,
    openSignalDrawer,
    reloadDrawerTrace,
    closeSignalDrawer,
  }
}