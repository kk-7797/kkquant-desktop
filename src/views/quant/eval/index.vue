<template>
  <div class="eval-page">
    <TitleArea title="考核评分" subtitle="策略研究考核评分与排行" />

    <el-tabs v-model="activeTab" class="eval-tabs">
      <el-tab-pane label="研究排行榜" name="ranking">
        <el-card shadow="never">
          <template #header>
            <div class="card-head">
              <span>策略综合评分排行</span>
              <el-button size="small" :icon="Refresh" @click="loadRanking">刷新</el-button>
            </div>
          </template>
          <el-table :data="ranking" v-loading="loadingRanking" stripe>
            <el-table-column type="index" label="排名" width="64" align="center" />
            <el-table-column prop="strategyId" label="策略 ID" width="110" />
            <el-table-column prop="strategyVersion" label="版本" width="120" show-overflow-tooltip />
            <el-table-column prop="totalScore" label="综合得分" width="120" sortable />
            <el-table-column label="等级" width="90" align="center">
              <template #default="{ row }">
                <el-tag :type="gradeType(row.grade)" size="small">{{ row.grade || '—' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="evalAt" label="评估时间" min-width="160" />
          </el-table>
        </el-card>
      </el-tab-pane>

      <el-tab-pane label="考核任务" name="tasks">
        <el-card shadow="never">
          <template #header>
            <div class="card-head">
              <span>考核任务</span>
              <el-button size="small" :icon="Refresh" @click="loadTasks">刷新</el-button>
            </div>
          </template>
          <el-table :data="tasks" v-loading="loadingTasks" stripe>
            <el-table-column prop="taskId" label="任务 ID" width="100" />
            <el-table-column prop="strategyId" label="策略 ID" width="110" />
            <el-table-column prop="strategyVersion" label="版本" width="120" />
            <el-table-column label="状态" width="110" align="center">
              <template #default="{ row }">
                <el-tag :type="taskStatusType(row.status)" size="small">{{ row.status || '—' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="evalAt" label="评估时间" min-width="160" />
            <el-table-column label="操作" width="120" align="center" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="handleReEval(row)">重新评估</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { getEvalRanking, getEvalTask, reEval } from '@/api/modules/quant'
import TitleArea from '@/components/business/TitleArea.vue'

defineOptions({ name: 'QuantEval' })

const activeTab = ref('ranking')
const loadingRanking = ref(false)
const loadingTasks = ref(false)
const ranking = ref<any[]>([])
const tasks = ref<any[]>([])

function gradeType(grade?: string): 'success' | 'info' | 'warning' | 'danger' | 'primary' {
  return ({ A: 'success', B: 'primary', C: 'warning', D: 'danger' } as Record<string, any>)[grade || ''] || 'info'
}
function taskStatusType(status?: string): 'success' | 'info' | 'warning' | 'danger' | 'primary' {
  const s = (status || '').toUpperCase()
  if (s.includes('SUCCESS') || s === 'DONE' || s === 'COMPLETED') return 'success'
  if (s.includes('RUN') || s === 'PENDING') return 'warning'
  if (s.includes('FAIL') || s === 'ERROR') return 'danger'
  return 'info'
}

async function loadRanking() {
  loadingRanking.value = true
  try {
    const res = await getEvalRanking({ pageNum: 1, pageSize: 50 })
    const data = (res as any)?.data?.data
    ranking.value = data?.records || data?.list || data || []
  } finally { loadingRanking.value = false }
}
async function loadTasks() {
  loadingTasks.value = true
  try {
    const res = await getEvalTask({ pageNum: 1, pageSize: 50 })
    const data = (res as any)?.data?.data
    tasks.value = data?.records || data?.list || data || []
  } finally { loadingTasks.value = false }
}
async function handleReEval(row: any) {
  if (row.taskId == null) return
  try {
    await reEval(row.taskId)
    ElMessage.success('已触发重新评估')
    await loadTasks()
  } catch { /* ignore */ }
}

onMounted(() => {
  loadRanking()
  loadTasks()
})
</script>

<style scoped>
.eval-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.eval-tabs :deep(.el-tabs__content) { padding-top: 8px; }
</style>
