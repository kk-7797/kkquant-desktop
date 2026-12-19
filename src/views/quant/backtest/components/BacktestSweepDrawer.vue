<template>
  <el-drawer
    v-model="visible"
    title="参数扫描"
    direction="rtl"
    size="72%"
    :destroy-on-close="false"
  >
    <div class="sweep-body">
      <p class="sweep-intro">
        把一张参数网格逐格回测，看结论对参数是否稳定。结果只按网格顺序展示，不排序、不标“最优参数”，也不会改写策略当前参数。
      </p>

      <el-form :model="form" label-width="92px" size="small" class="sweep-form">
        <el-form-item label="策略">
          <el-select v-model="form.strategyId" placeholder="请选择策略" filterable style="width:100%" aria-label="选择扫描策略">
            <el-option
              v-for="s in strategyOptions"
              :key="s.strategyId"
              :label="`${s.strategyId} - ${s.strategyName || ''}`"
              :value="s.strategyId!"
            />
          </el-select>
        </el-form-item>
        <div v-if="selectedStrategy?.paramsSchema" class="sweep-schema">
          <span class="sweep-schema-label">该策略参数结构（参数名需与网格键一致）：</span>
          <pre class="sweep-schema-pre">{{ selectedStrategy.paramsSchema }}</pre>
        </div>
        <el-form-item label="开始日期">
          <el-date-picker v-model="form.startDate" type="date" value-format="YYYY-MM-DD" placeholder="开始日期" style="width:100%" aria-label="扫描开始日期" />
        </el-form-item>
        <el-form-item label="结束日期">
          <el-date-picker v-model="form.endDate" type="date" value-format="YYYY-MM-DD" placeholder="结束日期" style="width:100%" aria-label="扫描结束日期" />
        </el-form-item>
        <el-form-item label="初始资金">
          <el-input-number v-model="form.initialCapital" :min="1000" :step="10000" :default-value="1000000" style="width:100%" aria-label="扫描初始资金" />
        </el-form-item>
        <el-form-item label="手续费">
          <el-input-number v-model="form.commission" :min="0" :max="0.01" :step="0.0001" :precision="4" style="width:100%" aria-label="扫描手续费" />
        </el-form-item>
        <el-form-item label="滑点">
          <el-input-number v-model="form.slippage" :min="0" :max="0.05" :step="0.0001" :precision="4" style="width:100%" aria-label="扫描滑点" />
        </el-form-item>
        <el-form-item label="基准">
          <el-input v-model="form.benchmark" placeholder="如 000300.SH" style="width:100%" aria-label="扫描基准" />
        </el-form-item>
        <el-form-item label="参数网格">
          <el-input
            v-model="form.gridText"
            class="grid-input"
            type="textarea"
            :rows="5"
            placeholder='JSON 格式，如 {"fast":[5,10,15],"slow":[20,30]}'
            aria-label="参数网格 JSON"
          />
        </el-form-item>
      </el-form>

      <div class="sweep-actions">
        <span class="sweep-grid-count" :class="{ 'is-error': !!gridError }">
          {{ gridError || `网格合计 ${gridTotal} 格（上限 20 格，按网格顺序执行）` }}
        </span>
        <el-button type="primary" :loading="submitting" :disabled="running" @click="runSweep">
          {{ running ? '扫描中...' : '开始扫描' }}
        </el-button>
      </div>

      <div v-if="job" class="sweep-progress">
        <el-progress :percentage="progress" :stroke-width="8" :status="progressStatus" />
        <div class="sweep-progress-meta">
          作业 #{{ job.jobId }} · {{ statusText(job.status) }} · 已完成 {{ job.completedCells }}/{{ job.totalCells }} 格
        </div>
        <el-alert
          v-if="job.status === 'FAILED'"
          :title="`参数扫描失败：${job.errorMessage || '未知原因'}`"
          type="error"
          :closable="false"
        />
      </div>

      <div v-if="result" class="sweep-result">
        <div class="sweep-headline">{{ sweepHeadline(result.summary) }}</div>
        <p class="sweep-caveat">{{ sweepCaveat() }}</p>
        <el-alert
          v-if="sweepIncompleteNote(result.summary)"
          :title="sweepIncompleteNote(result.summary) || ''"
          type="warning"
          :closable="false"
        />
        <SweepHeatmap :cells="result.cells" :grid="result.grid" />
        <el-table :data="displayCells" size="small" max-height="320" style="width:100%">
          <el-table-column label="参数" min-width="180">
            <template #default="{ row }">{{ row.paramText }}</template>
          </el-table-column>
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <span class="cell-status" :data-status="row.status">{{ row.statusLabel }}</span>
            </template>
          </el-table-column>
          <el-table-column label="收益" width="110" align="right">
            <template #default="{ row }">{{ row.readable ? pctText(row.return_pct) : '—' }}</template>
          </el-table-column>
          <el-table-column label="最大回撤" width="110" align="right">
            <template #default="{ row }">{{ row.readable ? pctText(row.max_drawdown_pct) : '—' }}</template>
          </el-table-column>
          <el-table-column label="夏普" width="90" align="right">
            <template #default="{ row }">{{ row.readable ? numText(row.sharpe_ratio) : '—' }}</template>
          </el-table-column>
          <el-table-column label="胜率" width="100" align="right">
            <template #default="{ row }">{{ row.readable ? pctText(row.win_rate) : '—' }}</template>
          </el-table-column>
          <el-table-column label="说明" min-width="180">
            <template #default="{ row }">{{ row.note || '—' }}</template>
          </el-table-column>
        </el-table>
      </div>
    </div>
  </el-drawer>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import SweepHeatmap from '@/components/quant/SweepHeatmap.vue'
import {
  startBacktestSweep,
  getBacktestSweep,
  type QuantStrategy,
  type BacktestSweepJob,
  type BacktestSweepResult,
} from '@/api/modules/quant'
import {
  sweepHeadline,
  sweepCaveat,
  sweepIncompleteNote,
  paramText,
  cellStatusLabel,
  cellReadable,
  cellNote,
} from '@/utils/sweep'

const props = defineProps<{
  modelValue: boolean
  strategyOptions: QuantStrategy[]
}>()
const emit = defineEmits<{ (e: 'update:modelValue', v: boolean): void }>()

const visible = computed({
  get: () => props.modelValue,
  set: (v: boolean) => emit('update:modelValue', v),
})

const form = reactive({
  strategyId: undefined as number | undefined,
  startDate: '',
  endDate: '',
  initialCapital: 1000000,
  commission: 0.0003,
  slippage: 0.0002,
  benchmark: '000300.SH',
  gridText: '{\n  "fast": [5, 10, 15],\n  "slow": [20, 30]\n}',
})

const selectedStrategy = computed(() =>
  props.strategyOptions.find((s) => s.strategyId === form.strategyId)
)

interface GridParseResult {
  ok: boolean
  grid: Record<string, number[]>
  total: number
  error: string
}

function parseGrid(text: string): GridParseResult {
  const fail = (error: string): GridParseResult => ({ ok: false, grid: {}, total: 0, error })
  let raw: unknown
  try {
    raw = JSON.parse(text)
  } catch {
    return fail('参数网格不是合法 JSON')
  }
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    return fail('参数网格必须是 {参数名: [取值...]} 对象')
  }
  const entries = Object.entries(raw as Record<string, unknown>)
  if (!entries.length) return fail('参数网格不能为空')
  if (entries.length > 5) return fail('参数个数最多 5 个')
  const grid: Record<string, number[]> = {}
  let total = 1
  for (const [rawKey, rawVals] of entries) {
    const key = rawKey.trim()
    if (!key) return fail('参数网格存在空参数名')
    if (key.length > 64) return fail(`参数名过长：${key}`)
    if (!Array.isArray(rawVals) || rawVals.length === 0) {
      return fail(`参数 ${key} 的取值必须是非空数组`)
    }
    if (rawVals.length > 10) return fail(`参数 ${key} 最多 10 个取值`)
    const seen = new Set<string>()
    const values: number[] = []
    for (const v of rawVals) {
      if (typeof v !== 'number' || !Number.isFinite(v)) {
        return fail(`参数 ${key} 的取值必须是有限数字`)
      }
      const sig = Number(v.toPrecision(12)).toString()
      if (seen.has(sig)) return fail(`参数 ${key} 存在重复取值：${v}`)
      seen.add(sig)
      values.push(v)
    }
    grid[key] = values
    total *= values.length
  }
  if (total > 20) return fail(`网格合计 ${total} 格，超过上限 20 格，请缩减取值`)
  return { ok: true, grid, total, error: '' }
}

const parsedGrid = computed(() => parseGrid(form.gridText))
const gridError = computed(() => (parsedGrid.value.ok ? '' : parsedGrid.value.error))
const gridTotal = computed(() => parsedGrid.value.total)

const submitting = ref(false)
const job = ref<BacktestSweepJob | null>(null)
const result = ref<BacktestSweepResult | null>(null)

const displayCells = computed(() =>
  (result.value?.cells || []).map((cell) => ({
    ...cell,
    paramText: paramText(cell.params),
    statusLabel: cellStatusLabel(cell),
    readable: cellReadable(cell),
    note: cellNote(cell),
  }))
)

const running = computed(
  () => job.value?.status === 'QUEUED' || job.value?.status === 'RUNNING'
)
const progress = computed(() => {
  const j = job.value
  if (!j || !j.totalCells) return 0
  return Math.min(100, Math.round(((j.completedCells || 0) * 100) / j.totalCells))
})
const progressStatus = computed(() => {
  if (job.value?.status === 'DONE') return 'success'
  if (job.value?.status === 'FAILED') return 'exception'
  return undefined
})

function statusText(status: string): string {
  const map: Record<string, string> = {
    QUEUED: '排队中',
    RUNNING: '扫描中',
    DONE: '已完成',
    FAILED: '失败',
  }
  return map[status] || status
}

function pctText(v?: number | null): string {
  return v == null || !Number.isFinite(v) ? '—' : `${v.toFixed(2)}%`
}

function numText(v?: number | null): string {
  return v == null || !Number.isFinite(v) ? '—' : v.toFixed(2)
}

let pollTimer: ReturnType<typeof setTimeout> | null = null

function stopPolling() {
  if (pollTimer) {
    clearTimeout(pollTimer)
    pollTimer = null
  }
}

function applyJob(next: BacktestSweepJob) {
  job.value = next
  if (next.status === 'DONE') {
    stopPolling()
    if (next.resultJson) {
      try {
        result.value = JSON.parse(next.resultJson) as BacktestSweepResult
      } catch {
        ElMessage.error('参数扫描结果解析失败')
      }
    }
    return
  }
  if (next.status === 'FAILED') {
    stopPolling()
    ElMessage.error(`参数扫描失败：${next.errorMessage || '未知原因'}`)
  }
}

async function pollJob(jobId: number) {
  stopPolling()
  try {
    const res = await getBacktestSweep(jobId)
    const next = res.data?.data ?? res.data
    if (!next?.jobId) {
      ElMessage.error('参数扫描作业查询失败')
      return
    }
    applyJob(next as BacktestSweepJob)
    if (running.value) {
      pollTimer = setTimeout(() => pollJob(jobId), 1500)
    }
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '参数扫描作业查询失败')
  }
}

async function runSweep() {
  if (!form.strategyId) {
    ElMessage.error('请选择要扫描的策略')
    return
  }
  if (!form.startDate || !form.endDate) {
    ElMessage.error('请选择开始和结束日期')
    return
  }
  if (form.startDate > form.endDate) {
    ElMessage.error('开始日期不能晚于结束日期')
    return
  }
  if (!parsedGrid.value.ok) {
    ElMessage.error(parsedGrid.value.error)
    return
  }
  submitting.value = true
  stopPolling()
  result.value = null
  job.value = null
  try {
    const res = await startBacktestSweep({
      strategyId: form.strategyId,
      startDate: form.startDate,
      endDate: form.endDate,
      initialCapital: form.initialCapital,
      commission: form.commission,
      slippage: form.slippage,
      benchmark: form.benchmark,
      grid: parsedGrid.value.grid,
      maxCells: 20,
    })
    const created = res.data?.data ?? res.data
    if (!created?.jobId) {
      ElMessage.error('参数扫描创建失败')
      return
    }
    applyJob(created as BacktestSweepJob)
    if (running.value) {
      pollTimer = setTimeout(() => pollJob(created.jobId), 800)
    }
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '参数扫描提交失败')
  } finally {
    submitting.value = false
  }
}

onBeforeUnmount(stopPolling)
</script>

<style scoped>
.sweep-body { display: flex; flex-direction: column; gap: 12px; }
.sweep-intro { margin: 0; font-size: var(--kk-font-size-sm); color: var(--kk-text-secondary); line-height: 1.6; }
.sweep-form { margin-top: 4px; }
.sweep-schema { margin: -8px 0 12px 92px; }
.sweep-schema-label { font-size: var(--kk-font-size-xs); color: var(--kk-text-secondary); }
.sweep-schema-pre {
  margin: 4px 0 0;
  padding: 8px 10px;
  max-height: 120px;
  overflow: auto;
  font-size: var(--kk-font-size-xs);
  background: var(--el-fill-color-light);
  border-radius: var(--kk-radius-control);
  white-space: pre-wrap;
  word-break: break-all;
}
.sweep-actions { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.sweep-grid-count { font-size: var(--kk-font-size-sm); color: var(--kk-text-secondary); }
.sweep-grid-count.is-error { color: var(--el-color-danger); }
.sweep-progress { display: flex; flex-direction: column; gap: 8px; }
.sweep-progress-meta { font-size: var(--kk-font-size-xs); color: var(--kk-text-secondary); }
.sweep-result { display: flex; flex-direction: column; gap: 8px; margin-top: 8px; }
.sweep-headline { font-size: var(--kk-font-size-body); font-weight: 600; color: var(--kk-text-primary); }
.sweep-caveat { margin: 0; font-size: var(--kk-font-size-xs); color: var(--kk-text-secondary); line-height: 1.6; }
.cell-status[data-status='ok'] { color: var(--el-color-success); }
.cell-status[data-status='invalid'] { color: var(--el-color-warning); }
.cell-status[data-status='error'] { color: var(--el-color-danger); }
</style>