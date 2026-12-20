<template>
  <div class="execution-page">
    <TitleArea title="执行日志" subtitle="定时任务执行实例（sys_job_instance）查询与详情" />

    <el-card shadow="never">
      <div class="filters">
        <el-input v-model="query.jobName" placeholder="任务名称" clearable style="width:160px" @keyup.enter="load" />
        <el-select v-model="query.status" placeholder="状态" clearable style="width:140px">
          <el-option label="PENDING" value="PENDING" />
          <el-option label="RUNNING" value="RUNNING" />
          <el-option label="SUCCESS" value="SUCCESS" />
          <el-option label="FAIL" value="FAIL" />
          <el-option label="TIMEOUT" value="TIMEOUT" />
        </el-select>
        <el-date-picker v-model="dateRange" type="daterange" value-format="YYYY-MM-DD" style="width:240px" />
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
        <el-button :icon="Refresh" @click="reset">重置</el-button>
      </div>

      <StateBlock v-if="loadError" type="error" :title="`执行日志加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="instanceId" label="实例ID" width="90" />
        <el-table-column prop="jobId" label="任务ID" width="90" />
        <el-table-column prop="jobName" label="任务名称" min-width="150" show-overflow-tooltip />
        <el-table-column prop="triggerTime" label="触发时间" width="160" />
        <el-table-column prop="startTime" label="开始" width="160" />
        <el-table-column prop="endTime" label="结束" width="160" />
        <el-table-column prop="duration" label="耗时(ms)" width="100" />
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }"><el-tag :type="statusType(row.status)" size="small">{{ row.status }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="retryIndex" label="重试" width="70" />
        <el-table-column label="操作" width="90" align="center" fixed="right">
          <template #default="{ row }"><el-button link type="primary" size="small" @click="view(row)">详情</el-button></template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
      </template>
    </el-card>

    <el-dialog v-model="visible" title="执行详情" width="680px">
      <el-descriptions :column="2" border v-if="detail">
        <el-descriptions-item label="实例ID">{{ detail.instanceId }}</el-descriptions-item>
        <el-descriptions-item label="状态">{{ detail.status }}</el-descriptions-item>
        <el-descriptions-item label="任务">{{ detail.jobName }}</el-descriptions-item>
        <el-descriptions-item label="耗时">{{ detail.duration }} ms</el-descriptions-item>
        <el-descriptions-item label="触发">{{ detail.triggerTime }}</el-descriptions-item>
        <el-descriptions-item label="结束">{{ detail.endTime }}</el-descriptions-item>
        <el-descriptions-item label="错误信息" :span="2">{{ detail.errorMessage || '-' }}</el-descriptions-item>
      </el-descriptions>
      <pre v-if="detail" class="log">{{ detail.logContent || '无日志' }}</pre>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Search, Refresh } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { getInstancePage, getInstanceById } from '@/api/modules/scheduler'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'SchedulerExecution' })

function errText(e: any, fallback: string): string {
  return e?.response?.data?.msg || e?.message || fallback
}

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, jobName: '', status: '' })
const dateRange = ref<[string, string] | null>(null)
const visible = ref(false)
const detail = ref<any>(null)

function statusType(s: string) {
  if (s === 'SUCCESS') return 'success'
  if (s === 'FAIL' || s === 'TIMEOUT') return 'danger'
  if (s === 'RUNNING' || s === 'PENDING') return 'warning'
  return 'info'
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getInstancePage({
      pageNum: query.pageNum, pageSize: query.pageSize,
      jobName: query.jobName || undefined, status: query.status || undefined,
      startDate: dateRange.value?.[0], endDate: dateRange.value?.[1]
    } as any)
    const data = (res as any)?.data?.data
    list.value = data?.records || []
    total.value = data?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = errText(e, '执行日志加载失败')
  } finally { loading.value = false }
}
function reset() { query.jobName = ''; query.status = ''; dateRange.value = null; load() }
async function view(row: any) {
  try { const res = await getInstanceById(row.instanceId); detail.value = (res as any)?.data?.data || row; visible.value = true } catch (e) {
    detail.value = row
    visible.value = true
    ElMessage.error('执行详情加载失败：' + errText(e, '未知错误'))
  }
}
onMounted(load)
</script>

<style scoped>
.execution-page { padding: 20px; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
.log { max-height: 300px; overflow: auto; background: var(--el-fill-color-light); padding: 12px; border-radius: var(--kk-radius-xs); font-size: var(--kk-font-size-sm); white-space: pre-wrap; }
</style>
