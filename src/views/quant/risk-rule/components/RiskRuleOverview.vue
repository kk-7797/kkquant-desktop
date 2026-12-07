<template>
  <div class="risk-overview" v-if="hasData">
    <div class="chart-row">
      <!-- ① 规则类型分布环形图 -->
      <div class="chart-card">
        <div class="chart-title">🛡️ 规则类型分布</div>
        <v-chart :option="typeDonutOption" autoresize style="width:100%;height:240px" />
      </div>

      <!-- ② 优先级分布柱状图 -->
      <div class="chart-card">
        <div class="chart-title">⚡ 优先级分布</div>
        <v-chart :option="priorityBarOption" autoresize style="width:100%;height:240px" />
      </div>

      <!-- ③ 启用/停用 + 范围分布 -->
      <div class="chart-card">
        <div class="chart-title">🔄 启用状态 & 范围</div>
        <v-chart :option="statusOption" autoresize style="width:100%;height:240px" />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import '@/config/echarts'
import VChart from 'vue-echarts'
import { chartColors } from '@/config/echarts'

interface RiskRuleVO {
  ruleCode?: string
  ruleName?: string
  ruleType?: string
  priority?: number
  scope?: string // GLOBAL | STRATEGY
  enabled?: number // 0 | 1
  isPreset?: number // 0 | 1
}

interface RiskRuleTypeVO {
  code: string
  name: string
}

const props = defineProps<{
  ruleList: RiskRuleVO[]
  ruleTypes: RiskRuleTypeVO[]
}>()

const hasData = computed(() => props.ruleList.length > 0)

// 规则类型 code → name 映射
const typeNameMap = computed(() => {
  const m: Record<string, string> = {}
  for (const t of props.ruleTypes) m[t.code] = t.name
  return m
})

// ── ① 规则类型分布环形图 ────────────────────────────────────
const typeDonutOption = computed(() => {
  const counts: Record<string, number> = {}
  for (const r of props.ruleList) {
    const code = r.ruleType || 'UNKNOWN'
    const name = typeNameMap.value[code] || code
    counts[name] = (counts[name] ?? 0) + 1
  }
  const data = Object.entries(counts).map(([name, value]) => ({ value, name }))

  return {
    tooltip: { trigger: 'item', formatter: '{b}: {c} 条 ({d}%)' },
    legend: { type: 'scroll', bottom: 0, left: 'center', textStyle: { fontSize: 11 } },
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

// ── ② 优先级分布柱状图 ──────────────────────────────────────
const priorityBarOption = computed(() => {
  // Group by priority ranges
  const ranges = [
    { label: 'P1(1-10)', min: 1, max: 10 },
    { label: 'P2(11-50)', min: 11, max: 50 },
    { label: 'P3(51-100)', min: 51, max: 100 },
    { label: 'P4(101-500)', min: 101, max: 500 },
    { label: 'P5(500+)', min: 501, max: Infinity },
  ]
  const counts = ranges.map(r => ({
    label: r.label,
    count: props.ruleList.filter(rule => {
      const p = rule.priority ?? 99
      return p >= r.min && p <= r.max
    }).length,
  }))

  return {
    tooltip: { trigger: 'axis', formatter: '{b}: {c} 条' },
    grid: { left: '3%', right: '4%', bottom: '12%', top: '8%', containLabel: true },
    xAxis: { type: 'category', data: counts.map(c => c.label), axisLabel: { fontSize: 11 } },
    yAxis: { type: 'value', minInterval: 1 },
    series: [{
      type: 'bar',
      data: counts.map((c, i) => ({
        value: c.count,
        itemStyle: {
          color: chartColors[i % chartColors.length],
          borderRadius: [4, 4, 0, 0],
        },
      })),
      barWidth: '50%',
      label: { show: true, position: 'top', fontSize: 11 },
    }],
  }
})

// ── ③ 启用/停用 + 范围分布（双饼图） ────────────────────────
const statusOption = computed(() => {
  const enabled = props.ruleList.filter(r => r.enabled === 1).length
  const disabled = props.ruleList.length - enabled
  const global = props.ruleList.filter(r => r.scope === 'GLOBAL').length
  const strategy = props.ruleList.filter(r => r.scope === 'STRATEGY').length
  const other = props.ruleList.length - global - strategy

  return {
    tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
    legend: { bottom: 0, left: 'center', textStyle: { fontSize: 11 } },
    series: [
      {
        name: '启用状态',
        type: 'pie',
        radius: ['20%', '40%'],
        center: ['30%', '42%'],
        label: { show: true, formatter: '{b}\n{c}', fontSize: 10 },
        data: [
          { value: enabled, name: '启用', itemStyle: { color: '#67c23a' } },
          { value: disabled, name: '停用', itemStyle: { color: '#909399' } },
        ],
      },
      {
        name: '范围',
        type: 'pie',
        radius: ['20%', '40%'],
        center: ['70%', '42%'],
        label: { show: true, formatter: '{b}\n{c}', fontSize: 10 },
        data: [
          { value: global, name: '全局', itemStyle: { color: '#409eff' } },
          { value: strategy, name: '策略级', itemStyle: { color: '#e6a23c' } },
          ...(other > 0 ? [{ value: other, name: '其他', itemStyle: { color: '#909399' } }] : []),
        ],
      },
    ],
  }
})
</script>

<style scoped>
.risk-overview { margin-bottom: 16px; }
.chart-row { display: flex; gap: 16px; }
.chart-card { flex: 1; background: var(--el-bg-color, #fff); border-radius: var(--kk-radius-sm); padding: 12px; box-shadow: 0 1px 4px rgba(0,0,0,0.06); }
.chart-title { font-size: var(--kk-font-size-base); font-weight: 600; margin-bottom: 4px; color: var(--el-text-color-primary, #303133); }
</style>
