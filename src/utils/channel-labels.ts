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
