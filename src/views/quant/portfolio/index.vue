<template>
  <div class="portfolio-container">
    <PageHeader title="投资组合" description="查看构建组合的净值与超额收益。">
      <template #actions>
        <el-button type="primary" size="small" @click="handleCreate">构建组合</el-button>
      </template>
    </PageHeader>

    <PageCard title="组合列表">
      <StateBlock v-if="listError" type="error" :title="`组合列表加载失败：${listError}`">
        <el-button type="primary" size="small" @click="loadList">重试</el-button>
      </StateBlock>
      <DataTable v-else :data="portfolioList" :loading="loading" border stripe @current-change="handleSelectPortfolio">
        <el-table-column prop="name" label="组合名称" min-width="150" />
        <el-table-column prop="benchmark" label="基准" width="120" />
        <el-table-column prop="status" label="状态" width="100" />
        <el-table-column prop="createTime" label="创建时间" width="180" />
      </DataTable>
    </PageCard>

    <ChartCard v-if="selectedPortfolio" :title="`净值曲线 — ${selectedPortfolio.name}`" :empty="!navError && navEmpty" :empty-text="'该组合暂无净值记录'" style="margin-top: 16px">
      <template #actions>
        <el-select v-model="period" size="small" style="width: 100px" @change="loadNav" aria-label="period">
          <el-option label="日" value="D" />
          <el-option label="周" value="W" />
          <el-option label="月" value="M" />
          <el-option label="季" value="Q" />
          <el-option label="年" value="Y" />
        </el-select>
      </template>
      <StateBlock v-if="navError" type="error" :title="`组合净值加载失败：${navError}`">
        <el-button type="primary" size="small" @click="loadNav">重试</el-button>
      </StateBlock>
      <div v-else ref="navChartRef" style="height: 100%" />
    </ChartCard>

    <PageCard v-if="selectedPortfolio" title="Brinson 归因分析" style="margin-top: 16px">
      <el-alert
        type="info"
        :closable="false"
        show-icon
        title="Brinson 归因需要组合与基准的行业权重及区间收益明细（/quant/attribution/brinson），组合净值记录暂不包含行业与收益分解，当前无法按组合自动计算。"
      />
    </PageCard>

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
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, DataZoomComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import request from '@/api/base'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import ChartCard from '@/components/business/ChartCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { unwrapApi } from '@/utils/api-response'

echarts.use([LineChart, GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, CanvasRenderer])

interface Portfolio {
  id?: number
  name?: string
  benchmark?: string
  status?: string
  holdingsJson?: string
  createTime?: string
}

interface RawPortfolio {
  portfolioId?: number
  portfolioName?: string
  id?: number
  name?: string
  benchmark?: string
  status?: string
  holdingsJson?: string
  createTime?: string
}

interface Holding {
  symbol: string
  weight: number
}

interface PortfolioNavRecord {
  tradeDate?: string
  nav?: number | string
  excessReturn?: number | string
}

const loading = ref(false)
const portfolioList = ref<Portfolio[]>([])
const selectedPortfolio = ref<Portfolio | null>(null)
const period = ref('D')
const navEmpty = ref(false)
const listError = ref('')
const navError = ref('')
const navChartRef = ref<HTMLElement>()
let navChart: echarts.ECharts | null = null

const createDialogVisible = ref(false)
const createForm = ref<{ name: string; benchmark: string; holdings: Holding[] }>({
  name: '',
  benchmark: '000300.SH',
  holdings: [],
})
const weightSum = computed(() => createForm.value.holdings.reduce((s, h) => s + h.weight, 0))

function errText(e: unknown, fallback: string) {
  if (e instanceof Error && e.message) return e.message
  return fallback
}

const loadList = async () => {
  loading.value = true
  listError.value = ''
  try {
    const res = await request.get('/quant/portfolio/list')
    const raw = unwrapApi<RawPortfolio[]>(res) || []
    portfolioList.value = raw
      .map((p) => ({
        id: Number(p.portfolioId ?? p.id),
        name: p.portfolioName ?? p.name ?? `组合#${p.portfolioId ?? p.id ?? ''}`,
        benchmark: p.benchmark,
        status: p.status,
        holdingsJson: p.holdingsJson,
        createTime: p.createTime,
      }))
      .filter((p) => Number.isFinite(p.id) && (p.id as number) > 0)
  } catch (e: unknown) {
    portfolioList.value = []
    listError.value = errText(e, '未知错误')
  } finally {
    loading.value = false
  }
}

const handleSelectPortfolio = (row: Portfolio | null) => {
  selectedPortfolio.value = row
  if (row) {
    loadNav()
  }
}

const loadNav = async () => {
  if (!selectedPortfolio.value?.id) return
  navError.value = ''
  try {
    const res = await request.get(`/quant/portfolio/${selectedPortfolio.value.id}/nav`)
    const records = unwrapApi<PortfolioNavRecord[]>(res) || []
    navEmpty.value = records.length === 0
    if (!records.length) {
      navChart?.clear()
      return
    }
    await nextTick()
    if (!navChart && navChartRef.value) navChart = echarts.init(navChartRef.value)
    navChart?.setOption({
      tooltip: { trigger: 'axis' },
      legend: { data: ['组合净值', '超额收益'] },
      xAxis: { type: 'category', data: records.map((r) => r.tradeDate || '') },
      yAxis: { type: 'value' },
      dataZoom: [{ type: 'inside' }],
      series: [
        { name: '组合净值', type: 'line', data: records.map((r) => Number(r.nav ?? 0)) },
        { name: '超额收益', type: 'line', data: records.map((r) => Number(r.excessReturn ?? 0)) },
      ],
    }, true)
  } catch (e: unknown) {
    navEmpty.value = false
    navError.value = errText(e, '未知错误')
    navChart?.clear()
  }
}

const handleCreate = () => {
  createForm.value = { name: '', benchmark: '000300.SH', holdings: [{ symbol: '', weight: 0 }] }
  createDialogVisible.value = true
}

const submitCreate = async () => {
  const name = createForm.value.name.trim()
  if (!name) {
    ElMessage.error('请输入组合名称')
    return
  }
  if (name.length < 2 || name.length > 128) {
    ElMessage.error('组合名称长度需在 2-128 个字符之间')
    return
  }
  const holdings = createForm.value.holdings.filter((h) => h.symbol.trim())
  if (!holdings.length) {
    ElMessage.error('请至少填写一个持仓标的')
    return
  }
  const normalized = holdings.map((h) => ({ symbol: h.symbol.trim().toUpperCase(), weight: Number(h.weight) }))
  const seen = new Set<string>()
  for (let i = 0; i < normalized.length; i++) {
    const h = normalized[i]
    if (h.symbol.length > 32) {
      ElMessage.error(`第 ${i + 1} 个标的代码过长`)
      return
    }
    if (seen.has(h.symbol)) {
      ElMessage.error(`持仓存在重复标的：${h.symbol}`)
      return
    }
    seen.add(h.symbol)
    if (!Number.isFinite(h.weight) || h.weight <= 0 || h.weight > 1) {
      ElMessage.error(`标的 ${h.symbol} 的权重须在 (0, 1] 之间`)
      return
    }
  }
  const sum = normalized.reduce((s, h) => s + h.weight, 0)
  if (Math.abs(sum - 1) > 0.0001) {
    ElMessage.error(`持仓权重和必须等于 1（当前 ${sum}）`)
    return
  }
  try {
    await request.post('/quant/portfolio/create', {
      portfolioName: name,
      benchmark: createForm.value.benchmark,
      holdingsJson: JSON.stringify(normalized),
      status: 'ACTIVE',
    })
    ElMessage.success('组合创建成功')
    createDialogVisible.value = false
    loadList()
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '组合创建失败')
  }
}

onMounted(loadList)

onUnmounted(() => {
  navChart?.dispose?.()
  navChart = null
})
</script>

<style scoped>
.portfolio-container { padding: 16px; }
</style>
