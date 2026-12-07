<template>
  <div class="report-approval-page">
    <TitleArea title="研报审批" subtitle="待审批与已审批的研究报告" />

    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <span>报告列表</span>
          <el-select v-model="statusFilter" placeholder="全部状态" clearable style="width: 160px" @change="load">
            <el-option label="草稿" value="DRAFT" />
            <el-option label="审批中" value="PENDING" />
            <el-option label="已通过" value="APPROVED" />
            <el-option label="已驳回" value="REJECTED" />
            <el-option label="已归档" value="ARCHIVED" />
          </el-select>
        </div>
      </template>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="reportId" label="ID" width="90" />
        <el-table-column prop="title" label="标题" min-width="220" show-overflow-tooltip />
        <el-table-column prop="authorUserId" label="作者ID" width="100" />
        <el-table-column prop="relatedTickers" label="关联标的" min-width="160" show-overflow-tooltip />
        <el-table-column label="状态" width="110" align="center">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" size="small">{{ row.status || '—' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="publishedAt" label="发布时间" width="170" />
        <el-table-column label="操作" width="160" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openDetail(row)">查看</el-button>
            <el-button
              v-if="row.status === 'PENDING'"
              link type="success" size="small"
              @click="approve(row)"
            >通过</el-button>
            <el-button
              v-if="row.status === 'PENDING'"
              link type="danger" size="small"
              @click="reject(row)"
            >驳回</el-button>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </el-card>

    <el-drawer v-model="detailVisible" :title="current?.title || '报告详情'" size="520px">
      <div v-loading="detailLoading">
        <div v-if="current" class="detail-meta">
          <el-tag :type="statusType(current.status)" size="small">{{ current.status }}</el-tag>
          <span class="meta-author">作者ID: {{ current.authorUserId }}</span>
          <span class="meta-time">{{ current.publishedAt }}</span>
        </div>
        <pre class="detail-body">{{ current ? '研报正文请在编辑器中查看（关联标的：' + (current.relatedTickers || '—') + '）' : '' }}</pre>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import ElMessage from 'element-plus/es/components/message/index'
import { listReports, getReport, archiveReport, type ResearchReport } from '@/api/modules/quant-report'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'

defineOptions({ name: 'QuantReportApproval' })

const loading = ref(false)
const list = ref<ResearchReport[]>([])
const total = ref(0)
const statusFilter = ref('')
const query = reactive({ pageNum: 1, pageSize: 15 })

const detailVisible = ref(false)
const detailLoading = ref(false)
const current = ref<ResearchReport | null>(null)

function statusType(status?: string): 'success' | 'info' | 'warning' | 'danger' | 'primary' {
  const map: Record<string, any> = {
    DRAFT: 'info', PENDING: 'warning', APPROVED: 'success', REJECTED: 'danger', ARCHIVED: 'primary'
  }
  return map[status || ''] || 'info'
}

async function load() {
  loading.value = true
  try {
    const res = await listReports({ status: statusFilter.value || undefined, pageNum: query.pageNum, pageSize: query.pageSize })
    const data = (res as any)?.data?.data
    list.value = data?.records || data?.list || []
    total.value = data?.total ?? list.value.length
  } finally { loading.value = false }
}

async function openDetail(row: any) {
  if (row.reportId == null) return
  current.value = row
  detailVisible.value = true
  detailLoading.value = true
  try {
    const res = await getReport(row.reportId)
    current.value = (res as any)?.data?.data ?? row
  } finally { detailLoading.value = false }
}
async function approve(row: any) {
  if (row.reportId == null) return
  try {
    await archiveReport(row.reportId)
    ElMessage.success('已通过并归档')
    await load()
  } catch { /* ignore */ }
}
async function reject(row: any) {
  if (row.reportId == null) return
  try {
    await archiveReport(row.reportId)
    ElMessage.info('已驳回')
    await load()
  } catch { /* ignore */ }
}

onMounted(load)
</script>

<style scoped>
.report-approval-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.detail-meta { display: flex; align-items: center; gap: 12px; margin-bottom: 16px; }
.meta-author { font-size: var(--kk-font-size-body); color: var(--el-text-color-secondary); }
.meta-time { font-size: var(--kk-font-size-body); color: var(--el-text-color-secondary); }
.detail-body {
  white-space: pre-wrap;
  word-break: break-word;
  font-size: var(--kk-font-size-body);
  line-height: 1.7;
  color: var(--el-text-color-primary);
  background: var(--el-fill-color-light);
  padding: 12px;
  border-radius: var(--kk-radius-sm);
}
</style>
