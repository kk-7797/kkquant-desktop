<template>
  <div class="eval-page">
    <PageHeader title="考核评分" description="策略研究考核评分与排行；排行榜看综合得分与等级，任务页可触发重新评估。" />

    <el-tabs v-model="activeTab" class="eval-tabs">
      <el-tab-pane label="研究排行榜" name="ranking">
        <PageCard title="策略综合评分排行">
          <template #actions>
            <el-button size="small" :icon="Refresh" @click="loadRanking">刷新</el-button>
          </template>
          <StateBlock v-if="rankingError" type="error" :title="`排行榜加载失败：${rankingError}`">
              <el-button type="primary" size="small" @click="loadRanking">重试</el-button>
            </StateBlock>
            <DataTable v-else :data="ranking" :loading="loadingRanking" :density="rankingPrefs.density.value" stripe>
            <template #toolbar>
              <TablePrefsControl
                :columns="RANKING_COLUMNS"
                :hidden="[...rankingPrefs.hidden.value]"
                :density="rankingPrefs.density.value"
                @toggle="rankingPrefs.toggleHidden"
                @update:density="rankingPrefs.setDensity"
                @reset="rankingPrefs.reset"
              />
            </template>
            <el-table-column type="index" label="排名" width="64" align="center" />
            <el-table-column v-if="!rankingPrefs.isHidden('strategyId')" prop="strategyId" label="策略 ID" width="110" />
            <el-table-column v-if="!rankingPrefs.isHidden('strategyVersion')" prop="strategyVersion" label="版本" width="120" show-overflow-tooltip />
            <el-table-column v-if="!rankingPrefs.isHidden('totalScore')" label="综合得分" width="120" align="right" sortable>
              <template #default="{ row }">
                <NumberCell :value="row.totalScore" />
              </template>
            </el-table-column>
            <el-table-column v-if="!rankingPrefs.isHidden('grade')" label="等级" width="90" align="center">
              <template #default="{ row }">
                <StatusTag :status="gradeKey(row.grade)" :map="GRADE_MAP" :text="row.grade || '—'" />
              </template>
            </el-table-column>
            <el-table-column v-if="!rankingPrefs.isHidden('evalAt')" prop="evalAt" label="评估时间" min-width="160" />
          </DataTable>
        </PageCard>
      </el-tab-pane>

      <el-tab-pane label="考核任务" name="tasks">
        <PageCard title="考核任务">
          <template #actions>
            <el-button size="small" :icon="Refresh" @click="loadTasks">刷新</el-button>
          </template>
          <StateBlock v-if="tasksError" type="error" :title="`考核任务加载失败：${tasksError}`">
              <el-button type="primary" size="small" @click="loadTasks">重试</el-button>
            </StateBlock>
            <DataTable v-else :data="tasks" :loading="loadingTasks" :density="taskPrefs.density.value" stripe>
            <template #toolbar>
              <TablePrefsControl
                :columns="TASK_COLUMNS"
                :hidden="[...taskPrefs.hidden.value]"
                :density="taskPrefs.density.value"
                @toggle="taskPrefs.toggleHidden"
                @update:density="taskPrefs.setDensity"
                @reset="taskPrefs.reset"
              />
            </template>
            <el-table-column prop="taskId" label="任务 ID" width="100" />
            <el-table-column v-if="!taskPrefs.isHidden('strategyId')" prop="strategyId" label="策略 ID" width="110" />
            <el-table-column v-if="!taskPrefs.isHidden('strategyVersion')" prop="strategyVersion" label="版本" width="120" />
            <el-table-column v-if="!taskPrefs.isHidden('status')" label="状态" width="110" align="center">
              <template #default="{ row }">
                <StatusTag :status="statusKey(row.status)" :map="TASK_STATUS_MAP" :text="row.status || '—'" />
              </template>
            </el-table-column>
            <el-table-column v-if="!taskPrefs.isHidden('evalAt')" prop="evalAt" label="评估时间" min-width="160" />
            <el-table-column label="操作" width="120" align="center" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="handleReEval(row)">重新评估</el-button>
              </template>
            </el-table-column>
          </DataTable>
        </PageCard>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { getEvalRanking, getEvalTask, reEval } from '@/api/modules/quant'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import NumberCell from '@/components/business/NumberCell.vue'
import TablePrefsControl from '@/components/business/TablePrefsControl.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { useTablePrefs } from '@/composables/useTablePrefs'

defineOptions({ name: 'QuantEval' })

const RANKING_COLUMNS = [
  { key: 'strategyId', label: '策略 ID' },
  { key: 'strategyVersion', label: '版本' },
  { key: 'totalScore', label: '综合得分' },
  { key: 'grade', label: '等级' },
  { key: 'evalAt', label: '评估时间' },
]
const TASK_COLUMNS = [
  { key: 'strategyId', label: '策略 ID' },
  { key: 'strategyVersion', label: '版本' },
  { key: 'status', label: '状态' },
  { key: 'evalAt', label: '评估时间' },
]
const rankingPrefs = useTablePrefs('quant.eval.ranking')
const taskPrefs = useTablePrefs('quant.eval.task')

interface EvalRankRow {
  strategyId?: number | string
  strategyVersion?: string
  totalScore?: number
  grade?: string
  evalAt?: string
  [key: string]: unknown
}
interface EvalTaskRow {
  taskId?: number
  strategyId?: number | string
  strategyVersion?: string
  status?: string
  evalAt?: string
  [key: string]: unknown
}

/** 等级 → StatusTag 色阶：A 优 / B 中性 / C 警示 / D 差。 */
const GRADE_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  A: { text: 'A', tone: 'ok' },
  B: { text: 'B', tone: 'muted' },
  C: { text: 'C', tone: 'warn' },
  D: { text: 'D', tone: 'error' },
}
/** 任务状态 → StatusTag 色阶（键统一大写）。 */
const TASK_STATUS_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  SUCCESS: { text: 'SUCCESS', tone: 'ok' },
  DONE: { text: 'DONE', tone: 'ok' },
  COMPLETED: { text: 'COMPLETED', tone: 'ok' },
  RUN: { text: 'RUN', tone: 'warn' },
  RUNNING: { text: 'RUNNING', tone: 'warn' },
  PENDING: { text: 'PENDING', tone: 'warn' },
  FAIL: { text: 'FAIL', tone: 'error' },
  ERROR: { text: 'ERROR', tone: 'error' },
}

const activeTab = ref('ranking')
const loadingRanking = ref(false)
const loadingTasks = ref(false)
const rankingError = ref('')
const tasksError = ref('')
const ranking = ref<EvalRankRow[]>([])
const tasks = ref<EvalTaskRow[]>([])

const gradeKey = (grade?: string) => (grade || '').toUpperCase()
const statusKey = (status?: string) => (status || '').toUpperCase()

function errText(e: any, fallback: string) {
  return e?.response?.data?.msg || e?.message || fallback
}

async function loadRanking() {
  loadingRanking.value = true
  rankingError.value = ''
  try {
    const res = await getEvalRanking({ pageNum: 1, pageSize: 50 })
    const data = (res as { data?: { data?: { records?: EvalRankRow[]; list?: EvalRankRow[] } | EvalRankRow[] } })?.data?.data
    ranking.value = Array.isArray(data) ? data : (data?.records ?? data?.list ?? [])
  } catch (e) {
    ranking.value = []
    rankingError.value = errText(e, '未知错误')
  } finally {
    loadingRanking.value = false
  }
}

async function loadTasks() {
  loadingTasks.value = true
  tasksError.value = ''
  try {
    const res = await getEvalTask({ pageNum: 1, pageSize: 50 })
    const data = (res as { data?: { data?: { records?: EvalTaskRow[]; list?: EvalTaskRow[] } | EvalTaskRow[] } })?.data?.data
    tasks.value = Array.isArray(data) ? data : (data?.records ?? data?.list ?? [])
  } catch (e) {
    tasks.value = []
    tasksError.value = errText(e, '未知错误')
  } finally {
    loadingTasks.value = false
  }
}

async function handleReEval(row: EvalTaskRow) {
  if (row.taskId == null) return
  try {
    await reEval(row.taskId)
    ElMessage.success('已触发重新评估')
    await loadTasks()
  } catch (e) {
    ElMessage.error('重新评估失败：' + errText(e, '未知错误'))
  }
}

defineExpose({ handleReEval })

onMounted(() => {
  loadRanking()
  loadTasks()
})
</script>

<style scoped>
.eval-page { padding: 20px; display: flex; flex-direction: column; gap: 16px; }
.eval-tabs :deep(.el-tabs__content) { padding-top: 8px; }
</style>
