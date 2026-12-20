<template>
  <div class="screener-container">
    <PageHeader title="标的筛选器" description="按关键词、行业、估值与市值区间筛选标的；结果可批量加入股票池。">
      <template #actions>
        <el-button type="primary" size="small" @click="handleSaveTemplate">保存为模板</el-button>
      </template>
    </PageHeader>

    <SearchArea
      :model="conditions"
      search-text="筛选"
      reset-text="重置"
      @search="handleScreen"
      @reset="handleReset"
    >
      <el-form-item label="关键词">
        <el-input v-model="conditions.keyword" placeholder="标的名称/代码" clearable style="width: 200px" aria-label="标的名称/代码" />
      </el-form-item>
      <el-form-item label="行业">
        <el-input v-model="conditions.industry" placeholder="行业名称" clearable style="width: 200px" aria-label="行业名称" />
      </el-form-item>
      <el-form-item label="PE 区间">
        <el-input-number v-model="conditions.peMin" :min="0" placeholder="最小" style="width: 100px" aria-label="PE 最小" />
        <span style="margin: 0 8px">-</span>
        <el-input-number v-model="conditions.peMax" :min="0" placeholder="最大" style="width: 100px" aria-label="PE 最大" />
      </el-form-item>
      <el-form-item label="市值区间">
        <el-input-number v-model="conditions.marketCapMin" :min="0" placeholder="最小(亿)" style="width: 120px" aria-label="市值最小(亿)" />
        <span style="margin: 0 8px">-</span>
        <el-input-number v-model="conditions.marketCapMax" :min="0" placeholder="最大(亿)" style="width: 120px" aria-label="市值最大(亿)" />
      </el-form-item>
    </SearchArea>

    <PageCard title="筛选结果" :description="`共 ${total} 只标的`" class="result-card">
      <template #actions>
        <el-button
          type="success"
          size="small"
          :disabled="selectedRows.length === 0"
          @click="handleExportToPool"
        >
          导出至股票池{{ selectedRows.length ? `（${selectedRows.length}）` : '' }}
        </el-button>
      </template>

      <el-alert
        v-if="screenError"
        type="error"
        :closable="false"
        show-icon
        style="margin-bottom: 12px"
        :title="`筛选失败：${screenError}`"
      >
        <el-button size="small" plain @click="handleScreen">重试</el-button>
      </el-alert>

      <ScreenerResultCharts :result-list="resultList" />

      <DataTable
        :data="resultList"
        :loading="loading"
        :density="density"
        @selection-change="onSelectionChange"
      >
        <template #toolbar>
          <TablePrefsControl
            :columns="TABLE_COLUMNS"
            :hidden="[...hidden]"
            :density="density"
            @toggle="toggleHidden"
            @update:density="setDensity"
            @reset="handleResetPrefs"
          />
        </template>
        <el-table-column type="selection" width="48" />
        <el-table-column type="index" label="序号" width="60" />
        <el-table-column label="标的" min-width="180">
          <template #default="{ row }">
            <TickerCell :code="row.thscode" :name="row.snapshot?.name" />
          </template>
        </el-table-column>
        <el-table-column v-if="!isHidden('price')" label="最新价" min-width="110" align="right">
          <template #default="{ row }">
            <NumberCell :value="row.snapshot?.price" />
          </template>
        </el-table-column>
        <el-table-column v-if="!isHidden('changePct')" label="涨跌幅" min-width="110" align="right">
          <template #default="{ row }">
            <PnlText :value="row.snapshot?.changePct" mode="rate" />
          </template>
        </el-table-column>
        <el-table-column v-if="!isHidden('pe')" label="PE" min-width="100" align="right">
          <template #default="{ row }">
            <NumberCell :value="row.snapshot?.pe" />
          </template>
        </el-table-column>
        <el-table-column v-if="!isHidden('pb')" label="PB" min-width="100" align="right">
          <template #default="{ row }">
            <NumberCell :value="row.snapshot?.pb" />
          </template>
        </el-table-column>
      </DataTable>

      <PaginationBar
        :current-page="pageNum"
        :page-size="pageSize"
        :total="total"
        :page-sizes="[20, 50, 100]"
        @change="onPageChange"
      />
    </PageCard>

    <el-dialog v-model="poolDialogVisible" title="导出至股票池" width="400px">
      <el-form label-width="80px">
        <el-form-item label="股票池">
          <el-select v-model="selectedPoolId" placeholder="选择股票池" style="width: 100%" :loading="poolListLoading" aria-label="选择股票池">
            <el-option v-for="pool in poolList" :key="pool.poolId" :label="pool.poolName" :value="pool.poolId!" />
          </el-select>
        </el-form-item>
      </el-form>
      <div v-if="poolError" class="pool-error" style="color: var(--el-color-danger); font-size: var(--kk-font-size-sm); line-height: 1.6;">
        · 股票池列表加载失败：{{ poolError }}
        <el-button link type="primary" size="small" @click="loadPoolList">重试</el-button>
      </div>
      <template #footer>
        <el-button @click="poolDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="poolExporting" @click="handleConfirmExport">确认导出</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import PageHeader from '@/components/business/PageHeader.vue'
import SearchArea from '@/components/business/SearchArea.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import TickerCell from '@/components/business/TickerCell.vue'
import NumberCell from '@/components/business/NumberCell.vue'
import PnlText from '@/components/business/PnlText.vue'
import TablePrefsControl from '@/components/business/TablePrefsControl.vue'
import { useTablePrefs } from '@/composables/useTablePrefs'
import { screen, saveScreenerTemplate } from '@/api/modules/quant-screener'
import { listStockPools, importFromScreen } from '@/api/modules/quant-stock-pool'
import type { StockPool } from '@/api/modules/quant-stock-pool'
import ScreenerResultCharts from './components/ScreenerResultCharts.vue'

interface ScreenerSnapshot {
  name?: string
  price?: number
  changePct?: number
  pe?: number
  pb?: number
  industry?: string
}
interface ScreenerRow {
  thscode: string
  snapshot?: ScreenerSnapshot
}

const loading = ref(false)
const resultList = ref<ScreenerRow[]>([])
const screenError = ref('')
const selectedRows = ref<ScreenerRow[]>([])
const total = ref(0)
const pageNum = ref(1)
const pageSize = ref(50)

const conditions = reactive({
  keyword: '',
  industry: '',
  peMin: undefined as number | undefined,
  peMax: undefined as number | undefined,
  marketCapMin: undefined as number | undefined,
  marketCapMax: undefined as number | undefined,
})

const TABLE_COLUMNS = [
  { key: 'price', label: '最新价' },
  { key: 'changePct', label: '涨跌幅' },
  { key: 'pe', label: 'PE' },
  { key: 'pb', label: 'PB' },
]
const { density, hidden, isHidden, toggleHidden, setDensity, saveFilter, filter, reset: resetTablePrefs } = useTablePrefs('quant.screener')

onMounted(() => {
  const f = filter.value
  if (typeof f.keyword === 'string') conditions.keyword = f.keyword
  if (typeof f.industry === 'string') conditions.industry = f.industry
  if (typeof f.peMin === 'number' || f.peMin == null) conditions.peMin = f.peMin as number | undefined
  if (typeof f.peMax === 'number' || f.peMax == null) conditions.peMax = f.peMax as number | undefined
  if (typeof f.marketCapMin === 'number' || f.marketCapMin == null) conditions.marketCapMin = f.marketCapMin as number | undefined
  if (typeof f.marketCapMax === 'number' || f.marketCapMax == null) conditions.marketCapMax = f.marketCapMax as number | undefined
})

const poolDialogVisible = ref(false)
const poolList = ref<StockPool[]>([])
const poolListLoading = ref(false)
const poolError = ref('')
const poolExporting = ref(false)
const selectedPoolId = ref<number>()

function errTextOf(e: unknown, fallback: string): string {
  const err = e as { response?: { data?: { msg?: string } }; message?: string } | null
  return err?.response?.data?.msg || err?.message || fallback
}

const loadPoolList = async () => {
  poolListLoading.value = true
  poolError.value = ''
  try {
    const res = await listStockPools()
    poolList.value = res.data?.data || res.data || []
  } catch (e) {
    poolList.value = []
    poolError.value = errTextOf(e, '未知错误')
  } finally {
    poolListLoading.value = false
  }
}

const handleScreen = async () => {
  saveFilter({
    keyword: conditions.keyword || '',
    industry: conditions.industry || '',
    peMin: conditions.peMin,
    peMax: conditions.peMax,
    marketCapMin: conditions.marketCapMin,
    marketCapMax: conditions.marketCapMax,
  })
  loading.value = true
  screenError.value = ''
  try {
    const res = await screen(conditions, { pageNum: pageNum.value, pageSize: pageSize.value })
    const page = res.data?.data ?? res.data
    resultList.value = Array.isArray(page) ? page : (page?.records ?? page?.list ?? [])
    // 总数优先取服务端分页口径；后端未返回 total 时回退为当前结果长度，避免把当前页长度误当全量
    total.value = page && !Array.isArray(page) && typeof page.total === 'number' ? page.total : resultList.value.length
  } catch (e) {
    resultList.value = []
    total.value = 0
    selectedRows.value = []
    screenError.value = errTextOf(e, '未知错误')
  } finally {
    loading.value = false
  }
}

const onPageChange = (page: number, size: number) => {
  pageNum.value = page
  pageSize.value = size
  void handleScreen()
}

const onSelectionChange = (rows: ScreenerRow[]) => {
  selectedRows.value = rows
}

const handleReset = () => {
  conditions.keyword = ''
  conditions.industry = ''
  conditions.peMin = undefined
  conditions.peMax = undefined
  conditions.marketCapMin = undefined
  conditions.marketCapMax = undefined
  pageNum.value = 1
  resultList.value = []
  selectedRows.value = []
  screenError.value = ''
  saveFilter({ keyword: '', industry: '', peMin: undefined, peMax: undefined, marketCapMin: undefined, marketCapMax: undefined })
}

function handleResetPrefs() {
  resetTablePrefs()
  conditions.keyword = ''
  conditions.industry = ''
  conditions.peMin = undefined
  conditions.peMax = undefined
  conditions.marketCapMin = undefined
  conditions.marketCapMax = undefined
  pageNum.value = 1
  resultList.value = []
  selectedRows.value = []
  screenError.value = ''
}

const handleSaveTemplate = async () => {
  try {
    await saveScreenerTemplate({
      templateName: `模板_${Date.now()}`,
      conditionsJson: JSON.stringify(conditions),
    })
    ElMessage.success('模板保存成功')
  } catch (e) {
    ElMessage.error('模板保存失败：' + errTextOf(e, '未知错误'))
  }
}

const handleExportToPool = async () => {
  if (selectedRows.value.length === 0) {
    ElMessage.warning('请先勾选要导出的标的')
    return
  }
  selectedPoolId.value = undefined
  poolDialogVisible.value = true
  await loadPoolList()
}

const handleConfirmExport = async () => {
  if (poolExporting.value) return
  if (!selectedPoolId.value) {
    ElMessage.warning('请选择股票池')
    return
  }
  const thscodes = selectedRows.value.map(r => r.thscode)
  poolExporting.value = true
  try {
    await importFromScreen(selectedPoolId.value, thscodes)
    ElMessage.success('导出成功')
    poolDialogVisible.value = false
  } catch (e) {
    ElMessage.error('导出失败：' + errTextOf(e, '未知错误'))
  } finally {
    poolExporting.value = false
  }
}
</script>

<style scoped lang="scss">
.screener-container {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;

  .result-card {
    margin-top: 0;
  }
}
</style>
