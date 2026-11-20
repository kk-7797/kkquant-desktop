<template>
  <div class="attribution-container">
    <el-card shadow="never">
      <template #header>
        <div class="card-header">
          <span>归因分析</span>
          <el-select v-model="period" size="small" style="width: 100px" @change="loadRanking" aria-label="period">
            <el-option label="日" value="D" />
            <el-option label="周" value="W" />
            <el-option label="月" value="M" />
            <el-option label="季" value="QUARTERLY" />
            <el-option label="年" value="Y" />
          </el-select>
        </div>
      </template>

      <el-tabs v-model="activeTab">
        <el-tab-pane label="研究员排名" name="ranking">
          <el-table :data="rankingList" border stripe>
            <el-table-column type="index" label="排名" width="60" />
            <el-table-column prop="researcherName" label="研究员" width="120" />
            <el-table-column prop="totalScore" label="综合得分" width="100" sortable />
            <el-table-column prop="accuracyScore" label="预测准确率" width="120" />
            <el-table-column prop="depthScore" label="深度评分" width="100" />
            <el-table-column prop="citationCount" label="引用次数" width="100" />
            <el-table-column label="操作" min-width="100">
              <template #default="{ row }">
                <el-button size="small" @click="handleViewReports(row)">研报列表</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="组合对比" name="compare">
          <el-form inline>
            <el-form-item label="选择组合">
              <el-select v-model="selectedPortfolios" multiple :max-collapse-tags="5" style="width: 400px" @change="loadCompare" aria-label="selectedPortfolios">
                <el-option v-for="p in portfolioOptions" :key="p.id" :label="p.name" :value="p.id" />
              </el-select>
            </el-form-item>
          </el-form>
          <div ref="compareChartRef" style="height: 400px" />
        </el-tab-pane>

        <el-tab-pane label="归因差异矩阵" name="diff">
          <div ref="diffChartRef" style="height: 400px" />
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <el-dialog v-model="reportDialogVisible" title="研报质量评分" width="700px">
      <el-table :data="reportQualityList" border>
        <el-table-column prop="title" label="标题" min-width="200" />
        <el-table-column prop="accuracyScore" label="准确率" width="100" />
        <el-table-column prop="depthScore" label="深度" width="100" />
        <el-table-column prop="citationCount" label="引用数" width="80" />
      </el-table>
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

echarts.use([LineChart, HeatmapChart, GridComponent, TooltipComponent, LegendComponent, VisualMapComponent, CanvasRenderer])

const activeTab = ref('ranking')
const period = ref('QUARTERLY')
const rankingList = ref<any[]>([])
const portfolioOptions = ref<any[]>([])
const selectedPortfolios = ref<number[]>([])
const reportDialogVisible = ref(false)
const reportQualityList = ref<any[]>([])
const compareChartRef = ref<HTMLElement>()
const diffChartRef = ref<HTMLElement>()
let compareChart: echarts.ECharts | null = null
let diffChart: echarts.ECharts | null = null

const loadRanking = async () => {
  const res = await request.get('/quant/attribution/ranking', { params: { period: period.value } })
  rankingList.value = res.data?.data || res.data || []
}

const handleViewReports = async (row: any) => {
  const res = await request.get(`/quant/attribution/report-quality/${row.researcherId}`)
  reportQualityList.value = res.data?.data || res.data || []
  reportDialogVisible.value = true
}

const loadCompare = async () => {
  if (selectedPortfolios.value.length < 2) return
  const res = await request.post('/quant/attribution/portfolio-compare', { portfolioIds: selectedPortfolios.value })
  const cmpData = res.data?.data || res.data || {}
  await nextTick()
  if (!compareChart && compareChartRef.value) compareChart = echarts.init(compareChartRef.value)
  compareChart?.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: cmpData.names || [] },
    xAxis: { type: 'category', data: cmpData.dates || [] },
    yAxis: { type: 'value' },
    series: (cmpData.series || []).map((s: Record<string, unknown>) => ({ ...s, type: 'line' }))
  })
}

const loadDiff = async () => {
  const res = await request.get('/quant/attribution/diff-matrix', { params: { period: period.value } })
  const diffData = res.data?.data || res.data || {}
  await nextTick()
  if (!diffChart && diffChartRef.value) diffChart = echarts.init(diffChartRef.value)
  diffChart?.setOption({
    tooltip: { position: 'top' },
    visualMap: { min: -0.05, max: 0.05, calculable: true, orient: 'horizontal', left: 'center', bottom: 0 },
    xAxis: { type: 'category', data: diffData.portfolios || [] },
    yAxis: { type: 'category', data: diffData.effects || [] },
    series: [{ type: 'heatmap', data: diffData.matrix || [], label: { show: true } }]
  })
}

onMounted(async () => {
  loadRanking()
  const pRes = await request.get('/quant/portfolio/list')
  portfolioOptions.value = pRes.data?.data || pRes.data || []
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
.card-header { display: flex; justify-content: space-between; align-items: center; }
</style>