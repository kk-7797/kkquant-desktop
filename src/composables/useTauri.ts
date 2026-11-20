import { invoke as tauriInvoke } from '@tauri-apps/api/core'
import { listen as tauriListen, type UnlistenFn } from '@tauri-apps/api/event'

export type { UnlistenFn }

export interface TauriError {
  code: string
  message: string
}

const ERROR_MAP: Record<string, string> = {
  disk_full: '磁盘空间不足',
  permission_denied: '没有文件系统权限',
  keychain_unavailable: '系统密钥链不可用',
  network_error: '网络连接失败',
  cache_corrupted: '缓存数据损坏',
  window_not_found: '窗口未找到',
  update_not_available: '当前已是最新版本',
  update_download_failed: '更新下载失败',
  update_install_failed: '更新安装失败'
}

function handleTauriError(error: unknown): TauriError {
  if (typeof error === 'string') {
    return { code: error, message: ERROR_MAP[error] || error }
  }
  if (error instanceof Error) {
    return { code: 'unknown', message: error.message }
  }
  return { code: 'unknown', message: '未知错误' }
}

export async function invoke<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  try {
    return await tauriInvoke<T>(cmd, args)
  } catch (error) {
    const tauriErr = handleTauriError(error)
    console.error(`[Tauri:${cmd}]`, tauriErr)
    throw tauriErr
  }
}

export async function listen<T>(event: string, handler: (payload: T) => void): Promise<UnlistenFn> {
  return tauriListen<T>(event, (e) => handler(e.payload))
}

export function isTauri(): boolean {
  return typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window
}

export { handleTauriError }