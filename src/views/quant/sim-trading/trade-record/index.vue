<template>
  <div class="sim-trade-record-page">
    <TitleArea title="模拟成交记录" subtitle="查询模拟交易策略的买卖成交明细" />

    <el-card shadow="never">
      <template #header><span>成交记录</span></template>
      <el-alert
        v-if="loadError"
        class="sim-load-error"
        type="error"
        :closable="false"
        show-icon
        :title="`成交记录加载失败：${loadError}`"
      >
        <el-button link type="primary" @click="load">重试</el-button>
      </el-alert>
      <div class="filters">
        <el-input v-model="query.symbol" placeholder="标的代码" clearable style="width: 140px" @keyup.enter="load" />
        <el-input v-model="query.instanceId" placeholder="实例ID" clearable style="width: 200px" @keyup.enter="load" />
        <el-input v-model="query.strategyId" placeholder="策略ID" clearable style="width: 120px" @keyup.enter="load" />
        <el-date-picker v-model="dateRange" type="daterange" value-format="YYYY-MM-DD" range-separator="~" start-placeholder="开始" end-placeholder="结束" style="width: 260px" />
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
        <el-button :icon="Refresh" @click="reset">重置</el-button>
      </div>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="id" label="ID" width="80" />
        <el-table-column prop="instanceId" label="实例ID" width="200" show-overflow-tooltip />
        <el-table-column prop="strategyId" label="策略ID" width="90" align="center" />
        <el-table-column prop="symbol" label="标的" width="110" />
        <el-table-column prop="buyPrice" label="买入价" width="100" align="right" />
        <el-table-column prop="buyTime" label="买入时间" width="180" />
        <el-table-column prop="sellPrice" label="卖出价" width="100" align="right" />
        <el-table-column prop="sellTime" label="卖出时间" width="180" />
        <el-table-column prop="quantity" label="数量" width="90" align="right" />
        <el-table-column prop="returnRate" label="收益率" width="100" align="right">
          <template #default="{ row }">
            <span :style="{ color: (row.returnRate ?? 0) >= 0 ? 'var(--el-color-danger)' : 'var(--el-color-success)' }">
              {{ row.returnRate != null ? (row.returnRate * 100).toFixed(2) + '%' : '—' }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="pnlAmount" label="盈亏额" width="120" align="right" />
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Search, Refresh } from '@element-plus/icons-vue'
import { queryTradeRecords } from '@/api/modules/quant-sim-trading'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'

defineOptions({ name: 'QuantSimTradeRecord' })

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const dateRange = ref<[string, string] | null>(null)
const query = reactive({ pageNum: 1, pageSize: 15, symbol: '', instanceId: '', strategyId: '' })

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await queryTradeRecords({
      symbol: query.symbol || undefined,
      instanceId: query.instanceId || undefined,
      strategyId: query.strategyId ? Number(query.strategyId) : undefined,
      startTime: dateRange.value?.[0],
      endTime: dateRange.value?.[1],
      pageNum: query.pageNum, pageSize: query.pageSize
    })
    const data = (res as any)?.data?.data
    list.value = data?.records || data?.list || []
    total.value = data?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = (e as Error).message || '未知错误'
  } finally { loading.value = false }
}
function reset() {
  query.symbol = ''; query.instanceId = ''; query.strategyId = ''; dateRange.value = null
  load()
}

onMounted(load)
</script>

<style scoped>
.sim-trade-record-page { padding: 20px; }
.sim-load-error { margin-bottom: 12px; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
</style>
