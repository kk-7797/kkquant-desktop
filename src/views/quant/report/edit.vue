<template>
  <div class="report-edit-container">
    <PageHeader :title="report.title || (reportId ? '研报编辑' : '新建研报')" description="编辑研报正文、关联标的，提交审批">
      <template #actions>
        <el-button size="small" @click="goDetail">版本历史</el-button>
        <el-button type="primary" size="small" :disabled="!isEditable" @click="handleSubmit">
          {{ isRejected ? '重新提交审批' : '提交审批' }}
        </el-button>
      </template>
    </PageHeader>

    <PageCard>
      <StateBlock v-if="loadError" type="error" :title="`研报加载失败：${loadError}`">
        <el-button type="primary" size="small" @click="loadReport">重试</el-button>
      </StateBlock>
      <template v-else>
      <el-alert v-if="autoSaveError" type="warning" :closable="false" show-icon :title="`自动保存失败：${autoSaveError}`" style="margin-bottom: 16px">
        <el-button size="small" plain @click="doAutoSave">重试保存</el-button>
      </el-alert>
      <el-alert v-if="report.status === 'REJECTED'" type="warning" title="当前研报已被驳回，可修改正文或关联标的后重新提交审批" style="margin-bottom: 16px" />
      <el-alert v-else-if="report.status && !isEditable" type="warning" :title="`当前状态: ${report.status}，仅可查看`" style="margin-bottom: 16px" />

      <el-form label-width="100px">
        <el-form-item label="标题">
          <el-input v-model="report.title" :disabled="!isEditable" aria-label="title" />
        </el-form-item>
        <el-form-item label="类型">
          <el-select v-model="report.reportType" :disabled="!!reportId" aria-label="报告类型" placeholder="请选择类型">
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
      </template>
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
import { getReport, saveReport, submitReport, createReport } from '@/api/modules/quant-report'
import request from '@/api/base'
import { sanitizeRichText, stripHtml } from '@/utils/sanitize'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import type { ResearchReport } from '@/api/modules/quant-report'
import { unwrapApi } from '@/utils/api-response'

const route = useRoute()
const router = useRouter()
const reportId = Number(route.params.reportId) || 0
const report = ref<ResearchReport>({ reportType: 'INDUSTRY_DEEP' })
const contentJson = ref('')
const tickers = ref<string[]>([])
const newTicker = ref('')
const isCreate = computed(() => !reportId)
let lastSavedKey = ''
const loadError = ref('')
const autoSaveError = ref('')
const autoSaveBusy = ref(false)
const isRejected = computed(() => report.value.status === 'REJECTED')
const isEditable = computed(() => !loadError.value && (!report.value.status || report.value.status === 'DRAFT' || report.value.status === 'REJECTED'))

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
    const res = await request.get('/quant/information-barrier/report-banned-check', { params: { thscode: newTicker.value } })
    if (res.data?.data === true) {
      ElMessage.error(`标的 ${newTicker.value} 已加入禁投池，无法关联`)
      return
    }
  } catch (e) {
    // 禁投池校验失败时不阻塞编辑，但必须显式提示校验未完成
    ElMessage.warning(`禁投池校验失败，未拦截本次添加：${errTextOf(e, '未知错误')}`)
  }
  if (!tickers.value.includes(newTicker.value)) {
    tickers.value.push(newTicker.value)
  }
  newTicker.value = ''
}

const handleRemoveTicker = (t: string) => {
  tickers.value = tickers.value.filter(x => x !== t)
}

const doAutoSave = async () => {
  if (!isEditable.value || !reportId || autoSaveBusy.value) return
  if (!stripHtml(contentJson.value).trim()) return
  const snapshotKey = `${contentJson.value}||${tickers.value.join(',')}`
  if (snapshotKey === lastSavedKey) return
  autoSaveBusy.value = true
  try {
    await saveReport(reportId, {
      contentJson: sanitizeRichText(contentJson.value),
      relatedTickers: tickers.value.join(','),
    })
    lastSavedKey = snapshotKey
    autoSaveError.value = ''
  } catch (e) {
    // 不打断编辑，但必须告知用户最新内容没有存到服务器
    autoSaveError.value = errTextOf(e, '未知错误')
  } finally {
    autoSaveBusy.value = false
  }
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
  if (!isEditable.value) return
  if (!report.value.title || !report.value.title.trim()) {
    ElMessage.warning('请输入研报标题')
    return
  }
  if (!report.value.reportType) {
    ElMessage.warning('请选择研报类型')
    return
  }
  if (!stripHtml(contentJson.value).trim()) {
    ElMessage.warning('请输入研报正文')
    return
  }
  const safeContent = sanitizeRichText(contentJson.value)
  const relatedTickers = tickers.value.join(',')
  try {
    let targetId = reportId
    if (isCreate.value) {
      const createdRes = await createReport({
        title: report.value.title.trim(),
        reportType: report.value.reportType,
        relatedTickers,
        contentJson: safeContent,
      })
      const created = unwrapApi<ResearchReport>(createdRes)
      if (!created?.reportId) {
        ElMessage.error('创建研报失败：未返回研报ID')
        return
      }
      targetId = created.reportId
      report.value = { ...report.value, ...created, reportId: targetId }
    } else {
      await saveReport(targetId, { contentJson: safeContent, relatedTickers })
    }
    await submitReport(targetId)
    ElMessage.success(isCreate.value ? '已创建并提交审批' : '已提交审批')
    router.push(`/quant/report/detail/${targetId}`)
  } catch (e) {
    ElMessage.error('提交失败：' + errTextOf(e, '未知错误'))
  }
}

async function loadReport() {
  if (!reportId) return
  loadError.value = ''
  try {
    const res = await getReport(reportId)
    report.value = { ...report.value, ...(unwrapApi<ResearchReport>(res) ?? {}) }
    contentJson.value = report.value.contentJson ?? ''
    tickers.value = report.value.relatedTickers ? report.value.relatedTickers.split(',').filter(Boolean) : []
    lastSavedKey = `${contentJson.value}||${tickers.value.join(',')}`
    autoSaveError.value = ''
  } catch (e) {
    loadError.value = errTextOf(e, '未知错误')
    ElMessage.error('研报加载失败：' + loadError.value)
  }
}

onMounted(async () => {
  if (reportId) await loadReport()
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
