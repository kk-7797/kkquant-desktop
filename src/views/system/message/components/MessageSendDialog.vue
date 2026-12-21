<template>
  <el-dialog v-model="visible" title="发送消息" width="750px" append-to-body @close="handleClose">
    <el-alert v-if="dictError" type="warning" :closable="false" show-icon :title="`消息选项读取失败：${dictError}`" style="margin-bottom: 12px">
      <el-button size="small" plain @click="loadDicts">重试</el-button>
    </el-alert>
    <el-alert v-if="roleDeptError" type="warning" :closable="false" show-icon :title="`角色/部门选项读取失败：${roleDeptError}`" style="margin-bottom: 12px">
      <el-button size="small" plain @click="loadRoleAndDept">重试</el-button>
    </el-alert>
    <el-form ref="formRef" :model="form" :rules="rules" label-width="100px">
      <el-form-item label="消息模板">
        <div class="template-row">
          <el-button v-permission="['system:message:template:list']" size="small" :icon="Document" @click="openTemplateDialog">选择模板</el-button>
          <el-tag v-if="form.templateKey" closable @close="clearTemplate">{{ form.templateKey }}</el-tag>
          <span v-else class="text-tertiary text-xs">可选,选中后自动填充标题/内容/类型/优先级</span>
        </div>
      </el-form-item>
      <el-form-item label="消息标题" prop="messageTitle">
        <el-input v-model="form.messageTitle" placeholder="请输入消息标题" maxlength="100" show-word-limit :aria-label="'消息标题'" />
      </el-form-item>
      <el-form-item label="消息类型" prop="messageType">
        <el-select v-model="form.messageType" placeholder="请选择" style="width:100%" :aria-label="'消息类型'">
          <el-option v-for="d in typeDict" :key="d.dictValue" :label="d.dictLabel" :value="d.dictValue" />
        </el-select>
      </el-form-item>
      <el-form-item label="优先级" prop="priority">
        <el-select v-model="form.priority" placeholder="请选择" style="width:100%" :aria-label="'优先级'">
          <el-option v-for="d in priorityDict" :key="d.dictValue" :label="d.dictLabel" :value="d.dictValue" />
        </el-select>
      </el-form-item>
      <el-form-item label="接收范围" prop="receiveScope">
        <el-radio-group v-model="form.receiveScope" @change="onScopeChange">
          <el-radio v-for="d in scopeDict" :key="d.dictValue" :value="d.dictValue">{{ d.dictLabel }}</el-radio>
        </el-radio-group>
      </el-form-item>
      <el-form-item v-if="form.receiveScope === 'U'" label="接收用户" prop="targetUserIds">
        <el-select v-model="form.targetUserIds" multiple filterable remote :remote-method="searchUsers"
          :loading="userLoading" placeholder="请输入用户名搜索" style="width:100%" :aria-label="'接收用户'">
          <el-option v-for="u in userOptions" :key="u.userId" :label="u.nickName ? `${u.nickName} (${u.userName})` : u.userName" :value="u.userId" />
        </el-select>
        <div v-if="userSearchError" class="user-search-error">
          <span>{{ userSearchError }}</span>
          <el-button link type="primary" size="small" @click="searchUsers(lastUserQuery)">重试</el-button>
        </div>
      </el-form-item>
      <el-form-item v-if="form.receiveScope === 'R'" label="接收角色" prop="targetRoleIds">
        <el-select v-model="form.targetRoleIds" multiple filterable placeholder="请选择角色" style="width:100%" :aria-label="'接收角色'">
          <el-option v-for="r in roleOptions" :key="r.roleId" :label="r.roleName" :value="r.roleId" />
        </el-select>
      </el-form-item>
      <el-form-item v-if="form.receiveScope === 'D'" label="接收部门" prop="targetDeptIds">
        <el-select v-model="form.targetDeptIds" multiple filterable placeholder="请选择部门" style="width:100%" :aria-label="'接收部门'">
          <el-option v-for="d in deptOptions" :key="d.deptId" :label="d.deptName" :value="d.deptId" />
        </el-select>
      </el-form-item>
      <el-form-item label="消息内容" prop="messageContent">
        <div class="editor-wrap">
          <Toolbar :editor="editorRef" :default-config="toolbarConfig" mode="default" />
          <Editor v-model="form.messageContent" :default-config="editorConfig" mode="default" @on-created="handleEditorCreated" />
        </div>
      </el-form-item>
      <el-form-item label="通知渠道">
        <el-checkbox-group v-model="form.channels">
          <el-checkbox value="station">站内信</el-checkbox>
          <el-checkbox value="email">邮件</el-checkbox>
        </el-checkbox-group>
        <div class="text-tertiary text-xs">邮件需服务端配置 SMTP（spring.mail.*），未配置时发送会失败并记录在渠道记录中</div>
      </el-form-item>
      <el-form-item label="发送方式">
        <el-radio-group v-model="form.publishWay">
          <el-radio value="0">立即发送</el-radio>
          <el-radio value="1">定时发送</el-radio>
        </el-radio-group>
      </el-form-item>
      <el-form-item v-if="form.publishWay === '1'" label="发送时间" prop="sendTime">
        <el-date-picker v-model="form.sendTime" type="datetime" placeholder="选择发送时间"
          value-format="YYYY-MM-DD HH:mm:ss" :disabled-date="disabledPastDate" style="width:100%" :aria-label="'发送时间'" />
      </el-form-item>
      <el-form-item label="过期时间">
        <el-date-picker v-model="form.expireTime" type="datetime" placeholder="选择过期时间(可选)"
          value-format="YYYY-MM-DD HH:mm:ss" style="width:100%" :aria-label="'过期时间'" />
      </el-form-item>
      <el-form-item label="业务模块">
        <el-select v-model="form.bizModule" placeholder="请选择业务模块" clearable style="width:100%" :aria-label="'业务模块'">
          <el-option v-for="opt in bizModuleOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
        </el-select>
      </el-form-item>
      <el-form-item label="业务ID">
        <el-input v-model="form.bizId" placeholder="关联业务对象ID(可选)" style="width:100%" :aria-label="'业务ID'" />
      </el-form-item>
      <el-form-item label="备注">
        <el-input v-model="form.remark" placeholder="备注(可选)" style="width:100%" :aria-label="'备注'" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="handleSubmit">发送</el-button>
    </template>
  </el-dialog>
  <!-- 模板选择弹窗 -->
  <el-dialog v-model="templateDialogVisible" title="选择消息模板" width="640px" append-to-body>
    <div style="margin-bottom:12px;display:flex;gap:8px">
      <el-input v-model="templateQuery" placeholder="按模板名称/编码搜索" clearable style="width:220px" :aria-label="'搜索模板'" @keyup.enter="loadTemplates" />
      <el-button type="primary" @click="loadTemplates">查询</el-button>
    </div>
    <el-alert v-if="templateLoadError" type="error" :closable="false" show-icon :title="`模板列表加载失败：${templateLoadError}`" style="margin-bottom: 12px">
      <el-button size="small" plain @click="loadTemplates">重试</el-button>
    </el-alert>
    <el-table :data="templateList" height="320" size="small" highlight-current-row @current-change="onTemplateCurrentChange">
      <el-table-column label="模板名称" prop="templateName" min-width="140" show-overflow-tooltip />
      <el-table-column label="模板编码" prop="templateKey" width="130" />
      <el-table-column label="标题模板" prop="templateTitle" min-width="160" show-overflow-tooltip />
      <el-table-column label="状态" width="70" align="center">
        <template #default="{ row }">
          <el-tag v-if="row.status === '0'" type="success" size="small">启用</el-tag>
          <el-tag v-else type="info" size="small">停用</el-tag>
        </template>
      </el-table-column>
    </el-table>
    <template #footer>
      <el-button @click="templateDialogVisible = false">取消</el-button>
      <el-button type="primary" :disabled="!currentTemplate" @click="confirmTemplate">使用此模板</el-button>
    </template>
  </el-dialog>
  <!-- 模板变量填写弹窗 -->
  <el-dialog v-model="varDialogVisible" title="填写模板变量" width="520px" append-to-body>
    <el-form label-width="100px">
      <el-form-item v-for="v in templateVars" :key="v" :label="`{${v}}`">
        <el-input v-model="varForm[v]" :placeholder="`请输入 ${v} 的值`" :aria-label="`请输入 ${v} 的值`" />
      </el-form-item>
      <el-form-item label="渲染预览">
        <div class="render-preview">
          <div><b>{{ renderPreview.title }}</b></div>
          <div v-html="sanitizeRichText(renderPreview.content)" />
        </div>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="varDialogVisible = false">取消</el-button>
      <el-button type="primary" @click="applyTemplate">应用并发送</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, reactive, watch, computed, shallowRef, onBeforeUnmount } from 'vue'
import { Document } from '@element-plus/icons-vue'
import type { FormInstance, FormRules } from 'element-plus'
import ElMessage from 'element-plus/es/components/message/index'
import '@wangeditor/editor/dist/css/style.css'
import { Editor, Toolbar } from '@wangeditor/editor-for-vue'
import type { IDomEditor, IEditorConfig, IToolbarConfig } from '@wangeditor/editor'
import { sendMessage, getMessageTemplateList, type MessageSendDTO, type MessageTemplate } from '@/api/modules/message'
import { getDictDataByType } from '@/api/modules/dict'
import { getUserList } from '@/api/modules/user'
import { getRoleList } from '@/api/modules/role'
import { getDeptList } from '@/api/modules/dept'
import { sanitizeRichText } from '@/utils/sanitize'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [boolean]; success: [] }>()

const visible = ref(props.modelValue)
watch(() => props.modelValue, (v) => { visible.value = v })
watch(visible, (v) => { emit('update:modelValue', v) })

const formRef = ref<FormInstance>()
const submitting = ref(false)

// 富文本编辑器
const editorRef = shallowRef<IDomEditor>()
const toolbarConfig: Partial<IToolbarConfig> = {}
const editorConfig: Partial<IEditorConfig> = { placeholder: '请输入消息内容(支持富文本)' }
function handleEditorCreated(editor: IDomEditor) {
  editorRef.value = editor
}
onBeforeUnmount(() => {
  editorRef.value?.destroy()
})

const typeDict = ref<any[]>([])
const priorityDict = ref<any[]>([])
const scopeDict = ref<any[]>([])
const userOptions = ref<any[]>([])
const userLoading = ref(false)
const roleOptions = ref<any[]>([])
const deptOptions = ref<any[]>([])
const dictError = ref('')
const roleDeptError = ref('')
const userSearchError = ref('')
const lastUserQuery = ref('')
const templateLoadError = ref('')

function errText(e: unknown, fallback: string) {
  const anyErr = e as { response?: { data?: { msg?: string } }; message?: string } | null
  return anyErr?.response?.data?.msg || anyErr?.message || fallback
}

const bizModuleOptions = [
  { label: '审批', value: 'approval' },
  { label: '告警', value: 'alert' },
  { label: '通知', value: 'notice' },
  { label: 'AI诊断', value: 'ai-diagnosis' }
]

const form = reactive<MessageSendDTO>({
  messageTitle: '', messageContent: '', messageType: '', priority: '0',
  receiveScope: 'A', targetUserIds: [], targetRoleIds: [], targetDeptIds: [],
  publishWay: '0', sendTime: '', expireTime: '', bizModule: '', bizId: '', remark: '',
  templateKey: '', variables: {}, channels: ['station']
})

// 模板选择
const templateDialogVisible = ref(false)
const templateQuery = ref('')
const templateList = ref<MessageTemplate[]>([])
const currentTemplate = ref<MessageTemplate | null>(null)
const varDialogVisible = ref(false)
const templateVars = ref<string[]>([])
const varForm = reactive<Record<string, string>>({})
const selectedTemplate = ref<MessageTemplate | null>(null)

const renderPreview = computed(() => {
  const title = renderVars(selectedTemplate.value?.templateTitle || '')
  const content = renderVars(selectedTemplate.value?.templateContent || '')
  return { title, content }
})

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
  for (const key of templateVars.value) {
    result = result.split(`{${key}}`).join(varForm[key] || `{${key}}`)
  }
  return result
}

async function openTemplateDialog() {
  templateQuery.value = ''
  currentTemplate.value = null
  await loadTemplates()
  templateDialogVisible.value = true
}

async function loadTemplates() {
  templateLoadError.value = ''
  try {
    const res = await getMessageTemplateList({ pageNum: 1, pageSize: 50, templateName: templateQuery.value, status: '0' })
    templateList.value = res.data?.data?.records || []
  } catch (e: unknown) {
    templateList.value = []
    templateLoadError.value = errText(e, '获取模板列表失败')
    ElMessage.error(templateLoadError.value)
  }
}

function onTemplateCurrentChange(row: MessageTemplate | null) {
  currentTemplate.value = row
}

function confirmTemplate() {
  if (!currentTemplate.value) return
  selectedTemplate.value = currentTemplate.value
  const tpl = currentTemplate.value
  templateVars.value = extractVars((tpl.templateTitle || '') + (tpl.templateContent || ''))
  Object.keys(varForm).forEach(k => delete varForm[k])
  if (templateVars.value.length > 0) {
    templateDialogVisible.value = false
    varDialogVisible.value = true
  } else {
    applyTemplate()
  }
}

function applyTemplate() {
  if (!selectedTemplate.value) return
  const tpl = selectedTemplate.value
  form.templateKey = tpl.templateKey
  form.variables = { ...varForm }
  form.messageTitle = renderPreview.value.title
  form.messageContent = renderPreview.value.content
  if (tpl.templateType) form.messageType = tpl.templateType
  if (tpl.priority) form.priority = tpl.priority
  if (tpl.channels) form.channels = (tpl.channels || 'station').split(',').filter((c: string) => c)
  varDialogVisible.value = false
  templateDialogVisible.value = false
  ElMessage.success('已应用模板,可直接编辑后发送')
}

function clearTemplate() {
  form.templateKey = ''
  form.variables = {}
  selectedTemplate.value = null
}

const rules: FormRules = {
  messageTitle: [{ required: true, message: '请输入消息标题', trigger: 'blur' }],
  messageType: [{ required: true, message: '请选择消息类型', trigger: 'change' }],
  priority: [{ required: true, message: '请选择优先级', trigger: 'change' }],
  receiveScope: [{ required: true, message: '请选择接收范围', trigger: 'change' }],
  messageContent: [{ required: true, message: '请输入消息内容', trigger: 'blur' }],
  targetUserIds: [{ required: true, message: '请选择接收用户', trigger: 'change' }],
  targetRoleIds: [{ required: true, message: '请选择接收角色', trigger: 'change' }],
  targetDeptIds: [{ required: true, message: '请选择接收部门', trigger: 'change' }],
  sendTime: [{ required: true, message: '请选择发送时间', trigger: 'change' }]
}

async function loadDicts() {
  dictError.value = ''
  try {
    const [typeRes, priRes, scopeRes] = await Promise.all([
      getDictDataByType('sys_message_type'),
      getDictDataByType('sys_message_priority'),
      getDictDataByType('sys_message_scope')
    ])
    typeDict.value = typeRes.data?.data || []
    priorityDict.value = priRes.data?.data || []
    scopeDict.value = scopeRes.data?.data || []
  } catch (e: unknown) {
    typeDict.value = []
    priorityDict.value = []
    scopeDict.value = []
    dictError.value = errText(e, '获取字典失败')
  }
}

async function loadRoleAndDept() {
  roleDeptError.value = ''
  try {
    const [roleRes, deptRes] = await Promise.all([
      getRoleList({ pageNum: 1, pageSize: 999 }),
      getDeptList({})
    ])
    roleOptions.value = roleRes.data?.data?.records || []
    deptOptions.value = deptRes.data?.data || []
  } catch (e: unknown) {
    roleOptions.value = []
    deptOptions.value = []
    roleDeptError.value = errText(e, '获取角色/部门失败')
  }
}

async function searchUsers(query: string) {
  if (!query) { userOptions.value = []; userSearchError.value = ''; return }
  lastUserQuery.value = query
  userLoading.value = true
  userSearchError.value = ''
  try {
    const res = await getUserList({ pageNum: 1, pageSize: 20, userName: query })
    userOptions.value = res.data?.data?.records || []
  } catch (e: unknown) {
    userOptions.value = []
    userSearchError.value = `用户搜索失败：${errText(e, '请求失败')}`
  } finally { userLoading.value = false }
}

function onScopeChange() {
  form.targetUserIds = []
  form.targetRoleIds = []
  form.targetDeptIds = []
}

function disabledPastDate(date: Date) {
  return date.getTime() < Date.now() - 86400000
}

function stripHtml(html: string): string {
  const div = document.createElement('div')
  div.innerHTML = html
  return div.textContent || ''
}

function resetForm() {
  Object.assign(form, {
    messageTitle: '', messageContent: '', messageType: '', priority: '0',
    receiveScope: 'A', targetUserIds: [], targetRoleIds: [], targetDeptIds: [],
    publishWay: '0', sendTime: '', expireTime: '', bizModule: '', bizId: '', remark: '',
    templateKey: '', variables: {}, channels: ['station']
  })
  selectedTemplate.value = null
  formRef.value?.clearValidate()
}

function handleClose() {
  resetForm()
}

async function handleSubmit() {
  if (!stripHtml(form.messageContent).trim()) {
    ElMessage.warning('请输入消息内容')
    return
  }
  if (!form.channels || form.channels.length === 0) {
    ElMessage.warning('请至少选择一个通知渠道')
    return
  }
  await formRef.value?.validate()
  submitting.value = true
  try {
    const payload: MessageSendDTO = { ...form }
    if (form.receiveScope !== 'U') delete payload.targetUserIds
    if (form.receiveScope !== 'R') delete payload.targetRoleIds
    if (form.receiveScope !== 'D') delete payload.targetDeptIds
    if (form.publishWay !== '1') delete payload.sendTime
    const res = await sendMessage(payload)
    if (res.data?.code === 200) {
      ElMessage.success(res.data.msg || '发送成功')
      visible.value = false
      emit('success')
      resetForm()
    } else {
      ElMessage.error(res.data?.msg || '发送失败')
    }
  } catch (e: unknown) {
    ElMessage.error((e as any)?.response?.data?.msg || '发送失败')
  } finally {
    submitting.value = false
  }
}

watch(() => props.modelValue, (v) => {
  if (v) {
    loadDicts()
    loadRoleAndDept()
  }
})
</script>

<style scoped>
.template-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.user-search-error {
  margin-top: 4px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-warning);
  display: flex;
  align-items: center;
  gap: 6px;
}
.render-preview {
  width: 100%;
  padding: 8px 12px;
  border: 1px solid var(--border-color-lighter);
  border-radius: var(--kk-radius-xs);
  background: var(--bg-color-tertiary);
  font-size: var(--kk-font-size-body);
  line-height: 1.6;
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
  height: 240px;
  overflow-y: auto;
}
.text-tertiary { color: var(--kk-text-tertiary); }
.text-xs { font-size: var(--kk-font-size-body); }
</style>