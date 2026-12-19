/**
 * 因子研究（P2）：IC/IR、分层回测、滚动样本外，走本机引擎只读接口。
 *
 * 计算是本机纯函数（不撮合、不落库）；引擎算不出来时在响应体带 error 字段，
 * 这里原样透传，由界面显式展示「判不了 + 原因」，不吞错误、不拿 0 冒充结论。
 */
import { localJson } from '@/api/modules/local'
import request from '@/api/base'

export interface FactorSpec {
  name: string
  label: string
  description: string
  default_params: Record<string, unknown>
  min_bars: number
}

export interface FactorQuery {
  code: string
  market?: string
  factor: string
  count?: number
  interval?: string
  adjust?: string
  horizon?: number
  layers?: number
  oos_window?: number
  oos_step?: number
  params?: Record<string, unknown>
}

/** 引擎在样本不足/参数非法/常数退化时返回的结构（HTTP 仍 200） */
export interface FactorErrorEnvelope {
  error: string
}

export function isFactorError(v: unknown): v is FactorErrorEnvelope {
  // 空 error 不算错误：否则界面会显示「判不了：」后面空空如也
  return !!v && typeof v === 'object' && typeof (v as FactorErrorEnvelope).error === 'string'
    && (v as FactorErrorEnvelope).error.trim().length > 0
}

export function listFactors(): Promise<{ factors: FactorSpec[] }> {
  return localJson<{ factors: FactorSpec[] }>('/api/factor/factors')
}

export function runFactorIc(q: FactorQuery): Promise<Record<string, unknown>> {
  return localJson('/api/factor/ic', { method: 'POST', body: JSON.stringify(q) })
}

export function runFactorLayered(q: FactorQuery): Promise<Record<string, unknown>> {
  return localJson('/api/factor/layered', { method: 'POST', body: JSON.stringify(q) })
}

export function runFactorOos(q: FactorQuery): Promise<Record<string, unknown>> {
  return localJson('/api/factor/oos', { method: 'POST', body: JSON.stringify(q) })
}

export function runFactorReport(q: FactorQuery): Promise<Record<string, unknown>> {
  return localJson('/api/factor/report', { method: 'POST', body: JSON.stringify(q) })
}

/** 多标的横截面因子检验请求（P3 深化）：codes 至少 5 只。 */
export interface CrossSectionQuery {
  codes: string[]
  market?: string
  factor: string
  count?: number
  interval?: string
  adjust?: string
  horizon?: number
  layers?: number
  params?: Record<string, unknown>
}

export function runCrossSectionIc(q: CrossSectionQuery): Promise<Record<string, unknown>> {
  return localJson('/api/factor/cross-section/ic', { method: 'POST', body: JSON.stringify(q) })
}

export function runCrossSectionReport(q: CrossSectionQuery): Promise<Record<string, unknown>> {
  return localJson('/api/factor/cross-section/report', { method: 'POST', body: JSON.stringify(q) })
}

/** 同一标的多因子横评请求（P3 深化）：factors 留空=全部内置因子。 */
export interface FactorCompareQuery {
  code: string
  market?: string
  factors?: string[]
  count?: number
  interval?: string
  adjust?: string
  horizon?: number
  layers?: number
  oos_window?: number
  oos_step?: number
  params?: Record<string, unknown>
}

export function runFactorCompare(q: FactorCompareQuery): Promise<Record<string, unknown>> {
  return localJson('/api/factor/compare', { method: 'POST', body: JSON.stringify(q) })
}

// ==================== 在线因子库（/quant/factor） ====================

export interface PersistedFactor {
  id?: number
  factorCode?: string
  factorName?: string
  factorType?: string
  description?: string
  formulaJson?: string
  version?: string
  isBuiltin?: number
  status?: string
  createBy?: string
  createTime?: string
  updateTime?: string
}

export interface FactorRunRecord {
  id?: number
  factorId?: number
  universe?: string
  startDate?: string
  endDate?: string
  icMean?: number | string
  icStd?: number | string
  ir?: number | string
  topGroupReturn?: number | string
  bottomGroupReturn?: number | string
  status?: string
  failReason?: string
  finishAt?: string
  createTime?: string
}

export interface CreateFactorReq {
  factorCode: string
  factorName?: string
  factorType?: string
  description?: string
  formulaJson?: string
  version?: string
}

export function listPersistedFactors() {
  return request.get('/quant/factor/list')
}

export function createPersistedFactor(data: CreateFactorReq) {
  return request.post('/quant/factor', data)
}

export function submitPersistedFactorRun(
  factorId: number,
  data: { universe: string; startDate?: string; endDate?: string }
) {
  return request.post(`/quant/factor/${factorId}/run`, data)
}

export function listPersistedFactorRuns(factorId: number, limit = 20) {
  return request.get(`/quant/factor/${factorId}/runs`, { params: { limit } })
}

export function getPersistedFactorRun(runId: number) {
  return request.get(`/quant/factor/run/${runId}`)
}

export interface FactorImportResult {
  model?: string
  version?: string | number
  scanned?: number
  created?: string[]
  skipped?: string[]
  unportedCount?: number | string | null
}

export function importModelFeatures(model: string, version?: string, topN?: number) {
  const params: Record<string, string | number> = { model }
  if (version) params.version = version
  if (topN != null) params.topN = topN
  return request.post('/quant/factor/import-model-features', null, { params })
}

export interface FactorFissionResult {
  base?: string
  variantCount?: number
  created?: string[]
  skipped?: string[]
  warnings?: string[]
}

export function fissionFactor(factorId: number, maxVariants?: number) {
  const params = maxVariants != null ? { maxVariants } : undefined
  return request.post(`/quant/factor/${factorId}/fission`, null, { params })
}

export interface GovernanceEnqueueResult {
  universe?: string
  range?: string
  queued?: number[]
  queuedCount?: number
  skipped?: string[]
}

export function enqueueDraftFactorRuns(params: { limit?: number; universe?: string } = {}) {
  return request.post('/quant/factor/governance/enqueue', null, { params })
}

export interface GovernanceEvaluateRow {
  factorId?: number
  factorCode?: string
  runId?: number
  icMean?: number | string | null
  icPValue?: number | null
  days?: number
  family?: string
  reason?: string
}

export interface GovernanceEvaluateResult {
  threshold?: {
    minAbsIc?: number
    maxP?: number
    minDays?: number
    dedupe?: string
  }
  scanned?: number
  promoted?: GovernanceEvaluateRow[]
  promotedCount?: number
  notPromoted?: GovernanceEvaluateRow[]
}

export function evaluateDraftFactors(params: {
  maxPerDay?: number
  minAbsIc?: number
  maxP?: number
  minDays?: number
} = {}) {
  return request.post('/quant/factor/governance/evaluate', null, { params })
}

export function listPendingFactors(limit = 50) {
  return request.get('/quant/factor/governance/pending', { params: { limit } })
}

export interface ActiveFactorStat {
  factorId?: number
  factorCode?: string
  factorType?: string
  runId?: number | null
  icMean?: number | string | null
  ir?: number | string | null
  finishAt?: string | null
  days?: number | null
  icPValue?: number | null
}

export function listActiveFactorStats(limit = 20) {
  return request.get('/quant/factor/governance/active-stats', { params: { limit } })
}

export interface SyncActiveResult {
  count?: number
  ok?: boolean
  reason?: string
}

export function syncActiveFactorsToEngine() {
  return request.post('/quant/factor/governance/sync-active', null)
}

export interface DeprecateStaleResult {
  windowDays?: number
  minRuns?: number
  scanned?: number
  deprecated?: Array<{ factorId?: number; factorCode?: string; runs?: number }>
  deprecatedCount?: number
  engineSync?: SyncActiveResult
}

export function deprecateStaleFactors(params: { days?: number; minRuns?: number } = {}) {
  return request.post('/quant/factor/governance/deprecate-stale', null, { params })
}

export function approveFactor(factorId: number) {
  return request.post(`/quant/factor/governance/${factorId}/approve`, null)
}

export function rejectFactor(factorId: number, reason: string) {
  return request.post(`/quant/factor/governance/${factorId}/reject`, null, { params: { reason } })
}
