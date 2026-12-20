<template>
  <div class="test-case-page">
    <TitleArea title="测试用例" subtitle="自测用例（任务）编排与管理（SysAutoTestController）" />

    <el-card shadow="never">
      <div class="filters">
        <el-input v-model="query.taskName" placeholder="任务名称" clearable style="width:160px" @keyup.enter="load" />
        <el-select v-model="query.status" placeholder="状态" clearable style="width:120px">
          <el-option label="启用" :value="1" /><el-option label="禁用" :value="0" />
        </el-select>
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
        <el-button :icon="Refresh" @click="reset">重置</el-button>
        <el-button type="success" :icon="Plus" @click="openAdd">新增用例</el-button>
      </div>

      <StateBlock v-if="loadError" type="error" :title="`测试用例加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="taskId" label="ID" width="80" />
        <el-table-column prop="taskName" label="用例名称" min-width="180" />
        <el-table-column prop="triggerType" label="触发类型" width="120" />
        <el-table-column prop="status" label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.status === 1 ? 'success' : 'info'" size="small">{{ row.status === 1 ? '启用' : '禁用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="description" label="描述" min-width="200" show-overflow-tooltip />
        <el-table-column prop="createTime" label="创建时间" width="160" />
        <el-table-column label="操作" width="230" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-button link type="warning" size="small" @click="toggle(row)">启停</el-button>
            <el-button link type="success" size="small" @click="run(row)">执行</el-button>
            <el-popconfirm title="确认删除？" @confirm="remove(row)">
              <template #reference><el-button link type="danger" size="small">删除</el-button></template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
      </template>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑用例' : '新增用例'" width="520px" append-to-body>
      <el-form :model="form" label-width="90px">
        <el-form-item label="用例名称" required><el-input v-model="form.taskName" /></el-form-item>
        <el-form-item label="触发类型">
          <el-select v-model="form.triggerType" style="width:100%">
            <el-option label="MANUAL" value="MANUAL" /><el-option label="CRON" value="CRON" /><el-option label="EVENT" value="EVENT" />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="form.status" style="width:100%">
            <el-option label="启用" :value="1" /><el-option label="禁用" :value="0" />
          </el-select>
        </el-form-item>
        <el-form-item label="描述"><el-input v-model="form.description" type="textarea" :rows="3" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible=false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Search, Refresh, Plus } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import {
  autoTestTaskPage, addAutoTestTask, updateAutoTestTask, deleteAutoTestTask, toggleAutoTestStatus, createAutoTestRun
} from '@/api/modules/test'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'TestCaseIndex' })

function errText(e: any, fallback: string): string {
  return e?.response?.data?.msg || e?.message || fallback
}

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, taskName: '', status: '' as number | string })

const dialogVisible = ref(false)
const editing = ref(false)
const saving = ref(false)
const form = reactive<any>({ taskId: undefined, taskName: '', triggerType: 'MANUAL', status: 1, description: '' })

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const r = await autoTestTaskPage({ pageNum: query.pageNum, pageSize: query.pageSize, taskName: query.taskName || undefined, status: query.status === '' ? undefined : query.status })
    const d = (r as any)?.data?.data
    list.value = d?.records || []
    total.value = d?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = errText(e, '测试用例加载失败')
  } finally { loading.value = false }
}
function reset() { query.taskName = ''; query.status = ''; load() }
function openAdd() {
  editing.value = false
  Object.assign(form, { taskId: undefined, taskName: '', triggerType: 'MANUAL', status: 1, description: '' })
  dialogVisible.value = true
}
function openEdit(row: any) {
  editing.value = true
  Object.assign(form, { ...row })
  dialogVisible.value = true
}
async function save() {
  if (!form.taskName) { ElMessage.warning('请输入用例名称'); return }
  saving.value = true
  try {
    if (editing.value) await updateAutoTestTask(form)
    else await addAutoTestTask(form)
    ElMessage.success('已保存'); dialogVisible.value = false; await load()
  } catch (e) { ElMessage.error(errText(e, '保存失败')) } finally { saving.value = false }
}
async function toggle(row: any) {
  try { await toggleAutoTestStatus(row.taskId); ElMessage.success('已切换'); await load() } catch (e) { ElMessage.error(errText(e, '切换状态失败')) }
}
async function run(row: any) {
  try { await createAutoTestRun(row.taskId); ElMessage.success('已创建执行记录') } catch (e) { ElMessage.error(errText(e, '执行失败')) }
}
async function remove(row: any) {
  try { await deleteAutoTestTask(row.taskId); ElMessage.success('已删除'); await load() } catch (e) { ElMessage.error(errText(e, '删除失败')) }
}

onMounted(load)
</script>

<style scoped>
.test-case-page { padding: 20px; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
</style>
