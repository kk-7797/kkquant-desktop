<template>
  <div class="report-approval-page">
    <PageHeader title="研报审批" description="查看研报审批状态与正文，对待审/审批中的研报执行通过或驳回。" />

    <PageCard>
      <el-alert
        class="approval-scope-tip"
        type="info"
        :closable="false"
        show-icon
        title="审批需具备审批流权限：通过后研报发布（PUBLISHED），驳回后置为已驳回（REJECTED）由作者修改重提；提交审批在「研报管理」中发起。"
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

      <DataTable :data="list" :loading="loading" :density="density" stripe @refresh="load">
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
        <el-table-column prop="reportId" label="ID" width="90" />
        <el-table-column prop="title" label="标题" min-width="220" show-overflow-tooltip />
        <el-table-column v-if="!isHidden('authorUserId')" prop="authorUserId" label="作者ID" width="100" />
        <el-table-column v-if="!isHidden('relatedTickers')" prop="relatedTickers" label="关联标的" min-width="160" show-overflow-tooltip />
        <el-table-column label="状态" width="110" align="center">
          <template #default="{ row }">
            <StatusTag :status="row.status" :map="APPROVAL_STATUS_MAP" />
          </template>
        </el-table-column>
        <el-table-column v-if="!isHidden('publishedAt')" prop="publishedAt" label="发布时间" width="170" />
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
        <div v-if="canDecide" class="decision-box">
          <el-input
            v-model="opinion"
            type="textarea"
            :rows="2"
            placeholder="审批意见（驳回时请填写原因）"
          />
          <div class="decision-actions">
            <el-button type="success" size="small" :loading="deciding" @click="decide('approve')">通过</el-button>
            <el-button type="danger" size="small" :loading="deciding" @click="decide('reject')">驳回</el-button>
          </div>
        </div>
        <pre class="detail-body">{{ detailBody }}</pre>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, reactive, onMounted } from 'vue'
import ElMessage from 'element-plus/es/components/message/index'
import { ElMessageBox } from 'element-plus'
import { listReports, getReport, approveReport, rejectReport, type ResearchReport } from '@/api/modules/quant-report'
import PageHeader from '@/components/business/PageHeader.vue'
import FilterBar from '@/components/business/FilterBar.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import TablePrefsControl from '@/components/business/TablePrefsControl.vue'
import { useTablePrefs } from '@/composables/useTablePrefs'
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

const TABLE_COLUMNS = [
  { key: 'authorUserId', label: '作者ID' },
  { key: 'relatedTickers', label: '关联标的' },
  { key: 'publishedAt', label: '发布时间' },
]
const { density, hidden, isHidden, toggleHidden, setDensity, saveFilter, filter, reset: resetTablePrefs } = useTablePrefs('quant.report-approval')

onMounted(() => {
  if (typeof filter.value.status === 'string') statusFilter.value = filter.value.status
  load()
})

const detailVisible = ref(false)
const detailLoading = ref(false)
const deciding = ref(false)
const opinion = ref('')
const current = ref<ResearchReport | null>(null)

const canDecide = computed(() => ['PENDING', 'APPROVING'].includes(current.value?.status ?? ''))

async function decide(action: 'approve' | 'reject') {
  if (!current.value?.reportId || deciding.value) return
  const text = opinion.value.trim()
  if (action === 'reject' && !text) {
    ElMessage.warning('驳回请填写审批意见')
    return
  }
  try {
    await ElMessageBox.confirm(
      action === 'approve' ? '确认通过该研报并发布？' : '确认驳回该研报？',
      action === 'approve' ? '通过研报' : '驳回研报',
      { type: 'warning', confirmButtonText: '确定', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  deciding.value = true
  try {
    const res = action === 'approve'
      ? await approveReport(current.value.reportId, text || undefined)
      : await rejectReport(current.value.reportId, text)
    const updated = unwrapApi<ResearchReport>(res)
    if (updated) current.value = updated
    opinion.value = ''
    ElMessage.success(action === 'approve' ? '已通过并发布' : '已驳回')
    await load()
  } catch (e) {
    ElMessage.error('审批操作失败：' + errTextOf(e, '未知错误'))
  } finally {
    deciding.value = false
  }
}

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
  saveFilter({ status: statusFilter.value })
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

function handleResetPrefs() {
  resetTablePrefs()
  statusFilter.value = ''
  query.pageNum = 1
  load()
}
</script>

<style scoped>
.report-approval-page { padding: 20px; }
.approval-scope-tip { margin-bottom: 12px; }
.detail-meta { display: flex; align-items: center; gap: 12px; margin-bottom: 16px; }
.meta-author { font-size: var(--kk-font-size-body); color: var(--el-text-color-secondary); }
.meta-time { font-size: var(--kk-font-size-body); color: var(--el-text-color-secondary); }
.decision-box { margin-bottom: 12px; display: flex; flex-direction: column; gap: 8px; }
.decision-actions { display: flex; gap: 8px; }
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