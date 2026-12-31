/**
 * 按通道的执行通道准备度校验定义（单一真源）。
 *
 * 下单统一使用 kktrade（quantdesk-kktrade）；历史 relay 注册名回落同一口径。
 * 本文件把「每类通道该查什么」集中在这里：
 *
 * - kktrade（quantdesk-kktrade）：通道注册与可用 / 引擎可达 / QD 令牌 / PreGate / allow_live / 合约闸门
 * - futu：通道注册与可用 / 券商凭证绑定
 * - demo：演示撮合，不依赖真实通道，无前置校验
 *
 * 判定口径：任何一项为 error → 该通道不可启动；warn 只提示不阻断
 * （与后端 ChannelReadinessGuard 一致：allow_live_off 属"可启动、仅预演不发包"）。
 *
 * 卡片（RelayChecklistCard）与启动对话框（StartInstanceDialog）共用本文件，
 * 保证「展示的条目」与「用于放行的判定」永远是同一套。
 */
import type { RelayConfigStatus } from '@/api/modules/quant'
import type { TradeChannelItem, TradeChannelsResult } from '@/api/modules/broker'

export type ItemStatus = 'ok' | 'warn' | 'error'

export type CheckEmitName =
  | 'goto:apiKeys'
  | 'goto:devices'
  | 'goto:autoSyncGuide'
  | 'enableAutoSync'
  | 'goto:channels'

export interface ChannelCheckItem {
  key: string
  title: string
  desc: string
  status: ItemStatus
  /** 非 ok 时给用户的操作指引 */
  action: string
  /** 需要跳转/按钮时派发的事件名 */
  emitName?: CheckEmitName
  /** 次要信息：来源、延迟、阻塞码等 */
  badge?: string
}

export interface ChannelReadinessInput {
  /** Java 注册名（quantdesk-kktrade / futu / demo；历史 relay 别名回落到 kktrade），缺省按 kktrade 处理 */
  channel?: string
  /** GET /quant/relay/config-status 的快照（兼容旧调用点，kktrade 校验不使用） */
  relayStatus: RelayConfigStatus | null
  /** 当前用户可见的在线客户端数；传入后覆盖 relayStatus 里的全局计数（普通用户只看自己） */
  deviceOnlineCount?: number | null
  /** Java /quant/broker/channels 中该通道的 available；未探测到为 null */
  channelAvailable?: boolean | null
  /** Java 注册表（BrokerAdapterRegistry）里是否存在该通道 */
  channelRegistered?: boolean | null
  /** quant-desk /api/trade-channels 中该通道的明细 */
  channelItem?: TradeChannelItem | null
  /** trade-channels 顶层元信息（unreachable / javaEnabled / blockers） */
  meta?: TradeChannelsResult | null
  /** 是否已绑定券商凭证（直连类通道需要凭证解析下单账户） */
  credentialBound?: boolean
}

/** 默认执行通道的 Java 注册名（历史 relay 作为别名回落到 kktrade） */
export const KKTRADE_CHANNEL = 'quantdesk-kktrade'
export const FUTU_CHANNEL = 'futu'
export const DEMO_CHANNEL = 'demo'
/** @deprecated 历史中继注册名，仅用于兼容存量入参，统一映射为 kktrade */
export const RELAY_CHANNEL = 'relay'

/** 注册名 → quant-desk 通道 code；空值与历史 relay 统一映射到 kktrade。 */
export function channelCodeOf(name: string | undefined | null): string {
  const n = (name ?? '').trim()
  if (!n || n === RELAY_CHANNEL || n === KKTRADE_CHANNEL) return 'kktrade'
  return n
}

/** 通道展示名（未知通道原样返回，便于接入新通道时无需改前端）。 */
export function channelLabel(name: string | undefined | null): string {
  const n = (name ?? '').trim() || KKTRADE_CHANNEL
  switch (n) {
    case RELAY_CHANNEL:
    case KKTRADE_CHANNEL:
      return 'KKTrade 本机交易网关'
    case FUTU_CHANNEL:
      return '富途直连（Futu）'
    case DEMO_CHANNEL:
      return '演示撮合（Demo）'
    default:
      return n
  }
}

/** 清单卡片标题：按通道切换，统一以 kktrade 为默认口径。 */
export function channelChecklistTitle(name: string | undefined | null): string {
  const n = (name ?? '').trim() || KKTRADE_CHANNEL
  switch (n) {
    case RELAY_CHANNEL:
    case KKTRADE_CHANNEL:
      return 'KKTrade 本机交易网关准备度清单'
    case FUTU_CHANNEL:
      return '富途直连通道准备度清单'
    case DEMO_CHANNEL:
      return '演示撮合通道（无需真实通道校验）'
    default:
      return `${n} 通道准备度清单`
  }
}

/** 该通道是否属于"需要真实通道前置校验"的类型；demo 恒为 false。 */
export function channelNeedsRealGate(name: string | undefined | null): boolean {
  return ((name ?? '').trim() || KKTRADE_CHANNEL) !== DEMO_CHANNEL
}

// ────────────────────────────── 内部工具 ──────────────────────────────

function blockerCodes(item: TradeChannelItem | null | undefined): string[] {
  const codes = item?.enablement?.blocker_codes
  return Array.isArray(codes) ? codes.filter((c): c is string => typeof c === 'string') : []
}

function blockerTexts(item: TradeChannelItem | null | undefined): string[] {
  const texts = item?.enablement?.blockers
  return Array.isArray(texts) ? texts.filter((t): t is string => typeof t === 'string' && t.trim().length > 0) : []
}

function pregateReady(item: TradeChannelItem | null | undefined): boolean | null {
  const status = item?.pregate?.status
  if (typeof status !== 'string' || !status.trim()) return null
  const s = status.trim().toLowerCase()
  return s === 'ready' || s === 'ok' || s === 'up' || s === 'healthy' || s === 'pass'
}

const WAITING_ITEM = (key: string, title: string, desc: string): ChannelCheckItem => ({
  key,
  title,
  desc,
  status: 'warn',
  action: '等待状态加载…',
})

// ────────────────────────────── kktrade（引擎直连）6 项 ──────────────────────────────

function buildKktradeItems(input: ChannelReadinessInput): ChannelCheckItem[] {
  const item = input.channelItem ?? null
  const meta = input.meta ?? null
  const codes = blockerCodes(item)
  const texts = blockerTexts(item)
  const codeBadge = codes.length ? codes.join(',') : undefined

  const registerItem: ChannelCheckItem = (() => {
    if (input.channelRegistered === false) {
      return {
        key: 'reg',
        title: 'Java 侧通道注册',
        desc: 'BrokerAdapterRegistry 里没有 quantdesk-kktrade，实例会以"通道未注册"被拒绝启动。',
        status: 'error',
        action: '检查 quant.quantdesk.enabled 与 broker adapter 注册配置，确认该通道已随 Java 启动加载。',
        emitName: 'goto:channels',
      }
    }
    if (input.channelAvailable === false) {
      return {
        key: 'reg',
        title: 'Java 侧通道可用',
        desc: 'Java 侧探测该通道不可用（isAvailable=false），后端会在启动时 fail-closed 拒绝。',
        status: 'error',
        action: '到「券商账户 → 通道健康状态」查看 quantdesk-kktrade 的 blocker，修复后重试。',
        emitName: 'goto:channels',
        badge: codeBadge,
      }
    }
    return {
      key: 'reg',
      title: 'Java 侧通道可用',
      desc: 'Java 已注册 quantdesk-kktrade 且探测可用。',
      status: 'ok',
      action: '无需操作',
    }
  })()

  const engineItem: ChannelCheckItem = (() => {
    if (meta && meta.unreachable) {
      return {
        key: 'engine',
        title: '本机引擎可达',
        desc: 'quant-desk 引擎未起或端口不通，取不到通道 enablement，无法判定令牌 / PreGate / allow_live。',
        status: 'error',
        action: '先启动本机量化引擎（客户端 setup 会自动拉起），确认端口与 quant.quantdesk.base-url 一致后刷新。',
      }
    }
    if (meta && meta.javaEnabled === false) {
      return {
        key: 'engine',
        title: '本机引擎可达',
        desc: 'Java 侧未开启 quant.quantdesk.enabled，直连通道不会启用。',
        status: 'error',
        action: '在 Nacos / yml 里把 quant.quantdesk.enabled 置为 true 并重启 kk-quant-trading。',
      }
    }
    if (!meta || !item) {
      return {
        key: 'engine',
        title: '本机引擎可达',
        desc: '尚未取得引擎通道明细（接口未返回该通道）。',
        status: 'warn',
        action: '点「刷新状态」重新探测；仍为空时检查引擎 /api/trade-channels 是否包含 kktrade。',
      }
    }
    return {
      key: 'engine',
      title: '本机引擎可达',
      desc: '已取到 quant-desk 的通道明细（含 enablement）。',
      status: 'ok',
      action: '无需操作',
      badge: item?.spec?.name,
    }
  })()

  const tokenItem: ChannelCheckItem = (() => {
    if (!item) return WAITING_ITEM('token', 'QD 通道令牌', '程序化下单需要 QD_CHANNEL_TOKEN，缺失会 503。')
    const isMissing = codes.includes('token_missing')
      || texts.some((t) => t.includes('令牌') || t.toLowerCase().includes('token'))
    if (isMissing) {
      return {
        key: 'token',
        title: 'QD 通道令牌',
        desc: '未配置通道令牌（QD_CHANNEL_TOKEN），程序化下单会被引擎拒绝（503）。',
        status: 'error',
        action: '配置 QD_CHANNEL_TOKEN（环境变量或后续确定的配置源），重启引擎后刷新。',
        badge: 'token_missing',
      }
    }
    return {
      key: 'token',
      title: 'QD 通道令牌',
      desc: '通道令牌已配置，程序化下单不会被令牌拦截。',
      status: 'ok',
      action: '无需操作',
    }
  })()

  const pregateItem: ChannelCheckItem = (() => {
    if (!item) return WAITING_ITEM('pregate', 'PreGate 探测', '引擎启动前会跑 PreGate 判断通道是否可达。')
    const preStatus = (item.pregate?.status ?? '').trim()
    const blocked = codes.includes('pregate_blocked') || pregateReady(item) === false
    if (blocked) {
      // 区分 kktrade 未启动 / 未登录 / 查询不可用，避免统一显示“通道不可达”
      let desc = `PreGate 未通过，通道不可达：${item.pregate?.detail ?? '引擎未给出详情'}。`
      let action = '按 PreGate 详情修复上游（网关地址 / 会话 / 插件状态），并在引擎侧复核 /api/trade-channels。'
      if (preStatus === 'not_available') {
        desc = 'kktrade 未启动或本机交易网关端口不可达，PreGate 无法连接。'
        action = '到 D:\\IdeaProjects\\kktrade 启动服务（默认 127.0.0.1:17800）后刷新。'
      } else if (preStatus === 'login_required') {
        desc = 'kktrade 已运行，但交易账号未登录/未就绪。'
        action = '在券商客户端登录账号，或调用 kktrade 的账户选择接口后刷新。'
      } else if (preStatus === 'query_blocked') {
        desc = `交易查询不可用：${item.pregate?.detail ?? '引擎未给出详情'}。`
        action = '检查交易插件与查询权限，修复后在引擎侧复核 /api/trade-channels。'
      }
      return {
        key: 'pregate',
        title: 'PreGate 探测',
        desc,
        status: 'error',
        action,
        badge: preStatus || item.pregate?.status,
        emitName: 'goto:channels',
      }
    }
    return {
      key: 'pregate',
      title: 'PreGate 探测',
      desc: 'PreGate 通过，通道可达。',
      status: 'ok',
      action: '无需操作',
      badge: item.pregate?.status ?? 'ready',
    }
  })()

  const allowLiveItem: ChannelCheckItem = (() => {
    if (!item) return WAITING_ITEM('live', 'allow_live 开关', '未开启时实例能启动、能预演，但不发真实委托。')
    if (codes.includes('allow_live_off')) {
      return {
        key: 'live',
        title: 'allow_live 开关',
        desc: 'allow_live 未开启：实例可启动、可预演，但不会发真实委托（仅预演不发包）。',
        status: 'warn',
        action: '确认是预演验证就无需处理；要真实下单，到「渠道管理」页在 KKTrade 卡片打开「实盘发包」开关。',
        badge: 'allow_live_off',
      }
    }
    return {
      key: 'live',
      title: 'allow_live 开关',
      desc: 'allow_live 已开启，可发真实委托。',
      status: 'ok',
      action: '无需操作',
    }
  })()

  const contractItem: ChannelCheckItem = (() => {
    if (!item) return WAITING_ITEM('contract', '合约闸门', '契约闸门未就绪时下单会被引擎拦截。')
    if (item.contract_gate_ready === true) {
      return {
        key: 'contract',
        title: '合约闸门',
        desc: '契约闸门已就绪。',
        status: 'ok',
        action: '无需操作',
        badge: item.contract_gate_enforced ? '已强制' : '未强制',
      }
    }
    if (item.contract_gate_ready === false) {
      return {
        key: 'contract',
        title: '合约闸门',
        desc: item.contract_gate_enforced
          ? '契约闸门未就绪且已强制，下单将被引擎拦截。'
          : '契约闸门未就绪（当前未强制，仍建议先补齐）。',
        status: item.contract_gate_enforced ? 'error' : 'warn',
        action: '在引擎侧补齐合约闸门（契约文件 / 版本校验）后刷新。',
      }
    }
    return {
      key: 'contract',
      title: '合约闸门',
      desc: '引擎未返回契约闸门状态（旧版引擎）。',
      status: 'warn',
      action: '升级引擎后重试；如确认不需要该闸门可忽略此警告。',
    }
  })()

  return [registerItem, engineItem, tokenItem, pregateItem, allowLiveItem, contractItem]
}

// ────────────────────────────── futu / 其它直连 ──────────────────────────────

function buildDirectItems(input: ChannelReadinessInput): ChannelCheckItem[] {
  const registerItem: ChannelCheckItem = (() => {
    if (input.channelRegistered === false) {
      return {
        key: 'reg',
        title: 'Java 侧通道注册',
        desc: 'Java 注册表里没有该通道，实例会以"通道未注册"被拒绝启动。',
        status: 'error',
        action: '确认该通道的 BrokerAdapter 已随 Java 启动加载，或改用已注册通道。',
        emitName: 'goto:channels',
      }
    }
    if (input.channelAvailable === false) {
      return {
        key: 'reg',
        title: 'Java 侧通道可用',
        desc: 'Java 侧探测该通道不可用（isAvailable=false），后端会在启动时拒绝。',
        status: 'error',
        action: '到「券商账户 → 通道健康状态」查看该通道的 blocker，修复后重试。',
        emitName: 'goto:channels',
      }
    }
    return {
      key: 'reg',
      title: 'Java 侧通道可用',
      desc: '通道已注册且探测可用。',
      status: 'ok',
      action: '无需操作',
    }
  })()

  const credentialItem: ChannelCheckItem = (() => {
    if (input.credentialBound) {
      return {
        key: 'cred',
        title: '券商凭证绑定',
        desc: '已绑定券商凭证，下单账户可由凭证解析。',
        status: 'ok',
        action: '无需操作',
      }
    }
    return {
      key: 'cred',
      title: '券商凭证绑定',
      desc: '未绑定券商凭证：直连通道需要凭证解析下单账户，否则启动后被拒或下单失败。',
      status: 'warn',
      action: '在「券商账户 → 凭证管理」为该通道绑定一张凭证后再启动。',
      emitName: 'goto:channels',
    }
  })()

  return [registerItem, credentialItem]
}

// ────────────────────────────── 对外入口 ──────────────────────────────

/** 生成该通道应展示 + 应执行的校验项。 */
export function buildChannelItems(input: ChannelReadinessInput): ChannelCheckItem[] {
  const channel = (input.channel ?? '').trim() || KKTRADE_CHANNEL
  switch (channel) {
    case RELAY_CHANNEL:
    case KKTRADE_CHANNEL:
      return buildKktradeItems(input)
    case DEMO_CHANNEL:
      return [{
        key: 'demo',
        title: '演示撮合',
        desc: '演示撮合通道不依赖真实中继 / 引擎，没有通道级前置校验。',
        status: 'ok',
        action: '无需操作',
        badge: '无需真实通道校验',
      }]
    default:
      return buildDirectItems(input)
  }
}

/** 是否可启动：没有任何 error（warn 只提示不阻断，与后端放行语义一致）。 */
export function isChannelReady(items: ChannelCheckItem[]): boolean {
  if (!items || items.length === 0) return false
  return items.every((it) => it.status !== 'error')
}

/** 未通过的明细，供对话框下方提示复用。 */
export function blockedItems(items: ChannelCheckItem[]): ChannelCheckItem[] {
  return (items ?? []).filter((it) => it.status === 'error')
}


