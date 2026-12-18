<template>
  <div class="report-edit-container">
    <PageHeader :title="report.title || '研报编辑'" description="编辑研报正文、关联标的，提交审批">
      <template #actions>
        <el-button size="small" @click="goDetail">版本历史</el-button>
        <el-button type="primary" size="small" :disabled="report.status !== 'DRAFT'" @click="handleSubmit">提交审批</el-button>
      </template>
    </PageHeader>

    <PageCard>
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
          <div class="ticker-row">
            <el-input v-model="newTicker" placeholder="输入标的代码" style="width: 200px" @keyup.enter="handleAddTicker" :disabled="!isEditable" aria-label="输入标的代码" />
            <el-button type="primary" size="small" @click="handleAddTicker" :disabled="!isEditable">添加</el-button>
            <el-tag v-for="t in tickers" :key="t" closable @close="handleRemoveTicker(t)" class="ticker-tag">{{ t }}</el-tag>
          </div>
        </el-form-item>
        <el-form-item label="研报内容">
          <div class="editor-wrap" :class="{ 'editor-wrap--readonly': !isEditable }">
            <Toolbar :editor="editorRef" :default-config="toolbarConfig" mode="default" />
            <Editor v-model="contentJson" :default-config="editorConfig" mode="default" @on-created="handleEditorCreated" />
          </div>
        </el-form-item>
      </el-form>
    </PageCard>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, shallowRef, onMounted, onUnmounted, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import '@wangeditor/editor/dist/css/style.css'
import { Editor, Toolbar } from '@wangeditor/editor-for-vue'
import type { IDomEditor, IEditorConfig, IToolbarConfig } from '@wangeditor/editor'
import { getReport, saveReport, submitReport } from '@/api/modules/quant-report'
import request from '@/api/base'
import { sanitizeRichText, stripHtml } from '@/utils/sanitize'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import type { ResearchReport } from '@/api/modules/quant-report'
import { unwrapApi } from '@/utils/api-response'

const route = useRoute()
const router = useRouter()
const reportId = Number(route.params.reportId) || 0
const report = ref<ResearchReport>({})
const contentJson = ref('')
const tickers = ref<string[]>([])
const newTicker = ref('')
const isEditable = computed(() => report.value.status === 'DRAFT' || !report.value.status)

const reportTypeOptions = [
  { label: '行业深度', value: 'INDUSTRY_DEEP' },
  { label: '行业', value: 'INDUSTRY' },
  { label: '主题', value: 'THEME' },
  { label: '策略', value: 'STRATEGY' }
]

// 富文本编辑器
const editorRef = shallowRef<IDomEditor>()
const toolbarConfig: Partial<IToolbarConfig> = {}
const editorConfig = computed<Partial<IEditorConfig>>(() => ({
  placeholder: '请输入研报正文（支持富文本）',
  readOnly: !isEditable.value,
}))
function handleEditorCreated(editor: IDomEditor) {
  editorRef.value = editor
}
onBeforeUnmount(() => {
  editorRef.value?.destroy()
})

let autoSaveTimer: ReturnType<typeof setInterval> | null = null

const handleAddTicker = async () => {
  if (!newTicker.value) return
  try {
    const res = await request.get('/quant/information-barrier/check', { params: { resourceType: 'TICKER', resourceId: newTicker.value } })
    if (res.data?.data === false) {
      ElMessage.error(`标的 ${newTicker.value} 已加入禁投池，无法关联`)
      return
    }
  } catch { /* 拦截检查失败时允许添加，不阻塞编辑 */ }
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
    await saveReport(reportId, {
      contentJson: sanitizeRichText(contentJson.value),
      relatedTickers: tickers.value.join(','),
    })
  } catch { /* 自动保存失败不打断编辑 */ }
}

const goDetail = () => {
  if (reportId) router.push(`/quant/report/detail/${reportId}`)
}

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  if (typeof e === 'string' && e) return e
  return fallback
}

const handleSubmit = async () => {
  if (!reportId) {
    ElMessage.error('无效的研报ID')
    return
  }
  if (!stripHtml(contentJson.value).trim()) {
    ElMessage.warning('请输入研报正文')
    return
  }
  try {
    await saveReport(reportId, {
      contentJson: sanitizeRichText(contentJson.value),
      relatedTickers: tickers.value.join(','),
    })
    await submitReport(reportId)
    ElMessage.success('已提交审批')
    router.push(`/quant/report/detail/${reportId}`)
  } catch (e) {
    ElMessage.error('提交失败：' + errTextOf(e, '未知错误'))
  }
}

onMounted(async () => {
  if (reportId) {
    try {
      const res = await getReport(reportId)
      report.value = unwrapApi<ResearchReport>(res) ?? {}
      contentJson.value = report.value.contentJson ?? ''
      tickers.value = report.value.relatedTickers ? report.value.relatedTickers.split(',') : []
    } catch (e) {
      ElMessage.error('研报加载失败：' + errTextOf(e, '未知错误'))
    }
  }
  autoSaveTimer = setInterval(doAutoSave, 30000)
})

onUnmounted(() => {
  if (autoSaveTimer) clearInterval(autoSaveTimer)
})
</script>

<style scoped>
.report-edit-container { padding: 16px; }
.ticker-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; width: 100%; }
.ticker-tag { margin: 0; }
.editor-wrap {
  width: 100%;
  border: 1px solid var(--kk-border-control);
  border-radius: var(--kk-radius-sm);
  z-index: 20;
}
.editor-wrap--readonly { opacity: 0.85; }
.editor-wrap :deep(.w-e-toolbar) { border-bottom: 1px solid var(--kk-border-divider); }
.editor-wrap :deep(.w-e-text-container.w-e-text-container) { height: 320px; overflow-y: auto; }
</style>
