<template>
  <div class="test-chat-wrap">
    <el-card shadow="never" class="test-chat-card">
      <template #header>
        <div class="test-chat-header">
          <span class="test-chat-title">自动化 AI 测试</span>
          <div class="test-chat-header-right">
            <el-tag v-if="sessionId" size="small" type="info" effect="plain">会话:{{ sessionId.slice(0, 8) }}</el-tag>
            <el-button size="small" text @click="resetSession">新会话</el-button>
          </div>
        </div>
        <div class="test-chat-toolbar">
          <el-radio-group v-model="mode" size="small">
            <el-radio-button value="dialog">对话</el-radio-button>
            <el-radio-button value="agent">Agent</el-radio-button>
            <el-radio-button value="team">Agent Team</el-radio-button>
          </el-radio-group>
          <el-select v-model="channelId" size="small" placeholder="自动路由" clearable style="width: 160px">
            <el-option v-for="ch in channelOptions" :key="ch.channelId" :label="ch.displayName" :value="ch.channelId" />
          </el-select>
          <el-select v-if="mode === 'agent'" v-model="agentId" size="small" placeholder="选择 Agent" filterable style="width: 200px">
            <el-option v-for="a in agentOptions" :key="a.agentId" :label="a.agentName" :value="a.agentId" />
          </el-select>
          <el-select v-if="mode === 'team'" v-model="teamId" size="small" placeholder="选择 Agent Team" filterable style="width: 200px">
            <el-option v-for="t in teamOptions" :key="t.teamId" :label="t.teamName" :value="t.teamId" />
          </el-select>
          <span v-if="optionsError" class="options-error">
            {{ optionsError }}
            <el-button link type="primary" size="small" @click="loadOptions">重试</el-button>
          </span>
        </div>
      </template>
      <div ref="msgListRef" class="test-msg-list">
        <el-empty v-if="messages.length === 0" description="输入测试需求,例如:对 kk-quant 做全量单元测试" />
        <div v-for="(msg, idx) in messages" :key="idx" class="test-msg" :class="msg.role">
          <div class="test-msg-avatar">{{ msg.role === 'user' ? '我' : 'AI' }}</div>
          <div class="test-msg-body">
            <div v-if="msg.role === 'assistant' && msg.status === 'streaming' && !msg.content" class="test-msg-text test-typing">正在分析测试需求并生成测试计划…</div>
            <div v-else class="test-msg-text" :class="{ 'is-streaming': msg.status === 'streaming' }">
              <span v-html="renderMarkdown(msg.content)"></span>
              <span v-if="msg.status === 'streaming'" class="stream-cursor">▋</span>
            </div>
            <div v-if="msg.role === 'user' && !msg.status" class="test-msg-actions">
              <el-button size="small" text @click="openSaveTemplateDialog(msg.content)">保存为模板</el-button>
            </div>
            <el-button v-if="msg.role === 'assistant' && msg.status === 'error'" size="small" type="primary" text @click="retry">重试</el-button>
            <AgentThoughtStream v-if="msg.role === 'assistant' && msg.thoughtProcess && msg.thoughtProcess.length > 0" :steps="msg.thoughtProcess" />
          </div>
        </div>
      </div>
      <div class="test-quick-area">
        <span class="test-quick-label">快捷指令</span>
        <el-button v-for="q in testQuickPrompts" :key="q.label" size="small" round :disabled="loading" @click="sendQuickPrompt(q.prompt)">{{ q.label }}</el-button>
        <el-button size="small" round plain @click="templateSelectorVisible = true">从模板开始</el-button>
      </div>
      <div class="test-input-area">
        <el-input v-model="input" type="textarea" :rows="3" :disabled="loading" placeholder="输入测试需求,Enter 发送,Shift+Enter 换行" @keydown.enter.exact.prevent="sendMessage" />
        <el-button v-if="loading" type="danger" plain @click="stopStreaming">停止</el-button>
        <el-button v-else type="primary" :disabled="!input.trim()" @click="sendMessage">发送</el-button>
      </div>
    </el-card>

    <TestTemplateSelector v-model="templateSelectorVisible" @apply="onTemplateApply" />

    <el-dialog v-model="saveTemplateVisible" title="保存为测试模板" width="520px" append-to-body>
      <el-form ref="saveTemplateFormRef" :model="saveTemplateForm" :rules="saveTemplateRules" label-width="90px">
        <el-form-item label="模板名称" prop="promptName">
          <el-input v-model="saveTemplateForm.promptName" placeholder="如:kk-system 全量单测模板" />
        </el-form-item>
        <el-form-item label="变量定义" prop="variables">
          <el-input v-model="saveTemplateForm.variables" placeholder="逗号分隔,如:module,scene" />
        </el-form-item>
        <el-form-item label="模板内容" prop="content">
          <el-input v-model="saveTemplateForm.content" type="textarea" :rows="6" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="saveTemplateVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingTemplate" @click="handleSaveTemplate">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref, reactive } from 'vue'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { useTestChat, testQuickPrompts } from '../composables/useTestChat'
import { useMarkdown } from '@/composables/useMarkdown'
import AgentThoughtStream from './AgentThoughtStream.vue'
import TestTemplateSelector from './TestTemplateSelector.vue'
import { getAiChannels, getAgentPage, getAgentTeamPage, addPrompt, type ChannelVO, type SysAgentVO } from '@/api/modules/ai'

const {
  messages, input, loading, sessionId, msgListRef, isStreaming,
  mode, channelId, agentId, teamId,
  resetSession, sendQuickPrompt, sendMessage, stopStreaming, retry,
} = useTestChat()

const { renderMarkdown } = useMarkdown()

const channelOptions = ref<ChannelVO[]>([])
const agentOptions = ref<SysAgentVO[]>([])
const teamOptions = ref<{ teamId: number; teamName: string }[]>([])
const optionsError = ref('')

function optErrText(e: unknown) {
  const anyErr = e as { response?: { data?: { msg?: string } }; message?: string } | null
  return anyErr?.response?.data?.msg || anyErr?.message || '请求失败'
}

async function loadOptions() {
  optionsError.value = ''
  const [ch, ag, tm] = await Promise.allSettled([
    getAiChannels(),
    getAgentPage({ pageSize: 100, enabled: 1 }),
    getAgentTeamPage({ pageSize: 100, enabled: 1 })
  ])
  const failed: string[] = []
  if (ch.status === 'fulfilled') {
    channelOptions.value = (ch.value.data?.data as ChannelVO[]) || []
  } else {
    channelOptions.value = []
    failed.push(`AI 渠道（${optErrText(ch.reason)}）`)
  }
  if (ag.status === 'fulfilled') {
    agentOptions.value = (ag.value.data?.data as { records?: SysAgentVO[] })?.records || []
  } else {
    agentOptions.value = []
    failed.push(`Agent（${optErrText(ag.reason)}）`)
  }
  if (tm.status === 'fulfilled') {
    teamOptions.value = (tm.value.data?.data as { records?: { teamId: number; teamName: string }[] })?.records || []
  } else {
    teamOptions.value = []
    failed.push(`Agent Team（${optErrText(tm.reason)}）`)
  }
  if (failed.length) optionsError.value = `选项读取失败：${failed.join('；')}`
}

const templateSelectorVisible = ref(false)
function onTemplateApply(content: string) { input.value = content }

const saveTemplateVisible = ref(false)
const savingTemplate = ref(false)
const saveTemplateFormRef = ref<FormInstance>()
const saveTemplateForm = reactive({ promptName: '', variables: '', content: '' })
const saveTemplateRules: FormRules = {
  promptName: [{ required: true, message: '请输入模板名称', trigger: 'blur' }],
  content: [{ required: true, message: '模板内容不能为空', trigger: 'blur' }],
}

function openSaveTemplateDialog(content: string) {
  saveTemplateForm.promptName = ''
  saveTemplateForm.variables = ''
  saveTemplateForm.content = content
  saveTemplateVisible.value = true
}

async function handleSaveTemplate() {
  if (!saveTemplateFormRef.value) return
  await saveTemplateFormRef.value.validate(async (valid) => {
    if (!valid) return
    savingTemplate.value = true
    try {
      await addPrompt({
        promptName: saveTemplateForm.promptName,
        scene: 'test',
        content: saveTemplateForm.content,
        variables: saveTemplateForm.variables || undefined,
        enabled: 1,
        isActive: 0,
      })
      ElMessage.success('模板保存成功')
      saveTemplateVisible.value = false
    } catch {
      ElMessage.error('模板保存失败')
    } finally {
      savingTemplate.value = false
    }
  })
}

onMounted(() => {
  loadOptions()
})
</script>

<style scoped lang="scss">
.test-chat-wrap {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 480px;
}
.test-chat-card {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  :deep(.el-card__body) { flex: 1; display: flex; flex-direction: column; overflow: hidden; min-height: 0; }
}
.test-chat-header { display: flex; align-items: center; justify-content: space-between; }
.test-chat-title { font-size: var(--kk-font-size-md); font-weight: 600; }
.test-chat-header-right { display: flex; align-items: center; gap: 8px; }
.test-chat-toolbar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding-top: 8px; }
.options-error {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-warning);
}
.test-msg-list { flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 14px; padding: 4px 8px 12px; }
.test-msg { display: flex; gap: 10px; align-items: flex-start;
  &.user { flex-direction: row-reverse; .test-msg-body { align-items: flex-end; } .test-msg-text { background: var(--el-color-primary); color: var(--kk-text-invert); border-radius: var(--kk-radius-md) var(--kk-radius-2xs) var(--kk-radius-md) var(--kk-radius-md); } }
}
.test-msg-avatar { width: 32px; height: 32px; border-radius: 50%; flex-shrink: 0; display: flex; align-items: center; justify-content: center; font-size: var(--kk-font-size-sm); font-weight: 600; background: var(--el-fill-color); }
.test-msg-body { display: flex; flex-direction: column; align-items: flex-start; gap: 6px; max-width: 80%; }
.test-msg-actions { opacity: 0; transition: opacity 0.2s; display: flex; gap: 4px; }
.test-msg:hover .test-msg-actions { opacity: 1; }
.test-msg-text { padding: 8px 12px; font-size: var(--kk-font-size-base); line-height: 1.6; word-break: break-word; background: var(--el-fill-color-light); border-radius: var(--kk-radius-2xs) var(--kk-radius-md) var(--kk-radius-md) var(--kk-radius-md);
  :deep(h1), :deep(h2), :deep(h3), :deep(h4) { margin: 8px 0 4px; font-weight: 600; }
  :deep(p) { margin: 4px 0; }
  :deep(ul), :deep(ol) { margin: 4px 0; padding-left: 20px; }
  :deep(code) { padding: 1px 5px; font-family: monospace; font-size: var(--kk-font-size-sm); background: var(--el-fill-color-darker, var(--kk-a-b-100)); border-radius: var(--kk-radius-tag); }
  :deep(.md-code-block) { margin: 8px 0; padding: 10px 12px; font-family: monospace; font-size: var(--kk-font-size-sm); line-height: 1.5; background: var(--el-fill-color-darker, var(--kk-a-b-100)); border-radius: var(--kk-radius-control); overflow-x: auto; white-space: pre; code { padding: 0; background: none; } }
  :deep(table) { margin: 8px 0; border-collapse: collapse; width: 100%; th, td { border: 1px solid var(--el-border-color); padding: 4px 8px; } th { background: var(--el-fill-color); font-weight: 600; } }
}
.test-typing { color: var(--el-text-color-secondary); }
.stream-cursor { display: inline-block; margin-left: 2px; color: var(--el-color-primary); animation: stream-blink 1s step-end infinite; }
@keyframes stream-blink { 0%, 50% { opacity: 1; } 51%, 100% { opacity: 0; } }
.test-quick-area { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 10px 0 0;
  .test-quick-label { font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); }
}
.test-input-area { display: flex; gap: 10px; align-items: flex-end; padding-top: 12px; border-top: 1px solid var(--el-border-color-lighter);
  .el-textarea { flex: 1; }
}
</style>

<style lang="scss">
@import 'highlight.js/styles/github.css';
</style>