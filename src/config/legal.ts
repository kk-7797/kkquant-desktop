/**
 * 风险提示与免责声明（首启一次，2026-11-17 产品口径）。
 *
 * 为什么用「复制确认语 + 粘贴校验」而不是只放一个勾选框：
 *  - 勾选框默认可以是"顺手点一下"，用户并没有真的读到"回测≠实盘"这类关键限制；
 *  - 要求把一句确认语完整复制/粘贴，成本很低但必须真的看过那句话，事后也留得住
 *    （用户可自证"我当时抄过这句"）；
 *  - 只在**第一次打开**出现：确认后写入本机安全存储，之后每次启动都不再打扰——
 *    反复弹声明会被当成广告，用户直接条件反射点同意，反而失去提示的意义。
 *
 * 文案边界：写"本软件是什么、不做什么、风险在哪、数据在哪、客户端不收费但云端能力有前置条件"，
 * 不承诺收益，也不替用户承担决策责任。
 */
import { secureStorage } from '@/utils/storage'

/** 版本号：改文案就升一版，老用户的旧确认不会覆盖新条款（当前只提示一次，升版会再提示一次） */
export const DISCLAIMER_VERSION = 'v2'

const STORAGE_KEY = `disclaimer_accept_${DISCLAIMER_VERSION}`

export interface DisclaimerAcceptRecord {
  at: string
  version: string
  /** 供排查：哪一端确认的（desktop / web dev） */
  env: string
}

export const DISCLAIMER_TITLE = '风险提示与免责声明'

/** 正文分段：每段一句话讲清一件事，避免大段法务腔导致没人读 */
export const DISCLAIMER_PARAGRAPHS: string[] = [
  '1. 本软件是量化策略的**研究与回测工具**，用于策略编写、历史数据回测、模拟盘演练与复盘。它不是投资顾问，不代客理财、不代客下单，也不构成任何买入或卖出的投资建议。',
  '2. 回测结果基于历史数据，存在过拟合、幸存者偏差与未来函数等固有局限；**历史收益不代表未来表现**，回测盈利的策略在实盘中可能亏损。任何收益、胜率、回撤数字都只是过去数据的统计结果。',
  '3. 单机模式不绑定账号、不连接服务端：策略与交易数据只保存在本机文件数据库（`.quant-desk` 目录）。卸载软件、重装系统或更换设备前请自行备份，本软件不承担本机数据丢失的责任。',
  '4. 客户端不设能力锁、不收费：本机完整流程（含实盘）与云端运行、云端回测、关机托管、手机直控云端策略均开放，不需要订阅或兑换码。云端能力的唯一前置是客观条件——需要在线模式并把策略转存到云端。',
  '5. 若你接入自己的大模型服务（BYOK），接口地址、密钥与 token 费用由你自行提供与承担；该接口是本机与模型服务方之间的直接通信。',
  '6. 实盘交易涉及真实资金：是否交易、交易什么、仓位多少，全部由你自行决策并自行承担盈亏与合规责任。请确认你已了解所在市场（含 A 股）的交易规则与适当性要求。',
  '7. 使用本软件即表示你已阅读并理解上述内容，并同意在完全知情的前提下自行承担使用本软件及据此作出的任何投资决策所带来的风险。'
]

/** 用户必须复制并粘贴的确认语（校验时忽略空白与中英文标点差异） */
export const DISCLAIMER_PHRASE =
  '我已阅读并同意《风险提示与免责声明》，理解回测不等于实盘收益，并自行承担投资风险。'

export interface DisclaimerSegment {
  text: string
  /** true = 原文里被 ** 包裹的关键词，展示为强调 */
  strong: boolean
}

/**
 * 把正文里的 `**关键词**` 拆成普通/强调片段。
 *
 * 为什么不直接用 v-html：条款正文将来可能从远端或配置文件读入，
 * 用文本节点渲染可以避免把外部内容当 HTML 执行。
 */
export function splitEmphasis(text: string): DisclaimerSegment[] {
  const out: DisclaimerSegment[] = []
  const re = /\*\*(.+?)\*\*/g
  let last = 0
  let match: RegExpExecArray | null
  while ((match = re.exec(text))) {
    if (match.index > last) out.push({ text: text.slice(last, match.index), strong: false })
    out.push({ text: match[1], strong: true })
    last = match.index + match[0].length
  }
  if (last < text.length) out.push({ text: text.slice(last), strong: false })
  return out
}

/** 归一化：去空白、统一标点，避免因为多一个空格或全角逗号就判失败 */
export function normalizePledge(text: string): string {
  return String(text || '')
    .replace(/\s+/g, '')
    .replace(/，/g, ',')
    .replace(/。/g, '.')
    .replace(/、/g, ',')
    .replace(/《/g, '<')
    .replace(/》/g, '>')
    .replace(/（/g, '(')
    .replace(/）/g, ')')
}

export function pledgeMatches(text: string): boolean {
  return normalizePledge(text) === normalizePledge(DISCLAIMER_PHRASE)
}

/** 是否已经确认过（只认本机存储；换机/清数据会重新提示一次，这是预期行为） */
export function isDisclaimerAccepted(): boolean {
  const rec = secureStorage.getJSON<DisclaimerAcceptRecord>(STORAGE_KEY)
  return Boolean(rec && rec.at)
}

/** 写入确认记录：时间戳 + 版本 + 环境，便于以后核对"用户是哪一版条款下同意的" */
export function acceptDisclaimer(env = 'desktop'): DisclaimerAcceptRecord {
  const rec: DisclaimerAcceptRecord = {
    at: new Date().toISOString(),
    version: DISCLAIMER_VERSION,
    env
  }
  secureStorage.setJSON(STORAGE_KEY, rec)
  return rec
}

/** 仅测试/重置用：清掉确认记录，下次启动重新提示 */
export function resetDisclaimerAcceptance(): void {
  secureStorage.remove(STORAGE_KEY)
}
