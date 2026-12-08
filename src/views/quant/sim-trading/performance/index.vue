<template>
  <div class="sim-performance-page">
    <TitleArea title="模拟绩效" subtitle="按策略查询模拟交易绩效指标与汇总" />

    <div class="toolbar">
      <el-input v-model="strategyId" placeholder="策略ID" clearable style="width: 140px" @keyup.enter="load" />
      <el-button type="primary" :icon="Search" @click="load">查询</el-button>
    </div>

    <el-alert
      v-if="loadError"
      class="sim-load-error"
      type="error"
      :closable="false"
      show-icon
      :title="`绩效加载失败：${loadError}`"
    >
      <el-button link type="primary" @click="load">重试</el-button>
    </el-alert>

    <el-row :gutter="16" class="summary-row" v-loading="summaryLoading">
      <el-col :span="4" v-for="s in summary" :key="s.label">
        <el-card shadow="never" class="summary-card">
          <div class="summary-value" :style="{ color: s.color }">{{ s.value }}</div>
          <div class="summary-label">{{ s.label }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" header="绩效明细">
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="id" label="ID" width="80" />
        <el-table-column prop="strategyId" label="策略ID" width="100" align="center" />
        <el-table-column prop="totalClosedTrades" label="平仓笔数" width="110" align="center" />
        <el-table-column prop="totalPnlAmount" label="累计盈亏" width="130" align="right">
          <template #default="{ row }">
            <span :style="{ color: pctColor(row.totalPnlAmount) }">{{ fmt(row.totalPnlAmount) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="returnRate" label="收益率" width="110" align="right">
          <template #default="{ row }">
            <span :style="{ color: pctColor(row.returnRate) }">
              <PlaceholderText :value="pctValue(row.returnRate)" kind="metric" reason="该策略暂无已平仓记录" />
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="winRatio" label="胜率" width="100" align="right">
          <template #default="{ row }"><PlaceholderText :value="pctValue(row.winRatio, 1)" kind="metric" reason="没有平仓笔数时胜率无定义" /></template>
        </el-table-column>
        <el-table-column prop="maxDrawdown" label="最大回撤" width="110" align="right">
          <template #default="{ row }"><PlaceholderText :value="row.maxDrawdown ?? null" kind="metric" /></template>
        </el-table-column>
        <el-table-column prop="sharpeRatio" label="夏普" width="100" align="right">
          <template #default="{ row }"><PlaceholderText :value="row.sharpeRatio ?? null" kind="metric" /></template>
        </el-table-column>
        <el-table-column prop="annualizedReturn" label="年化" width="100" align="right">
          <template #default="{ row }">
            <span :style="{ color: pctColor(row.annualizedReturn) }">
              <PlaceholderText :value="pctValue(row.annualizedReturn)" kind="metric" />
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="statisticTime" label="统计时间" width="180" />
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Search } from '@element-plus/icons-vue'
import { queryPerformance, queryPerformanceSummary } from '@/api/modules/quant-sim-trading'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import PlaceholderText from '@/components/common/PlaceholderText.vue'

defineOptions({ name: 'QuantSimPerformance' })

const loading = ref(false)
const summaryLoading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const strategyId = ref('')
const query = reactive({ pageNum: 1, pageSize: 15 })

const summary = ref([
  { label: '累计盈亏', value: '—', color: 'var(--el-text-color-primary)' },
  { label: '收益率', value: '—', color: 'var(--el-text-color-primary)' },
  { label: '胜率', value: '—', color: 'var(--el-color-warning)' },
  { label: '最大回撤', value: '—', color: 'var(--el-color-danger)' },
  { label: '夏普比率', value: '—', color: 'var(--el-color-success)' },
  { label: '年化收益', value: '—', color: 'var(--el-text-color-primary)' }
])

async function load() {
  if (!strategyId.value) return
  const sid = Number(strategyId.value)
  loading.value = true
  summaryLoading.value = true
  loadError.value = ''
  try {
    const [perf, sum] = await Promise.all([
      queryPerformance(sid, { }),
      queryPerformanceSummary(sid)
    ])
    const data = (perf as any)?.data?.data
    list.value = data?.records || data?.list || []
    total.value = data?.total ?? list.value.length
    const s = (sum as any)?.data?.data || {}
    summary.value = [
      { label: '累计盈亏', value: fmt(s.totalPnlAmount), color: pctColor(s.totalPnlAmount) },
      { label: '收益率', value: pct(s.returnRate), color: pctColor(s.returnRate) },
      { label: '胜率', value: pct(s.winRatio), color: 'var(--el-color-warning)' },
      { label: '最大回撤', value: s.maxDrawdown ?? '—', color: 'var(--el-color-danger)' },
      { label: '夏普比率', value: s.sharpeRatio ?? '—', color: 'var(--el-color-success)' },
      { label: '年化收益', value: pct(s.annualizedReturn), color: pctColor(s.annualizedReturn) }
    ]
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = (e as Error).message || '未知错误'
  } finally { loading.value = false; summaryLoading.value = false }
}
function fmt(v: any) {
  return v == null ? '—' : Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}
function pct(v: any) { return v == null ? '—' : (Number(v) * 100).toFixed(2) + '%' }
/** 表格用：缺值返回 null 交给 PlaceholderText，避免把 null 渲染成 0% */
function pctValue(v: any, digits = 2): string | null {
  return v == null ? null : (Number(v) * 100).toFixed(digits) + '%'
}
function pctColor(v: any) {
  if (v == null || !Number.isFinite(Number(v)) || Number(v) === 0) return 'inherit'
  return Number(v) > 0 ? 'var(--finance-up)' : 'var(--finance-down)'
}

onMounted(() => { strategyId.value = '1'; load() })
</script>

<style scoped>
.sim-performance-page { padding: 20px; }
.sim-load-error { margin-bottom: 12px; }
.toolbar { display: flex; gap: 12px; margin-bottom: 16px; }
.summary-row { margin-bottom: 16px; }
.summary-card { text-align: center; }
.summary-value { font-size: var(--kk-font-size-title); font-weight: 700; line-height: 1.2; }
.summary-label { font-size: var(--kk-font-size-body); color: var(--el-text-color-secondary); margin-top: 4px; }
</style>
