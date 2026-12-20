<template>
  <div class="job-page">
    <PageHeader title="量化执行计划" description="定时任务调度与执行记录">
      <template #actions>
        <el-button size="small" :icon="Refresh" @click="load">刷新</el-button>
      </template>
    </PageHeader>

    <PageCard>
      <el-tabs v-model="activeTab" @tab-change="onTabChange">
        <el-tab-pane label="执行计划" name="job" />
        <el-tab-pane label="执行记录" name="instance" />
      </el-tabs>

      <FilterBar :model="{ jobName }" @search="reload" @reset="resetFilter">
        <el-form-item label="任务名称">
          <el-input v-model="jobName" placeholder="任务名称" clearable style="width: 220px" />
        </el-form-item>
      </FilterBar>

      <StateBlock v-if="loadError" type="error" :title="`执行计划加载失败：${loadError}`">
        <el-button type="primary" size="small" @click="load">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <template v-if="activeTab === 'job'">
          <el-table-column label="任务名" prop="jobName" min-width="180" show-overflow-tooltip />
          <el-table-column label="分组" prop="jobGroup" width="120" />
          <el-table-column label="类型" width="100">
            <template #default="{ row }">{{ row.jobType || '-' }}</template>
          </el-table-column>
          <el-table-column label="Cron" prop="cronExpression" min-width="160" show-overflow-tooltip />
          <el-table-column label="状态" width="110">
            <template #default="{ row }">
              <StatusTag :status="String(row.status)" :map="JOB_STATUS_MAP" />
            </template>
          </el-table-column>
          <el-table-column label="操作" width="240" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="toggle(row)">{{ isRunning(row) ? '暂停' : '启用' }}</el-button>
              <el-button link type="success" @click="trigger(row)">立即执行</el-button>
              <el-button link type="danger" @click="remove(row)">删除</el-button>
            </template>
          </el-table-column>
        </template>
        <template v-else>
          <el-table-column label="任务名" prop="jobName" min-width="180" show-overflow-tooltip />
          <el-table-column label="触发时间" min-width="170">
            <template #default="{ row }">{{ formatTime(row.triggerTime) }}</template>
          </el-table-column>
          <el-table-column label="状态" width="120">
            <template #default="{ row }">
              <StatusTag :status="String(row.status)" :map="INSTANCE_STATUS_MAP" />
            </template>
          </el-table-column>
          <el-table-column label="耗时(ms)" prop="duration" width="110">
            <template #default="{ row }"><NumberCell :value="row.duration" /></template>
          </el-table-column>
          <el-table-column label="错误信息" prop="errorMessage" min-width="220" show-overflow-tooltip />
          <el-table-column type="expand">
            <template #default="{ row }">
              <pre class="inst-log">{{ row.logContent || '（无日志）' }}</pre>
            </template>
          </el-table-column>
        </template>
        <template #empty>
          <el-empty description="暂无数据" />
        </template>
      </DataTable>

      <PaginationBar
        v-model:current-page="pageNum"
        v-model:page-size="pageSize"
        :total="total"
        @change="onPageChange"
      />
      </template>
    </PageCard>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import PageHeader from '@/components/business/PageHeader.vue'
import FilterBar from '@/components/business/FilterBar.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import NumberCell from '@/components/business/NumberCell.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { formatTime } from '@/utils/relay-ui'
import {
  getJobPage,
  getInstancePage,
  changeJobStatus,
  triggerJob,
  deleteJob,
  type SysJob,
  type JobInstance,
} from '@/api/modules/scheduler'
import { unwrapApi } from '@/utils/api-response'

defineOptions({ name: 'QuantJob' })

type JobRow = SysJob | JobInstance
type JobPage = { records?: JobRow[]; total?: number }

const JOB_STATUS_MAP: Record<string, { text: string; tone: 'ok' | 'muted' }> = {
  '0': { text: '运行中', tone: 'ok' },
  '1': { text: '已暂停', tone: 'muted' },
}

const INSTANCE_STATUS_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  SUCCESS: { text: '成功', tone: 'ok' },
  成功: { text: '成功', tone: 'ok' },
  FAIL: { text: '失败', tone: 'error' },
  失败: { text: '失败', tone: 'error' },
  TIMEOUT: { text: '超时', tone: 'error' },
  RUNNING: { text: '运行中', tone: 'warn' },
  PENDING: { text: '待执行', tone: 'muted' },
}

const loading = ref(false)
const loadError = ref('')
const activeTab = ref<'job' | 'instance'>('job')
const list = ref<JobRow[]>([])
const total = ref(0)
const pageNum = ref(1)
const pageSize = ref(20)
const jobName = ref('')

function errMsg(e: unknown, fallback: string): string {
  const x = e as { response?: { data?: { msg?: string } }; message?: string } | null
  return x?.response?.data?.msg || x?.message || fallback
}

function isRunning(row: unknown): boolean {
  const r = row as SysJob
  return r.status === '0'
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const params = { pageNum: pageNum.value, pageSize: pageSize.value }
    if (jobName.value) Object.assign(params, { jobName: jobName.value })
    const res = activeTab.value === 'job' ? await getJobPage(params) : await getInstancePage(params)
    const body = unwrapApi<JobPage>(res)
    list.value = body?.records ?? []
    total.value = body?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = errMsg(e, '未知错误')
  } finally {
    loading.value = false
  }
}

function onTabChange() {
  pageNum.value = 1
  load()
}

function onPageChange(page: number, size: number) {
  pageNum.value = page
  pageSize.value = size
  load()
}

function reload() {
  pageNum.value = 1
  load()
}

function resetFilter() {
  jobName.value = ''
  reload()
}

async function toggle(row: unknown) {
  const r = row as SysJob
  const next = isRunning(r) ? '1' : '0'
  try {
    await changeJobStatus(r.jobId!, next)
    ElMessage.success(next === '0' ? '已启用' : '已暂停')
    await load()
  } catch (e) {
    ElMessage.error(errMsg(e, '操作失败'))
  }
}

async function trigger(row: unknown) {
  const r = row as SysJob
  try {
    await triggerJob(r.jobId!)
    ElMessage.success('已触发执行')
  } catch (e) {
    ElMessage.error(errMsg(e, '触发失败'))
  }
}

async function remove(row: unknown) {
  const r = row as SysJob
  try {
    await ElMessageBox.confirm(`确认删除任务 ${r.jobName}？`, '提示', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteJob(r.jobId!)
    ElMessage.success('已删除')
    await load()
  } catch (e) {
    ElMessage.error(errMsg(e, '删除失败'))
  }
}

onMounted(load)
</script>

<style scoped lang="scss">
.job-page { padding: 20px; }
.inst-log {
  margin: 0;
  padding: 8px 16px;
  font-size: var(--kk-font-size-sm);
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
