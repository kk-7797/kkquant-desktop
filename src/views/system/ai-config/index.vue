<template>
  <div class="ai-config-page">
    <TitleArea title="AI 配置" subtitle="管理 AI 通道、智能体（Agent）与提示词模板" />

    <el-tabs v-model="activeTab" class="cfg-tabs" @tab-change="onTabChange">
      <!-- 通道 -->
      <el-tab-pane label="AI 通道" name="channels">
        <el-card shadow="never">
          <StateBlock v-if="channelsError" type="error" :title="`AI 通道加载失败：${channelsError}`">
              <el-button type="primary" @click="loadChannels">重试</el-button>
            </StateBlock>
            <DataTable v-else :data="channels" :loading="loading" stripe>
            <el-table-column prop="channelId" label="通道 ID" width="120" />
            <el-table-column prop="channelName" label="通道名称" min-width="160" />
            <el-table-column prop="channelType" label="类型" width="140" />
            <el-table-column prop="model" label="模型" min-width="160" />
            <el-table-column label="状态" width="100" align="center">
              <template #default="{ row }">
                <el-tag :type="row.enabled === 0 ? 'success' : 'info'" size="small">
                  {{ row.enabled === 0 ? '启用' : '停用' }}
                </el-tag>
              </template>
            </el-table-column>
          </DataTable>
        </el-card>
      </el-tab-pane>

      <!-- 智能体 -->
      <el-tab-pane label="智能体" name="agents">
        <el-card shadow="never">
          <StateBlock v-if="agentsError" type="error" :title="`智能体列表加载失败：${agentsError}`">
              <el-button type="primary" @click="loadAgents">重试</el-button>
            </StateBlock>
            <DataTable v-else :data="agents" :loading="loading" stripe>
            <el-table-column prop="agentId" label="ID" width="100" />
            <el-table-column prop="agentName" label="名称" min-width="180" />
            <el-table-column prop="agentKey" label="标识" width="160" />
            <el-table-column prop="description" label="描述" min-width="220" show-overflow-tooltip />
            <el-table-column label="状态" width="100" align="center">
              <template #default="{ row }">
                <el-tag :type="row.enabled === 1 ? 'success' : 'info'" size="small">
                  {{ row.enabled === 1 ? '启用' : '停用' }}
                </el-tag>
              </template>
            </el-table-column>
          </DataTable>
        </el-card>
      </el-tab-pane>

      <!-- 提示词模板 -->
      <el-tab-pane label="提示词模板" name="prompts">
        <el-card shadow="never">
          <template #header>
            <div class="card-head">
              <span>提示词模板</span>
              <el-button type="primary" size="small" :icon="Plus" @click="openCreate">新建模板</el-button>
            </div>
          </template>
          <StateBlock v-if="promptsError" type="error" :title="`提示词模板加载失败：${promptsError}`">
              <el-button type="primary" @click="loadPrompts">重试</el-button>
            </StateBlock>
            <DataTable v-else :data="prompts" :loading="loading" stripe>
            <el-table-column prop="promptId" label="ID" width="100" />
            <el-table-column prop="promptName" label="名称" min-width="180" />
            <el-table-column prop="scene" label="场景" width="140" />
            <el-table-column prop="content" label="内容" min-width="260" show-overflow-tooltip />
            <el-table-column label="状态" width="100" align="center">
              <template #default="{ row }">
                <el-tag :type="row.enabled === 1 ? 'success' : 'info'" size="small">
                  {{ row.enabled === 1 ? '启用' : '停用' }}
                </el-tag>
              </template>
            </el-table-column>
          </DataTable>
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="dialogVisible" title="新建提示词模板" width="560px" append-to-body>
      <el-form ref="formRef" :model="form" :rules="rules" label-width="90px">
        <el-form-item label="模板名称" prop="promptName">
          <el-input v-model="form.promptName" placeholder="如:kk-system 全量单测模板" />
        </el-form-item>
        <el-form-item label="场景" prop="scene">
          <el-select v-model="form.scene" placeholder="请选择场景" clearable style="width:100%">
            <el-option v-for="opt in sceneOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="内容" prop="content">
          <el-input v-model="form.content" type="textarea" :rows="6" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="handleSave">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Plus } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import type { FormInstance, FormRules } from 'element-plus'
import {
  getAiChannels,
  getAgentPage,
  getPromptPage,
  addPrompt,
  type ChannelVO,
  type SysAgentVO,
  type SysPromptVO
} from '@/api/modules/ai'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'AiConfig' })

const sceneOptions = [
  { label: '策略生成', value: 'strategy' },
  { label: '标的筛选', value: 'screen' },
  { label: '对话', value: 'dialog' },
  { label: '研究分析', value: 'research' },
  { label: '日志诊断', value: 'log-diagnose' },
  { label: '一键修复', value: 'one-click-fix' },
  { label: '测试', value: 'test' }
]

const activeTab = ref('channels')
const loading = ref(false)
const channelsError = ref('')
const agentsError = ref('')
const promptsError = ref('')
const channels = ref<ChannelVO[]>([])
const agents = ref<SysAgentVO[]>([])
const prompts = ref<SysPromptVO[]>([])

const dialogVisible = ref(false)
const saving = ref(false)
const formRef = ref<FormInstance>()
const form = reactive({ promptName: '', scene: 'test', content: '' })
const rules: FormRules = {
  promptName: [{ required: true, message: '请输入模板名称', trigger: 'blur' }],
  content: [{ required: true, message: '模板内容不能为空', trigger: 'blur' }]
}

function errText(e: any, fallback: string) {
  return e?.response?.data?.msg || e?.message || fallback
}
async function loadChannels() {
  loading.value = true
  channelsError.value = ''
  try {
    const res = await getAiChannels()
    channels.value = (res.data?.data as ChannelVO[]) || []
  } catch (e) {
    channels.value = []
    channelsError.value = errText(e, 'AI 通道加载失败')
  } finally { loading.value = false }
}
async function loadAgents() {
  loading.value = true
  agentsError.value = ''
  try {
    const res = await getAgentPage({ pageSize: 100, enabled: 1 })
    agents.value = ((res.data?.data as { records?: SysAgentVO[] })?.records) || []
  } catch (e) {
    agents.value = []
    agentsError.value = errText(e, '智能体列表加载失败')
  } finally { loading.value = false }
}
async function loadPrompts() {
  loading.value = true
  promptsError.value = ''
  try {
    const res = await getPromptPage({ pageNum: 1, pageSize: 100 })
    prompts.value = ((res.data?.data as { records?: SysPromptVO[] })?.records) || []
  } catch (e) {
    prompts.value = []
    promptsError.value = errText(e, '提示词模板加载失败')
  } finally { loading.value = false }
}

function onTabChange() {
  if (activeTab.value === 'channels' && !channels.value.length) loadChannels()
  else if (activeTab.value === 'agents' && !agents.value.length) loadAgents()
  else if (activeTab.value === 'prompts' && !prompts.value.length) loadPrompts()
}

function openCreate() {
  form.promptName = ''
  form.scene = 'test'
  form.content = ''
  dialogVisible.value = true
}
async function handleSave() {
  if (!formRef.value) return
  await formRef.value.validate(async (valid) => {
    if (!valid) return
    saving.value = true
    try {
      await addPrompt({ promptName: form.promptName, scene: form.scene, content: form.content, enabled: 1 })
      ElMessage.success('模板保存成功')
      dialogVisible.value = false
      await loadPrompts()
    } catch {
      ElMessage.error('模板保存失败')
    } finally { saving.value = false }
  })
}

onMounted(loadChannels)
</script>

<style scoped>
.ai-config-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.cfg-tabs :deep(.el-tabs__content) { padding-top: 8px; }
</style>
