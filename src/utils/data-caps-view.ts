/**
 * 数据能力矩阵 / 本地数据仓的汇总视图推导（B3-4-3c-2）。
 *
 * 从 Settings.vue 下沉的纯函数：只做分组、提示优先级、汇总色调推导，
 * 不碰 ref、请求、ElMessage 与路由。行内格式化见 capability-format.ts。
 */
import type {
  CapabilityItem,
  DataCapabilitiesResponse,
  DataCapabilitySummary,
  DataStoreSummary,
  ProbeRun
} from '@/api/modules/data-capability'
import type { CapTone } from '@/utils/capability-format'

/** 能力矩阵按可落地 / 后续规划分组 */
export function capabilityGroups(all: CapabilityItem[]): {
  ready: CapabilityItem[]
  planned: CapabilityItem[]
} {
  return { ready: all.filter((c) => !c.planned), planned: all.filter((c) => c.planned) }
}

/** 探测前的总体提示：按来源状态优先级给出最该先处理的那一项 */
export function capabilityHint(caps: DataCapabilitiesResponse | null | undefined): string {
  if (!caps) return ''
  const statuses = caps.capabilities.flatMap((cap) => cap.providers.map((p) => p.status))
  if (statuses.includes('absent')) return 'kkdate 未启动：先启动本机 kkdate（默认 127.0.0.1:8787）后点「重新探测」。'
  if (statuses.includes('auth')) return 'kkdate 无账号体系；若显示未授权，请检查网关配置。'
  if (statuses.includes('unsupported')) return 'kkdate 暂不提供部分扩展接口，会在策略运行前被拦下；不再回退 FQGate。'
  return ''
}

/** 能力矩阵汇总色调：未探测且无结论 → muted；全 ok → ok；部分 → warn；全失败 → error */
export function capabilityTone(
  summary: DataCapabilitySummary | undefined,
  lastProbe: ProbeRun | null | undefined
): CapTone {
  if (!summary || (!summary.ok && summary.missing && !lastProbe)) return 'muted'
  if (summary.ok === summary.total) return 'ok'
  return summary.ok > 0 ? 'warn' : 'error'
}

/** 本地数据仓色调：读取失败 → error；无摘要 → muted；有缓存标的 → ok；空仓 → warn */
export function dataStoreTone(error: string, summary: DataStoreSummary | undefined): CapTone {
  if (error) return 'error'
  if (!summary) return 'muted'
  return summary.symbols > 0 ? 'ok' : 'warn'
}
