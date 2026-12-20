<template>
  <div class="research-page">
    <TitleArea title="研究分析" subtitle="策略研究排行榜、回测与对比任务总览" />

    <el-tabs v-model="activeTab" class="research-tabs">
      <!-- 研究排行榜 -->
      <el-tab-pane label="研究排行榜" name="ranking">
        <el-card shadow="never">
          <template #header>
            <div class="card-head">
              <span>策略考核评分排行</span>
              <el-button :icon="Refresh" size="small" @click="loadRanking">刷新</el-button>
            </div>
          </template>
          <StateBlock v-if="rankingError" type="error" :title="`研究排行榜加载失败：${rankingError}`">
              <el-button type="primary" size="small" @click="loadRanking">重试</el-button>
            </StateBlock>
            <el-table v-else :data="ranking" v-loading="loading.ranking" stripe>
            <el-table-column type="index" label="排名" width="64" align="center" />
            <el-table-column prop="strategyId" label="策略 ID" width="110" />
            <el-table-column prop="strategyVersion" label="版本" width="120" show-overflow-tooltip />
            <el-table-column prop="totalScore" label="综合得分" width="110" sortable />
            <el-table-column label="等级" width="90" align="center">
              <template #default="{ row }">
                <el-tag :type="gradeType(row.grade)" size="small">{{ row.grade || '—' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="evalAt" label="评估时间" min-width="160" />
          </el-table>
        </el-card>
      </el-tab-pane>

      <!-- 近期回测 -->
      <el-tab-pane label="近期回测" name="backtest">
        <el-card shadow="never">
          <template #header>
            <div class="card-head">
              <span>回测任务</span>
              <el-button :icon="Refresh" size="small" @click="loadBacktest">刷新</el-button>
            </div>
          </template>
          <StateBlock v-if="backtestError" type="error" :title="`近期回测加载失败：${backtestError}`">
              <el-button type="primary" size="small" @click="loadBacktest">重试</el-button>
            </StateBlock>
            <el-table v-else :data="backtests" v-loading="loading.backtest" stripe>
            <el-table-column prop="taskId" label="任务 ID" width="100" />
            <el-table-column prop="strategyId" label="策略 ID" width="110" />
            <el-table-column label="状态" width="100" align="center">
              <template #default="{ row }">
                <el-tag :type="statusType(row.status)" size="small">{{ row.status || '—' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="startDate" label="开始" width="130" />
            <el-table-column prop="endDate" label="结束" width="130" />
            <el-table-column prop="createTime" label="创建时间" min-width="160" />
          </el-table>
        </el-card>
      </el-tab-pane>

      <!-- 对比任务 -->
      <el-tab-pane label="对比任务" name="compare">
        <el-card shadow="never">
          <template #header>
            <div class="card-head">
              <span>策略对比任务</span>
              <el-button :icon="Refresh" size="small" @click="loadCompare">刷新</el-button>
            </div>
          </template>
          <StateBlock v-if="compareError" type="error" :title="`策略对比任务加载失败：${compareError}`">
              <el-button type="primary" size="small" @click="loadCompare">重试</el-button>
            </StateBlock>
            <el-table v-else :data="compares" v-loading="loading.compare" stripe>
            <el-table-column prop="compareId" label="任务 ID" width="100" />
            <el-table-column prop="compareName" label="名称" min-width="180" show-overflow-tooltip />
            <el-table-column label="类型" width="160">
              <template #default="{ row }">{{ row.compareType || '—' }}</template>
            </el-table-column>
            <el-table-column prop="taskIds" label="对比任务" min-width="160" show-overflow-tooltip />
            <el-table-column prop="createTime" label="创建时间" min-width="160" />
          </el-table>
        </el-card>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import {
  getEvalRanking,
  getBacktestList,
  getCompareList
} from '@/api/modules/quant'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'QuantResearch' })

const activeTab = ref('ranking')
const ranking = ref<any[]>([])
const backtests = ref<any[]>([])
const compares = ref<any[]>([])
const loading = reactive({ ranking: false, backtest: false, compare: false })
const rankingError = ref('')
const backtestError = ref('')
const compareError = ref('')

function errText(e: unknown, fallback: string) {
  if (e instanceof Error && e.message) return e.message
  return fallback
}

function gradeType(grade?: string): 'success' | 'info' | 'warning' | 'danger' | 'primary' {
  return ({ A: 'success', B: 'primary', C: 'warning', D: 'danger' } as Record<string, any>)[grade || ''] || 'info'
}
function statusType(status?: string): 'success' | 'info' | 'warning' | 'danger' | 'primary' {
  const s = (status || '').toUpperCase()
  if (s.includes('SUCCESS') || s === 'FINISHED' || s === 'COMPLETED') return 'success'
  if (s.includes('RUN') || s === 'PENDING') return 'warning'
  if (s.includes('FAIL') || s === 'ERROR') return 'danger'
  return 'info'
}

async function loadRanking() {
  loading.ranking = true
  rankingError.value = ''
  try {
    const res = await getEvalRanking({ pageNum: 1, pageSize: 50 })
    const data = (res as any)?.data?.data
    ranking.value = data?.records || data?.list || data || []
  } catch (e) {
    ranking.value = []
    rankingError.value = errText(e, '未知错误')
  } finally {
    loading.ranking = false
  }
}

async function loadBacktest() {
  loading.backtest = true
  backtestError.value = ''
  try {
    const res = await getBacktestList({ pageNum: 1, pageSize: 50 })
    const data = (res as any)?.data?.data
    backtests.value = data?.records || data?.list || data || []
  } catch (e) {
    backtests.value = []
    backtestError.value = errText(e, '未知错误')
  } finally {
    loading.backtest = false
  }
}

async function loadCompare() {
  loading.compare = true
  compareError.value = ''
  try {
    const res = await getCompareList({ pageNum: 1, pageSize: 50 })
    const data = (res as any)?.data?.data
    compares.value = data?.records || data?.list || data || []
  } catch (e) {
    compares.value = []
    compareError.value = errText(e, '未知错误')
  } finally {
    loading.compare = false
  }
}

onMounted(() => {
  loadRanking()
  loadBacktest()
  loadCompare()
})
</script>

<style scoped>
.research-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.research-tabs :deep(.el-tabs__content) { padding-top: 8px; }
</style>
