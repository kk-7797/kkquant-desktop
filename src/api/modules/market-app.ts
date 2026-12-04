/**
 * 一键启动本机行情软件（kkdate）。
 *
 * 客户端默认不自动拉起行情网关（三端职责拆分），只在用户点按钮时显式起一次；
 * 真正的进程拉起在 Rust 侧（`start_market_app`），前端只负责发起 + 等就绪。
 */
import { invoke, isTauri } from '@/composables/useTauri'

export interface MarketAppLaunch {
  /** 本次是否真的拉起了一个新进程 */
  started: boolean
  /** 探测时网关已在跑，不需要再拉 */
  alreadyRunning: boolean
  /** 拉起的可执行文件路径（没拉到就是 null） */
  exe: string | null
  /** 给用户看的一句话 */
  detail: string
}

/**
 * 拉起 KKDate 行情软件。
 * 网页端没有 Tauri 命令，直接返回一个「不能拉起」的结果，由调用方提示，不抛错。
 */
export async function startMarketApp(): Promise<MarketAppLaunch> {
  if (!isTauri()) {
    return {
      started: false,
      alreadyRunning: false,
      exe: null,
      detail: '网页端不能拉起本机行情软件，请用桌面客户端'
    }
  }
  try {
    return await invoke<MarketAppLaunch>('start_market_app')
  } catch (e) {
    const message = (e as { message?: string })?.message || '启动行情软件失败'
    return { started: false, alreadyRunning: false, exe: null, detail: message }
  }
}
