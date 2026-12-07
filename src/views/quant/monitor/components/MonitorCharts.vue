<template>
  <div class="monitor-charts">
    <!-- ① 综合负载 + 任务吞吐（综合负载包含磁盘，左列进度条只展示 CPU/内存，留磁盘指标在这里） -->
    <div class="chart-row chart-row--mixed">
      <div class="chart-card chart-card--load">
        <div class="chart-title">引擎综合负载</div>
        <div class="chart-desc">CPU · 内存 · 磁盘 三项均值</div>
        <v-chart :option="loadGaugeOption" autoresize style="width:100%;height:200px" />
      </div>
      <div class="chart-card chart-card--task">
        <div class="chart-title">回测任务吞吐量</div>
        <div class="chart-desc">排队中 / 执行中 / 今日完成 / 今日失败</div>
        <v-chart :option="taskBarOption" autoresize style="width:100%;height:260px" />
      </div>
    </div>

    <!-- ② 信号成交分布 + 实例状态分布 -->
    <div class="chart-row">
      <div class="chart-card chart-card--wide">
        <div class="chart-title">信号成交分布</div>
        <v-chart v-if="hasSignalData" :option="signalDonutOption" autoresize style="width:100%;height:260px" />
        <StateBlock v-else type="empty" title="暂无信号数据" description="引擎产生成交信号后此处将展示成交分布" size="small" />
      </div>
      <div class="chart-card">
        <div class="chart-title">实例状态分布</div>
        <v-chart v-if="hasInstanceData" :option="instancePieOption" autoresize style="width:100%;height:260px" />
        <StateBlock v-else type="empty" title="暂无实例数据" description="创建并启动量化实例后此处将展示状态分布" size="small" />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import '@/config/echarts'
import VChart from 'vue-echarts'
import StateBlock from '@/components/common/StateBlock.vue'
import { chartColors } from '@/config/echarts'

// ── Props ─────────────────────────────────────────────────────
interface EngineInfo {
  cpuPercent?: number | null
  memoryPercent?: number | null
  diskPercent?: number | null
  status?: string
  grpcAlive?: boolean
}
interface TaskInfo {
  queued?: number
  running?: number
  todayDone?: number
  todayFailed?: number
}
interface InstanceInfo {
  running?: number
  error?: number
  total?: number
}
interface PerfInfo {
  totalSignals?: number
  filled?: number
  rejected?: number
  fillRate?: number
}

const props = defineProps<{
  engine: EngineInfo | null
  tasks: TaskInfo | null
  instances: InstanceInfo | null
  perf: PerfInfo | null
}>()

// ── ① 仪表盘 ──────────────────────────────────────────────────
function buildGauge(value: number, name: string, color: string) {
  const v = Math.min(100, Math.max(0, Math.round(value)))
  return {
    series: [
      {
        type: 'gauge',
        radius: '90%',
        center: ['50%', '62%'],
        startAngle: 200,
        endAngle: -20,
        min: 0,
        max: 100,
        splitNumber: 5,
        itemStyle: { color },
        progress: {
          show: true,
          width: 14,
          roundCap: true,
        },
        pointer: {
          show: true,
          length: '55%',
          width: 4,
          itemStyle: { color },
        },
        axisLine: { lineStyle: { width: 14, color: [[1, '#E2E8F0']] } },
        axisTick: { show: false },
        splitLine: { show: false },
        axisLabel: { show: false },
        detail: {
          valueAnimation: true,
          fontSize: 28,
          fontWeight: 700,
          color,
          offsetCenter: [0, '20%'],
          formatter: '{value}%',
        },
        title: {
          fontSize: 12,
          color: '#909399',
          offsetCenter: [0, '55%'],
        },
        data: [{ value: v, name }],
      },
    ],
  }
}

const loadGaugeOption = computed(() => {
  const cpu = props.engine?.cpuPercent ?? 0
  const mem = props.engine?.memoryPercent ?? 0
  const disk = props.engine?.diskPercent ?? 0
  const v = (cpu + mem + disk) / 3
  const color = v > 80 ? '#f56c6c' : v > 60 ? '#e6a23c' : '#36D399'
  return buildGauge(v, '综合负载', color)
})

// ── ② 任务吞吐量柱状图 ────────────────────────────────────────
const taskBarOption = computed(() => {
  const t = props.tasks
  const categories = ['排队中', '执行中', '今日完成', '今日失败']
  const values = [t?.queued ?? 0, t?.running ?? 0, t?.todayDone ?? 0, t?.todayFailed ?? 0]
  const colors = [chartColors[0], chartColors[4], chartColors[1], chartColors[3]]

  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: '3%', right: '4%', bottom: '8%', top: '12%', containLabel: true },
    xAxis: {
      type: 'category',
      data: categories,
      axisLabel: { fontSize: 13 },
    },
    yAxis: { type: 'value', minInterval: 1 },
    series: [
      {
        type: 'bar',
        data: values.map((v, i) => ({
          value: v,
          itemStyle: {
            color: {
              type: 'linear',
              x: 0, y: 0, x2: 0, y2: 1,
              colorStops: [
                { offset: 0, color: colors[i] },
                { offset: 1, color: `${colors[i]  }80` },
              ],
            },
            borderRadius: [6, 6, 0, 0],
          },
        })),
        barWidth: '40%',
        label: {
          show: true,
          position: 'top',
          fontSize: 14,
          fontWeight: 600,
        },
      },
    ],
  }
})

// ── ③ 信号成交分布环形图 ──────────────────────────────────────
const hasSignalData = computed(() => {
  const p = props.perf
  return (p?.filled ?? 0) > 0 || (p?.rejected ?? 0) > 0
})

const signalDonutOption = computed(() => {
  const p = props.perf
  const filled = p?.filled ?? 0
  const rejected = p?.rejected ?? 0
  const total = p?.totalSignals ?? (filled + rejected)
  const pending = Math.max(0, total - filled - rejected)

  return {
    tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
    legend: {
      bottom: 0,
      left: 'center',
      data: ['已成交', '被拒绝', '待成交'],
    },
    series: [
      {
        type: 'pie',
        radius: ['42%', '68%'],
        center: ['50%', '45%'],
        avoidLabelOverlap: true,
        itemStyle: { borderRadius: 8, borderColor: '#fff', borderWidth: 2 },
        label: {
          show: true,
          formatter: '{b}\n{c}',
          fontSize: 12,
        },
        emphasis: {
          label: { show: true, fontSize: 14, fontWeight: 600 },
          itemStyle: { shadowBlur: 10, shadowOffsetX: 0, shadowColor: 'rgba(0,0,0,0.2)' },
        },
        data: [
          { value: filled, name: '已成交', itemStyle: { color: chartColors[1] } },
          { value: rejected, name: '被拒绝', itemStyle: { color: chartColors[3] } },
          { value: pending, name: '待成交', itemStyle: { color: chartColors[2] } },
        ].filter(d => d.value > 0),
      },
    ],
  }
})

// ── ④ 实例状态分布饼图 ────────────────────────────────────────
const hasInstanceData = computed(() => {
  const i = props.instances
  return (i?.total ?? 0) > 0
})

const instancePieOption = computed(() => {
  const inst = props.instances
  const running = inst?.running ?? 0
  const error = inst?.error ?? 0
  const total = inst?.total ?? 0
  const other = Math.max(0, total - running - error)

  return {
    tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
    legend: {
      bottom: 0,
      left: 'center',
      data: ['运行中', '异常', '其他'],
    },
    series: [
      {
        type: 'pie',
        radius: '65%',
        center: ['50%', '45%'],
        itemStyle: { borderRadius: 6, borderColor: '#fff', borderWidth: 2 },
        label: { show: true, formatter: '{b}: {c}', fontSize: 12 },
        data: [
          { value: running, name: '运行中', itemStyle: { color: chartColors[1] } },
          { value: error, name: '异常', itemStyle: { color: chartColors[3] } },
          { value: other, name: '其他', itemStyle: { color: chartColors[4] } },
        ].filter(d => d.value > 0),
      },
    ],
  }
})
</script>

<style scoped>
.monitor-charts {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.chart-row {
  display: flex;
  gap: 16px;
}
/* 混合行：综合负载窄一些、任务吞吐宽一些；其余两图行默认等宽 */
.chart-row--mixed > .chart-card--load { flex: 0 0 220px; }
.chart-row--mixed > .chart-card--task { flex: 1 1 auto; }
.chart-card {
  flex: 1;
  background: var(--el-bg-color, #fff);
  border-radius: var(--kk-radius-sm);
  padding: 12px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.06);
}
.chart-card--wide {
  flex: 2;
}
.chart-title {
  font-size: var(--kk-font-size-base);
  font-weight: 600;
  margin-bottom: 4px;
  color: var(--el-text-color-primary, #303133);
}
.chart-desc {
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary, #909399);
  margin-bottom: 8px;
}
</style>
