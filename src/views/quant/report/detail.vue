<template>
  <div class="report-detail-container">
    <el-card v-if="!accessDenied" shadow="never">
      <template #header>
        <div class="card-header">
          <span>{{ report.title || '研报详情' }}</span>
          <div>
            <el-button v-if="report.status === 'PUBLISHED'" type="success" size="small" @click="handleExport">导出PDF</el-button>
          </div>
        </div>
      </template>

      <el-descriptions :column="2" border>
        <el-descriptions-item label="标题">{{ report.title }}</el-descriptions-item>
        <el-descriptions-item label="类型">{{ report.reportType }}</el-descriptions-item>
        <el-descriptions-item label="状态">
          <el-tag>{{ report.status }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="版本号">{{ report.currentVersionNo }}</el-descriptions-item>
        <el-descriptions-item label="关联标的">{{ report.relatedTickers }}</el-descriptions-item>
        <el-descriptions-item label="发布时间">{{ report.publishedAt }}</el-descriptions-item>
      </el-descriptions>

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
      <div v-if="versionDiff" class="version-diff">
        <pre>{{ versionDiff }}</pre>
      </div>

      <el-divider content-position="left">审批进度</el-divider>
      <el-steps :active="approvalActive" finish-status="success">
        <el-step title="提交" />
        <el-step title="审批中" />
        <el-step title="发布" />
      </el-steps>
    </el-card>

    <el-result v-else icon="warning" title="无权限" sub-title="您无权查看此研报">
      <template #extra>
        <el-button type="primary" @click="$router.back()">返回</el-button>
      </template>
    </el-result>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { getReport, listReportVersions } from '@/api/modules/quant-report'
import request from '@/api/base'
import type { ResearchReport, ReportVersion } from '@/api/modules/quant-report'

const route = useRoute()
const reportId = Number(route.params.reportId) || 0
const report = ref<ResearchReport>({})
const versions = ref<ReportVersion[]>([])
const versionA = ref<number | undefined>(undefined)
const versionB = ref<number | undefined>(undefined)
const versionDiff = ref('')
const accessDenied = ref(false)
const approvalActive = ref(0)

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
  } catch { ElMessage.error('导出失败') }
}

const handleCompareVersions = async () => {
  if (!reportId || !versionA.value || !versionB.value) return
  try {
    const res = await request.post(`/quant/report/${reportId}/compare-versions`, null, { params: { v1: versionA.value, v2: versionB.value } })
    versionDiff.value = JSON.stringify(res.data?.data ?? res.data, null, 2)
  } catch { ElMessage.error('版本对比失败') }
}

onMounted(async () => {
  if (!reportId) return
  try {
    const res = await getReport(reportId)
    report.value = res.data?.data || res.data || {}
    const vRes = await listReportVersions(reportId)
    versions.value = vRes.data?.data || vRes.data || []
    if (report.value.status === 'PUBLISHED') approvalActive.value = 3
    else if (report.value.status === 'APPROVING') approvalActive.value = 1
    else if (report.value.status === 'PENDING') approvalActive.value = 1
  } catch (e: unknown) {
    if ((e as any)?.response?.status === 403) accessDenied.value = true
  }
})
</script>

<style scoped>
.report-detail-container { padding: 16px; }
.card-header { display: flex; justify-content: space-between; align-items: center; }
.version-diff { background: var(--kk-bg-content); padding: 12px; border-radius: var(--kk-radius-xs); margin-top: 8px; }
</style>