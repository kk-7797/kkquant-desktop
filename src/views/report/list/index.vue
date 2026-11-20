<template>
  <div class="report-page">
    <TitleArea title="报表管理" subtitle="报表定义维护、设计稿与数据集绑定、发布/停用" />

    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <span>报表列表</span>
          <el-button size="small" type="primary" :icon="Plus" @click="openAdd">新增报表</el-button>
        </div>
      </template>

      <div class="filters">
        <el-input v-model="query.name" placeholder="报表名称" clearable style="width: 180px" @keyup.enter="load" />
        <el-select v-model="query.category" placeholder="请选择分类" clearable style="width: 140px">
          <el-option v-for="opt in reportCategoryOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
        </el-select>
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
        <el-button :icon="Refresh" @click="reset">重置</el-button>
      </div>

      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="reportId" label="ID" width="80" />
        <el-table-column prop="code" label="编码" width="160" />
        <el-table-column prop="name" label="报表名称" min-width="180" show-overflow-tooltip />
        <el-table-column prop="category" label="分类" width="140" />
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === '1' ? 'success' : row.status === '2' ? 'info' : 'warning'" size="small">
              {{ statusText(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="createTime" label="创建时间" width="170" />
        <el-table-column label="操作" width="240" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-button v-if="row.status !== '1'" link type="success" size="small" @click="changeStatus(row, '1')">发布</el-button>
            <el-button v-if="row.status === '1'" link type="warning" size="small" @click="changeStatus(row, '2')">停用</el-button>
            <el-popconfirm title="确认删除该报表？" @confirm="remove(row)">
              <template #reference><el-button link type="danger" size="small">删除</el-button></template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑报表' : '新增报表'" width="560px">
      <el-form :model="form" label-width="90px">
        <el-form-item label="报表编码">
          <el-input v-model="form.code" placeholder="如 RPT_SALES_DAILY" />
        </el-form-item>
        <el-form-item label="报表名称" required>
          <el-input v-model="form.name" />
        </el-form-item>
        <el-form-item label="分类">
          <el-select v-model="form.category" placeholder="请选择分类" clearable>
            <el-option v-for="opt in reportCategoryOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="设计稿JSON">
          <el-input v-model="form.designJson" type="textarea" :rows="3" placeholder="luckysheet celldata 等" />
        </el-form-item>
        <el-form-item label="数据集绑定">
          <el-input v-model="form.datasetBindings" type="textarea" :rows="2" placeholder="JSON" />
        </el-form-item>
        <el-form-item label="查询参数">
          <el-input v-model="form.paramsJson" type="textarea" :rows="2" placeholder="JSON" />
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
import { Plus, Search, Refresh } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { ElMessageBox } from 'element-plus'
import { listReports, addReport, editReport, deleteReport, changeReportStatus } from '@/api/modules/report'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'

defineOptions({ name: 'ReportList' })

const reportCategoryOptions = [
  { label: '运营', value: '运营' },
  { label: '财务', value: '财务' },
  { label: '技术', value: '技术' },
  { label: '管理', value: '管理' },
  { label: '销售', value: '销售' },
  { label: '其他', value: '其他' }
]

function statusText(status: string) {
  return { '0': '草稿', '1': '已发布', '2': '已停用' }[status] || status
}

const loading = ref(false)
const list = ref<any[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, name: '', category: '' })

const dialogVisible = ref(false)
const editing = ref(false)
const saving = ref(false)
const form = reactive<any>({ reportId: undefined, code: '', name: '', category: '', designJson: '', datasetBindings: '', paramsJson: '' })

async function load() {
  loading.value = true
  try {
    const res = await listReports({ pageNum: query.pageNum, pageSize: query.pageSize, name: query.name || undefined, category: query.category || undefined })
    const data = (res as any)?.data?.data
    list.value = data?.records || []
    total.value = data?.total ?? list.value.length
  } finally { loading.value = false }
}
function reset() {
  query.name = ''; query.category = ''
  load()
}
function openAdd() {
  editing.value = false
  Object.assign(form, { reportId: undefined, code: '', name: '', category: '', designJson: '', datasetBindings: '', paramsJson: '' })
  dialogVisible.value = true
}
function openEdit(row: any) {
  editing.value = true
  Object.assign(form, { ...row })
  dialogVisible.value = true
}
async function save() {
  if (!form.name) { ElMessage.warning('请输入报表名称'); return }
  saving.value = true
  try {
    if (editing.value) await editReport(form)
    else await addReport(form)
    ElMessage.success('已保存')
    dialogVisible.value = false
    await load()
  } finally { saving.value = false }
}
async function changeStatus(row: any, status: string) {
  try {
    await changeReportStatus(row.reportId, status)
    ElMessage.success(status === '1' ? '已发布' : '已停用')
    await load()
  } catch { /* ignore */ }
}
async function remove(row: any) {
  try {
    await deleteReport(row.reportId)
    ElMessage.success('已删除')
    await load()
  } catch { /* ignore */ }
}
onMounted(load)
</script>

<style scoped>
.report-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
</style>
