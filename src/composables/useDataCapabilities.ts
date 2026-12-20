/**
 * 设置页「本机到底有哪些行情数据」能力矩阵状态（B3-4 从 Settings.vue 下沉，行为不变）。
 *
 * 负责：矩阵读取（含首屏待探测补轮询）、主动重新探测合并、轮询定时器清理。
 * 动作 runner（启停行情 / 派生 / 导入文件等）触碰 ElMessage、路由与其他加载器，
 * 仍留在父页，通过事件上抛后由父层执行。
 */
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  getDataCapabilities,
  probeDataCapabilities,
  type DataCapabilitiesResponse
} from '@/api/modules/data-capability'

export interface UseDataCapabilitiesOptions {
  /** 读取/探测后失效工作台 chip 与策略卡的 60 秒摘要缓存（不额外多发请求） */
  invalidate: () => void
}

const POLL_INTERVAL = 2500

export function useDataCapabilities(options: UseDataCapabilitiesOptions) {
  const { invalidate } = options

  const caps = ref<DataCapabilitiesResponse | null>(null)
  const loading = ref(false)
  const probing = ref(false)
  const error = ref('')
  let timer: ReturnType<typeof setTimeout> | null = null

  function clearTimer() {
    if (timer) {
      clearTimeout(timer)
      timer = null
    }
  }

  async function load(refresh = false, retries = 0) {
    clearTimer()
    loading.value = true
    error.value = ''
    try {
      const res = await getDataCapabilities(refresh)
      caps.value = res
      // 页面自己拿到了新矩阵，工作台 chip 的缓存同步失效（不额外多发一次请求）
      invalidate()
      // 只在「还没探测」时补轮询；已有结论就别反复读
      const pending = !res.lastProbe && res.summary.ok === 0
      if (!refresh && retries > 0 && pending) {
        timer = setTimeout(() => void load(false, retries - 1), POLL_INTERVAL)
      }
    } catch (e) {
      error.value = (e as Error)?.message || '读取数据能力失败'
    } finally {
      loading.value = false
    }
  }

  async function reprobe() {
    probing.value = true
    try {
      const res = await probeDataCapabilities()
      if (caps.value) {
        caps.value = {
          ...caps.value,
          generatedAt: res.generatedAt,
          summary: res.summary,
          capabilities: res.capabilities,
          providers: res.providers,
          lastProbe: res.run,
          probeError: ''
        }
      } else {
        await load()
      }
      invalidate()
      ElMessage.success(`探测完成：${res.run.ok}/${res.run.total} 项通过`)
    } catch (e) {
      ElMessage.error(`探测失败：${(e as Error)?.message || '接口异常'}`)
    } finally {
      probing.value = false
    }
  }

  /** 卸载时清掉待触发的补轮询定时器，避免组件销毁后再写状态 */
  function dispose() {
    clearTimer()
  }

  return {
    caps,
    loading,
    probing,
    error,
    load,
    reprobe,
    dispose
  }
}
