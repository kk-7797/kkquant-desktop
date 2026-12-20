<template>
  <el-dialog v-model="visible" title="从模板开始" width="680px" append-to-body @open="loadTemplates">
    <div class="template-selector-search">
      <el-input v-model="keyword" placeholder="按模板名称搜索" clearable style="width: 240px" @keyup.enter="loadTemplates" @clear="loadTemplates" />
      <el-button type="primary" @click="loadTemplates">查询</el-button>
    </div>
    <el-alert v-if="loadError" type="error" :closable="false" show-icon :title="`模板列表加载失败：${loadError}`" style="margin-bottom: 12px">
      <el-button size="small" plain @click="loadTemplates">重试</el-button>
    </el-alert>
    <el-table :data="templateList" v-loading="loading" height="300" size="small" highlight-current-row @current-change="onCurrentChange">
      <el-table-column label="模板名称" prop="promptName" min-width="160" show-overflow-tooltip />
      <el-table-column label="变量" width="120">
        <template #default="{ row }">
          <span v-if="parseVariables(row as SysPromptVO).length">{{ formatVars(row as SysPromptVO) }}</span>
          <span v-else style="color: var(--el-text-color-secondary)">无</span>
        </template>
      </el-table-column>
      <el-table-column label="内容预览" min-width="200" show-overflow-tooltip>
        <template #default="{ row }">{{ (row as SysPromptVO).content.slice(0, 60) }}{{ (row as SysPromptVO).content.length > 60 ? '…' : '' }}</template>
      </el-table-column>
    </el-table>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :disabled="!currentTemplate" @click="openVarDialog">选择此模板</el-button>
    </template>
  </el-dialog>

  <el-dialog v-model="varDialogVisible" title="填写模板变量" width="480px" append-to-body>
    <el-form label-width="100px" v-if="selectedTemplate">
      <el-form-item v-for="v in parseVariables(selectedTemplate)" :key="v" :label="v">
        <el-input v-model="varForm[v]" :placeholder="`请输入 {{${v}}}`" />
      </el-form-item>
      <el-form-item v-if="parseVariables(selectedTemplate).length === 0">
        <span style="color: var(--el-text-color-secondary)">该模板无变量,可直接应用</span>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="varDialogVisible = false">取消</el-button>
      <el-button type="primary" @click="confirmApply">应用模板</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, reactive, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { getPromptPage, type SysPromptVO } from '@/api/modules/ai'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [val: boolean]; apply: [content: string] }>()

const visible = ref(props.modelValue)
watch(() => props.modelValue, (v) => { visible.value = v })
watch(visible, (v) => { emit('update:modelValue', v) })

const keyword = ref('')
const loading = ref(false)
const templateList = ref<SysPromptVO[]>([])
const loadError = ref('')
const currentTemplate = ref<SysPromptVO | null>(null)
const varDialogVisible = ref(false)
const selectedTemplate = ref<SysPromptVO | null>(null)
const varForm = reactive<Record<string, string>>({})

async function loadTemplates() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getPromptPage({ scene: 'test', enabled: 1, pageSize: 200, promptName: keyword.value || undefined })
    if (res.data?.code !== undefined && res.data.code !== 200) throw new Error(res.data.msg || '接口返回异常')
    const page = res.data?.data as { records?: SysPromptVO[] } | undefined
    templateList.value = page?.records || []
  } catch (e: unknown) {
    templateList.value = []
    const anyErr = e as { response?: { data?: { msg?: string } }; message?: string } | null
    loadError.value = anyErr?.response?.data?.msg || anyErr?.message || '读取失败'
  } finally {
    loading.value = false
  }
}

function onCurrentChange(row: unknown) {
  currentTemplate.value = row as SysPromptVO | null
}

function parseVariables(template: SysPromptVO): string[] {
  const fromField = template.variables ? String(template.variables).split(',').map(s => s.trim()).filter(Boolean) : []
  const fromContent: string[] = []
  const re = /\{\{(\w+)\}\}/g
  let m: RegExpExecArray | null
  while ((m = re.exec(template.content)) !== null) {
    if (!fromContent.includes(m[1])) fromContent.push(m[1])
  }
  return [...new Set([...fromField, ...fromContent])]
}

/** 变量列表格式化为 {{var1}}, {{var2}}；须在 script 中拼接，
 *  模板插值内不能出现字面 }}（会被解析为插值结束符导致编译失败） */
function formatVars(template: SysPromptVO): string {
  return parseVariables(template).map((v) => '{{' + v + '}}').join(', ')
}

function openVarDialog() {
  if (!currentTemplate.value) return
  selectedTemplate.value = currentTemplate.value
  const vars = parseVariables(selectedTemplate.value)
  vars.forEach(v => { if (!(v in varForm)) varForm[v] = '' })
  varDialogVisible.value = true
}

function confirmApply() {
  if (!selectedTemplate.value) return
  let content = selectedTemplate.value.content
  const vars = parseVariables(selectedTemplate.value)
  for (const v of vars) {
    const val = varForm[v]?.trim()
    if (!val) { ElMessage.warning(`请填写变量: ${v}`); return }
    content = content.replace(new RegExp(`\\{\\{${v}\\}\\}`, 'g'), val)
  }
  varDialogVisible.value = false
  visible.value = false
  emit('apply', content)
}
</script>

<style scoped lang="scss">
.template-selector-search {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}
</style>