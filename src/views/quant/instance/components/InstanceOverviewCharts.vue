<template>
  <div class="instance-overview-charts" v-if="hasInstances">
    <!-- ① 实例状态分布环形图 -->
    <div class="chart-row">
      <div class="chart-card">
        <div class="chart-title">
          <el-icon aria-hidden="true" class="title-icon"><Aim /></el-icon>实例状态分布
        </div>
        <v-chart :option="statusDonutOption" autoresize style="width:100%;height:200px" />
      </div>

      <!-- ② 资源使用对比柱状图 -->
      <div class="chart-card chart-card--wide">
        <div class="chart-title">
          <el-icon aria-hidden="true" class="title-icon"><DataBoard /></el-icon>运行中实例资源使用对比
        </div>
        <v-chart v-if="hasRunningInstances" :option="resourceBarOption" autoresize style="width:100%;height:200px" />
        <StateBlock v-else type="empty" title="暂无运行中实例" />
      </div>
    </div>

    <!-- ③ 信号数量排行横向柱状图（无数据时隐藏，避免占用空间） -->
    <div v-if="hasSignalData" class="chart-section">
      <div class="chart-title">
        <el-icon aria-hidden="true" class="title-icon"><TrendCharts /></el-icon>实例信号数量排行
      </div>
      <v-chart :option="signalRankOption" autoresize style="width:100%;height:180px" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import '@/config/echarts'
import VChart from 'vue-echarts'
import { chartColors } from '@/config/echarts'
import { Aim, DataBoard, TrendCharts } from '@element-plus/icons-vue'
import StateBlock from '@/components/common/StateBlock.vue'

// ── Props ─────────────────────────────────────────────────────
interface InstanceInfo {
  instanceId: string
  strategyName?: string
  status?: string
}
interface HeartbeatInfo {
  cpu?: number
  mem?: number
  latencyMs?: number
  signalCount?: number
  orderCount?: number
}

const props = defineProps<{
  instances: InstanceInfo[]
  heartbeats: Record<string, HeartbeatInfo>
}>()

// ── ① 实例状态分布环形图 ──────────────────────────────────────
const statusMap: Record<string, { label: string; color: string }> = {
  RUNNING: { label: '运行中', color: '#67c23a' },
  STOPPED: { label: '已停止', color: '#909399' },
  PAUSED: { label: '已暂停', color: '#e6a23c' },
  ERROR: { label: '异常', color: '#f56c6c' },
  INIT: { label: '初始化', color: '#4D6BFE' },
}

const hasInstances = computed(() => props.instances.length > 0)

const statusDonutOption = computed(() => {
  const counts: Record<string, number> = {}
  for (const inst of props.instances) {
    const s = inst.status ?? 'UNKNOWN'
    counts[s] = (counts[s] ?? 0) + 1
  }

  const data = Object.entries(counts).map(([status, value]) => {
    const meta = statusMap[status] ?? { label: status, color: chartColors[4] }
    return { value, name: meta.label, itemStyle: { color: meta.color } }
  })

  return {
    tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
    legend: { bottom: 0, left: 'center', textStyle: { fontSize: 12 } },
    series: [
      {
        type: 'pie',
        radius: ['40%', '65%'],
        center: ['50%', '42%'],
        avoidLabelOverlap: true,
        itemStyle: { borderRadius: 6, borderColor: '#fff', borderWidth: 2 },
        label: { show: true, formatter: '{b}\n{c}', fontSize: 11 },
        emphasis: {
          label: { show: true, fontSize: 13, fontWeight: 600 },
          itemStyle: { shadowBlur: 10, shadowColor: 'rgba(0,0,0,0.15)' },
        },
        data,
      },
    ],
  }
})

// ── ② 资源使用对比柱状图 ──────────────────────────────────────
const runningInstances = computed(() =>
  props.instances.filter(i => i.status === 'RUNNING')
)
const hasRunningInstances = computed(() => runningInstances.value.length > 0)

const resourceBarOption = computed(() => {
  const insts = runningInstances.value
  const names = insts.map(i => i.strategyName || i.instanceId.slice(-6))
  const cpuData = insts.map(i => Math.round(((props.heartbeats[i.instanceId]?.cpu ?? 0) * 100)))
  const memData = insts.map(i => Math.round(((props.heartbeats[i.instanceId]?.mem ?? 0) * 100)))

  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { data: ['CPU %', '内存 %'], top: 0, textStyle: { fontSize: 12 } },
    grid: { left: '3%', right: '4%', bottom: '8%', top: '15%', containLabel: true },
    xAxis: {
      type: 'category',
      data: names,
      axisLabel: { fontSize: 11, rotate: names.length > 4 ? 20 : 0 },
    },
    yAxis: { type: 'value', max: 100, axisLabel: { formatter: '{value}%' } },
    series: [
      {
        name: 'CPU %',
        type: 'bar',
        data: cpuData,
        barWidth: '30%',
        itemStyle: {
          color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: chartColors[0] }, { offset: 1, color: `${chartColors[0]  }80` }] },
          borderRadius: [4, 4, 0, 0],
        },
        label: { show: true, position: 'top', fontSize: 11, formatter: '{c}%' },
      },
      {
        name: '内存 %',
        type: 'bar',
        data: memData,
        barWidth: '30%',
        itemStyle: {
          color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: chartColors[1] }, { offset: 1, color: `${chartColors[1]  }80` }] },
          borderRadius: [4, 4, 0, 0],
        },
        label: { show: true, position: 'top', fontSize: 11, formatter: '{c}%' },
      },
    ],
  }
})

// ── ③ 信号数量排行横向柱状图 ──────────────────────────────────
const hasSignalData = computed(() => {
  return props.instances.some(i => (props.heartbeats[i.instanceId]?.signalCount ?? 0) > 0)
})

const signalRankOption = computed(() => {
  const ranked = props.instances
    .map(i => ({
      name: i.strategyName || i.instanceId.slice(-6),
      count: props.heartbeats[i.instanceId]?.signalCount ?? 0,
    }))
    .filter(d => d.count > 0)
    .sort((a, b) => b.count - a.count)
    .slice(0, 10) // top 10
    .reverse() // reverse for horizontal bar display

  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: '3%', right: '8%', bottom: '5%', top: '5%', containLabel: true },
    xAxis: { type: 'value', minInterval: 1 },
    yAxis: {
      type: 'category',
      data: ranked.map(d => d.name),
      axisLabel: { fontSize: 12 },
    },
    series: [
      {
        type: 'bar',
        data: ranked.map((d, i) => ({
          value: d.count,
          itemStyle: {
            color: {
              type: 'linear',
              x: 0, y: 0, x2: 1, y2: 0,
              colorStops: [
                { offset: 0, color: chartColors[i % chartColors.length] },
                { offset: 1, color: `${chartColors[i % chartColors.length]  }80` },
              ],
            },
            borderRadius: [0, 4, 4, 0],
          },
        })),
        barWidth: '50%',
        label: { show: true, position: 'right', fontSize: 12, fontWeight: 600 },
      },
    ],
  }
})
</script>

<style scoped>
.instance-overview-charts {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 16px;
}
.chart-row {
  display: flex;
  gap: 12px;
}
.chart-card {
  flex: 1;
  background: var(--el-bg-color, #fff);
  border-radius: var(--kk-radius-sm);
  padding: 10px 12px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.06);
}
.chart-card--wide {
  flex: 2;
}
.chart-section {
  background: var(--el-bg-color, #fff);
  border-radius: var(--kk-radius-sm);
  padding: 10px 12px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.06);
}
.chart-title {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  margin-bottom: 4px;
  color: var(--el-text-color-primary, #303133);
  display: flex; align-items: center; gap: 6px;
}
.title-icon { color: var(--accent, #4D6BFE); flex-shrink: 0; }
</style>
