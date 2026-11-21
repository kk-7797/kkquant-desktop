import axios from 'axios'

const http = axios.create({ baseURL: '/api', timeout: 35000 })

export interface Envelope {
  ok: boolean
  status: string
  code: string
  data: any
  error_class?: string | null
  message?: string
  unconfirmed?: boolean
}

export interface Health {
  ok: boolean
  market: { online: boolean; error?: string | null; base_url: string }
  trader: { online: boolean; sessions: Session[] }
  risk: RiskSummary
}

export interface Session {
  device_id: string
  label: string
  user_id: string
  tenant_id: string
  client_ver: string
  broker: string | null
  account_name: string | null
  connected_secs: number
}

export interface RiskSummary {
  dry_run: boolean
  allowed_symbols: string[] | null
  max_order_value: number | null
  daily_cap: number | null
  max_qty: number | null
  used_value: number
  orders: number
}

/** 通道启用前置（GET /api/trade-channels 的 enablement）。blockers 非空即 ready=false */
export interface ChannelEnablement {
  ready: boolean
  blockers: string[]
  /** 机器可读码：token_missing / allow_live_off / pregate_blocked（旧版后端可能缺省） */
  blocker_codes?: string[]
  warnings: string[]
}

/** 单条通道状态（spec/pregate/enablement 节选，其余字段透传） */
export interface TradeChannelStatus {
  spec?: { code?: string; name?: string }
  pregate?: { status?: string; block_reason?: string }
  enablement?: ChannelEnablement
  live_allowed?: boolean
}

export interface TradeChannelsResult {
  ok: boolean
  channels: TradeChannelStatus[]
}

export interface BacktestResult {
  strategy: string
  initial_cash: number
  final_value: number
  pnl: number
  return_pct: number
  max_drawdown_pct: number
  trades: { total: number; won: number; lost: number; win_rate: number }
  fills: any[]
  equity_curve: { date: string; value: number }[]
  bars: number
}

async function get<T>(url: string, params?: any): Promise<T> {
  const res = await http.get(url, { params })
  return res.data
}

async function post<T>(url: string, body?: any): Promise<T> {
  const res = await http.post(url, body)
  return res.data
}

export const api = {
  health: () => get<Health>('/health'),
  risk: () => get<RiskSummary>('/risk'),
  /** 全通道协议状态 + 启用前置（供通道下拉按 enablement.ready 置灰并展示 blockers） */
  tradeChannels: (force = false) =>
    get<TradeChannelsResult>('/trade-channels', force ? { force: true } : undefined),

  // Octop · AI 对话
  chat: (message: string) =>
    post<{ reply: string; tool_calls: any[]; advice_card: any | null }>('/chat', { message }),

  marketHealth: () => get<any>('/market/health'),
  quote: (securities: string[], marketGroup = 'cn') =>
    post<any>('/market/quote', { securities, market_group: marketGroup }),
  klines: (market: string, code: string, count: number, interval = 'day', adjust = 'forward') =>
    post<{ klines: any[]; source?: string }>('/market/klines', { market, code, count, interval, adjust }),

  // --- AI 预测（知识蒸馏模型 / 规则基线） --------------------------------
  aiPredict: (market: string, code: string, count?: number, horizon?: number) =>
    post<{
      market: string; code: string; symbol: string; horizon_days: number
      prob_up: number; signal: string; model: string
      kline_count: number; source: string; generated_at: string; note?: string
    }>('/ai/predict', { market, code, count, horizon }),

  // 只读查询支持 channel：默认 guling(relay)，传 'fqgate' 时读插件交易通道口径
  balance: (channel = 'guling') => get<Envelope>('/trader/balance', { channel }),
  position: (channel = 'guling') => get<Envelope>('/trader/position', { channel }),
  ordersActive: (channel = 'guling') => get<Envelope>('/trader/orders-active', { channel }),
  ordersFilled: (channel = 'guling') => get<Envelope>('/trader/orders-filled', { channel }),
  accounts: () => get<Envelope>('/trader/accounts'),
  settlement: (dateRange = '', channel = 'guling') =>
    get<Envelope>('/trader/settlement', { date_range: dateRange, channel }),
  watchlist: () => get<Envelope>('/trader/watchlist'),
  queryOrder: (payload: { client_order_id?: string | null; entrust_no?: string | null; channel?: string }) =>
    post<Envelope>('/trader/query-order', payload),
  traderTools: () => get<Envelope>('/trader/tools'),
  switchAccount: (slot: number) => post<Envelope>('/trader/switch-account', { slot }),

  placeOrder: (payload: {
    side: 'buy' | 'sell'; stock_no: string; amount: number
    price?: number | null; order_type?: string
    client_order_id?: string | null; device_id?: string | null
    advice_id?: string | null
    /** 目标通道：默认 guling(relay)；fqgate 只支持限价单且必须带价 */
    channel?: string
  }) => post<Envelope>('/order', payload),
  cancelOrder: (entrustNo: string, clientOrderId?: string | null,
               opts?: { channel?: string; market?: string; code?: string }) =>
    post<Envelope>('/order/cancel', {
      entrust_no: entrustNo,
      client_order_id: clientOrderId,
      channel: opts?.channel,
      market: opts?.market,
      code: opts?.code,
    }),
  confirmExternalCancel: (payload: {
    confirmation_token: string; entrust_no?: string | null
    client_order_id?: string | null
  }) => post<Envelope>('/order/confirm-external-cancel', payload),

  adviceList: (params?: { date?: string; status?: string; symbol?: string }) =>
    get<{ count: number; items: any[] }>('/advice', params),
  adviceCreate: (payload: any) => post<any>('/advice', payload),
  adviceDetail: (id: string) => get<any>(`/advice/${id}`),
  adviceDecide: (id: string, decision: 'accept' | 'reject', orderClientId?: string) =>
    post<any>(`/advice/${id}/decide`, { decision, order_client_id: orderClientId }),
  adviceStats: (period: string = 'week') => get<any>('/advice/stats', { period }),
  adviceExpire: () => post<any>('/advice/expire'),

  alertRules: () => get<{ count: number; rules: any[] }>('/alerts/rules'),
  alertRuleSet: (rule: any) => post<any>('/alerts/rules', rule),
  alertRuleDelete: (id: string) => http.delete(`/alerts/rules/${id}`),
  alertsList: (params?: { date?: string; level?: string }) =>
    get<{ count: number; items: any[] }>('/alerts', params),
  alertAck: (id: string) => post<any>(`/alerts/${id}/ack`),

  memoryList: (params?: { category?: string; include_expired?: boolean }) =>
    get<{ count: number; items: any[] }>('/memory', params),
  memoryCreate: (payload: any) => post<any>('/memory', payload),
  memoryUpdate: (id: string, payload: any) => http.put(`/memory/${id}`, payload).then(r => r.data),
  memoryDelete: (id: string) => http.delete(`/memory/${id}`).then(r => r.data),

  trust: () => get<any>('/trust'),

  strategyList: (params?: { status?: string; tag?: string }) =>
    get<{ count: number; items: any[] }>('/strategy', params),
  strategyCreate: (payload: any) => post<any>('/strategy', payload),
  strategyDetail: (id: string) => get<any>(`/strategy/${id}`),
  strategyUpdate: (id: string, payload: any) => http.put(`/strategy/${id}`, payload).then(r => r.data),
  strategyTransition: (id: string, status: string) => post<any>(`/strategy/${id}/transition`, { status }),
  strategyRollback: (id: string, version: number) => post<any>(`/strategy/${id}/rollback`, { version }),
  strategyDelete: (id: string) => http.delete(`/strategy/${id}`).then(r => r.data),
  strategyBacktests: (id: string) => get<{ count: number; items: any[] }>(`/strategy/${id}/backtest`),
  tradingRules: () => get<any>('/trading-rules'),
  emergencyAllStop: () => post<any>('/emergency/all-stop'),
  emergencyAllClose: () => post<any>('/emergency/all-close'),
  emergencyCancel: () => post<any>('/emergency/cancel'),
  emergencyTighten: () => post<any>('/emergency/tighten'),
  emergencyAudit: () => get<any>('/emergency/audit'),

  strategies: () => get<{ strategies: string[] }>('/backtest/strategies'),
  backtest: (payload: {
    market: string; code: string; strategy: string
    count: number; cash: number; interval?: string; adjust?: string
    commission?: number; params?: any
  }) => post<BacktestResult>('/backtest', payload),
  portfolioBacktest: (payload: {
    symbols: { market: string; code: string; weight: number }[]
    strategy: string; count: number; cash: number
    interval?: string; adjust?: string; commission?: number; params?: any
  }) => post<any>('/backtest/portfolio', payload),

  // --- 策略产品线 P2 -----------------------------------------------------
  strategyTemplates: () => get<{ count: number; templates: any[] }>('/strategy/templates'),
  strategyGenerate: (payload: {
    mode: 'template' | 'free'; name: string; template?: string | null
    params?: any; code?: string | null; explanation?: string
    tags?: string[]; auto_backtest?: boolean
    backtest_market?: string; backtest_code?: string; backtest_count?: number
  }) => post<any>('/strategy/generate', payload),
  strategyDecay: (id: string) =>
    get<{ strategy_id: string; overall_level: string; action: string; action_reason: string; can_disable: boolean; metrics: any[] }>(`/strategy/${id}/decay`),
  strategyDecayEvaluate: (id: string) =>
    post<any>(`/strategy/${id}/decay/evaluate`),

  // --- 策略广场 ----------------------------------------------------------
  plazaList: (params?: { source?: string; tag?: string }) =>
    get<{ count: number; items: any[] }>('/strategy-plaza', params),
  plazaDetail: (id: string) => get<any>(`/strategy-plaza/${id}`),
  plazaPublish: (payload: any) => post<any>('/strategy-plaza', payload),
  plazaImport: (id: string) => post<any>(`/strategy-plaza/${id}/import`),

  // --- 多账户 ------------------------------------------------------------
  accountsManaged: () => get<{ current_slot: number; current: any | null; accounts: any[] }>('/accounts'),
  accountCreate: (payload: any) => post<any>('/accounts', payload),
  accountUpdate: (slot: number, payload: any) => http.put(`/accounts/${slot}`, payload).then(r => r.data),
  accountDelete: (slot: number) => http.delete(`/accounts/${slot}`).then(r => r.data),
  accountSwitch: (slot: number) => post<any>(`/accounts/${slot}/switch`),

  // --- 资金分配 ----------------------------------------------------------
  allocationSummary: () => get<any>('/allocation'),
  allocationGet: (sid: string) => get<any>(`/strategy/${sid}/allocation`),
  allocationSet: (sid: string, payload: { method: string; fixed_capital?: number; weight?: number }) =>
    http.put(`/strategy/${sid}/allocation`, payload).then(r => r.data),
  allocationResetDaily: () => post<any>('/allocation/reset-daily'),

  // --- LLM 配置 ----------------------------------------------------------
  llmConfig: () => get<{
    enabled: boolean; provider: string; api_key: string; api_key_set: boolean
    base_url: string; model: string; temperature: number; max_tokens: number
  }>('/llm/config'),
  llmConfigUpdate: (payload: {
    enabled?: boolean; provider?: string; api_key?: string
    base_url?: string; model?: string; temperature?: number; max_tokens?: number
  }) => http.put('/llm/config', payload).then(r => r.data),
  llmTest: () => post<{ ok: boolean; latency_ms?: number; model?: string; error?: string }>('/llm/test'),

  // --- 策略信号 ----------------------------------------------------------
  signalsList: (params?: { strategy_id?: string; symbol?: string; conflict_status?: string }) =>
    get<{ count: number; items: any[] }>('/signals', params),
  signalCreate: (payload: any) => post<any>('/signals', payload),
  signalResolve: (id: string, accept: boolean) =>
    post<any>(`/signals/${id}/resolve`, { accept }),
}

/** 事件流 WebSocket：受控端上下线 / 委托变化 / RPC 事件。 */
export function eventsWs(onEvent: (e: any) => void, onHello?: (s: any) => void): () => void {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  const ws = new WebSocket(`${proto}://${location.host}/api/ws/events`)
  ws.onmessage = (ev) => {
    try {
      const msg = JSON.parse(ev.data)
      if (msg.type === 'hello') onHello?.(msg)
      else onEvent(msg)
    } catch { /* ignore */ }
  }
  return () => ws.close()
}

/** 把后端错误整理成人话（后端已带 contract v2 的 message）。 */
export function errText(e: any): string {
  const data = e?.response?.data
  if (typeof data?.detail === 'string') return data.detail
  if (Array.isArray(data?.detail)) return data.detail.map((d: any) => d.msg ?? JSON.stringify(d)).join('; ')
  if (typeof data === 'string') return data
  return e?.message ?? '未知错误'
}

/** FQGate 不同版本字段名大小写/命名不一致，统一成小写标准列。 */
export function normalizeKlines(rows: any[]): any[] {
  return (rows ?? []).map((r) => {
    const out: any = {}
    for (const [k, v] of Object.entries(r ?? {})) out[k.toLowerCase()] = v
    return {
      date: String(out.date ?? out.day ?? out.time ?? out.datetime ?? ''),
      open: Number(out.open ?? 0),
      high: Number(out.high ?? 0),
      low: Number(out.low ?? 0),
      close: Number(out.close ?? 0),
      volume: Number(out.volume ?? 0),
    }
  }).filter((r) => r.date)
}
