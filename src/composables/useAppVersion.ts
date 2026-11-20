import { ref } from 'vue'
import { invoke, isTauri } from './useTauri'

export function useAppVersion() {
  const version = ref('未知版本')

  async function loadVersion(): Promise<void> {
    if (!isTauri()) {
      version.value = '未知版本'
      return
    }
    try {
      version.value = await invoke<string>('get_app_version')
    } catch {
      version.value = '未知版本'
    }
  }

  return { version, loadVersion }
}