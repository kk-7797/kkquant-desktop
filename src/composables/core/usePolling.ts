import { ref, onMounted, onUnmounted } from 'vue'

/**
 * usePolling — 统一轮询组合式函数
 *
 * 设计依据：《前端交互体验优化-专业投资科研平台设计-v1.0.md》§3.2 / 深度测试 DEF-013
 *
 * 能力：
 * - 首次立即执行，之后按 intervalMs 轮询
 * - 页面不可见（document.hidden）时自动暂停，恢复可见时立即补拉一次
 * - 单次失败不影响后续轮询；连续失败达到阈值后进入退避（interval 翻倍，上限 3 倍）
 * - pending 防重入：上一轮未完成时跳过本轮，避免请求堆积
 * - 组件卸载自动清理
 *
 * @example
 * const { refresh } = usePolling(loadOverview, { intervalMs: 10_000 })
 */
export interface UsePollingOptions {
  /** 轮询间隔（毫秒），默认 10s */
  intervalMs?: number
  /** 是否立即执行第一次（默认 true） */
  immediate?: boolean
  /** 连续失败多少次后开始退避（默认 3，0 表示不退避） */
  backoffAfter?: number
  /** 退避后的最大间隔倍数（默认 3） */
  maxBackoff?: number
  /** 失败回调（退避开始时触发一次提示用途） */
  onError?: (err: unknown) => void
}

export function usePolling(task: () => Promise<void> | void, options: UsePollingOptions = {}) {
  const {
    intervalMs = 10_000,
    immediate = true,
    backoffAfter = 3,
    maxBackoff = 3,
    onError,
  } = options

  const pending = ref(false)
  const consecutiveFailures = ref(0)
  const backoffMultiplier = ref(1)

  let timer: ReturnType<typeof setInterval> | null = null
  let disposed = false

  async function runOnce() {
    if (pending.value || disposed) return
    pending.value = true
    try {
      await task()
      consecutiveFailures.value = 0
      backoffMultiplier.value = 1
    } catch (err) {
      consecutiveFailures.value += 1
      if (backoffAfter > 0 && consecutiveFailures.value >= backoffAfter) {
        backoffMultiplier.value = Math.min(backoffMultiplier.value * 2, maxBackoff)
      }
      onError?.(err)
    } finally {
      pending.value = false
    }
  }

  function start() {
    stop()
    if (disposed || typeof document === 'undefined') return
    timer = setInterval(() => {
      // 页面隐藏时跳过本轮，避免后台标签页堆积请求
      if (document.hidden) return
      runOnce()
    }, intervalMs * backoffMultiplier.value)
  }

  function stop() {
    if (timer) {
      clearInterval(timer)
      timer = null
    }
  }

  /** 手动刷新：重置退避并立即执行一次 */
  async function refresh() {
    consecutiveFailures.value = 0
    backoffMultiplier.value = 1
    start()
    await runOnce()
  }

  function onVisibilityChange() {
    if (!document.hidden && timer) {
      // 恢复可见立即补拉一次，弥合暂停期间的数据空洞
      runOnce()
    }
  }

  onMounted(() => {
    if (immediate) runOnce()
    start()
    document.addEventListener('visibilitychange', onVisibilityChange)
  })

  onUnmounted(() => {
    disposed = true
    stop()
    document.removeEventListener('visibilitychange', onVisibilityChange)
  })

  return { pending, refresh, consecutiveFailures, start, stop }
}
