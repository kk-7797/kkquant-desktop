/**
 * Workbench 数据域：运行记录（B3-4-2a 从 useWorkbenchData 拆出）。
 * 运行记录两种模式共用，展示时按 mode 过滤；竞态丢弃仍由外部代次令牌判定。
 */
import { computed, ref, type ComputedRef } from 'vue'
import { listLocalRuns, type LocalRun } from '@/api/modules/local'
import { runningRunsOf } from '@/utils/workbench-positions'
import { workbenchErrorText } from '@/utils/workbench-error'

export function useWorkbenchRuns(ctx: {
  isLive: ComputedRef<boolean>
  isCurrent: (generation: number) => boolean
}) {
  const runs = ref<LocalRun[]>([])
  const runsError = ref('')

  async function loadRuns(generation: number) {
    const [runsRes] = await Promise.allSettled([listLocalRuns()])
    if (!ctx.isCurrent(generation)) return
    if (runsRes.status === 'fulfilled') {
      runs.value = runsRes.value.items ?? []
      runsError.value = ''
    } else {
      runs.value = []
      runsError.value = workbenchErrorText(runsRes.reason)
    }
  }

  const runningRuns = computed(() => runningRunsOf(runs.value, ctx.isLive.value))

  return { runs, runsError, loadRuns, runningRuns }
}