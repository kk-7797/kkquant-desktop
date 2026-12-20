/**
 * Workbench 数据域：实盘账户快照（B3-4-2a 从 useWorkbenchData 拆出）。
 * 通道跟着正在跑的实盘 run 走，模拟下不发这次调用。
 */
import { computed, ref, type ComputedRef, type Ref } from 'vue'
import { getLocalChannelAccount, type LocalChannelAccount, type LocalRun } from '@/api/modules/local'
import { resolveLiveChannel } from '@/utils/live-channel'
import { channelLabelText } from '@/utils/channel-label'
import { snapshotTimeLabel } from '@/utils/workbench-format'
import { livePositionsOf } from '@/utils/workbench-positions'
import { workbenchErrorText } from '@/utils/workbench-error'

export function useWorkbenchLive(ctx: {
  isLive: ComputedRef<boolean>
  runs: Ref<LocalRun[]>
  isCurrent: (generation: number) => boolean
}) {
  const liveAccount = ref<LocalChannelAccount | null>(null)
  const liveError = ref('')
  const liveLoading = ref(false)

  async function loadLiveAccount(generation: number) {
    if (!ctx.isLive.value) {
      liveAccount.value = null
      liveError.value = ''
      return
    }
    liveLoading.value = true
    liveError.value = ''
    const channel = resolveLiveChannel(ctx.runs.value)
    const label = channelLabelText(channel)
    try {
      const res = await getLocalChannelAccount(channel)
      if (!ctx.isCurrent(generation)) return
      if (!res.ok) throw new Error(res.message || `${label}账户不可用`)
      liveAccount.value = res
    } catch (e) {
      if (!ctx.isCurrent(generation)) return
      liveAccount.value = null
      liveError.value = `实盘账户读取失败（${label}）：${workbenchErrorText(e)}`
    } finally {
      // 过期请求不得清掉新请求的 loading 态
      if (ctx.isCurrent(generation)) liveLoading.value = false
    }
  }

  /** 实盘账户字段；缺值返回 null，由页面 computed 落「—」 */
  function liveField(key: 'totalAsset' | 'availableAmount' | 'marketValue' | 'dayProfit' | 'totalProfit'): number | null {
    const v = liveAccount.value?.account[key]
    return typeof v === 'number' && Number.isFinite(v) ? v : null
  }

  const liveSnapshotTime = computed(() => snapshotTimeLabel(liveAccount.value?.account.observedAtUtc))

  /** 券商持仓字段各渠道命名不一，按多键名兼容；缺数量就跳过这一行 */
  const livePositions = computed(() =>
    livePositionsOf(liveAccount.value?.account.positions ?? [])
  )
  const livePositionCount = computed(
    () => liveAccount.value?.account.positionRowCount ?? livePositions.value.length
  )

  /** 实盘通道：跟着正在跑的实盘 run 走，不再写死 FQGate；模拟下不发这次调用 */
  const liveChannel = computed(() => resolveLiveChannel(ctx.runs.value))
  const liveChannelLabel = computed(() => channelLabelText(liveChannel.value))

  return {
    liveAccount,
    liveError,
    liveLoading,
    loadLiveAccount,
    liveField,
    liveSnapshotTime,
    livePositions,
    livePositionCount,
    liveChannel,
    liveChannelLabel,
  }
}