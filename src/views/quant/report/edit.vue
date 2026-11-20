<template>
  <div class="report-edit-container">
    <el-card shadow="never">
      <template #header>
        <div class="card-header">
          <span>{{ report.title || '研报编辑' }}</span>
          <div>
            <el-tag v-if="autoSaveStatus" type="success" size="small">{{ autoSaveStatus }}</el-tag>
            <el-button type="primary" size="small" @click="handleSubmit" :disabled="report.status !== 'DRAFT'">提交审批</el-button>
          </div>
        </div>
      </template>

      <el-alert v-if="report.status && report.status !== 'DRAFT'" type="warning" :title="`当前状态: ${report.status}，仅可查看`" style="margin-bottom: 16px" />

      <el-form label-width="100px">
        <el-form-item label="标题">
          <el-input v-model="report.title" :disabled="!isEditable" aria-label="title" />
        </el-form-item>
        <el-form-item label="类型">
          <el-select v-model="report.reportType" disabled aria-label="报告类型" placeholder="请选择类型">
            <el-option v-for="opt in reportTypeOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="关联标的">
          <div style="width: 100%">
            <el-input v-model="newTicker" placeholder="输入标的代码" style="width: 200px" @keyup.enter="handleAddTicker" :disabled="!isEditable" aria-label="输入标的代码" />
            <el-button type="primary" size="small" @click="handleAddTicker" :disabled="!isEditable" style="margin-left: 8px">添加</el-button>
            <el-tag v-for="t in tickers" :key="t" closable @close="handleRemoveTicker(t)" style="margin: 4px">{{ t }}</el-tag>
          </div>
        </el-form-item>
        <el-form-item label="研报内容">
          <el-input v-model="contentJson" type="textarea" :rows="15" placeholder="研报内容 JSON" :disabled="!isEditable" aria-label="研报内容 JSON" />
        </el-form-item>
      </el-form>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { getReport, saveReport, submitReport } from '@/api/modules/quant-report'
import request from '@/api/base'
import type { ResearchReport } from '@/api/modules/quant-report'

const route = useRoute()
const router = useRouter()
const reportId = Number(route.params.reportId) || 0
const report = ref<ResearchReport>({})
const contentJson = ref('')
const tickers = ref<string[]>([])
const newTicker = ref('')
const autoSaveStatus = ref('')
const isEditable = computed(() => report.value.status === 'DRAFT' || !report.value.status)

const reportTypeOptions = [
  { label: '行业深度', value: 'INDUSTRY_DEEP' },
  { label: '行业', value: 'INDUSTRY' },
  { label: '主题', value: 'THEME' },
  { label: '策略', value: 'STRATEGY' }
]

let autoSaveTimer: ReturnType<typeof setInterval> | null = null

const handleAddTicker = async () => {
  if (!newTicker.value) return
  try {
    const res = await request.get('/quant/information-barrier/check', { params: { resourceType: 'TICKER', resourceId: newTicker.value } })
    if (res.data?.data === false) {
      ElMessage.error(`标的 ${newTicker.value} 已加入禁投池，无法关联`)
      return
    }
  } catch { /* ignore check failure, allow add */ }
  if (!tickers.value.includes(newTicker.value)) {
    tickers.value.push(newTicker.value)
  }
  newTicker.value = ''
}

const handleRemoveTicker = (t: string) => {
  tickers.value = tickers.value.filter(x => x !== t)
}

const doAutoSave = async () => {
  if (!isEditable.value || !reportId) return
  try {
    await saveReport(reportId, { contentJson: contentJson.value, relatedTickers: tickers.value.join(',') })
    autoSaveStatus.value = '已自动保存'
  } catch { /* ignore */ }
}

const handleSubmit = async () => {
  if (!reportId) {
    ElMessage.error('无效的研报ID')
    return
  }
  await submitReport(reportId)
  ElMessage.success('已提交审批')
  router.push(`/quant/report/detail/${reportId}`)
}

onMounted(async () => {
  if (reportId) {
    const res = await getReport(reportId)
    report.value = res.data?.data || res.data || {}
    contentJson.value = report.value.relatedTickers || ''
    tickers.value = report.value.relatedTickers ? report.value.relatedTickers.split(',') : []
  }
  autoSaveTimer = setInterval(doAutoSave, 30000)
})

onUnmounted(() => {
  if (autoSaveTimer) clearInterval(autoSaveTimer)
})
</script>

<style scoped>
.report-edit-container { padding: 16px; }
.card-header { display: flex; justify-content: space-between; align-items: center; }
</style>