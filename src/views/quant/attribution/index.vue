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
          <StateBlock v-if="rankingError" type="error" :title="`研究员排名加载失败：${rankingError}`">
              <el-button type="primary" size="small" @click="loadRanking">重试</el-button>
            </StateBlock>
            <DataTable v-else :data="rankingList" :density="rankingPrefs.density.value" border stripe>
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
            <el-table-column type="index" label="排名" width="60" />
            <el-table-column v-if="!rankingPrefs.isHidden('researcherId')" prop="researcherId" label="研究员ID" width="120" />
            <el-table-column v-if="!rankingPrefs.isHidden('reportCount')" prop="reportCount" label="已发布研报数" width="130" align="right" />
            <el-table-column v-if="!rankingPrefs.isHidden('score')" prop="score" label="综合得分" width="120" align="right" sortable>
              <template #default="{ row }"><NumberCell :value="row.score" /></template>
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
            <el-alert v-if="portfolioOptionsError" type="warning" :closable="false" class="inline-error">
              {{ portfolioOptionsError }}
              <el-button link type="primary" @click="loadPortfolios">重试</el-button>
            </el-alert>
            <el-form-item label="选择组合">
              <el-select v-model="selectedPortfolios" multiple :max-collapse-tags="5" style="width: 400px" @change="loadCompare" aria-label="selectedPortfolios">
                <el-option v-for="p in portfolioOptions" :key="p.id" :label="p.name" :value="p.id" />
              </el-select>
            </el-form-item>
          </el-form>
          <StateBlock v-if="compareError" type="error" :title="`组合对比加载失败：${compareError}`">
            <el-button type="primary" size="small" @click="loadCompare">重试</el-button>
          </StateBlock>
          <ChartCard v-else title="组合净值对比" :empty="selectedPortfolios.length < 2 || compareEmpty" :empty-text="selectedPortfolios.length < 2 ? '至少选择两个组合进行对比' : '所选组合暂无净值记录'">
            <div ref="compareChartRef" style="height: 100%" />
          </ChartCard>
        </el-tab-pane>

        <el-tab-pane label="归因差异矩阵" name="diff">
          <StateBlock v-if="diffError" type="error" :title="`归因差异矩阵加载失败：${diffError}`">
            <el-button type="primary" size="small" @click="loadDiff">重试</el-button>
          </StateBlock>
          <ChartCard v-else :title="diffTitle">
            <div ref="diffChartRef" style="height: 100%" />
          </ChartCard>
        </el-tab-pane>
      </el-tabs>
    </PageCard>

    <el-dialog v-model="reportDialogVisible" title="研报列表与质量分" width="760px">
      <StateBlock v-if="reportQualityError" type="error" :title="`研报质量列表加载失败：${reportQualityError}`">
        <el-button type="primary" size="small" @click="retryReportQuality">重试</el-button>
      </StateBlock>
      <DataTable v-else :data="reportQualityList" :density="qualityPrefs.density.value" border stripe>
        <template #toolbar>
          <TablePrefsControl
            :columns="QUALITY_COLUMNS"
            :hidden="[...qualityPrefs.hidden.value]"
            :density="qualityPrefs.density.value"
            @toggle="qualityPrefs.toggleHidden"
            @update:density="qualityPrefs.setDensity"
            @reset="qualityPrefs.reset"
          />
        </template>
        <el-table-column v-if="!qualityPrefs.isHidden('reportId')" prop="reportId" label="ID" width="80" />
        <el-table-column prop="title" label="标题" min-width="200" show-overflow-tooltip />
        <el-table-column v-if="!qualityPrefs.isHidden('reportType')" prop="reportType" label="类型" width="120" />
        <el-table-column v-if="!qualityPrefs.isHidden('status')" prop="status" label="状态" width="100" />
        <el-table-column v-if="!qualityPrefs.isHidden('versionNo')" prop="versionNo" label="版本" width="70" align="center" />
        <el-table-column v-if="!qualityPrefs.isHidden('publishedAt')" prop="publishedAt" label="发布时间" width="170" />
        <el-table-column v-if="!qualityPrefs.isHidden('qualityScore')" prop="qualityScore" label="质量分" width="90" align="right">
          <template #default="{ row }"><NumberCell :value="row.qualityScore" /></template>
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
import TablePrefsControl from '@/components/business/TablePrefsControl.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { useTablePrefs } from '@/composables/useTablePrefs'
import { unwrapApi } from '@/utils/api-response'

echarts.use([LineChart, HeatmapChart, GridComponent, TooltipComponent, LegendComponent, VisualMapComponent, CanvasRenderer])

interface RankingRow {
  researcherId: number | string
  reportCount: number
  score: number
}

interface PortfolioOption {
  id: number
  name: string
}

interface RawPortfolioOption {
  portfolioId?: number
  portfolioName?: string
  id?: number
  name?: string
}

interface ReportQualityRow {
  reportId?: number
  title: string
  reportType?: string
  status?: string
  versionNo?: number
  publishedAt?: string
  qualityScore?: number
}

interface CompareSeries {
  portfolioId?: number
  name?: string
  values?: number[]
}

interface CompareData {
  names?: string[]
  dates?: string[]
  series?: CompareSeries[]
}

interface DiffData {
  portfolios?: string[]
  effects?: string[]
  matrix?: Array<Array<number | string>> | number[][]
}

const RANKING_COLUMNS = [
  { key: 'researcherId', label: '研究员ID' },
  { key: 'reportCount', label: '已发布研报数' },
  { key: 'score', label: '综合得分' },
]
const QUALITY_COLUMNS = [
  { key: 'reportId', label: 'ID' },
  { key: 'reportType', label: '类型' },
  { key: 'status', label: '状态' },
  { key: 'versionNo', label: '版本' },
  { key: 'publishedAt', label: '发布时间' },
  { key: 'qualityScore', label: '质量分' },
]
const rankingPrefs = useTablePrefs('quant.attribution.ranking')
const qualityPrefs = useTablePrefs('quant.attribution.report-quality')

const compareEmpty = ref(false)
const diffTitle = ref('归因差异矩阵')
const rankingError = ref('')
const diffError = ref('')
const compareError = ref('')
const portfolioOptionsError = ref('')
const reportQualityError = ref('')
let reportQualityResearcherId: number | string | null = null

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

function errText(e: any, fallback: string) {
  return e?.response?.data?.msg || e?.message || fallback
}

const loadRanking = async () => {
  rankingError.value = ''
  try {
    const res = await request.get('/quant/attribution/ranking', { params: { period: period.value } })
    rankingList.value = unwrapApi<RankingRow[]>(res) || []
  } catch (e) {
    rankingList.value = []
    rankingError.value = errText(e, '未知错误')
  }
}

const fetchReportQuality = async (researcherId: number | string) => {
  reportQualityResearcherId = researcherId
  reportQualityError.value = ''
  try {
    const res = await request.get(`/quant/attribution/report-quality/${researcherId}`)
    reportQualityList.value = unwrapApi<ReportQualityRow[]>(res) || []
  } catch (e) {
    reportQualityList.value = []
    reportQualityError.value = errText(e, '未知错误')
  }
}

const retryReportQuality = () => {
  if (reportQualityResearcherId != null) void fetchReportQuality(reportQualityResearcherId)
}

const handleViewReports = async (row: unknown) => {
  const r = row as RankingRow
  reportDialogVisible.value = true
  await fetchReportQuality(r.researcherId)
}

const loadPortfolios = async () => {
  portfolioOptionsError.value = ''
  try {
    const pRes = await request.get('/quant/portfolio/list')
    const raw = unwrapApi<RawPortfolioOption[]>(pRes) || []
    portfolioOptions.value = raw
      .map((p) => ({ id: Number(p.portfolioId ?? p.id), name: String(p.portfolioName ?? p.name ?? '') }))
      .filter((p) => Number.isFinite(p.id) && p.id > 0)
  } catch (e) {
    portfolioOptions.value = []
    portfolioOptionsError.value = '可选组合加载失败：' + errText(e, '未知错误')
  }
}

const loadCompare = async () => {
  compareEmpty.value = selectedPortfolios.value.length < 2
  compareError.value = ''
  if (selectedPortfolios.value.length < 2) return
  try {
    const res = await request.post('/quant/attribution/portfolio-compare', { portfolioIds: selectedPortfolios.value })
    const cmpData = unwrapApi<CompareData>(res) || {}
    const selected = new Set(selectedPortfolios.value)
    const series = (cmpData.series || [])
      .filter((s) => s.portfolioId == null || selected.has(s.portfolioId))
      .map((s) => ({ name: s.name || `组合#${s.portfolioId ?? ''}`, type: 'line', data: s.values || [] }))
    const hasData = series.length > 0 && (cmpData.dates || []).length > 0
    compareEmpty.value = !hasData
    if (!hasData) {
      compareChart?.clear()
      return
    }
    await nextTick()
    if (!compareChart && compareChartRef.value) compareChart = echarts.init(compareChartRef.value)
    compareChart?.setOption({
      tooltip: { trigger: 'axis' },
      legend: { data: series.map((s) => s.name) },
      xAxis: { type: 'category', data: cmpData.dates || [] },
      yAxis: { type: 'value' },
      series,
    }, true)
  } catch (e) {
    compareEmpty.value = true
    compareError.value = errText(e, '未知错误')
    compareChart?.clear()
  }
}

const loadDiff = async () => {
  diffError.value = ''
  try {
    const res = await request.get('/quant/attribution/diff-matrix', { params: { period: period.value } })
    const diffData = unwrapApi<DiffData>(res) || {}
    const portfolios = diffData.portfolios || []
    const effects = diffData.effects || []
    const rawMatrix = diffData.matrix || []
    let xAxisData: string[] = portfolios
    let yAxisData: string[] = effects
    let points: [number, number, number][] = []
    let squareMatrix = false
    const firstRow = rawMatrix[0]
    if (Array.isArray(firstRow) && firstRow.length > 0 && typeof firstRow[0] === 'number') {
      // 后端当前返回「研究员 × 研究员」研报数差异方阵（effects 仅占位 reportCountDiff）
      squareMatrix = true
      xAxisData = portfolios
      yAxisData = portfolios
      points = []
      ;(rawMatrix as number[][]).forEach((row, y) => {
        row.forEach((value, x) => points.push([x, y, Number(value) || 0]))
      })
      diffTitle.value = '研究员研报数差异热力图（当前后端口径）'
    } else {
      diffTitle.value = effects.length ? `归因差异矩阵（${effects.join(' / ')}）` : '归因差异矩阵'
      points = (rawMatrix as Array<Array<number | string>>).map((item) => [
        Number(item[0]) || 0,
        Number(item[1]) || 0,
        Number(item[2]) || 0,
      ])
    }
    const values = points.map((p) => p[2])
    const maxAbs = values.length ? Math.max(...values.map((v) => Math.abs(v)), 0.0001) : 1
    await nextTick()
    if (!diffChart && diffChartRef.value) diffChart = echarts.init(diffChartRef.value)
    diffChart?.setOption({
      tooltip: { position: 'top' },
      visualMap: squareMatrix
        ? { min: 0, max: maxAbs, calculable: true, orient: 'horizontal', left: 'center', bottom: 0 }
        : { min: -maxAbs, max: maxAbs, calculable: true, orient: 'horizontal', left: 'center', bottom: 0 },
      xAxis: { type: 'category', data: xAxisData },
      yAxis: { type: 'category', data: yAxisData },
      series: [{ type: 'heatmap', data: points, label: { show: true } }],
    }, true)
  } catch (e) {
    diffError.value = errText(e, '未知错误')
    diffChart?.clear()
  }
}

function onPeriodChange() {
  loadRanking()
  loadDiff()
}

onMounted(async () => {
  loadRanking()
  loadPortfolios()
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
