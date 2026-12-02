import { ref } from 'vue'
import { invoke, isTauri, listen, type UnlistenFn } from './useTauri'
import { useDesktopStore } from '@/stores/desktop'
import { hasCheckedUpdateToday, markUpdateCheckedToday } from '@/utils/update-schedule'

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
    // 先确认本机数据目录不在安装目录内：安装包只替换程序文件，数据必须留在
    // 用户目录。若用户把 QD_DATA_DIR 指到了安装目录，宁可拒绝更新也不能覆盖。
    await invoke('update_preflight')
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

  /**
   * 启动时自动检查：每天最多一次，单机模式也检查（只发版本清单请求，
   * 不携带账号或业务数据）。网络/清单未部署时静默失败，不打扰用户。
   * 返回可用的新版本信息，调用方据此弹出更新提示；未检查或失败返回 null。
   */
  async function checkOnStartup(): Promise<UpdateInfo | null> {
    if (!isTauri()) return null
    if (hasCheckedUpdateToday()) return null
    try {
      const info = await checkUpdate()
      markUpdateCheckedToday()
      return info
    } catch {
      return null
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