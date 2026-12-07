<template>
  <div class="pool-overview" v-if="hasData">
    <div class="chart-row">
      <!-- ① 池类型分布环形图 -->
      <div class="chart-card">
        <div class="chart-title">
          <el-icon aria-hidden="true" class="title-icon"><Grid /></el-icon>池类型分布
        </div>
        <v-chart :option="typeDonutOption" autoresize style="width:100%;height:240px" />
      </div>

      <!-- ② 可见范围分布 -->
      <div class="chart-card">
        <div class="chart-title">
          <el-icon aria-hidden="true" class="title-icon"><View /></el-icon>可见范围分布
        </div>
        <v-chart :option="visibilityOption" autoresize style="width:100%;height:240px" />
      </div>

      <!-- ③ 选中池标的权重分布 -->
      <div class="chart-card">
        <div class="chart-title">
          <el-icon aria-hidden="true" class="title-icon"><PieChart /></el-icon>{{ selectedPoolName }}标的权重分布
        </div>
        <v-chart v-if="hasItems" :option="weightBarOption" autoresize style="width:100%;height:240px" />
        <StateBlock v-else type="empty" title="请选择股票池" />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import '@/config/echarts'
import VChart from 'vue-echarts'
import { chartColors } from '@/config/echarts'
import { Grid, View, PieChart } from '@element-plus/icons-vue'
import StateBlock from '@/components/common/StateBlock.vue'

interface StockPool {
  poolId?: number
  poolName?: string
  poolType?: string // OBSERVATION | CORE | BANNED
  isPublic?: number // 0 | 1
  description?: string
}

interface StockPoolItem {
  thscode?: string
  tickerName?: string
  weight?: number
  addedReason?: string
}

const props = defineProps<{
  poolList: StockPool[]
  items: StockPoolItem[]
  selectedPool?: StockPool
}>()

const hasData = computed(() => props.poolList.length > 0)
const hasItems = computed(() => props.items.length > 0)
const selectedPoolName = computed(() => props.selectedPool?.poolName || '当前')

const poolTypeLabels: Record<string, string> = {
  OBSERVATION: '观察池',
  CORE: '核心池',
  BANNED: '禁投池',
}
const poolTypeColors: Record<string, string> = {
  OBSERVATION: '#409eff',
  CORE: '#67c23a',
  BANNED: '#f56c6c',
}

// ── ① 池类型分布环形图 ──────────────────────────────────────
const typeDonutOption = computed(() => {
  const counts: Record<string, number> = {}
  for (const p of props.poolList) {
    const type = p.poolType || 'OTHER'
    const label = poolTypeLabels[type] || type
    counts[label] = (counts[label] ?? 0) + 1
  }
  const data = Object.entries(counts).map(([name, value]) => ({
    value,
    name,
    itemStyle: { color: poolTypeColors[Object.keys(poolTypeLabels).find(k => poolTypeLabels[k] === name) || ''] || chartColors[0] },
  }))

  return {
    tooltip: { trigger: 'item', formatter: '{b}: {c} 个 ({d}%)' },
    legend: { bottom: 0, left: 'center', textStyle: { fontSize: 11 } },
    series: [{
      type: 'pie',
      radius: ['38%', '62%'],
      center: ['50%', '42%'],
      itemStyle: { borderRadius: 5, borderColor: '#fff', borderWidth: 2 },
      label: { show: true, formatter: '{c}', fontSize: 11 },
      data,
    }],
  }
})

// ── ② 可见范围分布 ──────────────────────────────────────────
const visibilityOption = computed(() => {
  const publicCount = props.poolList.filter(p => p.isPublic === 1).length
  const privateCount = props.poolList.length - publicCount

  return {
    tooltip: { trigger: 'item', formatter: '{b}: {c} 个 ({d}%)' },
    legend: { bottom: 0, left: 'center', textStyle: { fontSize: 11 } },
    series: [{
      type: 'pie',
      radius: ['38%', '62%'],
      center: ['50%', '42%'],
      itemStyle: { borderRadius: 5, borderColor: '#fff', borderWidth: 2 },
      label: { show: true, formatter: '{b}\n{c}', fontSize: 11 },
      data: [
        { value: publicCount, name: '全员可见', itemStyle: { color: '#409eff' } },
        { value: privateCount, name: '仅创建人', itemStyle: { color: '#e6a23c' } },
      ],
    }],
  }
})

// ── ③ 选中池标的权重分布 ────────────────────────────────────
const weightBarOption = computed(() => {
  const sorted = [...props.items]
    .filter(item => item.weight != null && item.weight > 0)
    .sort((a, b) => (b.weight ?? 0) - (a.weight ?? 0))
    .slice(0, 15)
    .reverse()

  // If no weights, show count by ticker
  const displayData = sorted.length > 0
    ? sorted
    : [...props.items].slice(0, 15).map(item => ({ ...item, weight: 1 }))

  return {
    tooltip: {
      trigger: 'axis',
      formatter: (p: any) => {
        const item = displayData[displayData.length - 1 - p[0].dataIndex]
        return `${p[0].name}: 权重 ${p[0].value}`
      },
    },
    grid: { left: '3%', right: '8%', bottom: '5%', top: '5%', containLabel: true },
    xAxis: { type: 'value' },
    yAxis: {
      type: 'category',
      data: displayData.map(d => d.tickerName || d.thscode),
      axisLabel: { fontSize: 11 },
    },
    series: [{
      type: 'bar',
      data: displayData.map((d, i) => ({
        value: d.weight ?? 1,
        itemStyle: {
          color: chartColors[i % chartColors.length],
          borderRadius: [0, 4, 4, 0],
        },
      })),
      barWidth: '50%',
      label: { show: true, position: 'right', fontSize: 11 },
    }],
  }
})
</script>

<style scoped>
.pool-overview { margin-bottom: 16px; }
.chart-row { display: flex; gap: 16px; }
.chart-card { flex: 1; background: var(--el-bg-color, #fff); border-radius: var(--kk-radius-sm); padding: 12px; box-shadow: 0 1px 4px rgba(0,0,0,0.06); }
.chart-title {
  font-size: var(--kk-font-size-base); font-weight: 600; margin-bottom: 4px;
  color: var(--el-text-color-primary, #303133);
  display: flex; align-items: center; gap: 6px;
}
.title-icon { color: var(--accent, #4D6BFE); flex-shrink: 0; }
</style>
