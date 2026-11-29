/**
 * 「信任 / 模拟 / 实盘」统一语义层（走查 B3 / B6，对应优化方案主题 2）
 *
 * 单一口径：
 * - 信任等级：由运行时长 + 建议样本 + 胜率决定，只影响「能解锁什么能力」；
 * - 模拟门槛：模拟天数达标（引擎侧 /api/paper-trading/can-go-live 为权威判定）；
 * - 实盘开关：只有上面两项同时达标才进入「可申请」，开启仍需二次确认。
 *
 * 关键约束：测试版的 `DISABLE_ALL_LOCKS` 只影响引擎是否放行，
 * 绝不允许以「已解锁实盘」这类实现态词汇出现在用户界面。这里只认真实门槛数据。
 */

export type LiveGateState = 'locked' | 'appliable' | 'open'

/** 结构化入参：只取需要的字段，方便直接传 API 返回值，也便于单测构造 */
export interface TrustProgressLike {
  current_level?: string
  days_elapsed?: number
  days_needed?: number
  samples?: number
  samples_needed?: number
  win_rate?: number
  win_rate_needed?: number
  can_upgrade?: boolean
}

export interface PaperGateLike {
  can_go_live?: boolean
  trading_days?: number
  min_days?: number
  blockers?: string[]
}

export interface LiveGateInput {
  trust: TrustProgressLike | null
  paperGate: PaperGateLike | null
  /** 是否已有实盘实例在跑；为 true 时进入「已开启」态 */
  liveRunning?: boolean
}

export interface LiveGateView {
  state: LiveGateState
  /** 阶段条 / 卡片上的状态短词：未解锁 / 可申请 / 已开启 */
  label: string
  /** 阶段条编号文案，如「阶段 3 · 未解锁」的右半段 */
  phaseNo: string
  /** 一句话说明，讲清当前处于什么状态、下一步做什么 */
  detail: string
  /** 信任门槛进度（运行时长 / 样本 / 胜率） */
  trustProgress: string
  /** 同上的拆行版：窄卡片里逐行显示，避免「判不 / 了」被劈开 */
  trustLines: TrustProgressLines
  /** 模拟门槛进度（模拟天数 + 未达标原因） */
  paperProgress: string
  locked: boolean
}

function num(v: number | null | undefined, fallback = 0): number {
  return typeof v === 'number' && Number.isFinite(v) ? v : fallback
}

/**
 * 口径：引擎 /api/trust 的 win_rate 与 win_rate_needed 已经是 0–100 的百分数
 * （实测 win_rate=0.0、win_rate_needed=55.0），这里不再乘 100。
 * 历史缺陷：乘 100 后把「目标 55%」显示成「目标 5500%」，与引擎 blockers 文案自相矛盾。
 */
function pct(v: number | null | undefined): string {
  return `${Number(num(v).toFixed(1))}%`
}

/**
 * 信任门槛的拆行版本：运行时长 / 样本 / 胜率各占一行。
 *
 * 起因（1.0.38 真机）：工作台阶段 3 卡只有约 255px 宽，11px 字号下一行塞得下 23 个字，
 * 拼成一整句「信任：运行时长 0 / 14 天 · 样本 0 / 20 · 胜率 判不了 / 目标 55%」时，
 * 换行正好落在「判不」和「了」之间——"胜率 判不 / 了 / 目标 55%"，词被劈开。
 * 拆成三项各一行就不会再断在词中间。
 *
 * 三项都**不带**占位前缀（信任 / 样本 / 胜率），前缀由页面给。
 */
export interface TrustProgressLines {
  days: string
  samples: string
  win: string
}

export function trustProgressLines(t: TrustProgressLike | null): TrustProgressLines {
  if (!t) return { days: '运行时长 —', samples: '样本 —', win: '胜率 —' }
  const samples = num(t.samples)
  return {
    days: `运行时长 ${num(t.days_elapsed)} / ${num(t.days_needed)} 天`,
    samples: `样本 ${samples} / ${num(t.samples_needed)}`,
    // 样本为 0 时不算胜率，写「判不了」——不能拿引擎的 win_rate: 0.0 显示成 0%
    win: samples > 0
      ? `胜率 ${pct(t.win_rate)} / 目标 ${pct(t.win_rate_needed)}`
      : `胜率 判不了 / 目标 ${pct(t.win_rate_needed)}`,
  }
}

/**
 * 信任门槛进度：运行时长 / 样本 / 胜率，三项都带口径。
 *
 * 胜率在**一条结算样本都没有**时必须写「判不了」，不能拿引擎的 `win_rate: 0.0`
 * 直接显示成「胜率 0.0%」——那会被读成"跑出来的胜率是零"，而事实是"还没跑过"。
 * （与本项目一贯口径一致：算不出来的指标不补 0。）
 */
export function trustProgressText(t: TrustProgressLike | null): string {
  const l = trustProgressLines(t)
  return `${l.days} · ${l.samples} · ${l.win}`
}

/**
 * 模拟门槛进度：模拟天数 + 引擎给出的未达标原因。
 *
 * 引擎的 blockers 里那句「模拟运行 N 天，需 ≥ M 天」与前面的「模拟 N / M 天」
 * 说的是同一件事，拼在一起就是「模拟 0 / 20 天 · 模拟运行 0 天，需 ≥ 20 天」。
 * 这里把重复的那句滤掉，只留真正额外的原因（例如回溯胜率不达标）。
 *
 * 返回值**不带「模拟」二字**：调用方的标签已经是「模拟：」，再带一遍就成了
 * 「模拟：模拟 0 / 20 天」（1.0.38 真机）。
 */
export function paperProgressText(g: PaperGateLike | null): string {
  if (!g) return '—'
  const days = `${num(g.trading_days)} / ${num(g.min_days, 20)} 天`
  const blockers = (Array.isArray(g.blockers) ? g.blockers : [])
    .filter(Boolean)
    .filter((b) => !/^模拟运行\s*\d+\s*天/.test(b))
  if (blockers.length) return `${days} · ${blockers.join('；')}`
  return g.can_go_live === true ? `${days} · 已达标` : days
}

/**
 * 统一解析实盘三态。所有页面（首页阶段条、侧栏信任卡、模拟盘门槛、实盘弹窗）
 * 都必须通过本函数取文案，避免各处自己拼「已解锁」。
 */
export function resolveLiveGate(input: LiveGateInput): LiveGateView {
  const { trust, paperGate, liveRunning = false } = input
  const trustMet = trust?.can_upgrade === true
  const paperMet = paperGate?.can_go_live === true
  const trustProgress = trustProgressText(trust)
  const paperProgress = paperProgressText(paperGate)
  const trustLines = trustProgressLines(trust)

  let state: LiveGateState
  if (liveRunning) state = 'open'
  else if (trustMet && paperMet) state = 'appliable'
  else state = 'locked'

  const text: Record<LiveGateState, { label: string; detail: string }> = {
    locked: {
      label: '未解锁',
      detail: '信任与模拟门槛都达标后，才可申请开启实盘。当前仍在模拟练习阶段。'
    },
    appliable: {
      label: '可申请',
      detail: '信任等级与模拟记录均已达标，可申请开启实盘；开启前还会二次确认。'
    },
    open: {
      label: '已开启',
      detail: '实盘运行中。风控与强平入口在「策略运行」页。'
    }
  }

  return {
    state,
    ...text[state],
    phaseNo: `可申请状态：${text[state].label}`,
    trustProgress,
    trustLines,
    paperProgress,
    locked: state === 'locked'
  }
}

// —————————————— 策略状态文案（B6） ——————————————

export type StrategyStatusTag = 'info' | 'success' | 'warning' | 'danger'

export interface StrategyStatusMeta {
  text: string
  tag: StrategyStatusTag
}

/** 引擎状态码 → 产品文案的唯一映射。draft/verified 是草稿与已发布，simulating/live 是运行中 */
export const STRATEGY_STATUS_META: Record<string, StrategyStatusMeta> = {
  draft: { text: '草稿（未发布）', tag: 'info' },
  verified: { text: '已发布', tag: 'success' },
  simulating: { text: '模拟运行中', tag: 'warning' },
  live: { text: '实盘运行中', tag: 'danger' },
  stopped: { text: '已停用', tag: 'info' }
}

export function strategyStatusMeta(status?: string | null): StrategyStatusMeta {
  return STRATEGY_STATUS_META[status || ''] || { text: '未知状态', tag: 'info' }
}

export function strategyStatusText(status?: string | null): string {
  return strategyStatusMeta(status).text
}
