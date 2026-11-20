/**
 * 「策略跑在哪」的判定（D3 裁决的落地口径）。
 *
 * 两条轴不要混：会话模式（单机 / 在线）说的是**数据与算力归属**，
 * `run_target`（local / cloud）说的是**这一条策略这次在哪跑**。
 * 在线模式也能本机跑（D2：免费档可本机运行），单机模式却不可能云端跑
 * ——不是权限问题，是单机模式的策略只存在于本机，云端根本没有它的代码。
 *
 * 所以"云端运行"的准入是两段：
 *  1. 会话在在线模式（有账号、有云端）；
 *  2. 这条策略已经 `cloud_linked`（转存过）。
 * 只满足第 1 条就给"一键转存"，不能默默上传（转存是显式确认，见 §14.3）。
 */
export type StrategyStorageState = 'local_only' | 'cloud_linked'
export type StrategyRunTarget = 'local' | 'cloud'

export interface RunTargetGateInput {
  storageState: StrategyStorageState
  /** 当前会话是否在线模式（单机模式恒 false） */
  isOnline: boolean
}

export interface RunTargetGate {
  ok: boolean
  /** 不可用时给用户看的一句话（能直接放在按钮旁边） */
  reason?: string
  /** 不可用时该引导用户做什么：切模式 / 转存 */
  action?: 'switch-mode' | 'transfer'
}

/** 判定某个运行目标能不能选。`local` 永远可用（本机运行是基本盘）。 */
export function checkRunTarget(
  target: StrategyRunTarget,
  input: RunTargetGateInput
): RunTargetGate {
  if (target === 'local') return { ok: true }

  if (!input.isOnline) {
    return {
      ok: false,
      reason: '云端运行需要在线模式：单机模式的策略只在本机，云端没有它的副本',
      action: 'switch-mode'
    }
  }
  if (input.storageState === 'local_only') {
    return {
      ok: false,
      reason: '这条策略还只在本机：云端运行要先转存到云端（代码会上传并保存在云端，需你确认）',
      action: 'transfer'
    }
  }
  return { ok: true }
}

/** 策略列表/详情页的默认运行目标：本地优先，只有已转存且在线才允许记住 cloud */
export function defaultRunTarget(input: RunTargetGateInput): StrategyRunTarget {
  return input.isOnline && input.storageState === 'cloud_linked' ? 'cloud' : 'local'
}
