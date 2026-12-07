<template>
  <div class="compare-container">
    <el-card shadow="never">
      <template #header>
        <div class="card-header">
          <span>深度对比（2~10 个标的横向对比）</span>
          <el-button link type="primary" size="small" @click="loadSample">载入示例</el-button>
        </div>
      </template>

      <el-input
        v-model="tickerText"
        type="textarea"
        :rows="4"
        placeholder="输入 2~10 个标的代码，每行一个，支持逗号/空格/换行分隔" aria-label="标的代码"
      />
      <div class="actions">
        <span class="hint">共 {{ parsedTickers.length }} 个标的</span>
        <el-button type="primary" :loading="comparing" @click="handleCompare">开始对比</el-button>
      </div>
    </el-card>

    <el-alert
      v-if="errorRows.length > 0"
      :title="`部分标的行情获取失败：${errorRows.map(r => `${r.thscode}(${r.error})`).join('；')}`"
      type="warning"
      :closable="false"
      show-icon
      style="margin-top: 16px"
    />

    <el-card v-if="result" shadow="never" class="result-card">
      <template #header>
        <div class="card-header">
          <span>对比结果（{{ result.tickers?.length }} 个标的）</span>
        </div>
      </template>

      <el-table :data="metricRows" border stripe style="width: 100%">
        <el-table-column prop="label" label="指标" width="120" fixed="left" />
        <el-table-column v-for="col in tickerColumns" :key="col.key" :label="col.label" min-width="120" align="right">
          <template #default="{ row }">
            {{ row[col.key] ?? '-' }}
          </template>
        </el-table-column>
      </el-table>

      <div class="legend">
        <span v-for="col in tickerColumns" :key="col.key" class="legend-item">
          <span class="legend-name">{{ col.label }}</span>
          <span class="legend-code">{{ col.key }}</span>
        </span>
      </div>

      <!-- 可视化图表 -->
      <CompareTickerCharts :result="result" style="margin-top: 16px" />
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { ElMessage } from 'element-plus'
import { compareTickers } from '@/api/modules/quant-compare-ticker'
import CompareTickerCharts from './components/CompareTickerCharts.vue'

const tickerText = ref('')
const comparing = ref(false)
const result = ref<Record<string, any> | null>(null)

const METRIC_LABELS: Record<string, string> = {
  price: '最新价',
  pe: 'PE(倍)',
  pb: 'PB(倍)',
  changePct: '涨跌幅(%)',
  volume: '成交量'
}

const parsedTickers = computed(() => {
  const codes = tickerText.value
    .split(/[\s,;，;、\n]+/)
    .map(c => c.trim())
    .filter(Boolean)
  return [...new Set(codes)]
})

const loadSample = () => {
  tickerText.value = ['600519.SH', '000858.SZ', '601318.SH', '300750.SZ', '000333.SZ'].join('\n')
}

const errorRows = computed(() => {
  const snaps: any[] = result.value?.snapshots || []
  return snaps.filter((s: Record<string, unknown>) => s?.error != null && s.snapshot == null)
})

const snapByName = (code: string) => {
  const snaps: any[] = result.value?.snapshots || []
  return snaps.find(s => s.thscode === code)
}

const tickerColumns = computed(() => {
  const snaps: any[] = result.value?.snapshots || []
  return result.value?.tickers?.map((code: string) => {
    const snap = snapByName(code)
    return {
      key: code,
      label: snap?.snapshot?.name || code
    }
  }) || []
})

const metricRows = computed(() => {
  const dims: string[] = result.value?.diffMatrix?.dimensions || []
  const snaps: any[] = result.value?.snapshots || []
  return dims.map(dim => {
    const row: Record<string, unknown> = { label: METRIC_LABELS[dim] || dim }
    snaps.forEach((s: any) => {
      const value = s.snapshot?.[dim]
      row[s.thscode as string] = formatValue(dim, value)
    })
    return row
  })
})

const formatValue = (dim: string, value: unknown) => {
  if (value == null || value === '' || Number.isNaN(Number(value))) return '-'
  const num = Number(value)
  if (dim === 'changePct') return `${num.toFixed(2)}%`
  if (dim === 'volume') {
    if (num >= 100000000) return `${(num / 100000000).toFixed(2)}亿`
    if (num >= 10000) return `${(num / 10000).toFixed(2)}万`
    return num.toFixed(0)
  }
  if (dim === 'price') return num.toFixed(2)
  return Number.isInteger(num) ? String(num) : num.toFixed(2)
}

const handleCompare = async () => {
  if (parsedTickers.value.length < 2) {
    ElMessage.warning('至少输入 2 个标的才能对比')
    return
  }
  if (parsedTickers.value.length > 10) {
    ElMessage.warning('最多支持 10 个标的对比')
    return
  }
  comparing.value = true
  try {
    const res = await compareTickers(parsedTickers.value)
    result.value = res.data?.data || res.data || null
    if (result.value?.snapshots) {
      const fail = result.value.snapshots.filter((s: any) => s?.error != null && s.snapshot == null).length
      if (fail > 0) ElMessage.warning(`${fail} 个标的行情获取失败`)
    }
  } catch (e) {
    ElMessage.error('对比失败，请稍后重试')
    result.value = null
  } finally {
    comparing.value = false
  }
}
</script>

<style scoped lang="scss">
.compare-container {
  padding: 16px;

  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
  }

  .actions {
    margin-top: 12px;
    display: flex;
    justify-content: space-between;
    align-items: center;

    .hint {
      color: var(--el-text-color-secondary);
      font-size: var(--kk-font-size-body);
    }
  }

  .result-card {
    margin-top: 16px;

    .legend {
      margin-top: 12px;
      display: flex;
      flex-wrap: wrap;
      gap: 16px;

      .legend-item {
        display: flex;
        flex-direction: column;

        .legend-name {
          font-size: var(--kk-font-size-body);
          color: var(--el-text-color-regular);
        }

        .legend-code {
          font-size: var(--kk-font-size-sm);
          color: var(--el-text-color-secondary);
        }
      }
    }
  }
}
</style>
