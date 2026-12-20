<template>
  <div class="page-container">
    <TitleArea title="消息模板" />
    <SearchArea :model="queryParams" @search="handleQuery" @reset="resetQuery">
      <el-form-item label="模板名称">
        <el-input v-model="queryParams.templateName" placeholder="请输入" clearable style="width:160px" :aria-label="'模板名称'" @keyup.enter="handleQuery" />
      </el-form-item>
      <el-form-item label="消息类型">
        <el-select v-model="queryParams.templateType" placeholder="全部" clearable style="width:120px" :aria-label="'消息类型'">
          <el-option v-for="d in typeDict" :key="d.dictValue" :label="d.dictLabel" :value="d.dictValue" />
        </el-select>
      </el-form-item>
      <el-form-item label="状态">
        <el-select v-model="queryParams.status" placeholder="全部" clearable style="width:120px" :aria-label="'状态'">
          <el-option label="启用" value="0" />
          <el-option label="停用" value="1" />
        </el-select>
      </el-form-item>
    </SearchArea>
    <el-alert v-if="dictError" type="warning" :closable="false" show-icon :title="`消息字典读取失败（类型/优先级显示原始编码）：${dictError}`" style="margin-bottom: 12px">
      <el-button size="small" plain @click="loadDicts">重试</el-button>
    </el-alert>
    <StateBlock v-if="loadError" type="error" :title="`模板列表加载失败：${loadError}`">
      <el-button type="primary" @click="loadData">重试</el-button>
    </StateBlock>
    <template v-else>
    <DataTable
      :data="tableData"
      :loading="loading"
      stripe
      @refresh="loadData"
    >
      <template #toolbar>
        <el-button v-permission="['system:message:template:add']" type="primary" :icon="Plus" @click="handleAdd">新增模板</el-button>
        <el-button v-permission="['system:message:template:remove']" type="danger" plain :icon="Delete" :disabled="selectedIds.length === 0" @click="handleBatchDelete">删除</el-button>
      </template>
      <el-table-column type="selection" width="50" align="center" />
      <el-table-column label="模板名称" prop="templateName" min-width="140" show-overflow-tooltip />
      <el-table-column label="模板编码" prop="templateKey" width="150" />
      <el-table-column label="类型" width="100" align="center">
        <template #default="{ row }">
          <el-tag size="small">{{ getDictLabel(typeDict, row.templateType) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="优先级" width="80" align="center">
        <template #default="{ row }">
          <el-tag size="small" :type="getPriorityType(row.priority)">{{ getDictLabel(priorityDict, row.priority) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="渠道" width="130" align="center">
        <template #default="{ row }">
          <el-tag v-for="c in (row.channels || 'station').split(',').filter(Boolean)" :key="c" size="small"
            :type="c === 'station' ? 'primary' : 'warning'" style="margin-right:4px">
            {{ c === 'station' ? '站内信' : c === 'email' ? '邮件' : c }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="标题模板" prop="templateTitle" min-width="180" show-overflow-tooltip />
      <el-table-column label="状态" width="80" align="center">
        <template #default="{ row }">
          <el-tag :type="row.status === '0' ? 'success' : 'info'" size="small">
            {{ row.status === '0' ? '启用' : '停用' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="创建时间" prop="createTime" width="170" />
      <el-table-column label="操作" width="170" align="center" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="handlePreview(row)">预览</el-button>
          <el-button v-permission="['system:message:template:edit']" link type="primary" @click="handleEdit(row)">编辑</el-button>
          <el-button v-permission="['system:message:template:remove']" link type="danger" @click="handleDelete(row)">删除</el-button>
        </template>
      </el-table-column>
    </DataTable>
    <pagination-bar
      v-model:current-page="queryParams.pageNum"
      v-model:page-size="queryParams.pageSize"
      :total="total"
      @change="loadData"
    />
    </template>
    <!-- 新增/编辑弹窗 -->
    <el-dialog v-model="editVisible" :title="isEdit ? '编辑模板' : '新增模板'" width="720px" append-to-body @close="resetForm">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px">
        <el-form-item label="模板名称" prop="templateName">
          <el-input v-model="form.templateName" placeholder="请输入模板名称" maxlength="100" show-word-limit :aria-label="'模板名称'" />
        </el-form-item>
        <el-form-item label="模板编码" prop="templateKey">
          <el-input v-model="form.templateKey" placeholder="如 approval_remind(唯一,供程序调用)" :disabled="isEdit" maxlength="64" :aria-label="'模板编码'" />
        </el-form-item>
        <el-form-item label="消息类型" prop="templateType">
          <el-select v-model="form.templateType" placeholder="请选择" style="width:100%" :aria-label="'消息类型'">
            <el-option v-for="d in typeDict" :key="d.dictValue" :label="d.dictLabel" :value="d.dictValue" />
          </el-select>
        </el-form-item>
        <el-form-item label="优先级" prop="priority">
          <el-select v-model="form.priority" placeholder="请选择" style="width:100%" :aria-label="'优先级'">
            <el-option v-for="d in priorityDict" :key="d.dictValue" :label="d.dictLabel" :value="d.dictValue" />
          </el-select>
        </el-form-item>
        <el-form-item label="通知渠道">
          <el-checkbox-group v-model="channelList">
            <el-checkbox value="station">站内信</el-checkbox>
            <el-checkbox value="email">邮件</el-checkbox>
          </el-checkbox-group>
          <div class="text-tertiary text-xs">邮件需服务端配置 SMTP（spring.mail.*），未配置时发送会失败并记录在渠道记录中</div>
        </el-form-item>
        <el-form-item label="标题模板" prop="templateTitle">
          <el-input v-model="form.templateTitle" placeholder="支持 {变量} 占位,如:审批提醒-{applicant}" maxlength="100" show-word-limit :aria-label="'标题模板'" />
        </el-form-item>
        <el-form-item label="内容模板" prop="templateContent">
          <div class="editor-wrap">
            <Toolbar :editor="editorRef" :default-config="toolbarConfig" mode="default" />
            <Editor v-model="form.templateContent" :default-config="editorConfig" mode="default" @on-created="handleEditorCreated" />
          </div>
        </el-form-item>
        <el-form-item label="状态">
          <el-radio-group v-model="form.status">
            <el-radio value="0">启用</el-radio>
            <el-radio value="1">停用</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" placeholder="备注(可选)" maxlength="500" :aria-label="'备注'" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="handleSubmit">保存</el-button>
      </template>
    </el-dialog>
    <!-- 预览弹窗 -->
    <el-dialog v-model="previewVisible" title="模板预览" width="560px" append-to-body>
      <el-form label-width="100px">
        <el-form-item label="变量值">
          <div v-if="previewVariables.length === 0" class="text-tertiary text-xs">该模板无变量占位符</div>
          <el-input
            v-for="v in previewVariables"
            :key="v"
            v-model="previewForm[v]"
            :label="v"
            :placeholder="`{${v}} 的值`"
            style="margin-bottom:8px"
            :aria-label="`${v} 的值`"
          />
        </el-form-item>
        <el-form-item label="渲染标题">
          <div class="preview-box">{{ renderedTitle }}</div>
        </el-form-item>
        <el-form-item label="渲染内容">
          <div class="preview-box" v-html="sanitizeRichText(renderedContent)" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="previewVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, watch, shallowRef, onBeforeUnmount } from 'vue'
import { Plus, Delete } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import ElMessageBox from 'element-plus/es/components/message-box/index'
import type { FormInstance, FormRules } from 'element-plus'
import '@wangeditor/editor/dist/css/style.css'
import { Editor, Toolbar } from '@wangeditor/editor-for-vue'
import type { IDomEditor, IEditorConfig, IToolbarConfig } from '@wangeditor/editor'
import {
  getMessageTemplateList, addMessageTemplate, editMessageTemplate, deleteMessageTemplate,
  type MessageTemplate
} from '@/api/modules/message'
import { getDictDataByType } from '@/api/modules/dict'
import { sanitizeRichText } from '@/utils/sanitize'
import StateBlock from '@/components/common/StateBlock.vue'

const loading = ref(false)
const loadError = ref('')
const tableData = ref<MessageTemplate[]>([])
const total = ref(0)
const selectedIds = ref<number[]>([])
const queryParams = reactive({ pageNum: 1, pageSize: 20, templateName: '', templateType: '', status: '' })
const typeDict = ref<any[]>([])
const priorityDict = ref<any[]>([])
const dictError = ref('')

const editVisible = ref(false)
const isEdit = ref(false)
const submitting = ref(false)
const formRef = ref<FormInstance>()
const form = reactive<MessageTemplate>({
  templateName: '', templateKey: '', templateType: '', priority: '0',
  templateTitle: '', templateContent: '', status: '0', remark: '', channels: 'station'
})

// 富文本编辑器
const editorRef = shallowRef<IDomEditor>()
const toolbarConfig: Partial<IToolbarConfig> = {}
const editorConfig: Partial<IEditorConfig> = {
  placeholder: '支持 {变量} 占位,如:您有一条由 {applicant} 提交的审批申请待处理'
}
function handleEditorCreated(editor: IDomEditor) {
  editorRef.value = editor
}
onBeforeUnmount(() => {
  editorRef.value?.destroy()
})

// 通知渠道(多选数组,与 form.channels 逗号分隔字符串互转)
const channelList = ref<string[]>(['station'])
watch(channelList, (v) => {
  form.channels = v.join(',')
})

const rules: FormRules = {
  templateName: [{ required: true, message: '请输入模板名称', trigger: 'blur' }],
  templateKey: [{ required: true, message: '请输入模板编码', trigger: 'blur' }],
  templateType: [{ required: true, message: '请选择消息类型', trigger: 'change' }],
  templateTitle: [{ required: true, message: '请输入标题模板', trigger: 'blur' }],
  templateContent: [{ required: true, message: '请输入内容模板', trigger: 'blur' }]
}

// 预览
const previewVisible = ref(false)
const previewVariables = ref<string[]>([])
const previewForm = reactive<Record<string, string>>({})
const previewRaw = ref<MessageTemplate>({ templateName: '', templateKey: '', templateTitle: '', templateContent: '' })

const renderedTitle = computed(() => renderVars(previewRaw.value.templateTitle || ''))
const renderedContent = computed(() => renderVars(previewRaw.value.templateContent || ''))

function extractVars(text: string): string[] {
  const set = new Set<string>()
  const regex = /\{([^{}]+)\}/g
  let m: RegExpExecArray | null
  while ((m = regex.exec(text)) !== null) {
    set.add(m[1].trim())
  }
  return Array.from(set)
}

function renderVars(text: string): string {
  let result = text
  for (const key of previewVariables.value) {
    result = result.split(`{${key}}`).join(previewForm[key] || `{${key}}`)
  }
  return result
}

async function loadDicts() {
  dictError.value = ''
  try {
    const [typeRes, priRes] = await Promise.all([
      getDictDataByType('sys_message_type'),
      getDictDataByType('sys_message_priority')
    ])
    typeDict.value = typeRes.data?.data || []
    priorityDict.value = priRes.data?.data || []
  } catch (e: unknown) {
    typeDict.value = []
    priorityDict.value = []
    dictError.value = errText(e, '获取字典失败')
  }
}

function errText(e: any, fallback: string) {
  return e?.response?.data?.msg || e?.message || fallback
}
async function loadData() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getMessageTemplateList(queryParams)
    if (res.data?.code !== 200) throw new Error(res.data?.msg || '获取模板列表失败')
    tableData.value = res.data.data?.records || []
    total.value = res.data.data?.total || 0
  } catch (e: unknown) {
    tableData.value = []
    total.value = 0
    loadError.value = errText(e, '获取模板列表失败')
  }
  finally { loading.value = false }
}

function handleQuery() { queryParams.pageNum = 1; loadData() }
function resetQuery() {
  Object.assign(queryParams, { pageNum: 1, pageSize: 20, templateName: '', templateType: '', status: '' })
  loadData()
}

function handleSelectionChange(rows: MessageTemplate[]) {
  selectedIds.value = rows.map(r => r.templateId!).filter(id => id !== undefined)
}

function handleAdd() {
  isEdit.value = false
  Object.assign(form, {
    templateId: undefined, templateName: '', templateKey: '', templateType: '', priority: '0',
    templateTitle: '', templateContent: '', status: '0', remark: '', channels: 'station'
  })
  channelList.value = ['station']
  editVisible.value = true
}

function handleEdit(row: any) {
  isEdit.value = true
  Object.assign(form, row)
  channelList.value = (row.channels || 'station').split(',').filter((c: string) => c)
  editVisible.value = true
}

function resetForm() {
  formRef.value?.clearValidate()
}

function handlePreview(row: any) {
  previewRaw.value = { ...row }
  previewVariables.value = extractVars((row.templateTitle || '') + (row.templateContent || ''))
  Object.keys(previewForm).forEach(k => delete previewForm[k])
  previewVisible.value = true
}

async function handleSubmit() {
  if (!stripHtml(form.templateContent).trim()) {
    ElMessage.warning('请输入内容模板')
    return
  }
  // 通知渠道：站内信 + 邮件（后端 EmailChannel 已实现，按渠道记录投递结果）
  if (channelList.value.length === 0) {
    ElMessage.warning('请至少选择一个通知渠道')
    return
  }
  form.channels = channelList.value.join(',')
  await formRef.value?.validate()
  submitting.value = true
  try {
    const res = isEdit.value ? await editMessageTemplate({ ...form }) : await addMessageTemplate({ ...form })
    if (res.data?.code === 200) {
      ElMessage.success('保存成功')
      editVisible.value = false
      loadData()
    } else {
      ElMessage.error(res.data?.msg || '保存失败')
    }
  } catch (e: unknown) {
    ElMessage.error((e as any)?.response?.data?.msg || '保存失败')
  } finally {
    submitting.value = false
  }
}

async function handleDelete(row: any) {
  try {
    await ElMessageBox.confirm(`确认删除模板「${row.templateName}」吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteMessageTemplate(String(row.templateId))
    ElMessage.success('删除成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败'))
  }
}

async function handleBatchDelete() {
  if (selectedIds.value.length === 0) return
  try {
    await ElMessageBox.confirm(`确认删除选中的 ${selectedIds.value.length} 个模板吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteMessageTemplate(selectedIds.value.join(','))
    ElMessage.success('删除成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败'))
  }
}

function getDictLabel(dict: any[], value: string) {
  return dict.find(d => d.dictValue === value)?.dictLabel || value
}

function getPriorityType(priority: string): 'info' | 'success' | 'warning' | 'primary' | 'danger' {
  return ({ '0': 'info', '1': 'warning', '2': 'danger' }[priority] as 'info' | 'success' | 'warning' | 'primary' | 'danger') || 'info'
}

function stripHtml(html: string): string {
  const div = document.createElement('div')
  div.innerHTML = html
  return div.textContent || ''
}

onMounted(() => {
  loadDicts()
  loadData()
})
</script>

<style scoped>
.preview-box {
  width: 100%;
  padding: 8px 12px;
  border: 1px solid var(--border-color-lighter);
  border-radius: var(--kk-radius-xs);
  background: var(--bg-color-tertiary);
  font-size: var(--kk-font-size-body);
  line-height: 1.6;
  min-height: 32px;
}
.editor-wrap {
  width: 100%;
  border: 1px solid var(--border-color-lighter);
  border-radius: var(--kk-radius-xs);
  z-index: 20;
}
.editor-wrap :deep(.w-e-toolbar) {
  border-bottom: 1px solid var(--border-color-lighter);
}
.editor-wrap :deep(.w-e-text-container.w-e-text-container) {
  height: 220px;
  overflow-y: auto;
}
.text-tertiary { color: var(--kk-text-tertiary); }
.text-xs { font-size: var(--kk-font-size-body); }
</style>
