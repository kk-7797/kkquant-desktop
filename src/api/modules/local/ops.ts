/**
 * 本机引擎 · 运维体检与高危清空（从 `local.ts` 拆出，导入方仍从 `@/api/modules/local` 取）。
 *
 * `purge-all` 为整库一键清空：策略/版本/回测/账本/台账/记忆/告警/配置一并清除，
 * 前端两步复核后调用；只清本机，不动云端副本。
 */
import { localJson } from './http'

/** 一键清空本机全部业务数据返回结果 */
export interface PurgeAllLocalResult {
  /** 各 sqlite 业务表删除行数 */
  tables: Record<string, number>
  /** 已删除的业务 JSON / 备份文件名 */
  deletedFiles: string[]
  /** 后端内存态是否需重启引擎复位 */
  restartRequired: boolean
}

/** 一键清空本机全部业务数据（高危不可逆；只清本机，不动云端副本） */
export function purgeAllLocalData() {
  return localJson<PurgeAllLocalResult>('/api/local/ops/purge-all', { method: 'POST', body: '{}' })
}
