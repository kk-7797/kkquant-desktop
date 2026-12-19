<template>
  <div class="sim-performance-page">
    <PageHeader title="模拟绩效" description="按策略查询模拟交易绩效指标与汇总；未选择策略时不加载演示数据。" />

    <FilterBar :model="{ strategyId }" @search="load">
      <el-form-item label="策略">
        <StrategySelect v-model="strategyId" placeholder="选择策略" />
      </el-form-item>
    </FilterBar>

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

    <StateBlock
      v-if="!strategyId"
      type="info"
      title="请选择策略后查询"
      description="绩效按策略口径返回；未选择策略时不加载演示数据"
    />

    <el-row v-else :gutter="16" class="summary-row" v-loading="summaryLoading">
      <el-col :span="4" v-for="c in summaryCards" :key="c.label">
        <StatCard :label="c.label" :value="c.value" :unit="c.unit" :status="c.tone" :decimals="c.decimals" />
      </el-col>
    </el-row>

    <PageCard v-if="strategyId" title="绩效明细">
      <DataTable :data="list" :loading="loading" :density="density" stripe @refresh="load">
        <template #toolbar>
          <TablePrefsControl
            :columns="TABLE_COLUMNS"
            :hidden="[...hidden]"
            :density="density"
            @toggle="toggleHidden"
            @update:density="setDensity"
            @reset="handleResetPrefs"
          />
        </template>
        <el-table-column prop="id" label="ID" width="80" />
        <el-table-column v-if="!isHidden('strategyId')" prop="strategyId" label="策略ID" width="100" align="center" />
        <el-table-column prop="totalClosedTrades" label="平仓笔数" width="110" align="center">
          <template #default="{ row }"><NumberCell :value="row.totalClosedTrades" /></template>
        </el-table-column>
        <el-table-column prop="totalPnlAmount" label="累计盈亏" width="130" align="right">
          <template #default="{ row }"><PnlText :value="row.totalPnlAmount" mode="amount" /></template>
        </el-table-column>
        <el-table-column prop="returnRate" label="收益率" width="110" align="right">
          <template #default="{ row }">
            <PnlText :value="row.returnRate == null ? null : row.returnRate * 100" mode="rate" />
          </template>
        </el-table-column>
        <el-table-column v-if="!isHidden('winRatio')" prop="winRatio" label="胜率" width="100" align="right">
          <template #default="{ row }">
            <NumberCell :value="row.winRatio" :formatter="percentText" />
          </template>
        </el-table-column>
        <el-table-column v-if="!isHidden('maxDrawdown')" prop="maxDrawdown" label="最大回撤" width="110" align="right">
          <template #default="{ row }">
            <NumberCell :value="row.maxDrawdown" :formatter="percentText" />
          </template>
        </el-table-column>
        <el-table-column v-if="!isHidden('sharpeRatio')" prop="sharpeRatio" label="夏普" width="100" align="right">
          <template #default="{ row }"><NumberCell :value="row.sharpeRatio" /></template>
        </el-table-column>
        <el-table-column v-if="!isHidden('annualizedReturn')" prop="annualizedReturn" label="年化" width="100" align="right">
          <template #default="{ row }">
            <PnlText :value="row.annualizedReturn == null ? null : row.annualizedReturn * 100" mode="rate" />
          </template>
        </el-table-column>
        <el-table-column v-if="!isHidden('statisticTime')" prop="statisticTime" label="统计时间" width="180" />
      </DataTable>
      <PaginationBar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </PageCard>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import {
  queryPerformance,
  queryPerformanceSummary,
  type SimPerformanceVO,
} from '@/api/modules/quant-sim-trading'
import PageHeader from '@/components/business/PageHeader.vue'
import FilterBar from '@/components/business/FilterBar.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StatCard from '@/components/business/StatCard.vue'
import StrategySelect from '@/components/business/StrategySelect.vue'
import PnlText from '@/components/business/PnlText.vue'
import NumberCell from '@/components/business/NumberCell.vue'
import TablePrefsControl from '@/components/business/TablePrefsControl.vue'
import { useTablePrefs } from '@/composables/useTablePrefs'
import StateBlock from '@/components/common/StateBlock.vue'
import { unwrapApi } from '@/utils/api-response'

defineOptions({ name: 'QuantSimPerformance' })

type CardTone = 'up' | 'down' | 'neutral' | 'success' | 'warning' | 'danger'

interface PerfPage {
  records?: SimPerformanceVO[]
  list?: SimPerformanceVO[]
  total?: number
}

interface SummaryCard {
  label: string
  value: number | string | null
  unit: string
  tone: CardTone
  decimals: number
}

const loading = ref(false)
const summaryLoading = ref(false)
const loadError = ref('')
const list = ref<SimPerformanceVO[]>([])
const total = ref(0)
const strategyId = ref<string | undefined>(undefined)
const query = reactive({ pageNum: 1, pageSize: 15 })
const summaryCards = ref<SummaryCard[]>([])

const TABLE_COLUMNS = [
  { key: 'strategyId', label: '策略ID' },
  { key: 'winRatio', label: '胜率' },
  { key: 'maxDrawdown', label: '最大回撤' },
  { key: 'sharpeRatio', label: '夏普' },
  { key: 'annualizedReturn', label: '年化' },
  { key: 'statisticTime', label: '统计时间' },
]
const { density, hidden, isHidden, toggleHidden, setDensity, saveFilter, filter, reset: resetTablePrefs } = useTablePrefs('quant.sim-performance')

function signTone(v: number | null | undefined): 'up' | 'down' | 'neutral' {
  if (v == null || !Number.isFinite(v)) return 'neutral'
  return v > 0 ? 'up' : v < 0 ? 'down' : 'neutral'
}

function percentText(v: number | string): string {
  return `${(Number(v) * 100).toFixed(2)}%`
}

async function load() {
  saveFilter({ strategyId: strategyId.value })
  if (!strategyId.value) return
  const sid = Number(strategyId.value)
  if (!Number.isFinite(sid)) return
  loading.value = true
  summaryLoading.value = true
  loadError.value = ''
  try {
    const [perf, sum] = await Promise.all([
      queryPerformance(sid, {}),
      queryPerformanceSummary(sid),
    ])
    const data = unwrapApi<PerfPage>(perf)
    list.value = data?.records || data?.list || []
    total.value = data?.total ?? list.value.length
    const s = unwrapApi<Partial<SimPerformanceVO>>(sum) || {}
    summaryCards.value = [
      { label: '累计盈亏', value: s.totalPnlAmount ?? null, unit: '', tone: signTone(s.totalPnlAmount), decimals: 2 },
      { label: '收益率', value: s.returnRate == null ? null : s.returnRate * 100, unit: '%', tone: signTone(s.returnRate), decimals: 2 },
      { label: '胜率', value: s.winRatio == null ? null : s.winRatio * 100, unit: '%', tone: 'neutral', decimals: 2 },
      { label: '最大回撤', value: s.maxDrawdown == null ? null : s.maxDrawdown * 100, unit: '%', tone: 'danger', decimals: 2 },
      { label: '夏普比率', value: s.sharpeRatio ?? null, unit: '', tone: 'neutral', decimals: 2 },
      { label: '年化收益', value: s.annualizedReturn == null ? null : s.annualizedReturn * 100, unit: '%', tone: signTone(s.annualizedReturn), decimals: 2 },
    ]
  } catch (e) {
    list.value = []
    total.value = 0
    summaryCards.value = []
    loadError.value = e instanceof Error ? e.message || '未知错误' : '未知错误'
  } finally {
    loading.value = false
    summaryLoading.value = false
  }
}

function handleResetPrefs() {
  resetTablePrefs()
  strategyId.value = undefined
  list.value = []
  total.value = 0
  summaryCards.value = []
}

onMounted(() => {
  if (typeof filter.value.strategyId === 'string' && filter.value.strategyId) {
    strategyId.value = filter.value.strategyId
    load()
  }
})
</script>

<style scoped>
.sim-performance-page { padding: 20px; }
.sim-load-error { margin-bottom: 12px; }
.summary-row { margin-bottom: 16px; }
</style>
