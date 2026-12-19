<template>
  <div class="report-list-container">
    <PageHeader title="研报管理" description="研报草稿、提交审批、发布与归档列表。">
      <template #actions>
        <el-button type="primary" size="small" @click="handleCreate">新建研报</el-button>
      </template>
    </PageHeader>

    <PageCard>
      <FilterBar :model="{ filterStatus }">
        <el-form-item label="状态">
          <el-select v-model="filterStatus" placeholder="全部" clearable style="width: 150px" @change="loadList" aria-label="状态">
            <el-option label="草稿" value="DRAFT" />
            <el-option label="待审" value="PENDING" />
            <el-option label="审批中" value="APPROVING" />
            <el-option label="已发布" value="PUBLISHED" />
            <el-option label="已驳回" value="REJECTED" />
            <el-option label="已归档" value="ARCHIVED" />
          </el-select>
        </el-form-item>
      </FilterBar>

      <DataTable :data="reportList" :loading="loading" :density="density" border stripe>
        <template #toolbar>
          <TablePrefsControl
            :columns="TABLE_COLUMNS"
            :hidden="[...hidden]"
            :density="density"
            @toggle="toggleHidden"
            @update:density="setDensity"
            @reset="handleResetPrefs"
          />
        </template>
        <el-table-column type="index" label="序号" width="60" />
        <el-table-column prop="title" label="标题" min-width="200" show-overflow-tooltip />
        <el-table-column v-if="!isHidden('reportType')" prop="reportType" label="类型" width="120" />
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <StatusTag :status="row.status" :map="REPORT_STATUS_MAP" />
          </template>
        </el-table-column>
        <el-table-column v-if="!isHidden('currentVersionNo')" prop="currentVersionNo" label="版本" width="80" align="center" />
        <el-table-column v-if="!isHidden('publishedAt')" prop="publishedAt" label="发布时间" width="180" />
        <el-table-column label="操作" min-width="200" fixed="right">
          <template #default="{ row }">
            <el-button size="small" @click="handleView(row)">查看</el-button>
            <el-button size="small" type="primary" v-if="(row as ResearchReport).status === 'DRAFT' || (row as ResearchReport).status === 'REJECTED'" @click="handleEdit(row)">
              {{ (row as ResearchReport).status === 'REJECTED' ? '修改重提' : '编辑' }}
            </el-button>
            <el-button size="small" type="success" v-if="(row as ResearchReport).status === 'DRAFT'" @click="handleSubmit(row)">提交</el-button>
          </template>
        </el-table-column>
      </DataTable>
    </PageCard>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { listReports, submitReport } from '@/api/modules/quant-report'
import type { ResearchReport } from '@/api/modules/quant-report'
import PageHeader from '@/components/business/PageHeader.vue'
import FilterBar from '@/components/business/FilterBar.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import TablePrefsControl from '@/components/business/TablePrefsControl.vue'
import { useTablePrefs } from '@/composables/useTablePrefs'
import { unwrapApi } from '@/utils/api-response'

const router = useRouter()
const loading = ref(false)
const reportList = ref<ResearchReport[]>([])
const filterStatus = ref('')

const TABLE_COLUMNS = [
  { key: 'reportType', label: '类型' },
  { key: 'currentVersionNo', label: '版本' },
  { key: 'publishedAt', label: '发布时间' },
]
const { density, hidden, isHidden, toggleHidden, setDensity, saveFilter, filter, reset: resetTablePrefs } = useTablePrefs('quant.report')

const REPORT_STATUS_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  DRAFT: { text: '草稿', tone: 'muted' },
  PENDING: { text: '待审', tone: 'warn' },
  APPROVING: { text: '审批中', tone: 'warn' },
  PUBLISHED: { text: '已发布', tone: 'ok' },
  REJECTED: { text: '已驳回', tone: 'error' },
  ARCHIVED: { text: '已归档', tone: 'muted' },
}

const loadList = async () => {
  saveFilter({ status: filterStatus.value || '' })
  loading.value = true
  try {
    const res = await listReports({ status: filterStatus.value || undefined, pageNum: 1, pageSize: 20 })
    reportList.value = unwrapApi<ResearchReport[]>(res) || []
  } catch (e) {
    reportList.value = []
    ElMessage.error(e instanceof Error && e.message ? e.message : '加载研报列表失败')
  } finally {
    loading.value = false
  }
}

const handleCreate = () => {
  router.push('/quant/report/edit')
}

const handleView = (row: unknown) => {
  const r = row as ResearchReport
  if (r.reportId != null) router.push(`/quant/report/detail/${r.reportId}`)
}

const handleEdit = (row: unknown) => {
  const r = row as ResearchReport
  if (r.reportId != null) router.push(`/quant/report/edit/${r.reportId}`)
}

const handleSubmit = async (row: unknown) => {
  const r = row as ResearchReport
  try {
    await ElMessageBox.confirm('确认提交审批？', '提示')
    if (r.reportId == null) return
    await submitReport(r.reportId)
    ElMessage.success('提交成功')
    loadList()
  } catch (e) {
    // 取消确认不提示；其余失败给出可读信息
    if (e !== 'cancel' && e !== 'close') {
      ElMessage.error(e instanceof Error && e.message ? e.message : '提交失败')
    }
  }
}

function handleResetPrefs() {
  resetTablePrefs()
  filterStatus.value = ''
  loadList()
}

onMounted(() => {
  if (typeof filter.value.status === 'string') filterStatus.value = filter.value.status
  loadList()
})
</script>

<style scoped lang="scss">
.report-list-container {
  padding: 16px;
}
</style>
