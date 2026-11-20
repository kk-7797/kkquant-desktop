/**
 * 交易渠道（BrokerAdapter 注册名）→ 人话标签的共享映射。
 *
 * 为什么抽成 utils：启动弹窗、实例卡、凭证页三处都要展示同一渠道，
 * 各写一套中文标签会出现「relay / guling / 中继」混标。这里只做身份翻译，
 * 不判断渠道是否就绪——在线 / 预演 / 硬阻塞由 enablement 与后端裁决负责。
 *
 * 口径（对齐方案 §11 G4/G5）：
 *  - relay：guling 中继（同花顺），中继兜底通道；
 *  - quantdesk-fqgate / fqgate：FQGate 直连（本机引擎）；
 *  - 空值显示「未指定」，不再缺省回退成 relay。
 */
import type { Tone } from './personal-workbench'

export interface ChannelLabel {
  /** 列表 / 卡片上直接展示的中文名 */
  label: string
  /** 一句话说明这条通道是什么（可作 tooltip） */
  desc: string
  /** 标签语义色：直连主通道 ok，中继兜底 muted，未指定 muted */
  tone: Tone
}

const CHANNEL_MAP: Record<string, ChannelLabel> = {
  relay: {
    label: 'guling 中继（同花顺）',
    desc: '经配对设备转发的中继通道（应急兜底）',
    tone: 'muted',
  },
  guling: {
    label: 'guling-trader 主通道（同花顺）',
    desc: 'guling-trader-main 受控端通道（本机引擎直连）',
    tone: 'ok',
  },
  'quantdesk-fqgate': {
    label: 'FQGate 直连（本机引擎）',
    desc: '本机引擎直连交易端',
    tone: 'ok',
  },
  fqgate: {
    label: 'FQGate 直连（本机引擎）',
    desc: '本机引擎直连交易端',
    tone: 'ok',
  },
}

/** 取渠道人话标签；空值给「未指定」，未知注册名原样回退，不编造中文名。 */
export function channelLabel(name?: string | null): ChannelLabel {
  const key = (name ?? '').trim()
  if (!key) {
    return { label: '未指定', desc: '实例未登记交易渠道', tone: 'muted' }
  }
  return CHANNEL_MAP[key] ?? { label: key, desc: '', tone: 'muted' }
}

/** 只要中文名的场景（策略运行页的事件文案等） */
export function channelLabelText(name?: string | null): string {
  return channelLabel(name).label
}
