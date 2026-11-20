import { ref } from 'vue'
import { invoke, isTauri, listen, type UnlistenFn } from './useTauri'
import { useDesktopStore } from '@/stores/desktop'
import { useUserStore } from '@/stores/user'

export interface UpdateInfo {
  available: boolean
  version: string
  notes: string
}

interface ProgressPayload {
  downloaded: number
  total: number
  percent: number
}

export function useUpdate() {
  const desktopStore = useDesktopStore()
  const checking = ref(false)
  const downloading = ref(false)
  const downloadProgress = ref(0)

  async function checkUpdate(): Promise<UpdateInfo> {
    const userStore = useUserStore()
    if (userStore.isStandalone) {
      return { available: false, version: '', notes: '' }
    }
    if (!isTauri()) {
      return { available: false, version: '', notes: '' }
    }
    checking.value = true
    try {
      const info = await invoke<UpdateInfo>('check_update')
      desktopStore.setUpdateInfo({
        available: info.available,
        version: info.version,
        notes: info.notes
      })
      return info
    } finally {
      checking.value = false
    }
  }

  async function downloadAndInstall(): Promise<void> {
    if (!isTauri()) return
    downloading.value = true
    downloadProgress.value = 0
    let unlisten: UnlistenFn | null = null
    try {
      unlisten = await listen<ProgressPayload>('update:progress', (p) => {
        downloadProgress.value = p.percent
      })
      await invoke('download_and_install')
    } finally {
      unlisten?.()
      downloading.value = false
    }
  }

  async function checkOnStartup(): Promise<void> {
    const userStore = useUserStore()
    if (userStore.isStandalone) {
      return
    }
    try {
      const info = await checkUpdate()
      if (info.available) {
        console.log(`[Update] 发现新版本 ${info.version}`)
      }
    } catch {
      // 静默失败
    }
  }

  return {
    checking,
    downloading,
    downloadProgress,
    checkUpdate,
    downloadAndInstall,
    checkOnStartup
  }
}