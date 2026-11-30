/**
 * 数据能力摘要（只读，KKQ-IMP-DATA-002 §8）。
 *
 * 三个位置（设置页、工作台 chip、策略卡徽标）共用这一份状态：
 * - 只读能力矩阵，**不传 refresh、不触发探测**——探测会真打本机 FQGate，
 *   必须由用户显式点「重新探测」；
 * - 60 秒 TTL，与 KKQ-IMP-DATA-001 §13「能力矩阵不得缓存超过 60 秒」对齐；
 * - 模块级单例：多个组件同时挂载只发一次请求，后挂载的组件直接复用结果。
 */
import { computed, ref } from 'vue'
import {
  getDataCapabilities,
  type CapabilityItem,
  type CapabilityStatus,
  type DataCapabilitySummary
} from '@/api/modules/data-capability'
import { isCapabilityMissing } from '@/utils/capability-labels'

const TTL_MS = 60_000

interface Snapshot {
  at: number
  summary: DataCapabilitySummary
  capabilities: CapabilityItem[]
  gateEnabled: boolean
}

let cache: Snapshot | null = null
let inflight: Promise<void> | null = null

const summary = ref<DataCapabilitySummary | null>(null)
const capabilities = ref<CapabilityItem[]>([])
const gateEnabled = ref(false)
const error = ref('')
const loading = ref(false)

function hydrate(snapshot: Snapshot): void {
  summary.value = snapshot.summary
  capabilities.value = snapshot.capabilities
  gateEnabled.value = snapshot.gateEnabled
}

async function fetchOnce(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const res = await getDataCapabilities(false)
    const snapshot: Snapshot = {
      at: Date.now(),
      summary: res.summary,
      capabilities: res.capabilities,
      gateEnabled: Boolean(res.gateEnabled)
    }
    cache = snapshot
    hydrate(snapshot)
  } catch (e) {
    // 引擎没起来是常态（首屏、切换账户），保留上一次结果，只记错误供界面提示
    error.value = (e as Error)?.message || '读取数据能力失败'
  } finally {
    loading.value = false
    inflight = null
  }
}

/** 确保有数据：命中 60 秒缓存就直接返回，否则拉一次（并发调用共享同一个请求）。 */
async function ensure(force = false): Promise<void> {
  if (!force && cache && Date.now() - cache.at < TTL_MS) {
    hydrate(cache)
    return
  }
  if (inflight) return inflight
  inflight = fetchOnce()
  return inflight
}

/** 失效缓存后重取（设置页手动刷新/探测完成后调用）。 */
async function refresh(): Promise<void> {
  cache = null
  await ensure(true)
}

/** 只失效、不重取：探测已经拿到新结果时，让下一个读的人自己去拉。 */
function invalidate(): void {
  cache = null
}

const statusMap = computed(() => {
  const map = new Map<string, CapabilityStatus>()
  for (const cap of capabilities.value) map.set(cap.id, cap.status)
  return map
})

function statusOf(id: string): CapabilityStatus | undefined {
  return statusMap.value.get(id)
}

function missingOf(id: string): boolean {
  return isCapabilityMissing(statusOf(id))
}

export function useCapabilitySummary() {
  return {
    summary,
    capabilities,
    gateEnabled,
    error,
    loading,
    ensure,
    refresh,
    invalidate,
    statusOf,
    missingOf
  }
}
