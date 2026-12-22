/**
 * 游客本地离线 AI 请求层（PA-02）
 *
 * 直连本机 quant-desk（127.0.0.1:18788），不经过云端网关；必须携带
 * X-KK-Local-Token，由桌面运行时（Rust 侧）生成并透传给 Python 服务。
 * 游客态零出网：无 token 或云端不可达时，本层直接抛错，不回退到网关。
 */
import { platformFetch } from '@/config/server'

import { toCloudStrategyCode } from '@/utils/cloudStrategyCode'

import { getLocalBase, getLocalToken } from './local/runtime'
export * from './local/runtime'
import { localJson, LocalApiError, detailToText, normalizeLocalError, waitLocalEngineReady } from './local/http'
export * from './local/http'

/**
 * 本机库的归属上下文：单机模式与在线模式共用同一个 quant_desk.sqlite3，
 * 在线模式的请求必须带 X-Owner-Scope/X-Owner-Id，否则账号侧的建议/策略会落成
 * 单机行，表现为「工作台永远空、退出登录后反而看到自己的数据」。
 *
 * 值域与写入方都在 `@/config/ownerContext`（唯一写入口是 `stores/user.ts`）：
 * 这里只读，页面不再各自 setOwnerContext——多一处写入就多一种"首屏请求带错归属"的时序。
 * 对外发的是新模式值 `STANDALONE / ACCOUNT`，本机服务侧映射回存储值（见 scope.py）。
 */









export interface LocalToolCall {
  name: string
  args: Record<string, unknown>
  result: string
  ok: boolean
  duration_ms: number
  /** 数据来源与关键参数（P2 审计）：前端可展开核对 AI 结论来自哪次取数 */
  evidence?: Record<string, unknown>
}

export interface LocalChatResp {
  reply: string
  tool_calls: LocalToolCall[]
  advice_card: null
}

/** 单机模式本地 AI 对话：仅 help/diagnose，不返回 advice_card */
export async function localChat(message: string): Promise<LocalChatResp> {
  const token = await getLocalToken()
  const base = await getLocalBase()
  const buildInit = (): RequestInit => ({
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-KK-Local-Token': token
    },
    body: JSON.stringify({ message, identity: 'standalone' })
  })
  let resp: Response
  try {
    resp = await platformFetch(`${base}/api/local/chat`, buildInit())
  } catch (e) {
    // 与 localJson 同一条兜底：先等引擎就绪（含在线模式的按需拉起），再重试一次
    if (!(await waitLocalEngineReady())) normalizeLocalError(e)
    try {
      resp = await platformFetch(`${base}/api/local/chat`, buildInit())
    } catch (e2) {
      normalizeLocalError(e2)
    }
  }
  if (!resp.ok) {
    let msg = `本地 AI 不可用 (${resp.status})`
    try {
      const j = (await resp.json()) as { detail?: unknown }
      if (j?.detail) msg = detailToText(j.detail)
    } catch {
      /* ignore */
    }
    throw new Error(msg)
  }
  return (await resp.json()) as LocalChatResp
}

/**
 * 通用本机请求：游客态所有能力都走这里。
 * 失败直接抛错，不回退云端网关——保证「零出网」这条口径不被悄悄破坏。
 */






/** 内置策略模板（「建策略」下拉项来源） */
export interface LocalStrategyTemplate {
  name: string
  label: string
  description: string
  params: Record<string, unknown>
}

export function listLocalStrategyTemplates() {
  return localJson<{ count: number; templates: LocalStrategyTemplate[] }>('/api/strategy/templates')
}

/**
 * 告诉本机引擎「这台机器上是谁在用」，让行情调用带上账号。
 *
 * 为什么要这一步：桌面端的登录发生在云端，而请求行情的是本机引擎，引擎自己
 * 不知道账号是谁——结果 kkdate 的用量页只能看到「Python 脚本」，看不见在线用户。
 * 只做登记不做认证：写进去的账号在 kkdate 侧标为「自报」，与令牌验证过的账号区分开。
 */
export function reportMarketIdentity(account: string) {
  return localJson<{ ok: boolean; account: string; token: boolean }>('/api/market/identity', {
    method: 'POST',
    body: JSON.stringify({ account }),
  })
}

/** 可回测的策略名（与后端 STRATEGIES 同源，避免下拉项被 400 拒） */
export function listLocalBacktestStrategies() {
  return localJson<{ strategies: string[] }>('/api/backtest/strategies')
}

export interface LocalBacktestResult {
  /** 后端回测失败时只回这个字段（行情/K 线不可用等），没有收益指标 */
  error?: string
  /** B9：失败历史记录带 status=failed，成功记录无此字段或为 ok */
  status?: 'failed' | 'ok' | string
  strategy: string
  bars: number
  initial_cash: number
  final_value: number
  pnl: number
  return_pct: number
  max_drawdown_pct: number
  trades: { total: number; won: number; lost: number; win_rate: number }
  /** 净值曲线不足 / 无波动 / 无回撤时后端回 null：这几项是"算不出来"，不是成绩 0 */
  annualized_return?: number | null
  sharpe_ratio?: number | null
  calmar_ratio?: number | null
  profit_loss_ratio?: number | null
  [key: string]: unknown
}

/** 本地回测（行情源不可用时后端回 503/501，按错误原样抛出） */
export function runLocalBacktest(payload: {
  market?: string
  code: string
  strategy: string
  count?: number
  interval?: string
  adjust?: string
  cash?: number
  commission?: number
  params?: Record<string, unknown>
}) {
  return localJson<LocalBacktestResult>('/api/backtest', {
    method: 'POST',
    body: JSON.stringify({ market: 'USHA', count: 500, interval: 'day', adjust: 'forward', ...payload })
  })
}

/** 模拟盘账户摘要（本地 paper-trading 账本，游客态不落云端） */
export function getLocalPaperSummary() {
  return localJson<Record<string, unknown>>('/api/paper-trading/summary')
}

export interface LocalGenerateResp {
  ok: boolean
  sandbox?: Record<string, unknown> | null
  strategy?: { id?: string; name?: string; [key: string]: unknown } | null
  backtest?: LocalBacktestResult | null
  error?: string
}

/** 模板生成策略：沙箱校验 → 自动回测 → 保存，一步产出可回测结果 */
export function generateLocalStrategy(payload: {
  name: string
  template: string
  description?: string
  params?: Record<string, unknown>
  /** true 时后端生成完立刻跑一次回测（共享策略「本机复现回测」就靠这一步） */
  auto_backtest?: boolean
  backtest_market?: string
  backtest_code?: string
  backtest_count?: number
}) {
  return localJson<LocalGenerateResp>('/api/strategy/generate', {
    method: 'POST',
    body: JSON.stringify({ mode: 'template', ...payload })
  })
}

// --- 本地 AI 草稿（W5-2）与版本 diff（W5-3）----------------------------------
// 草稿由本机 quant-desk 确定性生成，不联网；认不出信号时后端回 422 + 可选表达方向。

export interface LocalAssumption {
  key: string
  label: string
  value: string
  required: boolean
  /** inferred=模型/默认值推断，user=用户给的值，missing=缺 */
  source: 'inferred' | 'user' | 'missing'
  hint: string
}

export interface LocalSandbox {
  passed: boolean
  errors: string[]
  warnings: string[]
}

export interface LocalDraft {
  ok: boolean
  intent: string
  intent_label: string
  template: string
  name: string
  code: string
  explanation: string
  params: Record<string, unknown>
  sandbox: LocalSandbox
  assumptions: LocalAssumption[]
  missing: string[]
  notes: string[]
  backtest: { market: string; code: string; count: number; interval?: string }
}

export interface LocalDraftSaveResp {
  ok: boolean
  sandbox: LocalSandbox
  strategy: LocalStrategy | null
  assumptions?: Record<string, string>
  warnings?: string[]
  missing?: string[]
  error?: string
}

/** 认不出信号的草稿请求：带后端的澄清问题，不生成任何策略 */
export class LocalDraftClarifyError extends LocalApiError {
  questions: string[]
  constructor(message: string, questions: string[]) {
    super(message, 422)
    this.name = 'LocalDraftClarifyError'
    this.questions = questions
  }
}

export function draftLocalStrategy(payload: {
  prompt: string
  market?: string
  symbol?: string
  timeframe?: string
  params?: Record<string, unknown>
  assumptions?: Record<string, string>
}) {
  return localJson<LocalDraft>('/api/strategy/draft', {
    method: 'POST',
    body: JSON.stringify(payload)
  }).catch((e: unknown) => {
    // 422 的 detail 是 {questions, recognized}，localJson 只留了字符串，这里还原问题列表
    if (e instanceof LocalApiError && e.status === 422) {
      try {
        const parsed = JSON.parse(e.message) as { questions?: string[] }
        if (Array.isArray(parsed?.questions)) {
          throw new LocalDraftClarifyError(parsed.questions.join('；'), parsed.questions)
        }
      } catch (inner) {
        if (inner instanceof LocalDraftClarifyError) throw inner
      }
    }
    throw e
  })
}

export function saveLocalStrategyDraft(payload: {
  prompt: string
  name?: string
  description?: string
  code?: string
  params?: Record<string, unknown>
  assumptions: Record<string, string>
  tags?: string[]
}) {
  return localJson<LocalDraftSaveResp>('/api/strategy/draft/save', {
    method: 'POST',
    body: JSON.stringify(payload)
  })
}

export interface LocalStrategyVersion {
  strategy_id: string
  version: number
  code: string
  params: Record<string, unknown>
  created_at: string
}

export function listLocalStrategyVersions(id: string) {
  return localJson<{ count: number; items: LocalStrategyVersion[] }>(
    `/api/strategy/${encodeURIComponent(id)}/versions`
  )
}

export interface LocalDiffItem {
  key: string
  label: string
  old: unknown
  new: unknown
  changed: boolean
  group: 'params' | 'assumptions' | 'meta'
  restorable: boolean
}

export interface LocalVersionDiff {
  strategy_id: string
  from_version: number
  to_version: number
  params: LocalDiffItem[]
  code_changed: boolean
  code_lines: { kind: '+' | '-' | ' '; text: string }[]
  code_truncated: boolean
  restorable: boolean
  restorable_reason: string
  changed_count: number
}

export function diffLocalStrategyVersions(id: string, fromVersion: number, toVersion?: number) {
  const q = new URLSearchParams({ from_version: String(fromVersion) })
  if (toVersion) q.set('to_version', String(toVersion))
  return localJson<LocalVersionDiff>(
    `/api/strategy/${encodeURIComponent(id)}/versions/diff?${q.toString()}`
  )
}

export interface LocalRollbackResult {
  ok: boolean
  strategy: LocalStrategy | null
  applied: string[]
  skipped: string[]
  params: Record<string, unknown>
  code: string
  sandbox: LocalSandbox | null
  error: string
}

/** 逐项回滚：只恢复选中项，生成新版本（不回写历史） */
export function rollbackLocalStrategyItems(id: string, fromVersion: number, keys: string[]) {
  return localJson<LocalRollbackResult>(
    `/api/strategy/${encodeURIComponent(id)}/versions/rollback-items`,
    { method: 'POST', body: JSON.stringify({ from_version: fromVersion, keys }) }
  )
}

/** 整版回滚：把当前策略整体恢复到某个版本（逐项回滚做不了时的退路） */
export function rollbackLocalStrategy(id: string, version: number) {
  return localJson<LocalStrategy>(`/api/strategy/${encodeURIComponent(id)}/rollback`, {
    method: 'POST',
    body: JSON.stringify({ version })
  })
}

// --- 回测与解释（W5-4）-----------------------------------------------------
// 解释里的每个数字都由后端从报告取值后注入，`verification` 是事后回报告的核对结果。

export interface LocalExplainPoint {
  key: string
  text: string
  refs: string[]
}

export interface LocalExplainCheck {
  key: string
  label: string
  verdict: 'ok' | 'warn' | 'unknown'
  detail: string
  refs: string[]
}

export interface LocalBacktestExplanation {
  strategy_id: string
  backtest_id: string
  generated_at: string
  has_report: boolean
  /** fqgate / trader_fallback / offline_sample；空表示旧报告没记来源 */
  market_source?: string
  metrics: LocalExplainPoint[]
  sample: LocalExplainPoint[]
  overfitting: LocalExplainCheck[]
  failure_conditions: LocalExplainPoint[]
  limits: string[]
  verification: { total: number; verified: number; unverified: string[]; passed: boolean }
}

/** 对已存策略跑一次回测并落库（行情不可用时 ok=false + error，不假造结果） */
export function runLocalStrategyBacktest(
  id: string,
  payload?: { market?: string; code?: string; count?: number; cash?: number; commission?: number }
) {
  return localJson<{
    ok: boolean
    backtest_id?: string
    backtest: LocalBacktestResult | null
    /** offline_sample 表示断网时用了随包样例行情，不是真实行情 */
    market_source: string | null
    /** 实际使用的标的（留空时由策略自带标的解析） */
    code?: string
    error: string | null
  }>(`/api/strategy/${encodeURIComponent(id)}/backtest/run`, {
    method: 'POST',
    body: JSON.stringify(payload ?? {})
  })
}

/** 解释一次回测（缺省取最新一次）；没跑过回测后端回 404 */
export function explainLocalBacktest(id: string, backtestId?: string) {
  return localJson<LocalBacktestExplanation>(`/api/strategy/${encodeURIComponent(id)}/explain`, {
    method: 'POST',
    body: JSON.stringify(backtestId ? { backtest_id: backtestId } : {})
  })
}

// --- 回测稳健性（内置策略：过拟合 / 参数扫描 / 组合）------------------------
// 这三个端点只接受后端内置策略名（/api/backtest/strategies），不接受本机策略 id。

export interface LocalOverfitResult {
  /** 样本不足时后端只回这个字段 */
  error?: string
  in_sample?: {
    bars: number
    return_pct: number
    max_drawdown_pct: number
    sharpe_ratio: number | null
  }
  out_sample?: {
    bars: number
    return_pct: number
    max_drawdown_pct: number
    sharpe_ratio: number | null
  }
  overfit_score?: number
  is_overfit?: boolean
  warning?: string
}

/** 参数扫描的一格。invalid = 参数本身不成立；error = 这一格没跑出来（都不从网格里删） */
export interface LocalSweepCell {
  params: Record<string, number>
  status: 'ok' | 'invalid' | 'error'
  reason: string | null
  return_pct?: number
  max_drawdown_pct?: number
  sharpe_ratio?: number | null
  win_rate?: number
  final_value?: number
}

/** 扫描的分布概括：整张网格跑成什么样，不给「最优」。 */
export interface LocalSweepSummary {
  cells: number
  ok: number
  invalid: number
  error: number
  positive_share: number | null
  return_min: number | null
  return_max: number | null
  complete: boolean
}

export interface LocalSweepResult {
  count: number
  strategy: string
  grid: Record<string, number[]>
  cells: LocalSweepCell[]
  summary: LocalSweepSummary
  note: string
}

export interface LocalPortfolioSymbol {
  market?: string
  code: string
  weight: number
}

export interface LocalPortfolioResult {
  strategy: string
  symbols: string[]
  weights: Record<string, number>
  initial_cash: number
  final_value: number
  pnl: number
  return_pct: number
  correlation: Record<string, Record<string, number>>
  per_symbol: Record<string, {
    final_value: number
    return_pct: number
    max_drawdown_pct: number
    trades: number
  }>
  equity_curve: Array<{ date: string; value: number }>
}

/** 过拟合检测：样本内/样本外分割（内置策略） */
export function runLocalOverfit(payload: {
  market?: string
  code: string
  strategy: string
  count?: number
  interval?: string
  adjust?: string
  cash?: number
  commission?: number
  params?: Record<string, unknown>
}) {
  return localJson<LocalOverfitResult>('/api/backtest/overfit', {
    method: 'POST',
    body: JSON.stringify({ market: 'USHA', count: 500, interval: 'day', adjust: 'forward', ...payload })
  })
}

/** 参数网格扫描（内置策略；不传 grid 时后端按策略给默认网格）
 *
 * 回的是整张网格：`cells` 按网格顺序排列、不排序，`summary` 只给分布概括。
 * 这里没有「最优参数」字段，界面上也不该自己挑一格出来说事。
 */
export function runLocalParamSweep(payload: {
  market?: string
  code: string
  strategy: string
  count?: number
  interval?: string
  adjust?: string
  cash?: number
  commission?: number
  params?: Record<string, unknown>
}) {
  return localJson<LocalSweepResult>('/api/backtest/sweep', {
    method: 'POST',
    body: JSON.stringify({ market: 'USHA', count: 500, interval: 'day', adjust: 'forward', ...payload })
  })
}

/** 佣金吃掉多少：同一套信号把佣金归零重跑一次
 *
 * 量词是「佣金」不是「成本」：账上真扣的只有佣金，印花税与滑点是估算、不进净值，
 * 所以单列在 `estimated_only`，不并进 `commission_drag`。
 */
export interface LocalCostDragResult {
  error?: string
  strategy?: string
  commission?: number
  actual?: { return_pct: number; final_value: number | null; fee: number | null; trades: number }
  cost_free?: { return_pct: number; final_value: number | null; fee: number; trades: number }
  commission_drag?: { return_pct: number; amount: number }
  estimated_only?: { stamp_tax: number; slippage: number; total: number; pct_of_cash: number | null }
  trades_differ?: boolean
  note?: string
}

/** 佣金吃掉多少：同一套信号把佣金归零重跑一次 */
export function runLocalCostDrag(payload: {
  market?: string
  code: string
  strategy: string
  count?: number
  interval?: string
  adjust?: string
  cash?: number
  commission?: number
  params?: Record<string, unknown>
}) {
  return localJson<LocalCostDragResult>('/api/backtest/cost-drag', {
    method: 'POST',
    body: JSON.stringify({ market: 'USHA', count: 500, interval: 'day', adjust: 'forward', ...payload })
  })
}

/** 多标的组合回测（权重按传入值归一化） */
export function runLocalPortfolioBacktest(payload: {
  symbols: LocalPortfolioSymbol[]
  strategy: string
  count?: number
  interval?: string
  adjust?: string
  cash?: number
  commission?: number
  params?: Record<string, unknown>
}) {
  return localJson<LocalPortfolioResult>('/api/backtest/portfolio', {
    method: 'POST',
    body: JSON.stringify({ count: 500, interval: 'day', adjust: 'forward', ...payload })
  })
}

// --- 风控应急（本机引擎）------------------------------------------------------
// 四个动作都由 quant-desk 的 EmergencyService 兜底（冷却 + 幂等），前端只负责二次确认。

export interface LocalEmergencyAuditEntry {
  at?: string
  action?: string
  channel?: string
  result?: unknown
  [key: string]: unknown
}

function emergencyPost(path: string) {
  return localJson<Record<string, unknown>>(`/api/emergency/${path}`, {
    method: 'POST',
    body: '{}'
  })
}

/** 一键全停：停止所有运行中的策略实例 */
export function emergencyAllStop() {
  return emergencyPost('all-stop')
}

/**
 * 一键全平：``channel=fqgate`` 时只对取得到最新价的标的下限价单，
 * 取不到价的标的会跳过并计入 ``no_price``，绝不猜价。
 */
export function emergencyAllClose(channel = 'kktrade') {
  return localJson<Record<string, unknown>>(
    `/api/emergency/all-close?channel=${encodeURIComponent(channel)}`,
    { method: 'POST', body: '{}' }
  )
}

/** 撤销全部未成交委托 */
export function emergencyCancel(channel = 'kktrade') {
  return localJson<Record<string, unknown>>(
    `/api/emergency/cancel?channel=${encodeURIComponent(channel)}`,
    { method: 'POST', body: '{}' }
  )
}

/** 收紧风控阈值 */
export function emergencyTighten() {
  return emergencyPost('tighten')
}

/** 应急操作审计日志（新的在前，由后端决定） */
export function getEmergencyAudit() {
  return localJson<{ log: LocalEmergencyAuditEntry[] }>('/api/emergency/audit')
}

// --- AI 推理 / 风险扫描 / 行情细粒度（W2 能力接线，2026-11-18）---------------
// 契约以 quant-desk app.py 为准：/api/ai/predict L1035、/api/ai/risk-scan L1047、
// /api/market/depth L1115、/tick L1126、/intraday L1144、/search-symbols L1165。
// 三条纪律：① 503（行情不可用）由 localJson 归一化后抛错，UI 显示明确原因，禁止占位数字；
//           ② 风险扫描返回 enabled=false 时前端隐藏面板而非显示空图；
//           ③ 全部沿用 ownerHeaders，保证个人/企业空间归属不串。

export interface LocalAIPredictResult {
  market: string
  code: string
  [key: string]: unknown
}

/** 单标的 AI 预测（返回结构随模型版本变化，故保留扩展字段） */
export function aiPredict(req: {
  market?: string
  code: string
  count?: number
  horizon?: number
  base_pct?: number
}) {
  return localJson<LocalAIPredictResult>('/api/ai/predict', {
    method: 'POST',
    body: JSON.stringify({ market: 'USHA', ...req })
  })
}

export interface LocalRiskItem {
  code: string
  risk?: number
  suggested_pct?: number
  [key: string]: unknown
}

export interface LocalRiskScanResult {
  enabled: boolean
  items: LocalRiskItem[]
  summary?: Record<string, unknown>
  [key: string]: unknown
}

/**
 * 组合风险扫描。风险模型未启用时后端返回 enabled=false，
 * 调用方据此隐藏面板，不要渲染空图或全 0 占位。
 */
export function aiRiskScan(req: { symbols: string[]; base_pct?: number; max_symbols?: number }) {
  return localJson<LocalRiskScanResult>('/api/ai/risk-scan', {
    method: 'POST',
    body: JSON.stringify(req)
  })
}

/** 五档盘口：后端 503 表示行情不可用，禁止用上一次价格冒充实时 */
export function marketDepth(securities: unknown[]) {
  return localJson<{ source: string; data: unknown }>('/api/market/depth', {
    method: 'POST',
    body: JSON.stringify({ securities })
  })
}

/** 逐笔快照 */
export function marketTick(market: string, code: string) {
  return localJson<{ source: string; data: unknown }>('/api/market/tick', {
    method: 'POST',
    body: JSON.stringify({ market, code })
  })
}

/** 分时数据 */
export function marketIntraday(market: string, code: string) {
  return localJson<{ source: string; data: unknown }>('/api/market/intraday', {
    method: 'POST',
    body: JSON.stringify({ market, code })
  })
}

/** 日线 K 线：回测历史缺 price_curve 时按当次标的/根数补画行情折线 */
export function fetchLocalKlines(payload: {
  market?: string
  code: string
  count?: number
}) {
  return localJson<{
    market: string
    code: string
    count: number
    source: string
    klines: Array<Record<string, unknown>>
  }>('/api/market/klines', {
    method: 'POST',
    body: JSON.stringify({
      market: 'USHA',
      count: 365,
      interval: 'day',
      adjust: 'forward',
      ...payload
    })
  })
}

/** 标的搜索（回测选标的用）；行情不可用时抛错，不返回空列表伪装"无结果" */
export function marketSearchSymbols(pattern: string, needMarket?: string) {
  return localJson<Record<string, unknown>>('/api/market/search-symbols', {
    method: 'POST',
    body: JSON.stringify({ pattern, need_market: needMarket })
  })
}

/** 告警规则 CRUD（后端 /api/alerts/rules 已实现；列表与启用态供 AlertCenter 规则 tab 使用） */
export function listAlertRules() {
  return localJson<{ count: number; rules: Record<string, unknown>[] }>('/api/alerts/rules')
}

export function saveAlertRule(rule: Record<string, unknown>) {
  return localJson<Record<string, unknown>>('/api/alerts/rules', {
    method: 'POST',
    body: JSON.stringify(rule)
  })
}

export function deleteAlertRule(ruleId: string) {
  return localJson<Record<string, unknown>>(`/api/alerts/rules/${encodeURIComponent(ruleId)}`, {
    method: 'DELETE'
  })
}

// --- 个人端工作台 / 状态条（W1-2 / W1-3）-------------------------------------
// 契约以 quant-desk 实测为准（2026-11-09 本机起服务逐个校验）：
// 行情不可用时 /api/health 的 market.online=false 且带 error，不返回任何价格。

export interface LocalMarketHealth {
  online: boolean
  error?: string
  base_url?: string
  [key: string]: unknown
}

export interface LocalHealth {
  ok: boolean
  /**
   * 引擎能力契约版本（quant_desk/api/app.py 的 API_CONTRACT）。
   * 打包运行时包比源码旧一代时这里会缺字段或小于 2，客户端据此提示「引擎需更新」。
   */
  api_contract?: number
  market: LocalMarketHealth
  trader: {
    online: boolean
    sessions?: unknown[]
    provider?: string
    base_url?: string
    channel_healthy?: boolean
    account_ready?: boolean
    live_ready?: boolean
    blocked_reason?: string | null
    error?: string | null
  }
  risk?: Record<string, unknown>
  local_trader?: { connected?: boolean; process_running?: boolean; last_action?: string }
  /** 2.0.1 起 local_fqgate 仅保留兼容形状，实际返回 kkdate 状态 */
  local_fqgate?: {
    exe_path?: string | null
    process_running?: boolean | null
    last_action?: string
    last_error?: string | null
  }
  kkdate?: { online: boolean; base_url?: string; error?: string | null }
  kktrade?: { online: boolean; base_url?: string; channel_state?: Record<string, unknown> }
}

/** 本机引擎 + 行情 + 执行通道健康（状态查询，行情不可用时 online=false 而非报错） */
export function getLocalHealth() {
  return localJson<LocalHealth>('/api/health')
}

export interface LocalTrust {
  current_level: string
  target_level: string
  dry_run: boolean
  days_elapsed: number
  days_needed: number
  win_rate: number
  win_rate_needed: number
  samples: number
  samples_needed: number
  incidents: number
  can_upgrade: boolean
  blockers: string[]
}

/** 信任阶梯（L0-L4）：状态条展示当前/下一级，工作台「最近复盘」展示解锁缺口 */
export function getLocalTrust() {
  return localJson<LocalTrust>('/api/trust')
}

/** T+5 结算结果：没有结算时接口返回 null，界面必须显示"待结算"而不是 0 或空 */
export interface LocalAdviceOutcome {
  advice_id: string
  settle_date: string
  horizon_days: number
  price_at_settle: number
  pnl_pct: number
  hit_stop: boolean
  outcome: 'win' | 'loss' | 'flat' | string
}

export interface LocalAdvice {
  id: string
  created_at: string
  trade_date: string
  symbol: string
  market: string
  side: 'buy' | 'sell' | string
  qty: number
  price_ref: number | null
  stop_loss: number | null
  position_pct: number | null
  thesis: string | null
  confidence: 'low' | 'medium' | 'high' | string
  evidence: Record<string, unknown>
  status: 'proposed' | 'accepted' | 'rejected' | 'executed' | 'expired' | string
  decided_at: string | null
  /** 拒绝原因码：too_expensive / disagree_logic / already_bought / qty_adjusted */
  reject_reason: string | null
  order_client_id: string | null
  source: string
  /** 仅 `with_outcome=true` 的列表与详情带这个字段 */
  outcome?: LocalAdviceOutcome | null
}

export interface LocalAdviceList {
  count: number
  items: LocalAdvice[]
}

/** 建议台账（待你处理 = status=proposed；可按拒绝原因筛出）
 *
 * `withOutcome` 让服务端一次带上 T+5 结算列（W3-1 台账），否则列表里没有 outcome。
 */
export function listLocalAdvice(
  params: {
    status?: string
    symbol?: string
    date?: string
    reject_reason?: string
    withOutcome?: boolean
  } = {}
) {
  const qs = new URLSearchParams()
  if (params.status) qs.set('status', params.status)
  if (params.symbol) qs.set('symbol', params.symbol)
  if (params.date) qs.set('date', params.date)
  if (params.reject_reason) qs.set('reject_reason', params.reject_reason)
  if (params.withOutcome) qs.set('with_outcome', 'true')
  const suffix = qs.toString()
  return localJson<LocalAdviceList>(`/api/advice${suffix ? `?${suffix}` : ''}`)
}

/** 台账下钻：建议详情 + 证据链 + 结算结果（无结算为 null） */
export function getLocalAdviceDetail(adviceId: string) {
  return localJson<{ advice: LocalAdvice; outcome: LocalAdviceOutcome | null }>(
    `/api/advice/${encodeURIComponent(adviceId)}`
  )
}

/** 用户决策：accept / reject。拒绝必须带原因码（后端缺 reason 会 422）
 *
 * accept 还要带 `nonce` + `pin`（W2-3）：nonce 由 `issueConfirmNonce()` 当场签发，
 * 60 秒有效且一次性；改量同理。
 */
export function decideLocalAdvice(
  adviceId: string,
  decision: 'accept' | 'reject',
  rejectReason?: 'too_expensive' | 'disagree_logic' | 'already_bought',
  confirm?: { nonce: string; pin: string }
) {
  return localJson<LocalAdvice>(`/api/advice/${encodeURIComponent(adviceId)}/decide`, {
    method: 'POST',
    body: JSON.stringify(
      decision === 'reject'
        ? { decision, reject_reason: rejectReason }
        : { decision, nonce: confirm?.nonce, pin: confirm?.pin }
    ),
  })
}

/** 改量：原建议记 rejected(qty_adjusted)，按新数量返回一条新的 proposed 建议 */
export function reviseLocalAdvice(
  adviceId: string,
  qty: number,
  stopLoss?: number | null,
  confirm?: { nonce: string; pin: string }
) {
  return localJson<LocalAdvice>(`/api/advice/${encodeURIComponent(adviceId)}/revise`, {
    method: 'POST',
    body: JSON.stringify({
      qty,
      ...(stopLoss === undefined ? {} : { stop_loss: stopLoss }),
      nonce: confirm?.nonce,
      pin: confirm?.pin,
    }),
  })
}

/** 确认校验状态：是否已设 PIN、是否锁定、nonce 有效期 */
export interface LocalConfirmState {
  pin_set: boolean
  updated_at: string | null
  failed_attempts: number
  locked: boolean
  lock_remaining_secs: number
  nonce_ttl_secs: number
}

export function getLocalConfirmState() {
  return localJson<LocalConfirmState>('/api/confirm/state')
}

/** 设置 / 重置确认 PIN（6 位数字，服务端只存派生值） */
export function setLocalConfirmPin(pin: string) {
  return localJson<LocalConfirmState>('/api/confirm/pin', {
    method: 'POST',
    body: JSON.stringify({ pin }),
  })
}

/** 签发一次性 nonce：过期或已用都会在提交时被服务端拒掉 */
export function issueLocalConfirmNonce() {
  return localJson<{ nonce: string; expires_in: number }>('/api/confirm/nonce', {
    method: 'POST',
  })
}

/** 回执状态：券商拿不到消息时归 submitted_unconfirmed，只允许查询委托 */
export type LocalReceiptState =
  | 'not_accepted'
  | 'not_submitted'
  | 'submitted_unconfirmed'
  | 'accepted_pending'
  | 'partially_filled'
  | 'filled'
  | 'broker_rejected'
  | 'cancelled'

export interface LocalReceiptAction {
  key: 'query_order' | 'cancel_order' | 'place_order'
  label: string
}

export interface LocalReceipt {
  advice_id: string
  symbol: string
  side: string
  qty: number
  client_order_id: string | null
  state: LocalReceiptState
  state_text: string
  order: { filled_qty: number | null; avg_price: number | null } | null
  position: {
    before: { qty: number | null; cost: number | null } | null
    after: { qty: number | null; cost: number | null } | null
    delta: { before_qty: number; after_qty: number; delta_qty: number } | null
  } | null
  review: { state: 'settled' | 'pending'; result: string | null; note: string | null } | null
  actions: LocalReceiptAction[]
  can_place_again: boolean
  notes: string[]
  as_of: string
}

/** 回执卡数据：委托号/状态/成交/持仓变化/复核结果，全部由服务端装配 */
export function getLocalAdviceReceipt(adviceId: string) {
  return localJson<LocalReceipt>(`/api/advice/${encodeURIComponent(adviceId)}/receipt`)
}

export interface LocalAdviceStats {
  period: string
  total: number
  accepted: number
  rejected: number
  executed: number
  expired: number
  settled: number
  win_rate: number
  avg_pnl_pct: number
  accept_rate: number
}

/** 近一周/一月的建议与结算统计（最近复盘的数据源） */
export function getLocalAdviceStats(period: 'week' | 'month' = 'week') {
  return localJson<LocalAdviceStats>(`/api/advice/stats?period=${period}`)
}

/** 复盘数据状态：partial 表示有数据源没读到，界面必须把 errors 显示出来 */
export interface LocalReviewBase {
  status: 'ok' | 'partial' | string
  errors: string[]
  generated_at: string
}

export interface LocalDailyReview extends LocalReviewBase {
  date: string
  headline: string
  counts: {
    proposed: number
    accepted: number
    rejected: number
    executed: number
    expired: number
    total: number
  }
  settled: number
  notes: string[]
  rows: Array<{
    id: string
    symbol: string
    side: string
    qty: number
    status: string
    status_text: string
    reject_reason: string | null
    ordered: boolean
    pnl_pct: number | null
    outcome: string | null
  }>
  schedule: { at: string; mode: string; note: string }
}

export interface LocalWeeklyReview extends LocalReviewBase {
  week: { from: string; to: string }
  headline: string
  said: {
    total: number
    buy: number
    sell: number
    accepted: number
    rejected: number
    proposed: number
    expired: number
  }
  did: { ordered: number; executed: number; accepted_not_ordered: number }
  gaps: Array<{ key: string; label: string; count: number }>
  rejects: Record<string, number>
  settled: number
  win_rate: number | null
  avg_pnl_pct: number | null
  notes: string[]
  rows: Array<Record<string, unknown>>
}

/** 当日复盘卡（15:10 口径；本机按需计算，响应里带 schedule 说明） */
export function getLocalDailyReview(date?: string) {
  const qs = date ? `?date=${encodeURIComponent(date)}` : ''
  return localJson<LocalDailyReview>(`/api/review/daily${qs}`)
}

/** 周报「说过 vs 做过」：建议数与真实委托数分开算 */
export function getLocalWeeklyReview(date?: string) {
  const qs = date ? `?date=${encodeURIComponent(date)}` : ''
  return localJson<LocalWeeklyReview>(`/api/review/week${qs}`)
}

// --- 长期记忆（W3-4）-------------------------------------------------------

export type LocalMemoryCategory = 'preference' | 'lesson' | 'incident'

/** 一条长期记忆。来源（source + source_type）必填——没有来源的记忆不允许进入 */
export interface LocalMemory {
  id: string
  category: LocalMemoryCategory | string
  key: string
  value: string
  source: string
  source_type: string
  created_at: string
  updated_at: string
  expired: boolean
}

/**
 * 读取长期记忆。**不分归属空间**（all_owners=true）：
 * Agent 经 MCP 写入的记忆没有归属头，按个人空间过滤会一条都看不到。
 * include_expired=true：过期条目也要看得见，否则用户以为删掉了。
 */
export function listLocalMemory(category?: LocalMemoryCategory) {
  const qs = new URLSearchParams({ all_owners: 'true', include_expired: 'true' })
  if (category) qs.set('category', category)
  return localJson<{ count: number; items: LocalMemory[] }>(`/api/memory?${qs.toString()}`)
}

/** 删除长期记忆。incident 由服务端拒绝（409），界面必须如实显示 */
export function deleteLocalMemory(id: string) {
  return localJson<{ deleted: string }>(
    `/api/memory/${encodeURIComponent(id)}?all_owners=true`, { method: 'DELETE' })
}

// --- 告警（W4-1）----------------------------------------------------------

/** 一条告警记录。level 三档：P0 打断 / P1 进中心 / P2 进简报 */
export interface LocalAlert {
  id: string
  rule_id: string
  symbol: string | null
  level: 'P0' | 'P1' | 'P2' | string
  triggered_at: string
  trigger_value: string
  message: string
  delivered_channels: string
  ack_at: string | null
  /** 仅 dedup=true 时返回：同一规则累计触发次数（>=1） */
  repeat_count?: number
  /** 仅 dedup=true 时返回：该规则最早 / 最近一次触发时间 */
  first_triggered_at?: string
  latest_triggered_at?: string
}

/** 告警列表。acked=false 只看未确认；level 只取一档；dedup 把同规则重复触发折叠成一个事件 */
export function listLocalAlerts(opts: {
  date?: string
  level?: string
  acked?: boolean
  dedup?: boolean
} = {}) {
  const qs = new URLSearchParams()
  if (opts.date) qs.set('date', opts.date)
  if (opts.level) qs.set('level', opts.level)
  if (opts.acked !== undefined) qs.set('acked', String(opts.acked))
  if (opts.dedup) qs.set('dedup', 'true')
  const tail = qs.toString() ? `?${qs.toString()}` : ''
  return localJson<{
    count: number
    items: LocalAlert[]
    /** dedup=true 时返回：折叠前的原始记录条数 */
    raw_count?: number
  }>(`/api/alerts${tail}`)
}

/** 确认告警（处理后调用）。确认不是删除，记录仍留档 */
export function ackLocalAlert(id: string) {
  return localJson<{ acked: boolean }>(
    `/api/alerts/${encodeURIComponent(id)}/ack`, { method: 'POST' })
}

/**
 * 按折叠组确认：dedup 折叠出来的是"一个事件"，同 rule_id + 标的 + 级别的
 * 未确认记录必须一起归档。只 ack 最新一条，组里历史行仍会让事件"复活"。
 */
export function ackLocalAlertGroup(opts: {
  rule_id: string
  symbol?: string | null
  level?: string
}) {
  return localJson<{ acked: number }>('/api/alerts/ack-group', {
    method: 'POST',
    body: JSON.stringify({
      rule_id: opts.rule_id,
      symbol: opts.symbol ?? null,
      level: opts.level,
    }),
  })
}

/** 批量确认历史告警（一次性归档）：只写 ack_at，不删记录；before 可选 */
export function ackAllLocalAlerts(before?: string) {
  const q = before ? `?before=${encodeURIComponent(before)}` : ''
  return localJson<{ acked: number }>(`/api/alerts/ack-all${q}`, { method: 'POST' })
}

/** 「为什么推给我」（W6-3）：规则 + 当时的值 + 判级理由 + 防骚扰计数 */
export interface LocalAlertWhy {
  alert_id: string
  rule_id: string
  rule_type: string
  rule_label: string
  /** 规则可能已被删除：false 时阈值无法追溯，界面必须说出来 */
  rule_exists: boolean
  level: string
  level_reason: string
  condition: string
  values: { key: string; label: string; value: string }[]
  throttle: {
    cooldown_secs: number
    daily_limit: number
    pushed_today: number
    suppressed_today: number
    cooldown_remaining_secs: number
  }
  channels: string[]
  /** 合并汇总条目：不是一次新的命中 */
  is_digest: boolean
  summary: string
  trace: { step: string; detail: string }[]
}

/** 取一条告警的推送原因。404 = 告警不存在，不是"没有原因" */
export function getLocalAlertWhy(id: string) {
  return localJson<LocalAlertWhy>(`/api/alerts/${encodeURIComponent(id)}/why`)
}

export interface LocalStrategy {
  id: string
  name: string
  description: string
  status: 'draft' | 'verified' | 'simulating' | 'live' | 'stopped' | string
  version: number
  explanation: string
  tags: string[]
  source: string
  created_at: string
  updated_at: string
  /** 策略参数（含 assumptions / template / symbol 等）；详情弹窗直接读这份 */
  params?: Record<string, unknown>
  /** 策略 Python 源码：列表摘要不需要，详情弹窗按需展示 */
  code?: string
  /** D3 转存前置：local_only（只在本机）/ cloud_linked（云端已有副本） */
  storage_state?: 'local_only' | 'cloud_linked'
  /** 云端记录 id，转存成功后由本机记下 */
  cloud_id?: string | null
  /** 本机视角的修订号（转存时作为云端初版 rev=1） */
  rev?: number
  /** 策略级运行位置，与会话模式正交 */
  run_target?: 'local' | 'cloud'
  /** 数据契约：策略声明需要哪些数据能力（P1，缺省=只依赖日线） */
  data_requirements?: Record<string, unknown>
}

/** 本机策略列表（按当前归属过滤，后端 owner_scope 透传；策略开发页/策略库共用） */
export function listLocalStrategies(params: { status?: string } = {}) {
  const suffix = params.status ? `?status=${encodeURIComponent(params.status)}` : ''
  return localJson<{ count: number; items: LocalStrategy[] }>(`/api/strategy${suffix}`)
}

/** 一条策略的完整资料：主体 + 版本历史 + 回测记录（详情弹窗一次取齐） */
export interface LocalStrategyBacktestRow {
  id: string
  strategy_id: string
  market: string
  code: string
  count: number
  result: Record<string, unknown>
  created_at: string
}

export interface LocalStrategyDetail {
  strategy: LocalStrategy
  versions: LocalStrategyVersion[]
  backtests: LocalStrategyBacktestRow[]
}

export function getLocalStrategyDetail(id: string) {
  return localJson<LocalStrategyDetail>(`/api/strategy/${encodeURIComponent(id)}`)
}

/** 删除一份本机策略：版本历史与回测记录一并清除，不可恢复 */
export function deleteLocalStrategy(id: string) {
  return localJson<{ deleted: string }>(`/api/strategy/${encodeURIComponent(id)}`, {
    method: 'DELETE'
  })
}

/**
 * 策略状态流转（引擎侧状态机校验，非法目标回 409 + 中文原因）。
 *
 * 产品口径：draft = 草稿（未发布）、verified = 已发布（可启动运行）、
 * simulating/live = 运行中、stopped = 已停用。只有 verified 才能启动运行，
 * 所以"发布"就是 draft → verified，"撤回发布"是 verified → draft。
 */
export function transitionLocalStrategy(
  id: string,
  status: 'draft' | 'verified' | 'simulating' | 'live' | 'stopped'
) {
  return localJson<LocalStrategy>(`/api/strategy/${encodeURIComponent(id)}/transition`, {
    method: 'POST',
    body: JSON.stringify({ status })
  })
}

/**
 * 转存成功后记账：把本机策略标成 `cloud_linked` 并记下云端 id。
 *
 * **不负责上传**——上传必须由用户在"代码将上传并保存在云端"的确认后触发
 * （P3 的云端 runner 一并做）。这里单独暴露，是为了让 `checkRunTarget`
 * 里的 `cloud_linked` 条件真的能成立，而不是永远停在 `local_only`。
 */
export function markLocalStrategyCloudLinked(id: string, cloudId: string, rev = 1) {
  return localJson<LocalStrategy>(`/api/strategy/${encodeURIComponent(id)}/cloud-link`, {
    method: 'POST',
    body: JSON.stringify({ cloud_id: cloudId, rev })
  })
}

/**
 * 取消转存（二期的反向动作）：本机退回 local_only，之后的成交只留本机。
 *
 * 明确不删云端副本——云端那份可能被网页端引用或正在运行，删不删由用户在网页端决定；
 * 引擎侧也会把 run_target 回落 local，避免留下指向不存在副本的云端运行意图。
 */
export function unlinkLocalStrategyFromCloud(id: string) {
  return localJson<LocalStrategy>(`/api/strategy/${encodeURIComponent(id)}/cloud-unlink`, {
    method: 'POST'
  })
}

/**
 * 把一份本机策略**真的上传**到云端策略库，成功后记下 cloud_id（D3 的"先转存"）。
 *
 * 为什么上传发起方是前端而不是本机引擎：Java 侧 `/quant/strategy` 走登录态鉴权，
 * token 只在客户端里（引擎进程没有）。引擎只负责本机库与记账，不碰云端 token。
 *
 * 幂等：`strategyCode` 由本机 id 派生（**不再带时间戳**），并附带
 * `originClientId + originRev`，Java 侧按 (用户, originClientId) upsert：
 * 重复转存只更新同一条云端记录，不会再堆出重复策略。
 *
 * 两段式：先 `POST /quant/strategy` 拿云端 strategyId，再 `cloud-link` 记账。
 * 记账失败不回滚云端记录——云端已经有一份副本，本机只是"没记住它在哪"，
 * 下一次转存会按 originClientId 找到同一条并补记账。
 */
export async function uploadLocalStrategyToCloud(id: string, name?: string): Promise<{
  cloudId: string
  strategy: LocalStrategy
}> {
  const detail = await localJson<{ count: number; items: LocalStrategyVersion[] }>(
    `/api/strategy/${encodeURIComponent(id)}/versions`
  )
  const latest = [...(detail.items || [])].sort((a, b) => b.version - a.version)[0]
  if (!latest?.code) throw new Error('这份策略没有可上传的代码：先在本机保存一个版本')

  // 本机跑 backtrader（class X(bt.Strategy)），云端只认 quant.BaseStrategy 且沙箱禁止
  // import backtrader：原样上传等于传一份云端跑不动的副本，云端回测会报
  // "name 'bt' is not defined"，发布门禁也就永远过不去。内置模板能翻成云端方言时
  // 优先传译版；翻不出来的仍传原文（至少云端能看代码），由云端回测的报错提示用户。
  const cloudCode = toCloudStrategyCode(latest.params as Record<string, unknown> | undefined)
  const uploadSource = cloudCode || latest.code
  const translated = Boolean(cloudCode)

  // 稳定业务键：由本机 id 派生，重传得到同一个 strategyCode（幂等，不再是新记录）
  const strategyCode = `KKL_${id.replace(/[^0-9A-Za-z]/g, '').slice(0, 8).toUpperCase()}`
  // 云端请求层按需加载：只有真的转存才把 quant.ts（→ axios/网关/router）拖进导入图，
  // 单机模式的请求路径不该因为"存在一个上传函数"就多背整条云端链路。
  const { addStrategy } = await import('./quant')
  const res: any = await addStrategy({
    strategyName: name?.trim() || `本机策略 ${id.slice(-6)}`,
    strategyCode,
    // Java 侧 strategy_source 就是"策略源码"，与 pythonClass 配合时源码优先
    strategySource: uploadSource,
    strategyJson: JSON.stringify(latest.params ?? {}),
    paramsSchema: JSON.stringify(Object.keys(latest.params ?? {}).map((k) => ({ name: k, type: 'number' }))),
    strategyType: 'Python 自定义',
    market: 'A股',
    frequency: '日线',
    status: 'DRAFT',
    description: `由 kk-desktop 本机策略转存（本机 id: ${id}，版本 ${latest.version}${translated ? '，云端方言译版' : ''}）`,
    // 转存幂等键：云端据此 upsert，而不是每次新建
    originClientId: id,
    originRev: latest.version
  })
  const body = res?.data ?? res
  const cloudId = String(body?.data ?? '')
  if (!cloudId) throw new Error(body?.msg || '云端没有返回 strategyId，转存未完成')

  try {
    // 记下"云端这个副本对应本机哪个修订号"，next 转存据此判断是否要覆盖
    const strategy = await markLocalStrategyCloudLinked(id, cloudId, latest.version)
    return { cloudId, strategy }
  } catch (e) {
    // 版本冲突（409）：云端副本比这次转存所基于的修订号新，本机拒绝覆盖并已落下
    // 一条 sync_conflict。这不是"记账失败"，要把用户引到裁决界面，而不是让他重试。
    if (e instanceof LocalApiError && e.status === 409) {
      const err = new Error(e.message) as Error & { cloudId?: string; conflict?: boolean }
      err.cloudId = cloudId
      err.conflict = true
      throw err
    }
    // 云端已落库、本机没记住位置：把云端 id 塞进错误里，别让这条副本变成"孤儿"
    const err = new Error(
      `云端已保存（id ${cloudId}），但本机记账失败：${(e as Error)?.message || '未知原因'}`
    ) as Error & { cloudId?: string }
    err.cloudId = cloudId
    throw err
  }
}

/**
 * 把单机模式产生的成交回执补传到云端账本（仅在线模式、有登录 token 时可用）。
 *
 * 三段式，Python 全程不出网（token 只在前端）：
 *   1. 读本机 outbox pending（带 owner 归属，只拿到本账号的单）；
 *   2. 用主网关 axios（Bearer token）POST 到 Java `/quant/order-receipt/sync`；
 *   3. 把 Java 确认的 entryId 回 ack，标记本地已同步（幂等，重复补传不会重复计数）。
 *
 * 任一环节失败都不抛给调用方 UI——补传是后台对账能力，不该打断用户下单；
 * 返回状态供「账本同步」状态卡展示。
 */
export * from './local/sync'

// ==================== F09 设置同步：本机兜底缓存 ====================
// 权威在云端（6.2.9），本机这份只在"云端不可用/单机模式"时兜底，
// 落 local_profile.settings_json（v13 加列），按归属分开记，不跨账号复用。

export interface LocalSettingsCache {
  settings: Record<string, string>
  updatedAt?: string | null
  syncedAt?: string | null
  /** 有本机改动还没被云端确认：界面显示"云端未同步"，下次修改/登录时重试 */
  dirty: boolean
  /** 这份缓存属于哪个归属：GUEST / PERSON:<id> */
  ownerKey: string
  /** cache=有本机缓存；owner_changed=上一归属的缓存，已按默认值重新水合 */
  source: 'cache' | 'empty' | 'owner_changed' | 'no_schema' | string
}

/** 读本机设置缓存（纯本地，不出网；单机模式同样可用） */
export function getLocalSettingsCache() {
  return localJson<LocalSettingsCache>('/api/local/settings')
}

/** 写本机缓存（界面即时生效），默认置 dirty 等云端确认 */
export function putLocalSettingsCache(settings: Record<string, string>) {
  return localJson<LocalSettingsCache>('/api/local/settings', {
    method: 'PUT',
    body: JSON.stringify({ settings })
  })
}

/** 云端水合成功：以云端为准整体覆盖本机缓存并清 dirty */
export function saveLocalSettingsFromCloud(settings: Record<string, string>, syncedAt?: string) {
  return localJson<LocalSettingsCache>('/api/local/settings/from-cloud', {
    method: 'POST',
    body: JSON.stringify({ settings, syncedAt })
  })
}

/** 云端 PUT 成功：清 dirty（没带回包值时保留本机值，不回滚用户刚改的） */
export function markLocalSettingsSynced(settings?: Record<string, string>) {
  return localJson<LocalSettingsCache>('/api/local/settings/mark-synced', {
    method: 'POST',
    body: JSON.stringify(settings ? { settings } : {})
  })
}

/** 恢复默认：只重置白名单内的键，不碰券商账号与密钥 */
export function resetLocalSettings() {
  return localJson<LocalSettingsCache>('/api/local/settings/reset', { method: 'POST' })
}

export * from './local/ops'
