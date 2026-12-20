<template>
  <div class="clearing-monitor-page">
    <TitleArea title="清算流程监控" subtitle="按业务日期查询清算任务流各节点执行状态预展示（/system/task-flow/display）" />

    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <span>节点执行看板</span>
          <div class="head-right">
            <el-date-picker v-model="bizDate" type="date" value-format="YYYY-MM-DD" placeholder="业务日期" style="width: 170px" />
            <el-button type="primary" :icon="Search" :loading="loading" @click="load">查询</el-button>
            <el-button :icon="Refresh" @click="load">刷新</el-button>
          </div>
        </div>
      </template>

      <el-alert v-if="loadError" type="error" :closable="false" show-icon :title="`清算流程监控加载失败：${loadError}`" style="margin-bottom: 12px">
        <el-button size="small" plain @click="load">重试</el-button>
      </el-alert>
      <el-alert v-else-if="!columns.length" type="info" :closable="false" title="暂无该业务日期的节点预展示记录" style="margin-bottom: 12px" />

      <DataTable v-else :data="rows" :loading="loading" stripe @refresh="load">
        <el-table-column
          v-for="col in columns"
          :key="col"
          :prop="col"
          :label="col"
          min-width="140"
          show-overflow-tooltip
        >
          <template #default="{ row }">
            <el-tag v-if="isStatusField(col)" :type="statusType(row[col])" size="small">{{ row[col] }}</el-tag>
            <span v-else>{{ row[col] }}</span>
          </template>
        </el-table-column>
      </DataTable>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { Search, Refresh } from '@element-plus/icons-vue'
import { getTaskFlowDisplay } from '@/api/modules/scheduler'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'

defineOptions({ name: 'SchedulerClearingMonitor' })

const loading = ref(false)
const loadError = ref('')
const bizDate = ref(new Date().toISOString().slice(0, 10))
const rows = ref<any[]>([])

const statusFields = ['status', 'nodeStatus', 'execStatus', 'state']
const columns = computed(() => (rows.value.length ? Object.keys(rows.value[0]) : []))

function isStatusField(col: string) { return statusFields.includes(col.toLowerCase()) }
function statusType(s: string) {
  if (!s) return 'info'
  const v = s.toUpperCase()
  if (v.includes('SUCCESS') || v === 'OK' || v === 'DONE') return 'success'
  if (v.includes('FAIL') || v === 'ERROR') return 'danger'
  if (v.includes('RUN') || v === 'PENDING' || v === 'WAIT') return 'warning'
  return 'info'
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getTaskFlowDisplay(bizDate.value)
    rows.value = (res as any)?.data?.data || []
  } catch (e: any) {
    rows.value = []
    loadError.value = e?.response?.data?.msg || e?.message || '未知错误'
  } finally { loading.value = false }
}
onMounted(load)
</script>

<style scoped>
.clearing-monitor-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.head-right { display: flex; gap: 8px; align-items: center; }
</style>
