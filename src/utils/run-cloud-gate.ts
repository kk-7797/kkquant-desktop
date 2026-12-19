/**
 * B3-4-4 RunsView 云端运行闸门纯判断（从 `views/agent/RunsView.vue` 下沉，行为不变）。
 */
import type { RunTargetGate } from '@/config/runTarget'

/** 云端运行不可用的完整原因（准入 → 通道探测），空字符串表示可选 */
export function cloudBlockedText(
  gate: RunTargetGate,
  runnerReady: boolean | null,
  probeError: string
): string {
  if (!gate.ok) return gate.reason || '云端运行暂不可用'
  if (runnerReady === null) return '正在检测云端执行通道…'
  if (runnerReady === false) {
    return `云端执行通道不可达：${probeError || '云端实例接口无响应'}（可先在本机运行）`
  }
  return ''
}

/** 云端实例 id（转存时记下的云端策略 id；非数字就不能拿去启动） */
export function cloudStrategyIdOf(raw: unknown): number | null {
  const n = Number(raw)
  return raw && Number.isFinite(n) && n > 0 ? n : null
}