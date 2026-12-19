<template>
  <div class="sim-position-page">
    <PageHeader title="模拟持仓" description="查询模拟交易实例的当前持仓；选择实例后查看其在仓标的与成本。" />

    <el-alert
      v-if="loadError"
      class="sim-load-error"
      type="error"
      :closable="false"
      show-icon
      :title="`持仓加载失败：${loadError}`"
    >
      <el-button link type="primary" @click="load">重试</el-button>
    </el-alert>

    <FilterBar :model="{ instanceId }" @search="load">
      <el-form-item label="实例">
        <InstanceSelect v-model="instanceId" placeholder="全部实例" @change="load" />
      </el-form-item>
    </FilterBar>

    <PageCard title="持仓列表">
      <el-empty v-if="!list.length" description="暂无持仓数据" />
      <DataTable v-else :data="list" :density="density" stripe>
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
        <el-table-column prop="id" label="ID" width="80" />
        <el-table-column v-if="!isHidden('instanceId')" prop="instanceId" label="实例ID" width="220" show-overflow-tooltip />
        <el-table-column prop="symbol" label="标的" width="120" />
        <el-table-column prop="quantity" label="数量" width="120" align="right">
          <template #default="{ row }"><NumberCell :value="row.quantity" /></template>
        </el-table-column>
        <el-table-column prop="costPrice" label="成本价" width="120" align="right">
          <template #default="{ row }"><NumberCell :value="row.costPrice" /></template>
        </el-table-column>
        <el-table-column v-if="!isHidden('openedAt')" prop="openedAt" label="开仓时间" width="180" />
        <el-table-column v-if="!isHidden('lastAddedAt')" prop="lastAddedAt" label="最近加仓" width="180" />
        <el-table-column v-if="!isHidden('openSignalCode')" prop="openSignalCode" label="开仓信号" min-width="160" show-overflow-tooltip />
      </DataTable>
    </PageCard>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { queryPositions, type SimPositionVO } from '@/api/modules/quant-sim-trading'
import PageHeader from '@/components/business/PageHeader.vue'
import FilterBar from '@/components/business/FilterBar.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import InstanceSelect from '@/components/business/InstanceSelect.vue'
import NumberCell from '@/components/business/NumberCell.vue'
import TablePrefsControl from '@/components/business/TablePrefsControl.vue'
import { useTablePrefs } from '@/composables/useTablePrefs'
import { unwrapApi } from '@/utils/api-response'

defineOptions({ name: 'QuantSimPosition' })

const loading = ref(false)
const loadError = ref('')
const list = ref<SimPositionVO[]>([])
const instanceId = ref<string | undefined>(undefined)

const TABLE_COLUMNS = [
  { key: 'instanceId', label: '实例ID' },
  { key: 'openedAt', label: '开仓时间' },
  { key: 'lastAddedAt', label: '最近加仓' },
  { key: 'openSignalCode', label: '开仓信号' },
]
const { density, hidden, isHidden, toggleHidden, setDensity, saveFilter, filter, reset: resetTablePrefs } = useTablePrefs('quant.sim-position')

async function load() {
  saveFilter({ instanceId: instanceId.value })
  loading.value = true
  loadError.value = ''
  try {
    const res = await queryPositions(instanceId.value || undefined)
    list.value = unwrapApi<SimPositionVO[]>(res) || []
  } catch (e) {
    list.value = []
    loadError.value = e instanceof Error ? e.message || '未知错误' : '未知错误'
  } finally { loading.value = false }
}

function handleResetPrefs() {
  resetTablePrefs()
  instanceId.value = undefined
  load()
}

onMounted(() => {
  if (typeof filter.value.instanceId === 'string') instanceId.value = filter.value.instanceId
  load()
})
</script>

<style scoped>
.sim-position-page { padding: 20px; }
.sim-load-error { margin-bottom: 12px; }
</style>
