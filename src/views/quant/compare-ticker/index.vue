<template>
  <div class="compare-container">
    <PageHeader title="深度对比" description="选择 2~10 个标的，横向对比行情、估值与财务指标" />

    <PageCard>
      <el-input
        v-model="tickerText"
        type="textarea"
        :rows="4"
        placeholder="输入 2~10 个标的代码，每行一个，支持逗号/空格/换行分隔" aria-label="标的代码"
      />
      <div class="actions">
        <span class="hint">共 {{ parsedTickers.length }} 个标的</span>
        <div class="actions__btns">
          <el-button @click="loadSample">载入示例</el-button>
          <el-button type="primary" :loading="comparing" @click="handleCompare">开始对比</el-button>
        </div>
      </div>
    </PageCard>

    <el-alert
      v-if="errorRows.length > 0"
      :title="`部分标的行情获取失败：${errorRows.map(r => `${r.thscode}(${r.error})`).join('；')}`"
      type="warning"
      :closable="false"
      show-icon
      class="error-alert"
    />

    <PageCard v-if="result" title="对比结果" :description="`${result.tickers?.length ?? 0} 个标的`" class="result-card">
      <template #actions>
        <el-button type="primary" plain @click="openPoolDialog">加入股票池</el-button>
      </template>

      <DataTable :data="metricRows" :loading="false">
        <el-table-column prop="label" label="指标" width="120" fixed="left" />
        <el-table-column v-for="col in tickerColumns" :key="col.key" :label="col.label" min-width="120" align="right">
          <template #default="{ row }">
            {{ row[col.key] ?? '—' }}
          </template>
        </el-table-column>
      </DataTable>

      <div class="legend">
        <span v-for="col in tickerColumns" :key="col.key" class="legend-item">
          <span class="legend-name">{{ col.label }}</span>
          <span class="legend-code">{{ col.key }}</span>
        </span>
      </div>

      <!-- 可视化图表 -->
      <CompareTickerCharts :result="result" class="result-charts" />
    </PageCard>

    <el-drawer v-model="poolVisible" title="加入股票池" direction="rtl" size="400px" :append-to-body="true">
      <el-alert v-if="poolError" type="warning" :closable="false" :title="poolError" style="margin-bottom: 12px">
        <el-button link type="primary" @click="loadPools">重试</el-button>
      </el-alert>
      <el-form label-width="80px">
        <el-form-item label="股票池">
          <el-select v-model="selectedPoolId" placeholder="选择股票池" style="width:100%" aria-label="股票池">
            <el-option v-for="p in pools" :key="p.poolId" :label="p.poolName || `#${p.poolId}`" :value="p.poolId!" />
          </el-select>
        </el-form-item>
        <el-form-item label="标的">
          <span class="pool-tickers">{{ poolTickers.join('、') || '—' }}</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="poolVisible = false">取消</el-button>
        <el-button type="primary" :loading="poolSaving" @click="confirmAddToPool">加入</el-button>
      </template>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { ElMessage } from 'element-plus'
import { compareTickers } from '@/api/modules/quant-compare-ticker'
import { listStockPools, addTickers, type StockPool } from '@/api/modules/quant-stock-pool'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import CompareTickerCharts from './components/CompareTickerCharts.vue'

interface CompareSnapshot {
  thscode?: string
  snapshot?: Record<string, unknown>
  error?: string
}

interface CompareResult {
  tickers?: string[]
  diffMatrix?: { dimensions?: string[] }
  snapshots?: CompareSnapshot[]
}

const tickerText = ref('')
const comparing = ref(false)
const result = ref<CompareResult | null>(null)

const METRIC_LABELS: Record<string, string> = {
  price: '最新价',
  pe: 'PE(倍)',
  pb: 'PB(倍)',
  changePct: '涨跌幅(%)',
  volume: '成交量',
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

const snapshots = computed<CompareSnapshot[]>(() => result.value?.snapshots || [])

const errorRows = computed(() =>
  snapshots.value.filter(s => s.error != null && s.snapshot == null),
)

const snapByName = (code: string) => snapshots.value.find(s => s.thscode === code)

const tickerColumns = computed(() =>
  result.value?.tickers?.map(code => {
    const snap = snapByName(code)
    const name = snap?.snapshot?.name
    return { key: code, label: typeof name === 'string' ? name : code }
  }) || [],
)

const metricRows = computed(() => {
  const dims: string[] = result.value?.diffMatrix?.dimensions || []
  return dims.map(dim => {
    const row: Record<string, unknown> = { label: METRIC_LABELS[dim] || dim }
    snapshots.value.forEach(s => {
      if (s.thscode) row[s.thscode] = formatValue(dim, s.snapshot?.[dim])
    })
    return row
  })
})

const formatValue = (dim: string, value: unknown) => {
  if (value == null || value === '' || Number.isNaN(Number(value))) return '—'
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
      const fail = snapshots.value.filter(s => s.error != null && s.snapshot == null).length
      if (fail > 0) ElMessage.warning(`${fail} 个标的行情获取失败`)
    }
  } catch {
    ElMessage.error('对比失败，请稍后重试')
    result.value = null
  } finally {
    comparing.value = false
  }
}

// ── 加入股票池 ──────────────────────────────────────────────
const poolVisible = ref(false)
const pools = ref<StockPool[]>([])
const poolError = ref('')
const selectedPoolId = ref<number | undefined>()
const poolSaving = ref(false)
const poolTickers = computed<string[]>(() => result.value?.tickers ?? [])

async function loadPools() {
  poolError.value = ''
  try {
    const res = await listStockPools()
    pools.value = res.data?.data || res.data || []
  } catch (e: unknown) {
    pools.value = []
    poolError.value = '股票池列表加载失败：' + (e instanceof Error && e.message ? e.message : '未知错误')
  }
}

async function openPoolDialog() {
  poolVisible.value = true
  selectedPoolId.value = undefined
  pools.value = []
  await loadPools()
}

async function confirmAddToPool() {
  if (!selectedPoolId.value) { ElMessage.warning('请选择股票池'); return }
  if (poolTickers.value.length === 0) { ElMessage.warning('无可加入的标的'); return }
  poolSaving.value = true
  try {
    await addTickers(selectedPoolId.value, poolTickers.value)
    ElMessage.success('已加入股票池')
    poolVisible.value = false
  } catch {
    ElMessage.error('加入股票池失败')
  } finally {
    poolSaving.value = false
  }
}
</script>

<style scoped lang="scss">
.compare-container {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;

  .actions {
    margin-top: 12px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;

    .actions__btns {
      display: flex;
      gap: 8px;
    }

    .hint {
      color: var(--el-text-color-secondary);
      font-size: var(--kk-font-size-body);
    }
  }

  .error-alert {
    margin-top: 0;
  }

  .result-card {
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

    .result-charts {
      margin-top: 16px;
    }
  }

  .pool-tickers {
    color: var(--el-text-color-regular);
  }
}
</style>
