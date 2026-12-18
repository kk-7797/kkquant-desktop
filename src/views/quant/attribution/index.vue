<template>
  <div class="attribution-container">
    <PageHeader title="归因分析" description="研究员排名、组合对比与归因差异矩阵。">
      <template #actions>
        <el-select v-model="period" size="small" style="width: 100px" @change="onPeriodChange" aria-label="period">
          <el-option label="日" value="D" />
          <el-option label="周" value="W" />
          <el-option label="月" value="M" />
          <el-option label="季" value="QUARTERLY" />
          <el-option label="年" value="Y" />
        </el-select>
      </template>
    </PageHeader>

    <PageCard>
      <el-tabs v-model="activeTab">
        <el-tab-pane label="研究员排名" name="ranking">
          <DataTable :data="rankingList" border stripe>
            <el-table-column type="index" label="排名" width="60" />
            <el-table-column prop="researcherName" label="研究员" width="120" />
            <el-table-column prop="totalScore" label="综合得分" width="100" align="right" sortable>
              <template #default="{ row }"><NumberCell :value="row.totalScore" /></template>
            </el-table-column>
            <el-table-column prop="accuracyScore" label="预测准确率" width="120" align="right">
              <template #default="{ row }"><NumberCell :value="row.accuracyScore" /></template>
            </el-table-column>
            <el-table-column prop="depthScore" label="深度评分" width="100" align="right">
              <template #default="{ row }"><NumberCell :value="row.depthScore" /></template>
            </el-table-column>
            <el-table-column prop="citationCount" label="引用次数" width="100" align="right">
              <template #default="{ row }"><NumberCell :value="row.citationCount" /></template>
            </el-table-column>
            <el-table-column label="操作" min-width="100">
              <template #default="{ row }">
                <el-button size="small" @click="handleViewReports(row)">研报列表</el-button>
              </template>
            </el-table-column>
          </DataTable>
        </el-tab-pane>

        <el-tab-pane label="组合对比" name="compare">
          <el-form inline>
            <el-form-item label="选择组合">
              <el-select v-model="selectedPortfolios" multiple :max-collapse-tags="5" style="width: 400px" @change="loadCompare" aria-label="selectedPortfolios">
                <el-option v-for="p in portfolioOptions" :key="p.id" :label="p.name" :value="p.id" />
              </el-select>
            </el-form-item>
          </el-form>
          <ChartCard title="组合净值对比" :empty="selectedPortfolios.length < 2" empty-text="至少选择两个组合进行对比">
            <div ref="compareChartRef" style="height: 100%" />
          </ChartCard>
        </el-tab-pane>

        <el-tab-pane label="归因差异矩阵" name="diff">
          <ChartCard title="配置 / 选择 / 交互效应热力图">
            <div ref="diffChartRef" style="height: 100%" />
          </ChartCard>
        </el-tab-pane>
      </el-tabs>
    </PageCard>

    <el-dialog v-model="reportDialogVisible" title="研报质量评分" width="700px">
      <DataTable :data="reportQualityList" border>
        <el-table-column prop="title" label="标题" min-width="200" />
        <el-table-column prop="accuracyScore" label="准确率" width="100" align="right">
          <template #default="{ row }"><NumberCell :value="row.accuracyScore" /></template>
        </el-table-column>
        <el-table-column prop="depthScore" label="深度" width="100" align="right">
          <template #default="{ row }"><NumberCell :value="row.depthScore" /></template>
        </el-table-column>
        <el-table-column prop="citationCount" label="引用数" width="80" align="right">
          <template #default="{ row }"><NumberCell :value="row.citationCount" /></template>
        </el-table-column>
      </DataTable>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted, nextTick } from 'vue'
import * as echarts from 'echarts/core'
import { LineChart, HeatmapChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, VisualMapComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import request from '@/api/base'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import ChartCard from '@/components/business/ChartCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import NumberCell from '@/components/business/NumberCell.vue'
import { unwrapApi } from '@/utils/api-response'

echarts.use([LineChart, HeatmapChart, GridComponent, TooltipComponent, LegendComponent, VisualMapComponent, CanvasRenderer])

interface RankingRow {
  researcherId: number | string
  researcherName: string
  totalScore: number
  accuracyScore: number
  depthScore: number
  citationCount: number
}

interface PortfolioOption {
  id: number
  name: string
}

interface ReportQualityRow {
  title: string
  accuracyScore: number
  depthScore: number
  citationCount: number
}

interface CompareData {
  names?: string[]
  dates?: string[]
  series?: Record<string, unknown>[]
}

interface DiffData {
  portfolios?: string[]
  effects?: string[]
  matrix?: [string, string, number][]
}

const activeTab = ref('ranking')
const period = ref('QUARTERLY')
const rankingList = ref<RankingRow[]>([])
const portfolioOptions = ref<PortfolioOption[]>([])
const selectedPortfolios = ref<number[]>([])
const reportDialogVisible = ref(false)
const reportQualityList = ref<ReportQualityRow[]>([])
const compareChartRef = ref<HTMLElement>()
const diffChartRef = ref<HTMLElement>()
let compareChart: echarts.ECharts | null = null
let diffChart: echarts.ECharts | null = null

const loadRanking = async () => {
  try {
    const res = await request.get('/quant/attribution/ranking', { params: { period: period.value } })
    rankingList.value = unwrapApi<RankingRow[]>(res) || []
  } catch {
    rankingList.value = []
  }
}

const handleViewReports = async (row: unknown) => {
  const r = row as RankingRow
  try {
    const res = await request.get(`/quant/attribution/report-quality/${r.researcherId}`)
    reportQualityList.value = unwrapApi<ReportQualityRow[]>(res) || []
    reportDialogVisible.value = true
  } catch {
    reportQualityList.value = []
  }
}

const loadCompare = async () => {
  if (selectedPortfolios.value.length < 2) return
  try {
    const res = await request.post('/quant/attribution/portfolio-compare', { portfolioIds: selectedPortfolios.value })
    const cmpData = unwrapApi<CompareData>(res) || {}
    await nextTick()
    if (!compareChart && compareChartRef.value) compareChart = echarts.init(compareChartRef.value)
    compareChart?.setOption({
      tooltip: { trigger: 'axis' },
      legend: { data: cmpData.names || [] },
      xAxis: { type: 'category', data: cmpData.dates || [] },
      yAxis: { type: 'value' },
      series: (cmpData.series || []).map((s) => ({ ...s, type: 'line' })),
    })
  } catch {
    compareChart?.setOption({ series: [] })
  }
}

const loadDiff = async () => {
  try {
    const res = await request.get('/quant/attribution/diff-matrix', { params: { period: period.value } })
    const diffData = unwrapApi<DiffData>(res) || {}
    await nextTick()
    if (!diffChart && diffChartRef.value) diffChart = echarts.init(diffChartRef.value)
    diffChart?.setOption({
      tooltip: { position: 'top' },
      visualMap: { min: -0.05, max: 0.05, calculable: true, orient: 'horizontal', left: 'center', bottom: 0 },
      xAxis: { type: 'category', data: diffData.portfolios || [] },
      yAxis: { type: 'category', data: diffData.effects || [] },
      series: [{ type: 'heatmap', data: diffData.matrix || [], label: { show: true } }],
    })
  } catch {
    diffChart?.setOption({ series: [] })
  }
}

function onPeriodChange() {
  loadRanking()
  loadDiff()
}

onMounted(async () => {
  loadRanking()
  try {
    const pRes = await request.get('/quant/portfolio/list')
    portfolioOptions.value = unwrapApi<PortfolioOption[]>(pRes) || []
  } catch {
    portfolioOptions.value = []
  }
  loadDiff()
})

onUnmounted(() => {
  compareChart?.dispose?.()
  diffChart?.dispose?.()
  compareChart = null
  diffChart = null
})
</script>

<style scoped>
.attribution-container { padding: 16px; }
</style>
