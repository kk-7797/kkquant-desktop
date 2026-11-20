<template>
  <div class="report-list-container">
    <el-card shadow="never">
      <template #header>
        <div class="card-header">
          <span>研报管理</span>
          <el-button type="primary" size="small" @click="handleCreate">新建研报</el-button>
        </div>
      </template>
      <el-form inline>
        <el-form-item label="状态">
          <el-select v-model="filterStatus" placeholder="全部" clearable style="width: 150px" @change="loadList" aria-label="全部">
            <el-option label="草稿" value="DRAFT" />
            <el-option label="待审" value="PENDING" />
            <el-option label="审批中" value="APPROVING" />
            <el-option label="已发布" value="PUBLISHED" />
            <el-option label="已驳回" value="REJECTED" />
            <el-option label="已归档" value="ARCHIVED" />
          </el-select>
        </el-form-item>
      </el-form>
      <el-table :data="reportList" v-loading="loading" border stripe>
        <el-table-column type="index" label="序号" width="60" />
        <el-table-column prop="title" label="标题" min-width="200" />
        <el-table-column prop="reportType" label="类型" width="120" />
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="getStatusType(row.status)">{{ getStatusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="currentVersionNo" label="版本" width="80" />
        <el-table-column prop="createTime" label="创建时间" width="180" />
        <el-table-column label="操作" min-width="200" fixed="right">
          <template #default="{ row }">
            <el-button size="small" @click="handleView(row)">查看</el-button>
            <el-button size="small" type="primary" v-if="row.status === 'DRAFT'" @click="handleEdit(row)">编辑</el-button>
            <el-button size="small" type="success" v-if="row.status === 'DRAFT'" @click="handleSubmit(row)">提交</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { listReports, submitReport } from '@/api/modules/quant-report'
import type { ResearchReport } from '@/api/modules/quant-report'

const router = useRouter()
const loading = ref(false)
const reportList = ref<ResearchReport[]>([])
const filterStatus = ref('')

const loadList = async () => {
  loading.value = true
  try {
    const res = await listReports({ status: filterStatus.value, pageNum: 1, pageSize: 20 })
    reportList.value = res.data?.data || res.data || []
  } catch (e) {
    ElMessage.error('加载研报列表失败')
  } finally {
    loading.value = false
  }
}

const handleCreate = () => {
  router.push('/quant/report/edit')
}

const handleView = (row: ResearchReport) => {
  router.push(`/quant/report/detail/${row.reportId}`)
}

const handleEdit = (row: ResearchReport) => {
  router.push(`/quant/report/edit/${row.reportId}`)
}

const handleSubmit = async (row: ResearchReport) => {
  try {
    await ElMessageBox.confirm('确认提交审批？', '提示')
    await submitReport(row.reportId!)
    ElMessage.success('提交成功')
    loadList()
  } catch (e) {
    // cancelled
  }
}

const getStatusType = (status: string): 'primary' | 'success' | 'warning' | 'info' | 'danger' => {
  const map: Record<string, 'primary' | 'success' | 'warning' | 'info' | 'danger'> = {
    DRAFT: 'info',
    PENDING: 'warning',
    APPROVING: 'warning',
    PUBLISHED: 'success',
    REJECTED: 'danger',
    ARCHIVED: 'info'
  }
  return map[status] || 'info'
}

const getStatusLabel = (status: string) => {
  const map: Record<string, string> = {
    DRAFT: '草稿',
    PENDING: '待审',
    APPROVING: '审批中',
    PUBLISHED: '已发布',
    REJECTED: '已驳回',
    ARCHIVED: '已归档'
  }
  return map[status] || status
}

onMounted(() => {
  loadList()
})
</script>

<style scoped lang="scss">
.report-list-container {
  padding: 16px;

  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
}
</style>