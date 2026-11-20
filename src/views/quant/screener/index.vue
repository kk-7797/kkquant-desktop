<template>
  <div class="screener-container">
    <el-card class="condition-card" shadow="never">
      <template #header>
        <div class="card-header">
          <span>标的筛选器</span>
          <el-button type="primary" size="small" @click="handleSaveTemplate">保存为模板</el-button>
        </div>
      </template>
      <el-form :model="conditions" label-width="100px" inline>
        <el-form-item label="关键词">
          <el-input v-model="conditions.keyword" placeholder="标的名称/代码" clearable style="width: 200px" aria-label="标的名称/代码" />
        </el-form-item>
        <el-form-item label="行业">
          <el-input v-model="conditions.industry" placeholder="行业名称" clearable style="width: 200px" aria-label="行业名称" />
        </el-form-item>
        <el-form-item label="PE区间">
          <el-input-number v-model="conditions.peMin" :min="0" placeholder="最小" style="width: 100px" aria-label="最小" />
          <span style="margin: 0 8px">-</span>
          <el-input-number v-model="conditions.peMax" :min="0" placeholder="最大" style="width: 100px" aria-label="最大" />
        </el-form-item>
        <el-form-item label="市值区间">
          <el-input-number v-model="conditions.marketCapMin" :min="0" placeholder="最小(亿)" style="width: 120px" aria-label="最小(亿)" />
          <span style="margin: 0 8px">-</span>
          <el-input-number v-model="conditions.marketCapMax" :min="0" placeholder="最大(亿)" style="width: 120px" aria-label="最大(亿)" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="handleScreen">筛选</el-button>
          <el-button @click="handleReset">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card class="result-card" shadow="never" style="margin-top: 16px">
      <template #header>
        <div class="card-header">
          <span>筛选结果（{{ resultList.length }}）</span>
          <div>
            <el-button type="success" size="small" :disabled="resultList.length === 0" @click="handleExportToPool">导出至股票池</el-button>
          </div>
        </div>
      </template>
      <ScreenerResultCharts :result-list="resultList" />
      <el-table :data="resultList" v-loading="loading" border stripe style="width: 100%">
        <el-table-column type="index" label="序号" width="60" />
        <el-table-column prop="thscode" label="标的代码" width="120" />
        <el-table-column label="标的名称">
          <template #default="{ row }">
            {{ row.snapshot?.name || '-' }}
          </template>
        </el-table-column>
        <el-table-column label="最新价">
          <template #default="{ row }">
            {{ row.snapshot?.price || '-' }}
          </template>
        </el-table-column>
        <el-table-column label="涨跌幅(%)">
          <template #default="{ row }">
            {{ row.snapshot?.changePct || '-' }}
          </template>
        </el-table-column>
        <el-table-column label="PE">
          <template #default="{ row }">
            {{ row.snapshot?.pe || '-' }}
          </template>
        </el-table-column>
        <el-table-column label="PB">
          <template #default="{ row }">
            {{ row.snapshot?.pb || '-' }}
          </template>
        </el-table-column>
      </el-table>
      <div class="pagination-wrapper">
        <el-pagination
          v-model:current-page="pageNum"
          v-model:page-size="pageSize"
          :page-sizes="[20, 50, 100]"
          layout="total, sizes, prev, pager, next"
          :total="total"
          @size-change="handleScreen"
          @current-change="handleScreen"
        />
      </div>
    </el-card>

    <el-dialog v-model="poolDialogVisible" title="导出至股票池" width="400px">
      <el-form label-width="80px">
        <el-form-item label="股票池">
          <el-select v-model="selectedPoolId" placeholder="选择股票池" style="width: 100%" aria-label="选择股票池">
            <el-option v-for="pool in poolList" :key="pool.poolId" :label="pool.poolName" :value="pool.poolId!" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="poolDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleConfirmExport">确认导出</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive } from 'vue'
import { ElMessage } from 'element-plus'
import { screen, saveScreenerTemplate } from '@/api/modules/quant-screener'
import { listStockPools, importFromScreen } from '@/api/modules/quant-stock-pool'
import type { StockPool } from '@/api/modules/quant-stock-pool'
import ScreenerResultCharts from './components/ScreenerResultCharts.vue'

const loading = ref(false)
const resultList = ref<any[]>([])
const total = ref(0)
const pageNum = ref(1)
const pageSize = ref(50)

const conditions = reactive({
  keyword: '',
  industry: '',
  peMin: undefined as number | undefined,
  peMax: undefined as number | undefined,
  marketCapMin: undefined as number | undefined,
  marketCapMax: undefined as number | undefined
})

const poolDialogVisible = ref(false)
const poolList = ref<StockPool[]>([])
const selectedPoolId = ref<number>()

const handleScreen = async () => {
  loading.value = true
  try {
    const res = await screen(conditions, { pageNum: pageNum.value, pageSize: pageSize.value })
    resultList.value = res.data?.data || res.data || []
    total.value = resultList.value.length
  } catch (e) {
    ElMessage.error('筛选失败')
  } finally {
    loading.value = false
  }
}

const handleReset = () => {
  Object.keys(conditions).forEach(key => {
    ;(conditions as any)[key] = undefined
  })
  resultList.value = []
}

const handleSaveTemplate = async () => {
  try {
    await saveScreenerTemplate({
      templateName: `模板_${Date.now()}`,
      conditionsJson: JSON.stringify(conditions)
    })
    ElMessage.success('模板保存成功')
  } catch (e) {
    ElMessage.error('模板保存失败')
  }
}

const handleExportToPool = async () => {
  const res = await listStockPools()
  poolList.value = res.data?.data || res.data || []
  poolDialogVisible.value = true
}

const handleConfirmExport = async () => {
  if (!selectedPoolId.value) {
    ElMessage.warning('请选择股票池')
    return
  }
  const thscodes = resultList.value.map(r => r.thscode)
  try {
    await importFromScreen(selectedPoolId.value, thscodes)
    ElMessage.success('导出成功')
    poolDialogVisible.value = false
  } catch (e) {
    ElMessage.error('导出失败')
  }
}
</script>

<style scoped lang="scss">
.screener-container {
  padding: 16px;

  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
  }

  .pagination-wrapper {
    margin-top: 16px;
    display: flex;
    justify-content: flex-end;
  }
}
</style>