<template>
  <div class="report-page">
    <PageHeader title="报表管理" description="报表定义维护、设计稿与数据集绑定、发布/停用" />

    <PageCard>
      <template #actions>
        <el-button size="small" type="primary" :icon="Plus" @click="openAdd">新增报表</el-button>
      </template>

      <FilterBar :model="{ name: query.name, category: query.category }" @search="load" @reset="reset">
        <el-form-item label="报表名称">
          <el-input v-model="query.name" placeholder="报表名称" clearable style="width: 180px" />
        </el-form-item>
        <el-form-item label="分类">
          <el-select v-model="query.category" placeholder="请选择分类" clearable style="width: 140px">
            <el-option v-for="opt in reportCategoryOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
      </FilterBar>

      <StateBlock v-if="loadError" type="error" :title="`报表列表加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="reportId" label="ID" width="80" />
        <el-table-column prop="code" label="编码" width="160" />
        <el-table-column prop="name" label="报表名称" min-width="180" show-overflow-tooltip />
        <el-table-column prop="category" label="分类" width="140" />
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <StatusTag :status="String(row.status)" :map="REPORT_STATUS_MAP" />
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
      <PaginationBar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
      </template>
    </PageCard>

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
import { Plus } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { listReports, addReport, editReport, deleteReport, changeReportStatus } from '@/api/modules/report'
import type { RptReportForm } from '@/api/modules/report'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import FilterBar from '@/components/business/FilterBar.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { unwrapApi } from '@/utils/api-response'

defineOptions({ name: 'ReportList' })

interface ReportRow {
  reportId?: number
  code?: string
  name?: string
  category?: string
  status?: string
  createTime?: string
}
interface ReportPage {
  records?: ReportRow[]
  list?: ReportRow[]
  total?: number
}

const reportCategoryOptions = [
  { label: '运营', value: '运营' },
  { label: '财务', value: '财务' },
  { label: '技术', value: '技术' },
  { label: '管理', value: '管理' },
  { label: '销售', value: '销售' },
  { label: '其他', value: '其他' }
]

const REPORT_STATUS_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  '0': { text: '草稿', tone: 'muted' },
  '1': { text: '已发布', tone: 'ok' },
  '2': { text: '已停用', tone: 'muted' },
}

const loading = ref(false)
const loadError = ref('')
const list = ref<ReportRow[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, name: '', category: '' })

const dialogVisible = ref(false)
const editing = ref(false)
const saving = ref(false)
const form = reactive<RptReportForm>({ reportId: undefined, code: '', name: '', category: '', designJson: '', datasetBindings: '', paramsJson: '' })

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  const resp = (e as { response?: { data?: { msg?: string } } })?.response?.data
  if (resp?.msg) return resp.msg
  if (typeof e === 'string' && e) return e
  return fallback
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await listReports({ pageNum: query.pageNum, pageSize: query.pageSize, name: query.name || undefined, category: query.category || undefined })
    const data = unwrapApi<ReportPage>(res)
    list.value = data?.records || data?.list || []
    total.value = data?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = errTextOf(e, '未知错误')
  } finally {
    loading.value = false
  }
}
function reset() {
  query.name = ''
  query.category = ''
  load()
}
function openAdd() {
  editing.value = false
  Object.assign(form, { reportId: undefined, code: '', name: '', category: '', designJson: '', datasetBindings: '', paramsJson: '' })
  dialogVisible.value = true
}
function openEdit(row: unknown) {
  editing.value = true
  Object.assign(form, { ...(row as ReportRow) })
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
  } catch (e) {
    ElMessage.error('保存失败：' + errTextOf(e, '未知错误'))
  } finally {
    saving.value = false
  }
}
async function changeStatus(row: unknown, status: string) {
  const r = row as ReportRow
  try {
    await changeReportStatus(r.reportId!, status)
    ElMessage.success(status === '1' ? '已发布' : '已停用')
    await load()
  } catch (e) {
    ElMessage.error('状态更新失败：' + errTextOf(e, '未知错误'))
  }
}
async function remove(row: unknown) {
  const r = row as ReportRow
  try {
    await deleteReport(r.reportId!)
    ElMessage.success('已删除')
    await load()
  } catch (e) {
    ElMessage.error('删除失败：' + errTextOf(e, '未知错误'))
  }
}
onMounted(load)
</script>

<style scoped>
.report-page { padding: 20px; }
</style>
