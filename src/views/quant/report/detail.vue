<template>
  <div class="report-detail-container">
    <PageCard v-if="!accessDenied" :title="report.title || '研报详情'">
      <template #actions>
        <el-button v-if="report.status === 'PUBLISHED'" type="success" size="small" @click="handleExport">导出PDF</el-button>
      </template>

      <el-descriptions :column="2" border>
        <el-descriptions-item label="标题">{{ report.title }}</el-descriptions-item>
        <el-descriptions-item label="类型">{{ report.reportType || '—' }}</el-descriptions-item>
        <el-descriptions-item label="状态">
          <StatusTag :status="report.status" :map="DETAIL_STATUS_MAP" />
        </el-descriptions-item>
        <el-descriptions-item label="版本号">{{ report.currentVersionNo ?? '—' }}</el-descriptions-item>
        <el-descriptions-item label="关联标的">{{ report.relatedTickers || '—' }}</el-descriptions-item>
        <el-descriptions-item label="发布时间">{{ report.publishedAt || '—' }}</el-descriptions-item>
      </el-descriptions>

      <el-divider content-position="left">研报正文</el-divider>
      <!-- 富文本记录走 sanitizeRichText 后 v-html；历史纯文本记录仍按插值转义，不套 v-html -->
      <div v-if="isHtmlBody" class="report-body report-body--html" v-html="safeBodyHtml" />
      <div v-else-if="report.contentJson" class="report-body">{{ report.contentJson }}</div>
      <StateBlock v-else type="empty" title="暂无正文" />

      <el-divider content-position="left">版本对比</el-divider>
      <el-form inline>
        <el-form-item label="版本A">
          <el-select v-model="versionA" placeholder="选择版本" style="width: 120px" aria-label="选择版本">
            <el-option v-for="v in versions" :key="v.versionNo" :label="`v${v.versionNo}`" :value="v.versionNo!" />
          </el-select>
        </el-form-item>
        <el-form-item label="版本B">
          <el-select v-model="versionB" placeholder="选择版本" style="width: 120px" aria-label="选择版本">
            <el-option v-for="v in versions" :key="v.versionNo" :label="`v${v.versionNo}`" :value="v.versionNo!" />
          </el-select>
        </el-form-item>
        <el-button @click="handleCompareVersions">对比</el-button>
      </el-form>
      <ResultFields v-if="versionData" :data="versionData" empty-text="暂无版本对比结果" />

      <el-divider content-position="left">审批进度</el-divider>
      <el-steps :active="approvalActive" finish-status="success">
        <el-step title="提交" />
        <el-step title="审批中" />
        <el-step title="发布" />
      </el-steps>
    </PageCard>

    <el-result v-else icon="warning" title="无权限" sub-title="您无权查看此研报">
      <template #extra>
        <el-button type="primary" @click="$router.back()">返回</el-button>
      </template>
    </el-result>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { getReport, listReportVersions } from '@/api/modules/quant-report'
import request from '@/api/base'
import { sanitizeRichText } from '@/utils/sanitize'
import type { ResearchReport, ReportVersion } from '@/api/modules/quant-report'
import PageCard from '@/components/business/PageCard.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import ResultFields from '@/components/business/ResultFields.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { unwrapApi } from '@/utils/api-response'

const route = useRoute()
const reportId = Number(route.params.reportId) || 0
const report = ref<ResearchReport>({})
const versions = ref<ReportVersion[]>([])
const versionA = ref<number | undefined>(undefined)
const versionB = ref<number | undefined>(undefined)
const versionData = ref<Record<string, unknown> | null>(null)
const accessDenied = ref(false)
const approvalActive = ref(0)

const DETAIL_STATUS_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  DRAFT: { text: '草稿', tone: 'muted' },
  PENDING: { text: '待审', tone: 'warn' },
  APPROVING: { text: '审批中', tone: 'warn' },
  PUBLISHED: { text: '已发布', tone: 'ok' },
  REJECTED: { text: '已驳回', tone: 'error' },
  ARCHIVED: { text: '已归档', tone: 'muted' },
}

const rawBody = computed(() => report.value.contentJson ?? '')
const isHtmlBody = computed(() => /<[a-z][\s\S]*>/i.test(rawBody.value))
const safeBodyHtml = computed(() => sanitizeRichText(rawBody.value))

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  if (typeof e === 'string' && e) return e
  return fallback
}

const handleExport = async () => {
  if (!reportId) return
  try {
    const res = await request.post(`/quant/report/${reportId}/export`, null, { params: { format: 'PDF' }, responseType: 'blob' })
    const url = URL.createObjectURL(res.data)
    const a = document.createElement('a')
    a.href = url
    a.download = `${report.value.title || 'report'}.pdf`
    a.click()
    URL.revokeObjectURL(url)
  } catch (e) {
    ElMessage.error('导出失败：' + errTextOf(e, '未知错误'))
  }
}

const handleCompareVersions = async () => {
  if (!reportId || !versionA.value || !versionB.value) return
  try {
    const res = await request.post(`/quant/report/${reportId}/compare-versions`, null, { params: { v1: versionA.value, v2: versionB.value } })
    versionData.value = unwrapApi<Record<string, unknown>>(res) ?? null
  } catch (e) {
    versionData.value = null
    ElMessage.error('版本对比失败：' + errTextOf(e, '未知错误'))
  }
}

onMounted(async () => {
  if (!reportId) return
  try {
    const res = await getReport(reportId)
    report.value = unwrapApi<ResearchReport>(res) ?? {}
    const vRes = await listReportVersions(reportId)
    versions.value = unwrapApi<ReportVersion[]>(vRes) || []
    if (report.value.status === 'PUBLISHED') approvalActive.value = 3
    else if (report.value.status === 'APPROVING') approvalActive.value = 1
    else if (report.value.status === 'PENDING') approvalActive.value = 1
  } catch (e) {
    const status = (e as { response?: { status?: number } })?.response?.status
    if (status === 403) accessDenied.value = true
    else ElMessage.error('研报详情加载失败：' + errTextOf(e, '未知错误'))
  }
})
</script>

<style scoped>
.report-detail-container { padding: 16px; }
.report-body { white-space: pre-wrap; word-break: break-all; line-height: 1.7; font-size: var(--kk-font-size-body); }
.report-body--html { white-space: normal; }
.report-body--html :deep(table) { border-collapse: collapse; }
.report-body--html :deep(td),
.report-body--html :deep(th) { border: 1px solid var(--kk-border-divider); padding: 4px 8px; }
</style>
