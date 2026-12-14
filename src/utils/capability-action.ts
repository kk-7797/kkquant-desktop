/**
 * 「数据能力」每行给哪个可行动作（纯函数）。
 *
 * 抽出来的原因很具体：2026-12-14 给公共研究源补按钮时，`absent` 先命中了通用的
 * 「一键启动行情软件」，点了完全没有反应——研究数据跟行情网关没关系。这种
 * 分支优先级错误在 2000 行的 SFC 里没法测，放在这里就能逐条钉住。
 *
 * 约定：每行最多一个动作；给"点了会发生什么"的具体动作，不给"你去命令行起服务"。
 */
import type { CapabilityItem } from '@/api/modules/data-capability'
import { IMPORTABLE_CAPABILITY_IDS } from '@/utils/capability-labels'

/** 公共研究源 Provider id（与后端 registry 一致） */
export const PUBLIC_RESEARCH_PROVIDER = 'public_research'

export type CapActionKey =
  | 'enable_public_research'
  | 'reprobe_public_research'
  | 'start_market'
  | 'check_config'
  | 'derive_limit_pool'
  | 'derive_profile'
  | 'derive_adj_factor'
  | 'import_file'

export const CAP_ACTION_LABELS: Record<CapActionKey, string> = {
  enable_public_research: '开启公共研究源',
  reprobe_public_research: '重新探测',
  start_market: '一键启动行情软件',
  check_config: '检查配置',
  derive_limit_pool: '生成涨停池',
  derive_profile: '生成画像',
  derive_adj_factor: '生成复权因子',
  import_file: '导入文件'
}

/** 公共研究源可能落到这些状态：关着、连不上、超时、报错、不稳 */
const PUBLIC_RESEARCH_BAD: ReadonlySet<string> = new Set([
  'absent',
  'timeout',
  'error',
  'degraded'
])

/**
 * 解析某一行该给的动作；`null` 表示这行没有"点一下就变好"的动作。
 *
 * 顺序即优先级，公共源必须排在通用 absent 分支之前。
 */
export function resolveCapAction(cap: CapabilityItem): CapActionKey | null {
  if (cap.planned) return null

  if (cap.providers.some((p) => p.id === PUBLIC_RESEARCH_PROVIDER)) {
    if (cap.status === 'unconfigured') return 'enable_public_research'
    if (PUBLIC_RESEARCH_BAD.has(cap.status)) return 'reprobe_public_research'
    // 已经取到了（ok / partial…）：不摆按钮，别让人以为还得点一下
    return null
  }

  if (cap.status === 'absent') return 'start_market'
  if (cap.status === 'auth') return 'check_config'
  if (cap.status === 'empty' && cap.id === 'limit.pool') return 'derive_limit_pool'
  if (cap.status === 'empty' && cap.id === 'profile.security') return 'derive_profile'
  if (cap.status === 'empty' && cap.id === 'adj.factor') return 'derive_adj_factor'
  if (cap.status === 'unsupported' && IMPORTABLE_CAPABILITY_IDS.has(cap.id)) {
    return 'import_file'
  }
  return null
}

/** 悬停里那句"去哪开、怎么排查"：取第一个带 detail 的 Provider */
export function capDetailText(cap: CapabilityItem): string {
  const cell = cap.providers.find((p) => p.detail) || null
  return cell?.detail || ''
}
