<template>
  <div class="batch-task-page">
    <TitleArea title="定时任务" subtitle="批处理定时任务（调度引擎）的增删改查、启停与立即执行" />

    <el-card shadow="never">
      <el-tabs v-model="activeTab">
        <el-tab-pane label="任务列表" name="jobs">
          <div class="filters">
            <el-input v-model="query.jobName" placeholder="任务名称" clearable style="width:160px" @keyup.enter="loadJobs" />
            <el-select v-model="query.status" placeholder="状态" clearable style="width:120px">
              <el-option label="正常" value="0" /><el-option label="暂停" value="1" />
            </el-select>
            <el-button type="primary" :icon="Search" @click="loadJobs">查询</el-button>
            <el-button :icon="Refresh" @click="resetJobs">重置</el-button>
            <el-button type="success" :icon="Plus" @click="openAdd">新增任务</el-button>
          </div>

          <StateBlock v-if="jobsError" type="error" :title="`定时任务加载失败：${jobsError}`">
            <el-button type="primary" @click="loadJobs">重试</el-button>
          </StateBlock>
          <template v-else>
          <DataTable :data="jobs" :loading="loading" stripe @refresh="loadJobs">
            <el-table-column prop="jobId" label="ID" width="80" />
            <el-table-column prop="jobName" label="任务名称" min-width="160" show-overflow-tooltip />
            <el-table-column prop="jobGroup" label="分组" width="120" />
            <el-table-column prop="jobType" label="类型" width="90">
              <template #default="{ row }"><el-tag size="small">{{ row.jobType }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="cronExpression" label="Cron" min-width="150" show-overflow-tooltip />
            <el-table-column prop="misfirePolicy" label="错失策略" width="140" />
            <el-table-column prop="concurrent" label="并发" width="80">
              <template #default="{ row }">{{ row.concurrent === '1' ? '禁止' : '允许' }}</template>
            </el-table-column>
            <el-table-column prop="status" label="状态" width="90">
              <template #default="{ row }"><el-tag :type="row.status === 0 ? 'success' : 'info'" size="small">{{ row.status === 0 ? '正常' : '暂停' }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="createTime" label="创建时间" width="160" />
            <el-table-column label="操作" width="260" align="center" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
                <el-button link type="warning" size="small" @click="toggleStatus(row)">{{ row.status === 0 ? '暂停' : '启用' }}</el-button>
                <el-button link type="success" size="small" @click="trigger(row)">执行</el-button>
                <el-popconfirm title="确认删除该任务？" @confirm="remove(row)">
                  <template #reference><el-button link type="danger" size="small">删除</el-button></template>
                </el-popconfirm>
              </template>
            </el-table-column>
          </DataTable>
          <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="jobTotal" @change="loadJobs" />
          </template>
        </el-tab-pane>

        <el-tab-pane label="执行日志" name="logs">
          <div class="filters">
            <el-input v-model="instQuery.jobName" placeholder="任务名称" clearable style="width:160px" @keyup.enter="loadInstances" />
            <el-select v-model="instQuery.status" placeholder="状态" clearable style="width:140px">
              <el-option label="运行中" value="RUNNING" /><el-option label="成功" value="SUCCESS" />
              <el-option label="失败" value="FAIL" /><el-option label="超时" value="TIMEOUT" />
            </el-select>
            <el-button type="primary" :icon="Search" @click="loadInstances">查询</el-button>
            <el-button :icon="Refresh" @click="resetInst">重置</el-button>
          </div>
          <StateBlock v-if="instError" type="error" :title="`执行日志加载失败：${instError}`">
            <el-button type="primary" @click="loadInstances">重试</el-button>
          </StateBlock>
          <template v-else>
          <DataTable :data="instances" :loading="instLoading" stripe @refresh="loadInstances">
            <el-table-column prop="instanceId" label="实例ID" width="90" />
            <el-table-column prop="jobName" label="任务" min-width="150" />
            <el-table-column prop="triggerTime" label="触发时间" width="160" />
            <el-table-column prop="startTime" label="开始" width="160" />
            <el-table-column prop="endTime" label="结束" width="160" />
            <el-table-column prop="duration" label="耗时(ms)" width="100" />
            <el-table-column prop="status" label="状态" width="100">
              <template #default="{ row }">
                <el-tag :type="instType(row.status)" size="small">{{ row.status }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="90" align="center">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="viewLog(row)">详情</el-button>
              </template>
            </el-table-column>
          </DataTable>
          <pagination-bar v-model:current-page="instQuery.pageNum" v-model:page-size="instQuery.pageSize" :total="instTotal" @change="loadInstances" />
          </template>
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑任务' : '新增任务'" width="600px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="任务名称" required><el-input v-model="form.jobName" /></el-form-item>
        <el-form-item label="任务分组"><el-input v-model="form.jobGroup" placeholder="默认 DEFAULT" /></el-form-item>
        <el-form-item label="调用目标" required><el-input v-model="form.invokeTarget" placeholder="类名.方法名 或 HTTP URL" /></el-form-item>
        <el-form-item label="任务类型">
          <el-select v-model="form.jobType" style="width:100%"><el-option label="JAVA" value="JAVA" /><el-option label="HTTP" value="HTTP" /><el-option label="SCRIPT" value="SCRIPT" /></el-select>
        </el-form-item>
        <el-form-item label="Cron 表达式" required><el-input v-model="form.cronExpression" /></el-form-item>
        <el-form-item label="错失策略">
          <el-select v-model="form.misfirePolicy" style="width:100%">
            <el-option label="DO_NOTHING（默认）" value="DO_NOTHING" />
            <el-option label="FIRE_NOW" value="FIRE_NOW" />
            <el-option label="IGNORE_MISFIRE" value="IGNORE_MISFIRE" />
          </el-select>
        </el-form-item>
        <el-form-item label="并发">
          <el-select v-model="form.concurrent" style="width:100%"><el-option label="允许" value="0" /><el-option label="禁止" value="1" /></el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="form.status" style="width:100%"><el-option label="正常" :value="0" /><el-option label="暂停" :value="1" /></el-select>
        </el-form-item>
        <el-form-item label="参数(JSON)"><el-input v-model="form.params" type="textarea" :rows="2" /></el-form-item>
        <el-form-item label="重试/超时">
          <el-input-number v-model="form.retryCount" :min="0" /> 次 / <el-input-number v-model="form.retryInterval" :min="0" /> 秒 / 超时 <el-input-number v-model="form.timeout" :min="0" /> 秒
        </el-form-item>
        <el-form-item label="备注"><el-input v-model="form.remark" type="textarea" :rows="2" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="logVisible" title="执行详情" width="640px">
      <el-descriptions :column="2" border v-if="logDetail">
        <el-descriptions-item label="实例ID">{{ logDetail.instanceId }}</el-descriptions-item>
        <el-descriptions-item label="状态">{{ logDetail.status }}</el-descriptions-item>
        <el-descriptions-item label="任务">{{ logDetail.jobName }}</el-descriptions-item>
        <el-descriptions-item label="耗时">{{ logDetail.duration }} ms</el-descriptions-item>
        <el-descriptions-item label="开始">{{ logDetail.startTime }}</el-descriptions-item>
        <el-descriptions-item label="结束">{{ logDetail.endTime }}</el-descriptions-item>
      </el-descriptions>
      <pre v-if="logDetail" class="log">{{ logDetail.logContent || logDetail.errorMessage || '无日志' }}</pre>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Search, Refresh, Plus } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { getJobPage, addJob, updateJob, deleteJob, changeJobStatus, triggerJob, getInstancePage, getInstanceById } from '@/api/modules/scheduler'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'SchedulerBatchTask' })

function errText(e: any, fallback: string): string {
  return e?.response?.data?.msg || e?.message || fallback
}

const activeTab = ref('jobs')
const loading = ref(false)
const jobsError = ref('')
const jobs = ref<any[]>([])
const jobTotal = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, jobName: '', status: '' })

const instLoading = ref(false)
const instError = ref('')
const instances = ref<any[]>([])
const instTotal = ref(0)
const instQuery = reactive({ pageNum: 1, pageSize: 15, jobName: '', status: '' })

const dialogVisible = ref(false)
const editing = ref(false)
const saving = ref(false)
const form = reactive<any>({
  jobId: undefined, jobName: '', jobGroup: 'DEFAULT', invokeTarget: '', jobType: 'JAVA',
  cronExpression: '', misfirePolicy: 'DO_NOTHING', concurrent: '0', status: 0,
  params: '', retryCount: 0, retryInterval: 0, timeout: 0, remark: ''
})

const logVisible = ref(false)
const logDetail = ref<any>(null)

function instType(s: string) {
  if (s === 'SUCCESS') return 'success'
  if (s === 'FAIL' || s === 'TIMEOUT') return 'danger'
  if (s === 'RUNNING') return 'warning'
  return 'info'
}

async function loadJobs() {
  loading.value = true
  jobsError.value = ''
  try {
    const res = await getJobPage({ pageNum: query.pageNum, pageSize: query.pageSize, jobName: query.jobName || undefined, status: query.status || undefined })
    const data = (res as any)?.data?.data
    jobs.value = data?.records || []
    jobTotal.value = data?.total ?? jobs.value.length
  } catch (e) {
    jobs.value = []
    jobTotal.value = 0
    jobsError.value = errText(e, '定时任务加载失败')
  } finally { loading.value = false }
}
function resetJobs() { query.jobName = ''; query.status = ''; loadJobs() }
async function loadInstances() {
  instLoading.value = true
  instError.value = ''
  try {
    const res = await getInstancePage({ pageNum: instQuery.pageNum, pageSize: instQuery.pageSize, jobName: instQuery.jobName || undefined, status: instQuery.status || undefined })
    const data = (res as any)?.data?.data
    instances.value = data?.records || []
    instTotal.value = data?.total ?? instances.value.length
  } catch (e) {
    instances.value = []
    instTotal.value = 0
    instError.value = errText(e, '执行日志加载失败')
  } finally { instLoading.value = false }
}
function resetInst() { instQuery.jobName = ''; instQuery.status = ''; loadInstances() }
function openAdd() { editing.value = false; Object.assign(form, { jobId: undefined, jobName: '', jobGroup: 'DEFAULT', invokeTarget: '', jobType: 'JAVA', cronExpression: '', misfirePolicy: 'DO_NOTHING', concurrent: '0', status: 0, params: '', retryCount: 0, retryInterval: 0, timeout: 0, remark: '' }); dialogVisible.value = true }
function openEdit(row: any) { editing.value = true; Object.assign(form, { ...row }); dialogVisible.value = true }
async function save() {
  if (!form.jobName || !form.invokeTarget || !form.cronExpression) { ElMessage.warning('请填写名称/调用目标/Cron'); return }
  saving.value = true
  try { if (editing.value) await updateJob(form); else await addJob(form); ElMessage.success('已保存'); dialogVisible.value = false; await loadJobs() } catch (e) { ElMessage.error(errText(e, '保存失败')) } finally { saving.value = false }
}
async function toggleStatus(row: any) {
  const next = row.status === 0 ? 1 : 0
  try { await changeJobStatus(row.jobId, String(next)); ElMessage.success('已更新'); await loadJobs() } catch (e) { ElMessage.error(errText(e, '状态更新失败')) }
}
async function trigger(row: any) { try { await triggerJob(row.jobId); ElMessage.success('已触发执行') } catch (e) { ElMessage.error(errText(e, '触发执行失败')) } }
async function remove(row: any) { try { await deleteJob(row.jobId); ElMessage.success('已删除'); await loadJobs() } catch (e) { ElMessage.error(errText(e, '删除失败')) } }
async function viewLog(row: any) { try { const res = await getInstanceById(row.instanceId); logDetail.value = (res as any)?.data?.data || row; logVisible.value = true } catch (e) { logDetail.value = row; logVisible.value = true; ElMessage.error('执行详情加载失败：' + errText(e, '未知错误')) } }

onMounted(() => { loadJobs(); loadInstances() })
</script>

<style scoped>
.batch-task-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
.log { max-height: 320px; overflow: auto; background: var(--el-fill-color-light); padding: 12px; border-radius: var(--kk-radius-xs); font-size: var(--kk-font-size-sm); white-space: pre-wrap; }
</style>
