/**
 * 数据能力层（P0）：本机「到底有哪些行情数据」的只读视图。
 *
 * 能力 ID 是策略依赖的稳定标识（`bar.daily` / `sector.member` …），不是 FQGate
 * 的接口名：换源、加本地仓都不用改策略。这里只做展示与手动探测，取数路由
 * 在 P2 才接入（见 KKQuant_数据能力层_实施计划.md）。
 */
import { localJson } from '@/api/modules/local'

export type CapabilityStatus =
  | 'ok'
  | 'degraded'
  | 'absent'
  | 'auth'
  | 'unsupported'
  | 'timeout'
  | 'throttled'
  | 'empty'
  | 'error'
  | 'unknown'
  | 'planned'
  | 'unconfigured'

export interface CapabilityProviderCell {
  id: string
  label: string
  status: CapabilityStatus
  statusLabel: string
  lastStatus?: string | null
  stale: boolean
  lastProbeAt: string | null
  lastOkAt: string | null
  latencyMs: number | null
  errorClass: string
  errorMessage: string
  detail?: string
  /** 来源使用限制（公共源必填）：只在本机自用，不得再分发 */
  compliance?: string
}

export interface CapabilityItem {
  id: string
  label: string
  description: string
  grain: string[]
  fields: string[]
  frequency: string
  historyDepthDays: number
  adjustSupported: string[]
  pitRequired: boolean
  latencyClass: string
  license: string
  phase: string
  planned: boolean
  /**
   * 是否在回测/模拟/实盘的运行时投递白名单里；false 表示「能取数但策略用不了」
   */
  runtimeDelivered?: boolean
  /** 具体在哪些模式投递：板块成分只有 ['sim','live']（回测会引入成分漂移） */
  runtimeModes?: Array<'backtest' | 'sim' | 'live'>
  derived: boolean
  status: CapabilityStatus
  statusLabel: string
  providers: CapabilityProviderCell[]
  /** 增量契约（1.1）：来源、截至时间、单位、限制、探测与降级原因 */
  schemaVersion?: string
  source?: string
  sourceLabel?: string
  asOf?: string
  unit?: Record<string, string>
  limits?: {
    historyDepthDays: number
    frequency: string
    adjustSupported: string[]
    latencyClass: string
  }
  probeStatus?: CapabilityStatus
  degradedReason?: string
  deliverable?: boolean
}

export interface DataProviderItem {
  id: string
  label: string
  kind: string
  description: string
  capabilities: string[]
  planned: string[]
  markets: string[]
  priority: Record<string, number>
  requires: string
  compliance?: string
  lastRun: { id: string; finishedAt: string; total: number; ok: number; failed: number } | null
}

export interface ProbeRun {
  id: string
  providerId: string
  startedAt: string
  finishedAt: string
  total: number
  ok: number
  failed: number
  reused?: boolean
  results?: Array<{
    case: string
    capability: string | null
    status: CapabilityStatus
    latencyMs: number
    errorClass: string
    errorMessage: string
    detail: string
    retryable?: boolean
  }>
}

export interface DataCapabilitySummary {
  total: number
  ok: number
  degraded: number
  /** 所有非 ok 项的总数（旧口径） */
  missing: number
  planned: number
  /** 真故障（探测 error/timeout） */
  error?: number
  /** 网关/来源明确不支持 */
  unsupported?: number
  /** 限频/额度耗尽（日限 retryable=false） */
  throttled?: number
  /** 本地派生或导入后才有数据 */
  empty?: number
  /** 网关未安装/未启动/未授权 */
  unavailable?: number
  /** 还没探测出结论 */
  unknown?: number
}

export interface DataCapabilitiesResponse {
  ok: boolean
  schemaVersion?: string
  generatedAt: string
  summary: DataCapabilitySummary
  capabilities: CapabilityItem[]
  providers: DataProviderItem[]
  runs: Array<{
    id: string
    startedAt: string
    finishedAt: string
    providerId: string
    total: number
    ok: number
    failed: number
  }>
  lastProbe: ProbeRun | null
  probeError: string
  /** P1 数据门禁是否开启：关闭时缺失只提示，不拦截回测/启动 */
  gateEnabled?: boolean
  /** P4 公共研究源开关：关闭时研究能力一律显示「未配置」 */
  publicSourcesEnabled?: boolean
}

export interface DataProbeResponse {
  ok: boolean
  schemaVersion?: string
  generatedAt: string
  run: ProbeRun
  summary: DataCapabilitySummary
  capabilities: CapabilityItem[]
  providers: DataProviderItem[]
  gateEnabled?: boolean
  publicSourcesEnabled?: boolean
}

/** 读能力矩阵；`refresh` 会顺带跑一轮探测（10 秒内复用，页面刷新不重复打网关）。 */
export function getDataCapabilities(refresh = false): Promise<DataCapabilitiesResponse> {
  return localJson<DataCapabilitiesResponse>(
    `/api/data/capabilities${refresh ? '?refresh=1' : ''}`
  )
}

/** 用户手动「重新探测」：必须重新打网关，不复用 10 秒缓存。 */
export function probeDataCapabilities(
  providers: string[] = ['fqgate']
): Promise<DataProbeResponse> {
  return localJson<DataProbeResponse>('/api/data/probe', {
    method: 'POST',
    body: JSON.stringify({ providers })
  })
}

// --- P1 策略数据契约 ---------------------------------------------------------

export interface DataCheckItem {
  capability: string
  label: string
  required: boolean
  status: CapabilityStatus
  statusLabel: string
  ok: boolean
  providers: Array<{ id: string; label: string; status: CapabilityStatus; statusLabel: string }>
  availableFrom: string[]
  message: string
}

export interface DataCheckIssue {
  code: string
  capability: string
  status: string
  message: string
  action: string
}

export interface StrategyDataCheck {
  strategyId: string
  version: number
  mode: 'backtest' | 'sim' | 'live' | string
  gateEnabled: boolean
  ok: boolean
  blocked: boolean
  manifest: Record<string, unknown>
  checks: DataCheckItem[]
  missing: string[]
  optionalMissing: string[]
  errors: DataCheckIssue[]
  warnings: DataCheckIssue[]
  summary: string
  checkedAt: string
}

/** 回测/启动前体检：契约要求的能力当前有没有来源、缺了怎么办。 */
export function checkStrategyData(
  strategyId: string,
  mode: 'backtest' | 'sim' | 'live' = 'backtest'
): Promise<StrategyDataCheck> {
  return localJson<StrategyDataCheck>(
    `/api/strategy/${encodeURIComponent(strategyId)}/data-check?mode=${mode}`
  )
}

/** 修改策略的数据契约；传 {} 回到默认（只依赖日线）。 */
export function updateStrategyDataRequirements(
  strategyId: string,
  manifest: Record<string, unknown>
): Promise<{ strategy: Record<string, unknown>; dataCheck: StrategyDataCheck }> {
  return localJson(`/api/strategy/${encodeURIComponent(strategyId)}/data-requirements`, {
    method: 'PUT',
    body: JSON.stringify({ manifest })
  })
}

// --- P2 本地数据仓 -----------------------------------------------------------

export interface DataStoreSummary {
  symbols: number
  bars: number
  startDate: string | null
  endDate: string | null
  lastIngested: string | null
  adjust: string
}

export interface DataStoreCoverageItem {
  symbol: string
  adjust: string
  bars: number
  startDate: string
  endDate: string
  lastIngested: string
}

export interface DataDerivedSummary {
  capabilities: number
  rows: number
  symbols: number
  startDate: string | null
  endDate: string | null
  ruleVersion: string | null
  createdAt: string | null
  capability?: string | null
}

export interface AdjFactorSummary {
  symbols: number
  rows: number
  startDate: string | null
  endDate: string | null
  capability?: string | null
}

export interface DataStoreResponse {
  ok: boolean
  summary: DataStoreSummary
  coverage: DataStoreCoverageItem[]
  derived?: DataDerivedSummary
  adjFactors?: AdjFactorSummary
}

export interface DataQualityEvent {
  id: string
  capability: string
  source: string
  symbol: string
  asOf: string
  kind: string
  detail: Record<string, unknown>
  createdAt: string
}

export interface DataGapItem {
  symbol: string
  capability: string
  startDate: string
  endDate: string
  reason: string
  createdAt: string
}

export interface DataQualityResponse {
  ok: boolean
  events: DataQualityEvent[]
  gaps: DataGapItem[]
}

export interface DataSyncResult {
  symbol: string
  ok: boolean
  written?: number
  source?: string
  startDate?: string | null
  endDate?: string | null
  error?: string
}

export interface DataSyncDerive {
  ok: boolean
  written?: number
  skipped?: number
  asOf?: string
  symbols?: number
  error?: string
  message?: string
}

export interface DataSyncResponse {
  ok: boolean
  results: DataSyncResult[]
  calendar?: DataCalendarSync | null
  derive?: DataSyncDerive | null
  summary: DataStoreSummary
}

/** 本地仓覆盖：哪些标的已缓存、覆盖到哪一天。 */
export function getDataStore(adjust = 'all'): Promise<DataStoreResponse> {
  return localJson<DataStoreResponse>(
    `/api/data/store?adjust=${encodeURIComponent(adjust)}`
  )
}

/** 预暖日线：在线时把标的灌进本地仓，之后断网回测也能复现。 */
export function syncDataStore(
  symbols: string[],
  count = 250,
  adjust = 'none',
  autoDerive = true
): Promise<DataSyncResponse> {
  return localJson<DataSyncResponse>('/api/data/store/sync', {
    method: 'POST',
    body: JSON.stringify({ symbols, count, adjust, auto_derive: autoDerive })
  })
}

/** 降级 / 不一致 / 缺口事件：只解释，不自动改数。 */
export function getDataQuality(limit = 50): Promise<DataQualityResponse> {
  return localJson<DataQualityResponse>(
    `/api/data/quality/events?limit=${encodeURIComponent(String(limit))}`
  )
}

export interface DataCalendarSource {
  source: string
  days: number
}

export interface DataCalendarSnapshot {
  days: number
  firstDay: string | null
  lastDay: string | null
  updatedAt: string | null
  source: string | null
  /** 按来源分行统计：两次同步区间不同时会有多条，`source` 只是天数最多的那条。 */
  sources?: DataCalendarSource[]
}

export interface DataCalendarSync {
  ok: boolean
  start: string
  end: string
  written: number
  firstDay?: string
  lastDay?: string
  error: string | null
  /** 实际写入的来源，如 `fqgate`、`index.kline:SH.000001`。 */
  source?: string | null
  /** true 表示网关日历不可用，这份是按指数日线反推的。 */
  derived?: boolean
  /** 反推时把网关那边的失败原因也带上，不吞掉。 */
  priorError?: string
  /** 顺带写进节假日文件的结果：交易时段判定、报价时效都用这份。 */
  holidays?: DataCalendarHolidays | null
  note?: string
}

/** 日历同步顺带导出的节假日（休市日 = 工作日 − 交易日）。 */
export interface DataCalendarHolidays {
  ok: boolean
  /** 本次判定为休市的天数。 */
  written?: number
  added?: number
  removed?: number
  /** 日历真正覆盖到的最后一天，之后的日期不判休市。 */
  judgedUntil?: string
  total?: number
  reason?: string
}

/** 快照来源种类：`index` 是上证指数日线反推，`mixed` 表示两种来源混在一份快照里。 */
export type DataCalendarSourceKind = 'gateway' | 'index' | 'mixed'

export interface DataCalendarResponse {
  ok: boolean
  sync: DataCalendarSync | null
  capability: string
  market: string
  snapshot: DataCalendarSnapshot
  days: string[]
  count: number
  coverageGaps: [string, string][]
  /** 没同步过时是 null——不是故障。 */
  sourceKind?: DataCalendarSourceKind | null
  note: string
}

/** 交易日历快照：默认只读本地，refresh 才会向本机网关要一次并落库。 */
export function getDataCalendar(refresh = false): Promise<DataCalendarResponse> {
  return localJson<DataCalendarResponse>(
    `/api/data/calendar${refresh ? '?refresh=1' : ''}`
  )
}

export type AdjustJumpKind = 'price_only' | 'factor_only' | 'mismatch'

export interface AdjustJump {
  date: string
  prevDate: string
  kind: AdjustJumpKind
  priceRatio: number
  factorRatio: number
  deviationPct: number
}

export interface AdjustCheck {
  status: 'consistent' | 'differs' | 'insufficient'
  days: number
  checked: number
  jumps: AdjustJump[]
  jumpCount?: number
  maxDeviationPct: number | null
  tolerancePct: number
  note: string
  reason?: string
}

export interface AdjustCheckResponse {
  ok: boolean
  symbol: string
  requested: number
  rawBars: number
  forwardBars: number
  factorRows: number
  check: AdjustCheck
}

/** 前复权价与复权因子对账：只读本地两张表，不出网。 */
export function checkForwardAdjust(
  symbol: string,
  count = 250
): Promise<AdjustCheckResponse> {
  return localJson<AdjustCheckResponse>(
    `/api/data/adjust/check?symbol=${encodeURIComponent(symbol)}&count=${encodeURIComponent(String(count))}`
  )
}

export interface DataDeriveRequest {
  capability?: 'limit.pool' | 'profile.security' | 'adj.factor'
  symbols?: string[]
  count?: number
  adjust?: string
  asOf?: string
  persist?: boolean
  incremental?: boolean
}

export interface DataDeriveResponse {
  ok: boolean
  capability: string
  ruleVersion: string
  asOf: string
  symbols: number
  missing: string[]
  rows: Array<Record<string, unknown>>
  counts: Record<string, number>
  /** adj.factor 专用：真正写进 adj_factor 表的行数 */
  written?: number
  summary: DataDerivedSummary
}

/** P3a 派生：从本地日线仓生成涨停池/画像，默认全部已缓存标的。 */
export function deriveLocalData(req: DataDeriveRequest = {}): Promise<DataDeriveResponse> {
  return localJson<DataDeriveResponse>('/api/data/derive', {
    method: 'POST',
    body: JSON.stringify({
      capability: req.capability ?? 'limit.pool',
      symbols: req.symbols ?? [],
      count: req.count ?? 120,
      adjust: req.adjust ?? 'all',
      as_of: req.asOf ?? '',
      persist: req.persist ?? true,
      incremental: req.incremental ?? false
    })
  })
}

// --- P2b 文件导入（CSV/Parquet）---------------------------------------------

export interface DataImportField {
  field: string
  label: string
  mapped?: boolean
}

export interface DataImportCapability {
  capability: string
  label: string
  required: DataImportField[]
  optional: DataImportField[]
}

export interface DataImportSpecsResponse {
  ok: boolean
  capabilities: DataImportCapability[]
  summary: DataImportSummary
}

export interface DataImportSummary {
  datasets: number
  rows: number
  capabilities: number
  lastImported: string | null
}

export interface DataImportIssue {
  row: number
  field: string
  message: string
}

export interface DataImportPreview {
  ok: boolean
  path: string
  name: string
  capability: string
  label: string
  format: string
  columns: string[]
  mapping: Record<string, string>
  required: DataImportField[]
  optional: DataImportField[]
  rowCount: number
  validRows: number
  invalidRows: number
  duplicateRows: number
  symbolCount: number
  startDate: string | null
  endDate: string | null
  sample: Array<Record<string, unknown>>
  errors: DataImportIssue[]
  warnings: string[]
}

export interface DataImportDataset {
  id: string
  capability: string
  name: string
  sourcePath: string
  format: string
  columns: string[]
  mapping: Record<string, string>
  rowCount: number
  symbolCount: number
  startDate: string | null
  endDate: string | null
  status: string
  error: string
  createdAt: string
  updatedAt: string
}

export interface DataImportDatasetsResponse {
  ok: boolean
  datasets: DataImportDataset[]
  summary: DataImportSummary
}

/** 可导入能力与字段口径：只列真正支持文件导入的五类（含复权因子的除权除息输入）。 */
export function getDataImportSpecs(): Promise<DataImportSpecsResponse> {
  return localJson<DataImportSpecsResponse>('/api/data/import/specs')
}

/** 预览只读：解析表头、自动猜列、校验，不落库。 */
export function previewDataImport(
  path: string,
  capability: string,
  mapping?: Record<string, string>
): Promise<{ ok: boolean; preview: DataImportPreview }> {
  return localJson('/api/data/import/preview', {
    method: 'POST',
    body: JSON.stringify({ path, capability, mapping: mapping || null })
  })
}

/** 确认导入：按同一份 mapping 落库并复制原文件。 */
export function importDataFile(
  path: string,
  capability: string,
  name = '',
  mapping?: Record<string, string>
): Promise<{ ok: boolean; dataset: DataImportDataset; preview: DataImportPreview }> {
  return localJson('/api/data/import', {
    method: 'POST',
    body: JSON.stringify({ path, capability, name, mapping: mapping || null })
  })
}

export function getDataImportDatasets(
  capability = ''
): Promise<DataImportDatasetsResponse> {
  const query = capability ? `?capability=${encodeURIComponent(capability)}` : ''
  return localJson<DataImportDatasetsResponse>(`/api/data/import/datasets${query}`)
}

export function deleteDataImportDataset(
  datasetId: string
): Promise<{ ok: boolean; id: string }> {
  return localJson(`/api/data/import/datasets/${encodeURIComponent(datasetId)}`, {
    method: 'DELETE'
  })
}

// --- P4 公共研究源（默认关闭，需在设置里显式开启）----------------------------

/** 公共源能提供的研究数据：与引擎 `clients/public_research.py` 的四个能力一一对应。 */
export type ResearchCapability =
  | 'fundamental.report'
  | 'estimate.consensus'
  | 'valuation.history'
  | 'news.announcement'

export interface ResearchFetchError {
  /** timeout / auth / absent / unsupported / bad_response / bad_request / empty */
  class: string
  message: string
}

export interface ResearchFetch {
  ok: boolean
  cached: boolean
  capability: string
  symbol: string
  /** ok / partial / failed；partial 表示拿到了但有整块字段缺失 */
  status: 'ok' | 'partial' | 'failed' | string
  items: Array<Record<string, unknown>>
  missing: string[]
  errors: ResearchFetchError[]
  source: string
  url: string
  latencyMs: number
  fetchedAt: string
  written?: number
  summary?: ResearchSummary
}

export interface ResearchCoverage {
  rows: number
  symbols: number
  startDate: string | null
  endDate: string | null
  fetchedAt: string | null
}

export interface ResearchSummary {
  rows: number
  capabilities: Record<string, ResearchCoverage>
}

export interface ResearchSummaryResponse {
  ok: boolean
  /** 开关是否打开：关着时只能看已落库数据，任何按需抓取都会 409 */
  enabled: boolean
  capabilities: string[]
  summary: ResearchSummary
}

/** 已落库的研究数据概况：不出网。 */
export function getResearchSummary(): Promise<ResearchSummaryResponse> {
  return localJson<ResearchSummaryResponse>('/api/data/research/summary')
}

/**
 * 按需抓一类研究数据（单标的）。
 *
 * 默认先读本地落库；`refresh` 为真才重新出网。抓取失败也返回 200 信封
 * （`status=failed` + `errors`），界面按 `errors[0].message` 显示原因即可。
 * 开关未打开时抛 409 `PUBLIC_SOURCES_DISABLED`。
 */
export function fetchResearch(
  capability: ResearchCapability | string,
  symbol: string,
  options: { refresh?: boolean; limit?: number } = {}
): Promise<ResearchFetch> {
  const query = new URLSearchParams({ symbol })
  if (options.refresh) query.set('refresh', '1')
  if (options.limit) query.set('limit', String(options.limit))
  return localJson<ResearchFetch>(
    `/api/data/research/${encodeURIComponent(capability)}?${query.toString()}`
  )
}

export type BreadthKind = 'up' | 'down' | 'flat' | 'limit_up' | 'limit_down'

export interface MarketBreadthBucket {
  asOf: string
  bucket: number
  kind: BreadthKind
  count: number
}

export interface MarketBreadthSummary {
  total: number
  up: number
  down: number
  flat: number
  limitUp: number
  limitDown: number
  upShare: number | null
}

export interface MarketBreadthResponse {
  ok: boolean
  cached?: boolean
  capability: string
  asOf: string | null
  items: MarketBreadthBucket[]
  summary: MarketBreadthSummary
  source: string
  fetchedAt?: string
  note: string
  status?: string
  errors?: { class: string; message: string }[]
}

export interface TurnoverRow {
  asOf: string
  symbol: string
  name: string
  price: number | null
  changePct: number | null
  amount: number
  turnoverRate: number | null
  tickTime: string | null
}

export interface MarketTurnoverResponse {
  ok: boolean
  cached?: boolean
  capability: string
  asOf: string | null
  items: TurnoverRow[]
  source: string
  fetchedAt?: string
  note: string
  status?: string
  errors?: { class: string; message: string }[]
}

/** 涨跌分布（23 档家数）：默认读本地快照，refresh 才出网。开关关着时 409。 */
export function getMarketBreadth(refresh = false): Promise<MarketBreadthResponse> {
  return localJson<MarketBreadthResponse>(
    `/api/data/market/breadth${refresh ? '?refresh=1' : ''}`
  )
}

/** 成交额榜：默认读本地快照，refresh 才出网。口径与东财不可拼接。 */
export function getMarketTurnover(
  refresh = false,
  limit = 10
): Promise<MarketTurnoverResponse> {
  const query = new URLSearchParams({ limit: String(limit) })
  if (refresh) query.set('refresh', '1')
  return localJson<MarketTurnoverResponse>(
    `/api/data/market/turnover?${query.toString()}`
  )
}
