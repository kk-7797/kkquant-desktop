<template>
  <div class="report-approval-page">
    <PageHeader title="研报审批" description="查看研报审批状态与正文；审批结论（通过/驳回）由审批流引擎在待办中处理，本页不改写审批状态。" />

    <PageCard>
      <el-alert
        class="approval-scope-tip"
        type="info"
        :closable="false"
        show-icon
        title="本页仅提供审批状态查询：提交审批在「研报管理」中发起，结论由对应审批流任务回写，避免绕过审批流直接改状态。"
      />
      <FilterBar :model="{ statusFilter }">
        <el-form-item label="状态">
          <el-select v-model="statusFilter" placeholder="全部状态" clearable style="width: 160px" @change="load">
            <el-option label="草稿" value="DRAFT" />
            <el-option label="待审" value="PENDING" />
            <el-option label="审批中" value="APPROVING" />
            <el-option label="已发布" value="PUBLISHED" />
            <el-option label="已驳回" value="REJECTED" />
            <el-option label="已归档" value="ARCHIVED" />
          </el-select>
        </el-form-item>
      </FilterBar>

      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="reportId" label="ID" width="90" />
        <el-table-column prop="title" label="标题" min-width="220" show-overflow-tooltip />
        <el-table-column prop="authorUserId" label="作者ID" width="100" />
        <el-table-column prop="relatedTickers" label="关联标的" min-width="160" show-overflow-tooltip />
        <el-table-column label="状态" width="110" align="center">
          <template #default="{ row }">
            <StatusTag :status="row.status" :map="APPROVAL_STATUS_MAP" />
          </template>
        </el-table-column>
        <el-table-column prop="publishedAt" label="发布时间" width="170" />
        <el-table-column label="操作" width="100" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openDetail(row)">查看</el-button>
          </template>
        </el-table-column>
      </DataTable>
      <PaginationBar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </PageCard>

    <el-drawer v-model="detailVisible" :title="current?.title || '报告详情'" size="560px">
      <div v-loading="detailLoading">
        <div v-if="current" class="detail-meta">
          <StatusTag :status="current.status" :map="APPROVAL_STATUS_MAP" />
          <span class="meta-author">作者ID: {{ current.authorUserId ?? '—' }}</span>
          <span class="meta-time">{{ current.publishedAt || '—' }}</span>
        </div>
        <pre class="detail-body">{{ detailBody }}</pre>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, reactive, onMounted } from 'vue'
import ElMessage from 'element-plus/es/components/message/index'
import { listReports, getReport, type ResearchReport } from '@/api/modules/quant-report'
import PageHeader from '@/components/business/PageHeader.vue'
import FilterBar from '@/components/business/FilterBar.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import { unwrapApi } from '@/utils/api-response'

defineOptions({ name: 'QuantReportApproval' })

interface ReportPage {
  records?: ResearchReport[]
  list?: ResearchReport[]
  total?: number
}

const APPROVAL_STATUS_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  DRAFT: { text: '草稿', tone: 'muted' },
  PENDING: { text: '待审', tone: 'warn' },
  APPROVING: { text: '审批中', tone: 'warn' },
  PUBLISHED: { text: '已发布', tone: 'ok' },
  REJECTED: { text: '已驳回', tone: 'error' },
  ARCHIVED: { text: '已归档', tone: 'muted' },
}

const loading = ref(false)
const list = ref<ResearchReport[]>([])
const total = ref(0)
const statusFilter = ref('')
const query = reactive({ pageNum: 1, pageSize: 15 })

const detailVisible = ref(false)
const detailLoading = ref(false)
const current = ref<ResearchReport | null>(null)

const detailBody = computed(() => {
  const raw = (current.value?.contentJson ?? '').trim()
  if (!raw) return '该研报暂无正文内容。'
  try {
    return JSON.stringify(JSON.parse(raw), null, 2)
  } catch {
    return raw
  }
})

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  if (typeof e === 'string' && e) return e
  return fallback
}

async function load() {
  loading.value = true
  try {
    const res = await listReports({ status: statusFilter.value || undefined, pageNum: query.pageNum, pageSize: query.pageSize })
    const data = unwrapApi<ReportPage>(res)
    list.value = data?.records || data?.list || []
    total.value = data?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    ElMessage.error('审批列表加载失败：' + errTextOf(e, '未知错误'))
  } finally {
    loading.value = false
  }
}

async function openDetail(row: unknown) {
  const r = row as ResearchReport
  if (r.reportId == null) return
  current.value = r
  detailVisible.value = true
  detailLoading.value = true
  try {
    const res = await getReport(r.reportId)
    current.value = unwrapApi<ResearchReport>(res) ?? r
  } catch (e) {
    ElMessage.error('详情加载失败：' + errTextOf(e, '未知错误'))
  } finally {
    detailLoading.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.report-approval-page { padding: 20px; }
.approval-scope-tip { margin-bottom: 12px; }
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