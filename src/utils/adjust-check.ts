/**
 * 前复权对账的文案口径：三种「对不上」分开说，别混成一句「数据有问题」。
 */
import type { AdjustCheck, AdjustJump, AdjustJumpKind } from '@/api/modules/data-capability'

const KIND_LABELS: Record<AdjustJumpKind, string> = {
  price_only: '来源价里有除权，因子表没记',
  factor_only: '因子表记了除权，前复权价没体现',
  mismatch: '两边都记了除权，但幅度不同'
}

export function jumpKindLabel(kind: AdjustJumpKind): string {
  return KIND_LABELS[kind] ?? '对不上'
}

export function adjustStatusLabel(status: AdjustCheck['status']): string {
  if (status === 'consistent') return '一致'
  if (status === 'differs') return '对不上'
  return '数据不够'
}

/** 一句话结论：主体是「校验了多少组」，不是「谁错了」。 */
export function adjustHeadline(result: AdjustCheck | null | undefined, symbol = ''): string {
  const prefix = symbol ? `${symbol}：` : ''
  if (!result) return `${prefix}还没校验`
  if (result.status === 'insufficient') {
    return `${prefix}${result.reason || '原始价与前复权价没有足够的同日交集'}`
  }
  const base = `校验 ${result.checked} 组相邻交易日`
  const dev = result.maxDeviationPct
  const devText = dev === null || dev === undefined ? '' : `，最大偏差 ${dev}%`
  if (result.status === 'consistent') {
    return `${prefix}${base}，未发现对不上的除权（容差 ${result.tolerancePct}%${devText}）`
  }
  const count = result.jumpCount ?? result.jumps.length
  return `${prefix}${base}，有 ${count} 处对不上${devText}`
}

/** 明细行：哪一天、哪种不一致、差多少。 */
export function jumpText(jump: AdjustJump): string {
  return `${jump.date} ${jumpKindLabel(jump.kind)}（${jump.deviationPct > 0 ? '+' : ''}${jump.deviationPct}%）`
}

export function adjustCaveat(): string {
  return '对不上不等于算错：来源前复权价的口径与因子表可能不同，按日期逐条看再决定以谁为准。'
}
