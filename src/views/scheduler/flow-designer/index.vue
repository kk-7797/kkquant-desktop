<template>
  <div class="task-flow-page">
    <TitleArea title="任务流设计" subtitle="任务流程编排（草稿/发布/下线）、启停与手动触发执行" />

    <el-card shadow="never">
      <el-tabs v-model="activeTab">
        <el-tab-pane label="任务流列表" name="flows">
          <div class="filters">
            <el-input v-model="query.flowName" placeholder="流程名称" clearable style="width:180px" @keyup.enter="loadFlows" />
            <el-button type="primary" :icon="Search" @click="loadFlows">查询</el-button>
            <el-button :icon="Refresh" @click="resetFlows">重置</el-button>
            <el-button type="success" :icon="Plus" @click="openAdd">新增流程</el-button>
          </div>

          <StateBlock v-if="flowsError" type="error" :title="`任务流加载失败：${flowsError}`">
            <el-button type="primary" @click="loadFlows">重试</el-button>
          </StateBlock>
          <template v-else>
          <DataTable :data="flows" :loading="loading" stripe @refresh="loadFlows">
            <el-table-column prop="flowId" label="ID" width="80" />
            <el-table-column prop="flowName" label="流程名称" min-width="160" show-overflow-tooltip />
            <el-table-column prop="flowCode" label="编码" width="160" />
            <el-table-column prop="triggerType" label="触发方式" width="100">
              <template #default="{ row }"><el-tag size="small" type="info">{{ row.triggerType || 'MANUAL' }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="triggerMode" label="触发模式" width="100" />
            <el-table-column prop="status" label="状态" width="100">
              <template #default="{ row }"><el-tag :type="flowStatusType(row.status)" size="small">{{ flowStatusText(row.status) }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="isEnabled" label="启用" width="80">
              <template #default="{ row }"><el-tag :type="row.isEnabled === 1 ? 'success' : 'info'" size="small">{{ row.isEnabled === 1 ? '启用' : '禁用' }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="createTime" label="创建时间" width="160" />
            <el-table-column label="操作" width="320" align="center" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
                <el-button v-if="row.status !== 1" link type="success" size="small" @click="publish(row)">发布</el-button>
                <el-button v-if="row.status === 1" link type="warning" size="small" @click="offline(row)">下线</el-button>
                <el-button link :type="row.isEnabled === 1 ? 'warning' : 'success'" size="small" @click="toggleEnabled(row)">{{ row.isEnabled === 1 ? '禁用' : '启用' }}</el-button>
                <el-button link type="success" size="small" @click="trigger(row)">触发</el-button>
                <el-popconfirm title="确认删除该流程？" @confirm="remove(row)">
                  <template #reference><el-button link type="danger" size="small">删除</el-button></template>
                </el-popconfirm>
              </template>
            </el-table-column>
          </DataTable>
          <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="flowTotal" @change="loadFlows" />
          </template>
        </el-tab-pane>

        <el-tab-pane label="执行实例" name="instances">
          <div class="filters">
            <el-input-number v-model="filterFlowId" :min="0" placeholder="流程ID(可选)" style="width:160px" />
            <el-select v-model="instQuery.status" placeholder="状态" clearable style="width:140px">
              <el-option label="运行中" value="RUNNING" /><el-option label="成功" value="SUCCESS" />
              <el-option label="失败" value="FAIL" /><el-option label="已取消" value="CANCELED" />
            </el-select>
            <el-button type="primary" :icon="Search" @click="loadInstances">查询</el-button>
          </div>
          <StateBlock v-if="instError" type="error" :title="`执行实例加载失败：${instError}`">
            <el-button type="primary" @click="loadInstances">重试</el-button>
          </StateBlock>
          <template v-else>
          <DataTable :data="instances" :loading="instLoading" stripe @refresh="loadInstances">
            <el-table-column prop="instanceId" label="实例ID" width="90" />
            <el-table-column prop="flowId" label="流程ID" width="90" />
            <el-table-column prop="status" label="状态" width="100">
              <template #default="{ row }"><el-tag :type="instType(row.status)" size="small">{{ row.status }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="businessDate" label="业务日期" width="140" />
            <el-table-column prop="startTime" label="开始" width="160" />
            <el-table-column prop="endTime" label="结束" width="160" />
            <el-table-column label="操作" width="90" align="center">
              <template #default="{ row }"><el-button link type="primary" size="small" @click="viewInstance(row)">详情</el-button></template>
            </el-table-column>
          </DataTable>
          <pagination-bar v-model:current-page="instQuery.pageNum" v-model:page-size="instQuery.pageSize" :total="instTotal" @change="loadInstances" />
          </template>
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑任务流' : '新增任务流'" width="620px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="流程名称" required><el-input v-model="form.flowName" /></el-form-item>
        <el-form-item label="流程编码" required><el-input v-model="form.flowCode" placeholder="唯一编码" /></el-form-item>
        <el-form-item label="描述"><el-input v-model="form.description" type="textarea" :rows="2" /></el-form-item>
        <el-form-item label="触发方式">
          <el-select v-model="form.triggerType" style="width:100%"><el-option label="手动 MANUAL" value="MANUAL" /><el-option label="定时 TRIGGER" value="TRIGGER" /></el-select>
        </el-form-item>
        <el-form-item label="触发模式">
          <el-select v-model="form.triggerMode" style="width:100%"><el-option label="CRON（流级）" value="CRON" /><el-option label="TIMELINE（节点级）" value="TIMELINE" /></el-select>
        </el-form-item>
        <el-form-item label="Cron" v-if="form.triggerType === 'TRIGGER'"><el-input v-model="form.cronExpression" /></el-form-item>
        <el-form-item label="状态">
          <el-select v-model="form.status" style="width:100%"><el-option label="草稿" :value="0" /><el-option label="已发布" :value="1" /><el-option label="已下线" :value="2" /></el-select>
        </el-form-item>
        <el-form-item label="启用">
          <el-select v-model="form.isEnabled" style="width:100%"><el-option label="启用" :value="1" /><el-option label="禁用" :value="0" /></el-select>
        </el-form-item>
        <el-form-item label="流程配置(JSON)"><el-input v-model="form.flowConfig" type="textarea" :rows="3" placeholder="画布节点+连线 JSON" /></el-form-item>
        <el-form-item label="告警配置(JSON)"><el-input v-model="form.notifyConfig" type="textarea" :rows="2" placeholder="{channels,onFail,...}" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="instVisible" title="执行实例详情" width="640px">
      <pre class="detail">{{ instDetail || '无数据' }}</pre>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Search, Refresh, Plus } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import {
  getTaskFlowPage, addTaskFlow, updateTaskFlow, deleteTaskFlow, publishTaskFlow,
  offlineTaskFlow, changeTaskFlowEnabled, triggerTaskFlow, getTaskFlowInstancePage, getTaskFlowInstanceDetail
} from '@/api/modules/scheduler'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'SchedulerFlowDesigner' })

function errText(e: any, fallback: string): string {
  return e?.response?.data?.msg || e?.message || fallback
}

const activeTab = ref('flows')
const loading = ref(false)
const flowsError = ref('')
const flows = ref<any[]>([])
const flowTotal = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, flowName: '' })

const instLoading = ref(false)
const instError = ref('')
const instances = ref<any[]>([])
const instTotal = ref(0)
const filterFlowId = ref<number | undefined>(undefined)
const instQuery = reactive({ pageNum: 1, pageSize: 15, flowId: undefined as number | undefined, status: '' })

const dialogVisible = ref(false)
const editing = ref(false)
const saving = ref(false)
const form = reactive<any>({
  flowId: undefined, flowName: '', flowCode: '', description: '', flowConfig: '', notifyConfig: '',
  cronExpression: '', triggerType: 'MANUAL', triggerMode: 'CRON', status: 0, isEnabled: 1
})

const instVisible = ref(false)
const instDetail = ref('')

function flowStatusType(s: number) { return s === 1 ? 'success' : s === 2 ? 'info' : 'warning' }
function flowStatusText(s: number) { return s === 1 ? '已发布' : s === 2 ? '已下线' : '草稿' }
function instType(s: string) {
  if (s === 'SUCCESS') return 'success'
  if (s === 'FAIL' || s === 'TIMEOUT') return 'danger'
  if (s === 'RUNNING') return 'warning'
  return 'info'
}

async function loadFlows() {
  loading.value = true
  flowsError.value = ''
  try {
    const res = await getTaskFlowPage({ pageNum: query.pageNum, pageSize: query.pageSize, flowName: query.flowName || undefined })
    const data = (res as any)?.data?.data
    flows.value = data?.records || []
    flowTotal.value = data?.total ?? flows.value.length
  } catch (e) {
    flows.value = []
    flowTotal.value = 0
    flowsError.value = errText(e, '任务流加载失败')
  } finally { loading.value = false }
}
function resetFlows() { query.flowName = ''; loadFlows() }
async function loadInstances() {
  instQuery.flowId = filterFlowId.value || undefined
  instLoading.value = true
  instError.value = ''
  try {
    const res = await getTaskFlowInstancePage({ pageNum: instQuery.pageNum, pageSize: instQuery.pageSize, flowId: instQuery.flowId, status: instQuery.status || undefined })
    const data = (res as any)?.data?.data
    instances.value = data?.records || []
    instTotal.value = data?.total ?? instances.value.length
  } catch (e) {
    instances.value = []
    instTotal.value = 0
    instError.value = errText(e, '执行实例加载失败')
  } finally { instLoading.value = false }
}
function openAdd() { editing.value = false; Object.assign(form, { flowId: undefined, flowName: '', flowCode: '', description: '', flowConfig: '', notifyConfig: '', cronExpression: '', triggerType: 'MANUAL', triggerMode: 'CRON', status: 0, isEnabled: 1 }); dialogVisible.value = true }
function openEdit(row: any) { editing.value = true; Object.assign(form, { ...row }); dialogVisible.value = true }
async function save() {
  if (!form.flowName || !form.flowCode) { ElMessage.warning('请填写名称与编码'); return }
  saving.value = true
  try { if (editing.value) await updateTaskFlow(form); else await addTaskFlow(form); ElMessage.success('已保存'); dialogVisible.value = false; await loadFlows() } catch (e) { ElMessage.error(errText(e, '保存失败')) } finally { saving.value = false }
}
async function publish(row: any) { try { await publishTaskFlow(row.flowId); ElMessage.success('已发布'); await loadFlows() } catch (e) { ElMessage.error(errText(e, '发布失败')) } }
async function offline(row: any) { try { await offlineTaskFlow(row.flowId); ElMessage.success('已下线'); await loadFlows() } catch (e) { ElMessage.error(errText(e, '下线失败')) } }
async function toggleEnabled(row: any) {
  const next = row.isEnabled === 1 ? 0 : 1
  try { await changeTaskFlowEnabled(row.flowId, next); ElMessage.success('已更新'); await loadFlows() } catch (e) { ElMessage.error(errText(e, '启停失败')) }
}
async function trigger(row: any) {
  try {
    await triggerTaskFlow(row.flowId)
    ElMessage.success('已触发执行'); setTimeout(loadInstances, 500)
  } catch (e) { ElMessage.error(errText(e, '触发失败')) }
}
async function remove(row: any) { try { await deleteTaskFlow(row.flowId); ElMessage.success('已删除'); await loadFlows() } catch (e) { ElMessage.error(errText(e, '删除失败')) } }
async function viewInstance(row: any) {
  try {
    const res = await getTaskFlowInstanceDetail(row.instanceId)
    instDetail.value = JSON.stringify((res as any)?.data?.data || row, null, 2)
    instVisible.value = true
  } catch (e) { instDetail.value = JSON.stringify(row, null, 2); instVisible.value = true; ElMessage.error('实例详情加载失败：' + errText(e, '未知错误')) }
}

onMounted(() => { loadFlows(); loadInstances() })
</script>

<style scoped>
.task-flow-page { padding: 20px; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
.detail { max-height: 420px; overflow: auto; background: var(--el-fill-color-light); padding: 12px; border-radius: var(--kk-radius-xs); font-size: var(--kk-font-size-sm); white-space: pre-wrap; }
</style>
