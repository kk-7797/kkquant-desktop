import { ref, shallowReactive, type Ref } from 'vue'
import { getEngineLogs, type EngineLogEntry } from '@/api/modules/quant'
import { unwrapApi } from '@/utils/api-response'
import { usePolling } from '@/composables/core/usePolling'
import type { InstanceItemLike } from './useInstanceOps'

export interface UseLogDrawerReturn {
  logDrawerVisible: Ref<boolean>
  logDrawerInstance: Ref<InstanceItemLike | null>
  engineLogs: EngineLogEntry[]
  logError: Ref<string>
  logLevel: Ref<string>
  includePublicLogs: Ref<boolean>
  logContainer: Ref<HTMLElement | null>
  openLogDrawer: (inst: InstanceItemLike) => void
  closeLogDrawer: () => void
  resetEngineLogs: () => void
  loadEngineLogs: () => Promise<void>
}

/**
 * 运行日志抽屉：拉取引擎日志，按实例 ID 客户端兜底过滤，
 * 可选保留空 instance_id 的公共日志；3 秒轮询增量拉取。
 */
export function useLogDrawer(): UseLogDrawerReturn {
  const logDrawerVisible = ref(false)
  const logDrawerInstance = ref<InstanceItemLike | null>(null)
  const engineLogs = shallowReactive<EngineLogEntry[]>([])
  const logError = ref('')
  const logLevel = ref('ALL')
  const logLastId = ref(0)
  const includePublicLogs = ref(true)
  const logContainer = ref<HTMLElement | null>(null)

  async function loadEngineLogs() {
    logError.value = ''
    try {
      const currentInstId = logDrawerInstance.value?.instanceId
      const res = await getEngineLogs({
        lastId: logLastId.value || undefined,
        level: logLevel.value === 'ALL' ? undefined : logLevel.value,
        limit: 200,
        instanceId: currentInstId || undefined,
      })
      const data = unwrapApi<{ logs?: EngineLogEntry[]; latest_id?: number }>(res)
      let logs = data.logs ?? []
      if (currentInstId) {
        if (includePublicLogs.value) {
          logs = logs.filter(l => l.instance_id === currentInstId || !l.instance_id)
        } else {
          logs = logs.filter(l => l.instance_id === currentInstId)
        }
      }
      const latestId = data.latest_id ?? 0
      if (logs.length > 0) {
        engineLogs.push(...logs)
        logLastId.value = latestId || logLastId.value
      }
    } catch (e: unknown) {
      const err = e as { response?: { data?: { msg?: string } }; message?: string } | null
      logError.value = err?.response?.data?.msg || err?.message || '读取失败'
    }
  }

  const { start: startPolling, stop: stopPolling } = usePolling(loadEngineLogs, {
    intervalMs: 3_000,
    immediate: false,
  })

  function openLogDrawer(inst: InstanceItemLike) {
    logDrawerInstance.value = inst
    logDrawerVisible.value = true
    resetEngineLogs()
    startPolling()
  }

  function closeLogDrawer() {
    logDrawerVisible.value = false
    logDrawerInstance.value = null
    stopPolling()
  }

  function resetEngineLogs() {
    engineLogs.length = 0
    logLastId.value = 0
    logError.value = ''
    loadEngineLogs()
  }

  return {
    logDrawerVisible,
    logDrawerInstance,
    engineLogs,
    logError,
    logLevel,
    includePublicLogs,
    logContainer,
    openLogDrawer,
    closeLogDrawer,
    resetEngineLogs,
    loadEngineLogs,
  }
}
