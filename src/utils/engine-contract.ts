/**
 * 引擎能力契约版本对照（2026-11-28 深度测试 D-03 的防复发闸门）。
 *
 * 背景：客户端实际加载的打包运行时包（%APPDATA%\KK\runtime\venv 内的 quant_desk）
 * 可能比源码旧一代。那次真机上二期的 409 SYNC_CONFLICT 没生效，界面却毫无提示，
 * 用户直到「云端版本更高的策略被静默接受」才会发现问题。
 *
 * 口径：引擎在 /api/health 上带 `api_contract`；客户端拿它和期望值比。
 * 旧包不带字段、或数字小于期望值，都算「引擎需更新」——宁可提示一次，
 * 也不要让冲突拦截静默失效。
 */
export const REQUIRED_API_CONTRACT = 2

export interface ContractHealthLike {
  api_contract?: number | null
}

export interface EngineContractState {
  /** 引擎能力落后于客户端期望，需要更新运行时包 */
  stale: boolean
  /** 引擎自报的契约版本；读不到为 null */
  contract: number | null
  /** 落后时给用户看的一句话标题 */
  label: string
  /** 落后时的处置说明（放在设置页详情行） */
  detail: string
}

const OK: EngineContractState = { stale: false, contract: null, label: '', detail: '' }

const STALE_DETAIL =
  '本机引擎为旧版本（缺少版本冲突拦截），请更新客户端或重装运行环境后重启'

export function engineContractState(health: ContractHealthLike | null | undefined): EngineContractState {
  if (!health) return OK
  const raw = Number(health.api_contract)
  // 字段缺失 / 非数字：旧包的特征，按落后处理（不能当成「正好达标」）
  if (!Number.isFinite(raw) || raw <= 0) {
    return { stale: true, contract: null, label: '引擎需更新', detail: STALE_DETAIL }
  }
  if (raw < REQUIRED_API_CONTRACT) {
    return { stale: true, contract: raw, label: '引擎需更新', detail: STALE_DETAIL }
  }
  return { stale: false, contract: raw, label: '', detail: '' }
}
