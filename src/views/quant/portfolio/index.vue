<template>
  <div class="portfolio-container">
    <PageHeader title="投资组合" description="查看构建组合的净值、基准对比与 Brinson 归因。">
      <template #actions>
        <el-button type="primary" size="small" @click="handleCreate">构建组合</el-button>
      </template>
    </PageHeader>

    <PageCard title="组合列表">
      <DataTable :data="portfolioList" :loading="loading" border stripe @current-change="handleSelectPortfolio">
        <el-table-column prop="name" label="组合名称" min-width="150" />
        <el-table-column prop="benchmark" label="基准" width="120" />
        <el-table-column prop="nav" label="最新净值" width="120" align="right">
          <template #default="{ row }"><NumberCell :value="row.nav" /></template>
        </el-table-column>
        <el-table-column prop="dailyReturn" label="日收益" width="100" align="right">
          <template #default="{ row }"><NumberCell :value="row.dailyReturn" /></template>
        </el-table-column>
        <el-table-column prop="createTime" label="创建时间" width="180" />
      </DataTable>
    </PageCard>

    <ChartCard v-if="selectedPortfolio" :title="`净值曲线 — ${selectedPortfolio.name}`" style="margin-top: 16px">
      <template #actions>
        <el-select v-model="benchmark" size="small" style="width: 120px" @change="loadNav" aria-label="基准">
          <el-option label="沪深300" value="000300.SH" />
          <el-option label="中证500" value="000905.SH" />
        </el-select>
        <el-select v-model="period" size="small" style="width: 100px; margin-left: 8px" @change="loadNav" aria-label="period">
          <el-option label="日" value="D" />
          <el-option label="周" value="W" />
          <el-option label="月" value="M" />
          <el-option label="季" value="Q" />
          <el-option label="年" value="Y" />
        </el-select>
      </template>
      <div ref="navChartRef" style="height: 100%" />
    </ChartCard>

    <ChartCard v-if="selectedPortfolio" title="Brinson 归因分析" style="margin-top: 16px">
      <div ref="brinsonChartRef" style="height: 100%" />
    </ChartCard>

    <el-dialog v-model="createDialogVisible" title="构建组合" width="600px">
      <el-form label-width="100px">
        <el-form-item label="组合名称" required>
          <el-input v-model="createForm.name" aria-label="名称" />
        </el-form-item>
        <el-form-item label="基准">
          <el-select v-model="createForm.benchmark" aria-label="基准">
            <el-option label="沪深300" value="000300.SH" />
            <el-option label="中证500" value="000905.SH" />
          </el-select>
        </el-form-item>
        <el-form-item label="持仓">
          <div v-for="(h, i) in createForm.holdings" :key="i" style="margin-bottom: 8px">
            <el-input v-model="h.symbol" placeholder="标的" style="width: 150px" aria-label="标的" />
            <el-input-number v-model="h.weight" :min="0" :max="1" :precision="4" style="margin-left: 8px" aria-label="weight" />
            <el-button type="danger" size="small" @click="createForm.holdings.splice(i, 1)" style="margin-left: 8px">删除</el-button>
          </div>
          <el-button size="small" @click="createForm.holdings.push({ symbol: '', weight: 0 })">添加持仓</el-button>
        </el-form-item>
        <el-form-item>
          <el-text :type="weightSum === 1 ? 'success' : 'danger'">权重和: {{ weightSum.toFixed(4) }}（须等于1）</el-text>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="submitCreate" :disabled="Math.abs(weightSum - 1) > 0.0001">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, nextTick } from 'vue'
import { ElMessage } from 'element-plus'
import * as echarts from 'echarts/core'
import { LineChart, BarChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, DataZoomComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import request from '@/api/base'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import ChartCard from '@/components/business/ChartCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import NumberCell from '@/components/business/NumberCell.vue'
import { unwrapApi } from '@/utils/api-response'

echarts.use([LineChart, BarChart, GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, CanvasRenderer])

interface Portfolio {
  id?: number
  name?: string
  benchmark?: string
  nav?: number
  dailyReturn?: number
  createTime?: string
}

interface Holding {
  symbol: string
  weight: number
}

interface NavData {
  dates?: string[]
  nav?: number[]
  benchmarkNav?: number[]
  excess?: number[]
}

interface BrinsonData {
  allocation?: number
  selection?: number
  interaction?: number
}

const loading = ref(false)
const portfolioList = ref<Portfolio[]>([])
const selectedPortfolio = ref<Portfolio | null>(null)
const benchmark = ref('000300.SH')
const period = ref('D')
const navChartRef = ref<HTMLElement>()
const brinsonChartRef = ref<HTMLElement>()
let navChart: echarts.ECharts | null = null
let brinsonChart: echarts.ECharts | null = null

const createDialogVisible = ref(false)
const createForm = ref<{ name: string; benchmark: string; holdings: Holding[] }>({
  name: '',
  benchmark: '000300.SH',
  holdings: [],
})
const weightSum = computed(() => createForm.value.holdings.reduce((s, h) => s + h.weight, 0))

const loadList = async () => {
  loading.value = true
  try {
    const res = await request.get('/quant/portfolio/list')
    portfolioList.value = unwrapApi<Portfolio[]>(res) || []
  } catch {
    portfolioList.value = []
  } finally {
    loading.value = false
  }
}

const handleSelectPortfolio = (row: Portfolio | null) => {
  selectedPortfolio.value = row
  if (row) {
    loadNav()
    loadBrinson()
  }
}

const loadNav = async () => {
  if (!selectedPortfolio.value?.id) return
  try {
    const res = await request.get(`/quant/portfolio/${selectedPortfolio.value.id}/nav`, {
      params: { benchmark: benchmark.value, period: period.value },
    })
    const navData = unwrapApi<NavData>(res) || {}
    await nextTick()
    if (!navChart && navChartRef.value) navChart = echarts.init(navChartRef.value)
    navChart?.setOption({
      tooltip: { trigger: 'axis' },
      legend: { data: ['组合净值', '基准净值', '超额收益'] },
      xAxis: { type: 'category', data: navData.dates || [] },
      yAxis: { type: 'value' },
      dataZoom: [{ type: 'inside' }],
      series: [
        { name: '组合净值', type: 'line', data: navData.nav || [] },
        { name: '基准净值', type: 'line', data: navData.benchmarkNav || [] },
        { name: '超额收益', type: 'line', data: navData.excess || [] },
      ],
    })
  } catch {
    navChart?.setOption({ series: [] })
  }
}

const loadBrinson = async () => {
  if (!selectedPortfolio.value?.id) return
  try {
    const res = await request.post('/quant/attribution/brinson', {
      portfolioId: selectedPortfolio.value.id,
      period: period.value,
    })
    const brinsonData = unwrapApi<BrinsonData>(res) || {}
    await nextTick()
    if (!brinsonChart && brinsonChartRef.value) brinsonChart = echarts.init(brinsonChartRef.value)
    brinsonChart?.setOption({
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'category', data: ['配置效应', '选择效应', '交互效应'] },
      yAxis: { type: 'value' },
      series: [{ type: 'bar', data: [brinsonData.allocation || 0, brinsonData.selection || 0, brinsonData.interaction || 0] }],
    })
  } catch {
    brinsonChart?.setOption({ series: [] })
  }
}

const handleCreate = () => {
  createForm.value = { name: '', benchmark: '000300.SH', holdings: [{ symbol: '', weight: 0 }] }
  createDialogVisible.value = true
}

const submitCreate = async () => {
  await request.post('/quant/portfolio/create', createForm.value)
  ElMessage.success('组合创建成功')
  createDialogVisible.value = false
  loadList()
}

onMounted(loadList)

onUnmounted(() => {
  navChart?.dispose?.()
  brinsonChart?.dispose?.()
  navChart = null
  brinsonChart = null
})
</script>

<style scoped>
.portfolio-container { padding: 16px; }
</style>
