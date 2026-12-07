<template>
  <div class="page-container">
    <TitleArea title="量化执行计划" description="定时任务调度与执行记录" :loading="loading" show-refresh @refresh="load" />

    <el-card shadow="never" class="section-card">
      <el-tabs v-model="activeTab" @tab-change="onTabChange">
        <el-tab-pane label="执行计划" name="job" />
        <el-tab-pane label="执行记录" name="instance" />
      </el-tabs>

      <div class="filters" v-if="activeTab === 'job'">
        <el-input v-model="jobName" placeholder="任务名称" clearable style="width: 220px" @keyup.enter="reload" @clear="reload" />
        <el-button type="primary" @click="reload">查询</el-button>
      </div>
      <div class="filters" v-else>
        <el-input v-model="jobName" placeholder="任务名称" clearable style="width: 220px" @keyup.enter="reload" @clear="reload" />
        <el-button type="primary" @click="reload">查询</el-button>
      </div>

      <el-table :data="list" v-loading="loading" stripe>
        <template v-if="activeTab === 'job'">
          <el-table-column label="任务名" prop="jobName" min-width="180" show-overflow-tooltip />
          <el-table-column label="分组" prop="jobGroup" width="120" />
          <el-table-column label="类型" width="100">
            <template #default="{ row }"><el-tag size="small">{{ row.jobType }}</el-tag></template>
          </el-table-column>
          <el-table-column label="Cron" prop="cronExpression" min-width="160" show-overflow-tooltip />
          <el-table-column label="状态" width="110">
            <template #default="{ row }">
              <el-tag size="small" :type="row.status === '0' || row.status === 0 ? 'success' : 'info'">
                {{ row.status === '0' || row.status === 0 ? '运行中' : '已暂停' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="240" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="toggle(row)">{{ row.status === '0' || row.status === 0 ? '暂停' : '启用' }}</el-button>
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
            <template #default="{ row }"><el-tag size="small" :type="instType(row.status)">{{ row.status }}</el-tag></template>
          </el-table-column>
          <el-table-column label="耗时(ms)" prop="duration" width="110" />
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
      </el-table>

      <el-pagination
        class="pager"
        layout="total, sizes, prev, pager, next"
        :total="total"
        :page-size="pageSize"
        :current-page="pageNum"
        :page-sizes="[10, 20, 50]"
        @size-change="(s: number) => { pageSize = s; pageNum = 1; load() }"
        @current-change="(p: number) => { pageNum = p; load() }"
      />
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import TitleArea from '@/components/business/TitleArea.vue'
import { formatTime } from '@/utils/relay-ui'
import { getJobPage, getInstancePage, changeJobStatus, triggerJob, deleteJob } from '@/api/modules/scheduler'

const loading = ref(false)
const activeTab = ref<'job' | 'instance'>('job')
const list = ref<any[]>([])
const total = ref(0)
const pageNum = ref(1)
const pageSize = ref(20)
const jobName = ref('')

function instType(s?: string) {
  if (s === 'SUCCESS' || s === '成功') return 'success'
  if (s === 'FAIL' || s === '失败' || s === 'TIMEOUT') return 'danger'
  if (s === 'RUNNING') return 'warning'
  return 'info'
}

async function load() {
  loading.value = true
  try {
    const params: Record<string, unknown> = { pageNum: pageNum.value, pageSize: pageSize.value }
    if (jobName.value) params.jobName = jobName.value
    const res: any =
      activeTab.value === 'job' ? await getJobPage(params) : await getInstancePage(params)
    const body = res?.data?.data ?? {}
    list.value = body?.records ?? []
    total.value = body?.total ?? list.value.length
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '加载失败')
  } finally {
    loading.value = false
  }
}

function onTabChange() {
  pageNum.value = 1
  load()
}
function reload() {
  pageNum.value = 1
  load()
}

async function toggle(row: any) {
  const next = row.status === '0' || row.status === 0 ? '1' : '0'
  try {
    await changeJobStatus(row.jobId, next)
    ElMessage.success(next === '0' ? '已启用' : '已暂停')
    await load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '操作失败')
  }
}
async function trigger(row: any) {
  try {
    await triggerJob(row.jobId)
    ElMessage.success('已触发执行')
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '触发失败')
  }
}
async function remove(row: any) {
  try {
    await ElMessageBox.confirm(`确认删除任务 ${row.jobName}？`, '提示', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteJob(row.jobId)
    ElMessage.success('已删除')
    await load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '删除失败')
  }
}

onMounted(load)
</script>

<style scoped lang="scss">
.section-card {
  border-radius: var(--kk-radius-sm);
}
.filters {
  display: flex;
  gap: 12px;
  margin-bottom: 12px;
}
.pager {
  margin-top: 16px;
  justify-content: flex-end;
}
.inst-log {
  margin: 0;
  padding: 8px 16px;
  font-size: var(--kk-font-size-sm);
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
