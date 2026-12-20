<template>
  <div class="stock-pool-container">
    <PageHeader title="股票池管理" description="按观察/核心/禁投分类维护标的池，支持勾选多选加入与移除；池级分布与权重概览见上方图表。">
      <template #actions>
        <el-button type="primary" size="small" @click="openPoolDialog()">新建股票池</el-button>
      </template>
    </PageHeader>

    <FilterBar
      :model="{ poolType: poolTypeFilter }"
      search-text="查询"
      reset-text="重置"
      @search="loadPools"
      @reset="resetFilter"
    >
      <el-form-item label="池类型">
        <el-radio-group v-model="poolTypeFilter" @change="loadPools">
          <el-radio-button value="">全部</el-radio-button>
          <el-radio-button value="OBSERVATION">观察池</el-radio-button>
          <el-radio-button value="CORE">核心池</el-radio-button>
          <el-radio-button value="BANNED">禁投池</el-radio-button>
        </el-radio-group>
      </el-form-item>
    </FilterBar>

    <PageCard title="股票池" :description="`共 ${poolList.length} 个池`">
      <StockPoolOverview :pool-list="poolList" :items="items" :selected-pool="selectedPool" />

      <StateBlock v-if="poolError" type="error" :title="`股票池加载失败：${poolError}`">
        <el-button type="primary" size="small" @click="loadPools">重试</el-button>
      </StateBlock>
      <DataTable
        v-else
        :data="poolList"
        :loading="poolsLoading"
        :density="poolPrefs.density.value"
        @row-click="selectPool"
      >
        <template #toolbar>
          <TablePrefsControl
            :columns="POOL_COLUMNS"
            :hidden="[...poolPrefs.hidden.value]"
            :density="poolPrefs.density.value"
            @toggle="poolPrefs.toggleHidden"
            @update:density="poolPrefs.setDensity"
            @reset="poolPrefs.reset"
          />
        </template>
        <el-table-column prop="poolName" label="池名称" min-width="160" show-overflow-tooltip />
        <el-table-column v-if="!poolPrefs.isHidden('poolType')" label="池类型" width="110" align="center">
          <template #default="{ row }">
            <StatusTag :status="row.poolType" :map="POOL_TYPE_MAP" />
          </template>
        </el-table-column>
        <el-table-column v-if="!poolPrefs.isHidden('visible')" label="可见范围" width="110" align="center">
          <template #default="{ row }">
            {{ row.isPublic === 1 ? '全员可见' : '仅创建人' }}
          </template>
        </el-table-column>
        <el-table-column v-if="!poolPrefs.isHidden('description')" prop="description" label="说明" min-width="200" show-overflow-tooltip />
        <el-table-column label="操作" min-width="130" align="center">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click.stop="openPoolDialog(row)">编辑</el-button>
            <el-button link type="danger" size="small" @click.stop="handleDelete(row)">删除</el-button>
          </template>
        </el-table-column>
      </DataTable>
    </PageCard>

    <PageCard
      v-if="selectedPool"
      :title="`${selectedPool.poolName || '未命名池'} · 标的明细`"
      :description="`共 ${items.length} 只标的`"
      class="items-card"
    >
      <template #actions>
        <el-button size="small" type="primary" @click="addItemsVisible = true">添加标的</el-button>
        <el-button
          size="small"
          type="danger"
          :disabled="selectedItemIds.length === 0"
          @click="handleRemoveItems"
        >
          移除所选（{{ selectedItemIds.length }}）
        </el-button>
      </template>

      <el-alert
        v-if="selectedPool.poolType === 'BANNED'"
        title="禁投池由内幕信息隔离约束，新增标的将自动过滤合规限制。"
        type="warning"
        :closable="false"
        show-icon
        style="margin-bottom: 12px"
      />

      <StateBlock v-if="itemsError" type="error" :title="`标的明细加载失败：${itemsError}`">
        <el-button type="primary" size="small" @click="selectedPool && loadItems(selectedPool)">重试</el-button>
      </StateBlock>
      <DataTable
        v-else
        :data="items"
        :loading="itemsLoading"
        :density="itemPrefs.density.value"
        @selection-change="onSelectionChange"
      >
        <template #toolbar>
          <TablePrefsControl
            :columns="ITEM_COLUMNS"
            :hidden="[...itemPrefs.hidden.value]"
            :density="itemPrefs.density.value"
            @toggle="itemPrefs.toggleHidden"
            @update:density="itemPrefs.setDensity"
            @reset="itemPrefs.reset"
          />
        </template>
        <el-table-column type="selection" width="45" />
        <el-table-column label="标的" min-width="180">
          <template #default="{ row }">
            <TickerCell :code="row.thscode" :name="row.tickerName" />
          </template>
        </el-table-column>
        <el-table-column v-if="!itemPrefs.isHidden('weight')" label="权重" width="120" align="right">
          <template #default="{ row }">
            <NumberCell :value="row.weight" />
          </template>
        </el-table-column>
        <el-table-column v-if="!itemPrefs.isHidden('addedReason')" prop="addedReason" label="加入原因" min-width="200" show-overflow-tooltip />
      </DataTable>
    </PageCard>

    <el-dialog v-model="poolDialogVisible" :title="poolForm.poolId ? '编辑股票池' : '新建股票池'" width="480px" destroy-on-close>
      <el-form ref="poolFormRef" :model="poolForm" :rules="poolRules" label-width="90px">
        <el-form-item label="池名称" prop="poolName">
          <el-input v-model="poolForm.poolName" placeholder="如：核心观察池" maxlength="40" aria-label="如：核心观察池" />
        </el-form-item>
        <el-form-item label="池类型" prop="poolType">
          <el-select v-model="poolForm.poolType" style="width: 100%" aria-label="poolType">
            <el-option label="观察池 OBSERVATION" value="OBSERVATION" />
            <el-option label="核心池 CORE" value="CORE" />
            <el-option label="禁投池 BANNED" value="BANNED" />
          </el-select>
        </el-form-item>
        <el-form-item label="可见范围">
          <el-radio-group v-model="poolForm.isPublic">
            <el-radio :value="0">仅创建人可见</el-radio>
            <el-radio :value="1">全员可见</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="说明">
          <el-input v-model="poolForm.description" type="textarea" :rows="3" maxlength="200" placeholder="用途说明（可选）" aria-label="用途说明（可选）" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="poolDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="handleSavePool">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="addItemsVisible" :title="`添加标的 - ${selectedPool?.poolName || ''}`" width="480px" destroy-on-close>
      <el-input
        v-model="tickerInput"
        type="textarea"
        :rows="8"
        placeholder="输入标的代码，每行一个，支持逗号/空格/换行分隔&#10;例如：&#10;600519.SH&#10;000858.SZ" aria-label="标的代码"
      />
      <template #footer>
        <el-button @click="addItemsVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingItems" @click="handleAddItems">添加</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import PageHeader from '@/components/business/PageHeader.vue'
import FilterBar from '@/components/business/FilterBar.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import TickerCell from '@/components/business/TickerCell.vue'
import NumberCell from '@/components/business/NumberCell.vue'
import TablePrefsControl from '@/components/business/TablePrefsControl.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { useTablePrefs } from '@/composables/useTablePrefs'
import {
  listStockPools,
  saveStockPool,
  deleteStockPool,
  listPoolItems,
  addTickers,
  removeTickers,
  type StockPool,
  type StockPoolItem,
} from '@/api/modules/quant-stock-pool'
import StockPoolOverview from './components/StockPoolOverview.vue'

const POOL_COLUMNS = [
  { key: 'poolType', label: '池类型' },
  { key: 'visible', label: '可见范围' },
  { key: 'description', label: '说明' },
]
const ITEM_COLUMNS = [
  { key: 'weight', label: '权重' },
  { key: 'addedReason', label: '加入原因' },
]
const poolPrefs = useTablePrefs('quant.stock-pool.pool')
const itemPrefs = useTablePrefs('quant.stock-pool.items')

/** 池类型 → StatusTag 文案/色阶：观察池中性、核心池 ok、禁投池 error。 */
const POOL_TYPE_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  OBSERVATION: { text: '观察池', tone: 'muted' },
  CORE: { text: '核心池', tone: 'ok' },
  BANNED: { text: '禁投池', tone: 'error' },
}

const poolsLoading = ref(false)
const itemsLoading = ref(false)
const poolError = ref('')
const itemsError = ref('')
function errText(e: unknown, fallback: string) {
  return e instanceof Error && e.message ? e.message : fallback
}
const saving = ref(false)
const savingItems = ref(false)
const poolList = ref<StockPool[]>([])
const items = ref<StockPoolItem[]>([])
const poolTypeFilter = ref('')
const selectedPool = ref<StockPool>()
const selectedItemIds = ref<string[]>([])

/** 表格多选：只取有代码的行（thscode 可能为空，用类型守卫过滤） */
function onSelectionChange(rows: Array<{ thscode?: string }>) {
  selectedItemIds.value = rows
    .map((r) => r.thscode)
    .filter((x): x is string => Boolean(x))
}
const poolDialogVisible = ref(false)
const addItemsVisible = ref(false)
const tickerInput = ref('')
const poolFormRef = ref<FormInstance>()

const poolForm = reactive<StockPool>({
  poolId: undefined,
  poolName: '',
  poolType: 'OBSERVATION',
  description: '',
  isPublic: 1,
})

const poolRules: FormRules = {
  poolName: [{ required: true, message: '请输入池名称', trigger: 'blur' }],
  poolType: [{ required: true, message: '请选择池类型', trigger: 'change' }],
}

const loadPools = async () => {
  poolsLoading.value = true
  poolError.value = ''
  try {
    const res = await listStockPools(poolTypeFilter.value || undefined)
    poolList.value = res.data?.data || res.data || []
    if (selectedPool.value) {
      const hit = poolList.value.find(p => p.poolId === selectedPool.value?.poolId)
      selectedPool.value = hit || undefined
      if (!hit) items.value = []
      else loadItems(hit)
    }
  } catch (e) {
    poolList.value = []
    poolError.value = errText(e, '未知错误')
  } finally {
    poolsLoading.value = false
  }
}

const resetFilter = () => {
  poolTypeFilter.value = ''
  loadPools()
}

const selectPool = async (pool: StockPool) => {
  selectedPool.value = pool
  loadItems(pool)
}

const loadItems = async (pool: StockPool) => {
  itemsLoading.value = true
  itemsError.value = ''
  try {
    const res = await listPoolItems(pool.poolId!)
    items.value = res.data?.data || res.data || []
  } catch (e) {
    ElMessage.error('标的明细加载失败：' + errText(e, '未知错误'))
    items.value = []
    itemsError.value = errText(e, '未知错误')
  } finally {
    itemsLoading.value = false
  }
}

const openPoolDialog = (row?: StockPool) => {
  poolForm.poolId = row?.poolId
  poolForm.poolName = row?.poolName || ''
  poolForm.poolType = row?.poolType || 'OBSERVATION'
  poolForm.description = row?.description || ''
  poolForm.isPublic = row?.isPublic ?? 1
  poolDialogVisible.value = true
}

const handleSavePool = async () => {
  const valid = await poolFormRef.value?.validate().catch(() => false)
  if (!valid) return
  saving.value = true
  try {
    const res = await saveStockPool({ ...poolForm })
    ElMessage.success('保存成功')
    poolDialogVisible.value = false
    if (selectedPool.value && poolForm.poolId === selectedPool.value.poolId) {
      selectedPool.value = res.data?.data || res.data || { ...poolForm }
    }
    loadPools()
  } catch {
    ElMessage.error('保存失败')
  } finally {
    saving.value = false
  }
}

const handleDelete = async (row: StockPool) => {
  try {
    await ElMessageBox.confirm(`确认删除股票池「${row.poolName}」及其全部标的？`, '删除确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteStockPool(row.poolId!)
    ElMessage.success('删除成功')
    loadPools()
  } catch (e) {
    ElMessage.error('删除失败：' + errText(e, '未知错误'))
  }
}

const handleAddItems = async () => {
  const codes = parseTickers(tickerInput.value)
  if (codes.length === 0) {
    ElMessage.warning('请输入至少一个标的代码')
    return
  }
  savingItems.value = true
  try {
    await addTickers(selectedPool.value!.poolId!, codes)
    ElMessage.success(`已添加 ${codes.length} 个标的`)
    addItemsVisible.value = false
    tickerInput.value = ''
    loadItems(selectedPool.value!)
  } catch {
    ElMessage.error('添加失败，请检查代码格式或合规限制')
  } finally {
    savingItems.value = false
  }
}

const handleRemoveItems = async () => {
  if (selectedItemIds.value.length === 0) return
  try {
    await ElMessageBox.confirm(`确认从股票池移除所选 ${selectedItemIds.value.length} 个标的？`, '移除确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    await removeTickers(selectedPool.value!.poolId!, selectedItemIds.value)
    ElMessage.success('移除成功')
    loadItems(selectedPool.value!)
  } catch (e) {
    ElMessage.error('移除失败：' + errText(e, '未知错误'))
  }
}

const parseTickers = (text: string) => {
  const codes = text
    .split(/[\s,;，;、\n]+/)
    .map(c => c.trim())
    .filter(Boolean)
  return [...new Set(codes)]
}

loadPools()
</script>

<style scoped lang="scss">
.stock-pool-container {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;

  .items-card {
    margin-top: 0;
  }
}
</style>
