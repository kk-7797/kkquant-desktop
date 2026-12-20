<template>
  <div class="auto-test-page">
    <TitleArea title="自动化自测" subtitle="自测任务编排、执行记录与修复报告（SysAutoTestController）" />

    <el-card shadow="never">
      <el-tabs v-model="activeTab">
        <el-tab-pane label="自测任务" name="tasks">
          <div class="filters">
            <el-input v-model="query.taskName" placeholder="任务名称" clearable style="width:160px" @keyup.enter="loadTasks" />
            <el-select v-model="query.status" placeholder="状态" clearable style="width:120px">
              <el-option label="启用" :value="1" /><el-option label="禁用" :value="0" />
            </el-select>
            <el-button type="primary" :icon="Search" @click="loadTasks">查询</el-button>
            <el-button :icon="Refresh" @click="resetTasks">重置</el-button>
            <el-button type="success" :icon="Plus" @click="openAdd">新增任务</el-button>
          </div>
          <StateBlock v-if="tasksError" type="error" :title="`自测任务加载失败：${tasksError}`">
            <el-button type="primary" @click="loadTasks">重试</el-button>
          </StateBlock>
          <template v-else>
          <DataTable :data="tasks" :loading="taskLoading" stripe @refresh="loadTasks">
            <el-table-column prop="taskId" label="ID" width="80" />
            <el-table-column prop="taskName" label="任务名称" min-width="160" />
            <el-table-column prop="triggerType" label="触发类型" width="120" />
            <el-table-column prop="status" label="状态" width="90">
              <template #default="{ row }"><el-tag :type="row.status === 1 ? 'success' : 'info'" size="small">{{ row.status === 1 ? '启用' : '禁用' }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="createTime" label="创建时间" width="160" />
            <el-table-column label="操作" width="220" align="center" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
                <el-button link type="warning" size="small" @click="toggle(row)">启停</el-button>
                <el-button link type="success" size="small" @click="run(row)">执行</el-button>
                <el-popconfirm title="确认删除？" @confirm="remove(row)"><template #reference><el-button link type="danger" size="small">删除</el-button></template></el-popconfirm>
              </template>
            </el-table-column>
          </DataTable>
          <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="taskTotal" @change="loadTasks" />
          </template>
        </el-tab-pane>

        <el-tab-pane label="执行记录" name="runs">
          <div class="filters">
            <el-input v-model="runQuery.taskId" placeholder="任务ID" clearable style="width:140px" @keyup.enter="loadRuns" />
            <el-select v-model="runQuery.status" placeholder="状态" clearable style="width:140px">
              <el-option label="RUNNING" value="RUNNING" /><el-option label="SUCCESS" value="SUCCESS" /><el-option label="FAIL" value="FAIL" />
            </el-select>
            <el-button type="primary" :icon="Search" @click="loadRuns">查询</el-button>
          </div>
          <StateBlock v-if="runsError" type="error" :title="`执行记录加载失败：${runsError}`">
            <el-button type="primary" @click="loadRuns">重试</el-button>
          </StateBlock>
          <template v-else>
          <DataTable :data="runs" :loading="runLoading" stripe @refresh="loadRuns">
            <el-table-column prop="runId" label="运行ID" width="90" />
            <el-table-column prop="taskId" label="任务ID" width="90" />
            <el-table-column prop="status" label="状态" width="110">
              <template #default="{ row }"><el-tag :type="row.status === 'SUCCESS' ? 'success' : row.status === 'FAIL' ? 'danger' : 'warning'" size="small">{{ row.status }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="createTime" label="创建时间" width="160" />
            <el-table-column prop="updateTime" label="更新时间" width="160" />
            <el-table-column label="操作" width="100" align="center">
              <template #default="{ row }"><el-button link type="primary" size="small" @click="viewReport(row)">报告</el-button></template>
            </el-table-column>
          </DataTable>
          <pagination-bar v-model:current-page="runQuery.pageNum" v-model:page-size="runQuery.pageSize" :total="runTotal" @change="loadRuns" />
          </template>
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑任务' : '新增任务'" width="520px">
      <el-form :model="form" label-width="90px">
        <el-form-item label="任务名称" required><el-input v-model="form.taskName" /></el-form-item>
        <el-form-item label="触发类型"><el-select v-model="form.triggerType" style="width:100%"><el-option label="MANUAL" value="MANUAL" /><el-option label="CRON" value="CRON" /><el-option label="EVENT" value="EVENT" /></el-select></el-form-item>
        <el-form-item label="状态"><el-select v-model="form.status" style="width:100%"><el-option label="启用" :value="1" /><el-option label="禁用" :value="0" /></el-select></el-form-item>
        <el-form-item label="描述"><el-input v-model="form.description" type="textarea" :rows="3" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="dialogVisible=false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存</el-button></template>
    </el-dialog>

    <el-dialog v-model="reportVisible" title="执行报告与修复记录" width="680px">
      <pre class="box">{{ reportText || '无报告' }}</pre>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Search, Refresh, Plus } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import {
  autoTestTaskPage, addAutoTestTask, updateAutoTestTask, deleteAutoTestTask, toggleAutoTestStatus,
  createAutoTestRun, autoTestRunPage, getAutoTestReportByRun, listAutoTestFixRecords
} from '@/api/modules/test'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'TestAuto' })

function errText(e: any, fallback: string): string {
  return e?.response?.data?.msg || e?.message || fallback
}

const activeTab = ref('tasks')
const taskLoading = ref(false)
const tasksError = ref('')
const tasks = ref<any[]>([])
const taskTotal = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, taskName: '', status: '' })

const runLoading = ref(false)
const runsError = ref('')
const runs = ref<any[]>([])
const runTotal = ref(0)
const runQuery = reactive({ pageNum: 1, pageSize: 15, taskId: '', status: '' })

const dialogVisible = ref(false)
const editing = ref(false)
const saving = ref(false)
const form = reactive<any>({ taskId: undefined, taskName: '', triggerType: 'MANUAL', status: 1, description: '' })

const reportVisible = ref(false)
const reportText = ref('')

async function loadTasks() {
  taskLoading.value = true
  tasksError.value = ''
  try { const r = await autoTestTaskPage({ pageNum: query.pageNum, pageSize: query.pageSize, taskName: query.taskName || undefined, status: query.status === '' ? undefined : query.status }); const d = (r as any)?.data?.data; tasks.value = d?.records || []; taskTotal.value = d?.total ?? tasks.value.length } catch (e) {
    tasks.value = []
    taskTotal.value = 0
    tasksError.value = errText(e, '自测任务加载失败')
  } finally { taskLoading.value = false }
}
function resetTasks() { query.taskName = ''; query.status = ''; loadTasks() }
function openAdd() { editing.value = false; Object.assign(form, { taskId: undefined, taskName: '', triggerType: 'MANUAL', status: 1, description: '' }); dialogVisible.value = true }
function openEdit(row: any) { editing.value = true; Object.assign(form, { ...row }); dialogVisible.value = true }
async function save() {
  if (!form.taskName) { ElMessage.warning('请输入任务名称'); return }
  saving.value = true
  try { if (editing.value) await updateAutoTestTask(form); else await addAutoTestTask(form); ElMessage.success('已保存'); dialogVisible.value = false; await loadTasks() } catch (e) { ElMessage.error(errText(e, '保存失败')) } finally { saving.value = false }
}
async function toggle(row: any) { try { await toggleAutoTestStatus(row.taskId); ElMessage.success('已切换'); await loadTasks() } catch (e) { ElMessage.error(errText(e, '切换状态失败')) } }
async function run(row: any) { try { await createAutoTestRun(row.taskId); ElMessage.success('已创建执行记录'); loadRuns() } catch (e) { ElMessage.error(errText(e, '执行失败')) } }
async function remove(row: any) { try { await deleteAutoTestTask(row.taskId); ElMessage.success('已删除'); await loadTasks() } catch (e) { ElMessage.error(errText(e, '删除失败')) } }

async function loadRuns() {
  runLoading.value = true
  runsError.value = ''
  try { const r = await autoTestRunPage({ pageNum: runQuery.pageNum, pageSize: runQuery.pageSize, taskId: runQuery.taskId ? Number(runQuery.taskId) : undefined, status: runQuery.status || undefined }); const d = (r as any)?.data?.data; runs.value = d?.records || []; runTotal.value = d?.total ?? runs.value.length } catch (e) {
    runs.value = []
    runTotal.value = 0
    runsError.value = errText(e, '执行记录加载失败')
  } finally { runLoading.value = false }
}
async function viewReport(row: any) {
  reportText.value = ''
  try {
    const [rep, fix] = await Promise.all([getAutoTestReportByRun(row.runId), listAutoTestFixRecords(row.runId)])
    reportText.value = JSON.stringify({ report: (rep as any)?.data?.data, fixRecords: (fix as any)?.data?.data }, null, 2)
  } catch (e) { reportText.value = '加载失败：' + errText(e, '未知错误') }
  reportVisible.value = true
}
onMounted(() => { loadTasks(); loadRuns() })
</script>

<style scoped>
.auto-test-page { padding: 20px; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
.box { background: var(--el-fill-color-light); padding: 12px; border-radius: var(--kk-radius-xs); font-size: var(--kk-font-size-sm); max-height: 420px; overflow: auto; white-space: pre-wrap; }
</style>
