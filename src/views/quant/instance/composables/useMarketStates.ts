import { ref, shallowReactive } from 'vue'
import { getInstanceStateList } from '@/api/modules/quant'

/** 行情流状态（market_state）映射文本 */
export const MARKET_STATE_TEXT: Record<string, string> = {
  streaming: '正常流式',
  silent: '静默检出',
  reconnecting: '重连中',
  degraded: '行情降级，暂停新信号',
  recovering: '恢复中（缺口补齐）',
  halted_manual: '已手动停机'
}

export interface UseMarketStatesReturn {
  marketStates: Record<string, string>
  marketStatesError: ReturnType<typeof ref<string>>
  loadMarketStates: () => Promise<void>
  marketStateText: (instanceId: string) => string
  marketStateTextClass: (instanceId: string) => string
  marketStateRowClass: (instanceId: string) => string
}

/**
 * 行情流状态管理：拉取实例状态快照（含 market_state），
 * 供卡片显示行情降级/恢复提示。
 */
export function useMarketStates(): UseMarketStatesReturn {
  const marketStates = shallowReactive<Record<string, string>>({})
  const marketStatesError = ref('')

  async function loadMarketStates() {
    marketStatesError.value = ''
    try {
      const res = await getInstanceStateList()
      const raw = res.data?.data ?? res.data
      const list = Array.isArray(raw) ? raw : (raw?.records ?? [])
      Object.keys(marketStates).forEach(k => delete marketStates[k])
      list.forEach((s: { instanceId?: string; marketState?: string }) => {
        if (s.instanceId && s.marketState) marketStates[s.instanceId] = s.marketState
      })
    } catch (e: unknown) {
      Object.keys(marketStates).forEach(k => delete marketStates[k])
      const anyErr = e as { response?: { data?: { msg?: string } }; message?: string } | null
      marketStatesError.value = anyErr?.response?.data?.msg || anyErr?.message || '读取失败'
    }
  }

  function marketStateText(instanceId: string): string {
    const s = marketStates[instanceId]
    return s ? (MARKET_STATE_TEXT[s] ?? s) : ''
  }

  function marketStateTextClass(instanceId: string): string {
    const s = marketStates[instanceId]
    if (s === 'degraded' || s === 'halted_manual') return 'error-text'
    if (s === 'recovering' || s === 'reconnecting' || s === 'silent') return 'warn-text'
    return ''
  }

  function marketStateRowClass(instanceId: string): string {
    const s = marketStates[instanceId]
    if (s === 'degraded' || s === 'halted_manual') return 'error-row'
    if (s === 'recovering' || s === 'reconnecting' || s === 'silent') return 'warn-row'
    return ''
  }

  return {
    marketStates,
    marketStatesError,
    loadMarketStates,
    marketStateText,
    marketStateTextClass,
    marketStateRowClass,
  }
}