/**
 * 渠道卡片上的三个标签口径。
 *
 * 事故背景（1.0.35 真机）：引擎把 qmt / miniQMT、paper / 纸面模拟标成
 * `desktop_supported: false`（桌面端没接），卡片上于是同时出现三种说法：
 * 顶部「规划中」、右上「不可用」、PreGate 行「未实现 / 不可用」。
 * 同一件事说三遍，而且「未实现」是开发词——用户只会问"那我到底能用哪个通道"。
 *
 * 这里把"桌面端没接入"抽成单一结论，三个位置都读它：
 * 有 planned 标志就必须先说"桌面端未接入"，不能再说"不可用"。
 */

export interface ChannelLabelInput {
  /** 引擎的 spec.desktop_supported === false（桌面端没接这个通道） */
  planned: boolean
  pregateStatus?: string
  ready?: boolean
  liveAllowed?: boolean
  /** 引擎是否强制契约校验（gate_enforced） */
  gateEnforced?: boolean
}

/** 桌面端没接入时，三个位置统一用这一句，别再各写一份 */
export const DESKTOP_UNSUPPORTED_TEXT = '桌面端未接入'

const PREGATE_LABELS: Record<string, string> = {
  ready: '就绪',
  login_required: '需登录交易端',
  not_available: '还没接上',
  blocked: '被阻断',
  ok: '就绪',
}

/** 右上角状态标签：能干什么，而不是"能不能" */
export function channelReadyLabel(ch: ChannelLabelInput): string {
  if (ch.planned) return DESKTOP_UNSUPPORTED_TEXT
  if (ch.ready) return '可启动实盘'
  if (ch.liveAllowed) return '可预演'
  return '不可用'
}

/** 标签配色：桌面端未接入是"现在本来就没有"，用 info；不是失败的红 */
export function channelReadyTone(ch: ChannelLabelInput): 'success' | 'warning' | 'danger' | 'info' {
  if (ch.planned) return 'info'
  if (ch.ready) return 'success'
  if (ch.liveAllowed) return 'warning'
  return 'danger'
}

/** PreGate 行的文字：桌面端没接入时不再显示引擎的「未实现」 */
export function channelPregateLabel(ch: ChannelLabelInput): string {
  if (ch.planned) return DESKTOP_UNSUPPORTED_TEXT
  const status = ch.pregateStatus || ''
  if (!status) return '未知'
  return PREGATE_LABELS[status] || status
}

/**
 * 「实盘放行」这一格：只说"是/否"会跟下面「实盘发包 已开启」并排出现，
 * 用户读到的是「我都开了，怎么还是否」。放行与否取决于 PreGate，跟开关无关，得写出来。
 */
export function channelLiveAllowedText(ch: ChannelLabelInput): string {
  if (ch.liveAllowed) return '是'
  if (ch.planned) return `否（${DESKTOP_UNSUPPORTED_TEXT}）`
  return `否（卡在 PreGate：${channelPregateLabel(ch)}）`
}

/**
 * 「实盘发包」开关的状态说明。
 *
 * 开启 ≠ 会下单：PreGate 没就绪时引擎照样拦住。以前开关行只写「已开启：下单请求会提交
 * 真实委托」，同一张卡上又有「实盘放行：否」，两句话互相打脸。
 */
export function allowLiveSwitchText(ch: ChannelLabelInput & { enabled: boolean }): string {
  if (!ch.enabled) return '已关闭：只预演，不向券商发真实委托'
  if (ch.liveAllowed) return '已开启：下单请求会提交真实委托'
  if (ch.planned) return `已开启，但${DESKTOP_UNSUPPORTED_TEXT}，不会发真实委托`
  return `已开启，但 PreGate 还没就绪（${channelPregateLabel(ch)}），现在仍不会发真实委托`
}

/**
 * 「契约闸门」这一格：返回空串表示这一格不显示。
 *
 * 桌面端没接入的通道本身就没有闸门可言，写「待启用」会让人以为"点一下就能启用"——
 * 跟卡上另有「桌面端未接入」相冲突。已接入但没开强校验的通道照旧写「待启用」，
 * 那是真信息（guling 就是这样：能用，但契约校验还没强制）。
 */
export function channelGateLabel(ch: ChannelLabelInput): string {
  if (ch.planned) return ''
  return ch.gateEnforced ? '强校验' : '待启用'
}
