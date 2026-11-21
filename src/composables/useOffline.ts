import { ref, onMounted, onUnmounted } from 'vue'
import { useDesktopStore } from '@/stores/desktop'
import { useUserStore } from '@/stores/user'

export function useOffline() {
  const desktopStore = useDesktopStore()
  const userStore = useUserStore()
  const isOffline = ref(desktopStore.offline)
  const checkInterval = ref(5000)
  let timer: ReturnType<typeof setInterval> | null = null

  function enterOfflineMode() {
    if (!isOffline.value) {
      isOffline.value = true
      desktopStore.enterOfflineMode()
    }
  }

  function exitOfflineMode() {
    if (isOffline.value) {
      isOffline.value = false
      desktopStore.exitOfflineMode()
    }
  }

  function checkConnectivity() {
    // 单机模式没有"离线"这个概念：本来就不连服务端，断网也不影响。
    // 不写 offline，避免状态条出现"离线模式已启用"与"单机模式（本机运行）"两套说法打架。
    if (userStore.isStandalone) {
      exitOfflineMode()
      return
    }
    if (!navigator.onLine) {
      enterOfflineMode()
      return
    }
    // 在线模式：navigator.onLine=true 不代表网关可达（WebView 里它几乎恒为 true），
    // 离线态由真实请求结果驱动（见 api/base.ts），这里不抢着把它清掉。
  }

  /** 系统网络恢复：单机模式直接恢复；在线模式等一次真实请求成功再恢复（网关可能仍不可达） */
  function onNetworkOnline() {
    if (userStore.isStandalone) exitOfflineMode()
  }

  function startMonitoring(intervalMs = 5000) {
    checkInterval.value = intervalMs
    checkConnectivity()
    timer = setInterval(checkConnectivity, intervalMs)
    window.addEventListener('online', onNetworkOnline)
    window.addEventListener('offline', enterOfflineMode)
  }

  function stopMonitoring() {
    if (timer) {
      clearInterval(timer)
      timer = null
    }
    window.removeEventListener('online', onNetworkOnline)
    window.removeEventListener('offline', enterOfflineMode)
  }

  onMounted(() => startMonitoring())
  onUnmounted(() => stopMonitoring())

  return {
    isOffline,
    enterOfflineMode,
    exitOfflineMode,
    startMonitoring,
    stopMonitoring
  }
}