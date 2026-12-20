<template>
  <div class="task-def-page">
    <TitleArea title="任务定义" subtitle="批处理任务定义（供流程编排引用，与 sys_job 调度分离）" />

    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <span>任务定义列表</span>
          <el-button size="small" type="primary" :icon="Plus" @click="openAdd">新增定义</el-button>
        </div>
      </template>

      <div class="filters">
        <el-input v-model="query.taskName" placeholder="任务名称" clearable style="width:160px" @keyup.enter="load" />
        <el-select v-model="query.taskType" placeholder="任务类型" clearable style="width:140px" @change="load">
          <el-option v-for="opt in taskTypeOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
        </el-select>
        <el-select v-model="query.status" placeholder="状态" clearable style="width:120px">
          <el-option label="启用" value="ENABLED" /><el-option label="禁用" value="DISABLED" />
        </el-select>
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
        <el-button :icon="Refresh" @click="reset">重置</el-button>
      </div>

      <StateBlock v-if="loadError" type="error" :title="`任务定义加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="taskId" label="ID" width="80" />
        <el-table-column prop="taskName" label="任务名称" min-width="160" show-overflow-tooltip />
        <el-table-column prop="taskType" label="类型" width="120" />
        <el-table-column prop="description" label="描述" min-width="160" show-overflow-tooltip />
        <el-table-column prop="status" label="状态" width="90">
          <template #default="{ row }"><el-tag :type="row.status === 'ENABLED' ? 'success' : 'info'" size="small">{{ row.status === 'ENABLED' ? '启用' : '禁用' }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="createTime" label="创建时间" width="160" />
        <el-table-column label="操作" width="180" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-popconfirm title="确认删除该任务定义？" @confirm="remove(row)">
              <template #reference><el-button link type="danger" size="small">删除</el-button></template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
      </template>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑任务定义' : '新增任务定义'" width="560px">
      <el-form :model="form" label-width="90px">
        <el-form-item label="任务名称" required><el-input v-model="form.taskName" /></el-form-item>
        <el-form-item label="任务类型"><el-select v-model="form.taskType" placeholder="请选择任务类型" clearable><el-option v-for="opt in taskTypeOptions" :key="opt.value" :label="opt.label" :value="opt.value" /></el-select></el-form-item>
        <el-form-item label="描述"><el-input v-model="form.description" type="textarea" :rows="2" /></el-form-item>
        <el-form-item label="配置(JSON)"><el-input v-model="form.configJson" type="textarea" :rows="4" placeholder="{...}" /></el-form-item>
        <el-form-item label="状态">
          <el-select v-model="form.status" style="width:100%"><el-option label="启用" value="ENABLED" /><el-option label="禁用" value="DISABLED" /></el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Search, Refresh, Plus } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { getTaskDefinitionPage, addTaskDefinition, updateTaskDefinition, deleteTaskDefinition } from '@/api/modules/scheduler'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'SchedulerTask' })

function errText(e: any, fallback: string): string {
  return e?.response?.data?.msg || e?.message || fallback
}

const taskTypeOptions = [
  { label: 'Java任务', value: 'JAVA' },
  { label: 'HTTP任务', value: 'HTTP' },
  { label: '脚本任务', value: 'SCRIPT' }
]

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, taskName: '', taskType: '', status: '' })
const dialogVisible = ref(false)
const editing = ref(false)
const saving = ref(false)
const form = reactive<any>({ taskId: undefined, taskName: '', taskType: '', description: '', configJson: '', status: 'ENABLED' })

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getTaskDefinitionPage({ pageNum: query.pageNum, pageSize: query.pageSize, taskName: query.taskName || undefined, taskType: query.taskType || undefined, status: query.status || undefined })
    const data = (res as any)?.data?.data
    list.value = data?.records || []
    total.value = data?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = errText(e, '任务定义加载失败')
  } finally { loading.value = false }
}
function reset() { query.taskName = ''; query.taskType = ''; query.status = ''; load() }
function openAdd() { editing.value = false; Object.assign(form, { taskId: undefined, taskName: '', taskType: '', description: '', configJson: '', status: 'ENABLED' }); dialogVisible.value = true }
function openEdit(row: any) { editing.value = true; Object.assign(form, { ...row }); dialogVisible.value = true }
async function save() {
  if (!form.taskName) { ElMessage.warning('请输入任务名称'); return }
  saving.value = true
  try { if (editing.value) await updateTaskDefinition(form); else await addTaskDefinition(form); ElMessage.success('已保存'); dialogVisible.value = false; await load() } catch (e) { ElMessage.error(errText(e, '保存失败')) } finally { saving.value = false }
}
async function remove(row: any) { try { await deleteTaskDefinition(row.taskId); ElMessage.success('已删除'); await load() } catch (e) { ElMessage.error(errText(e, '删除失败')) } }
onMounted(load)
</script>

<style scoped>
.task-def-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
</style>
