<template>
  <el-dialog
    v-model="visible"
    title="策略智能体 · 模型设置"
    width="620px"
    append-to-body
    destroy-on-close
  >
    <div class="model-dialog">
      <el-alert
        v-if="!userStore.isStandalone"
        type="info"
        :closable="false"
        show-icon
        title="后端网关未配置 AI 渠道时，可在此填入自己的模型密钥（BYOK）后立即使用；密钥只保存在本机。"
      />
      <el-alert
        v-else
        type="info"
        :closable="false"
        show-icon
        title="单机模式没有内置模型：填一条你自己的模型服务（接口地址 + 密钥）即可，不需要在本机安装模型；密钥只保存在本机。"
      />

      <el-form label-width="96px" class="model-form">
        <el-form-item label="选路偏好">
          <el-radio-group :model-value="models.preference" @change="onPreference">
            <el-radio-button value="quality">质量优先</el-radio-button>
            <el-radio-button value="balanced">均衡</el-radio-button>
            <el-radio-button value="cost">成本优先</el-radio-button>
          </el-radio-group>
        </el-form-item>
      </el-form>

      <div class="model-list">
        <div v-for="cfg in visibleConfigs" :key="cfg.id" class="model-item">
          <div class="model-item-main">
            <div class="model-item-title">
              {{ cfg.label }}
              <el-tag size="small" :type="cfg.providerType === 'gateway' ? 'success' : 'info'" effect="plain">
                {{ providerLabel(cfg.providerType) }}
              </el-tag>
              <el-tag v-if="!cfg.enabled" size="small" type="warning" effect="plain">已停用</el-tag>
            </div>
            <div class="model-item-sub">
              <span v-if="cfg.providerType === 'gateway'">走后端 kk-ai 网关推理，无需密钥</span>
              <span v-else>{{ cfg.baseUrl }} · {{ cfg.models[0]?.id }}</span>
            </div>
            <div
              v-if="cfgTests[cfg.id]"
              class="model-item-test"
              :class="{ 'is-error': !cfgTests[cfg.id].ok }"
            >
              最近测试：{{ cfgTests[cfg.id].message }}（{{ cfgTests[cfg.id].testedAt }}）
            </div>
          </div>
          <div class="model-item-actions">
            <el-button
              v-if="cfg.providerType !== 'scripted'"
              size="small"
              :loading="testingCfgId === cfg.id"
              @click="testByok(cfg)"
            >
              测试
            </el-button>
            <el-button
              v-if="cfg.providerType !== 'gateway'"
              size="small"
              text
              type="danger"
              @click="models.removeConfig(cfg.id)"
            >
              删除
            </el-button>
          </div>
        </div>
      </div>

      <template v-if="!userStore.isStandalone">
        <el-divider content-position="left">服务端 AI 渠道（KK 网关）</el-divider>

        <div class="channel-list">
          <div v-for="ch in serverChannels" :key="ch.channelId" class="channel-item">
            <div class="channel-main">
              <div class="channel-title">
                {{ ch.displayName }}
                <el-tag size="small" :type="ch.healthStatus === 'UP' ? 'success' : 'danger'" effect="plain">
                  {{ ch.healthStatus || 'UNKNOWN' }}
                </el-tag>
                <el-tag v-if="!ch.hasApiKey" size="small" type="warning" effect="plain">未配置密钥</el-tag>
              </div>
              <div class="channel-sub">{{ ch.channelId }} · {{ ch.model }} · 场景 {{ (ch.scenes || []).join(' / ') }}</div>
              <div v-if="ch.lastTest && !ch.lastTest.ok" class="channel-sub is-error">
                最近测试：{{ ch.lastTest.message }}（{{ ch.lastTest.testedAt }}）
              </div>
            </div>
            <el-button size="small" :loading="testingId === ch.channelId" @click="runTest(ch.channelId)">
              测试
            </el-button>
          </div>
          <div v-if="!serverChannels.length" class="channel-empty">
            {{ channelHint }}
          </div>
        </div>
      </template>
      <el-alert
        v-else
        type="info"
        :closable="false"
        show-icon
        class="standalone-model-tip"
        title="单机模式只认你自己配的模型（BYOK）"
        description="网关渠道在单机下不列、不请求：它要连服务端。你自己填的接口就是唯一出网口——填云端 OpenAI 兼容 / Anthropic 接口即可（不需要在本机装模型），费用由你直接付给该模型服务方。"
      />

      <el-divider content-position="left">添加自有模型（BYOK）</el-divider>

      <el-form label-width="96px" class="model-form">
        <el-form-item label="协议">
          <el-select v-model="form.providerType" style="width: 100%">
            <el-option label="OpenAI 兼容（OpenAI / DeepSeek / GLM / 自定义）" value="custom" />
            <el-option label="Anthropic" value="anthropic" />
            <!-- 演示模式没有密钥：单机"必须自配模型"的口径下原本不列；
                 测试版关锁后（config/locks.ts）列出来，方便不填密钥就跑通工具链 -->
            <el-option
              v-if="!userStore.isStandalone || DISABLE_ALL_LOCKS"
              label="演示模式（无需密钥，脚本化跑通工具链）"
              value="scripted"
            />
          </el-select>
        </el-form-item>
        <el-alert
          v-if="form.providerType === 'scripted'"
          type="warning"
          :closable="false"
          show-icon
          class="scripted-tip"
          title="演示模式不做模型推理，而是按脚本自动调用后端工具：创建一条草稿策略 → 提交回测 → 输出解读。会真实写入一条 DRAFT 策略与一次回测记录。"
        />
        <el-form-item label="名称">
          <el-input v-model="form.label" placeholder="例如：DeepSeek / 演示模式" />
        </el-form-item>
        <template v-if="form.providerType !== 'scripted'">
          <el-form-item label="Base URL">
            <el-input v-model="form.baseUrl" placeholder="https://api.deepseek.com/v1 （Anthropic 填到域名即可）" />
          </el-form-item>
          <el-form-item label="API Key">
            <el-input v-model="form.apiKey" type="password" show-password placeholder="sk-..." />
          </el-form-item>
          <el-form-item label="模型名">
            <el-input v-model="form.modelId" placeholder="deepseek-chat / gpt-4o-mini / claude-3-5-sonnet-20241022" />
          </el-form-item>
        </template>
        <el-form-item>
          <el-button type="primary" :disabled="!canSave" @click="save">保存并启用</el-button>
          <span v-if="saveDisabledReason" class="save-reason">{{ saveDisabledReason }}</span>
        </el-form-item>
      </el-form>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, reactive, computed } from 'vue'
import { ElMessage } from 'element-plus'
import { useAgentModelStore } from '@/stores/agent'
import { useUserStore } from '@/stores/user'
import { DISABLE_ALL_LOCKS } from '@/config/locks'
import type { ModelConfig, ProviderType } from '@kk/agent-core'
import type { RoutePreference } from '@kk/agent-core'
import { getAiChannels, testAiChannel } from '@/api/modules/ai'
import { platformFetch } from '@/config/server'
import { unwrapApi } from '@/utils/api-response'

interface ServerChannel {
  channelId: string
  displayName: string
  providerCode?: string
  model?: string
  scenes?: string[]
  hasApiKey?: boolean
  healthStatus?: string
  lastTest?: { ok?: boolean; message?: string; testedAt?: string } | null
}

const visible = ref(false)
const models = useAgentModelStore()
const userStore = useUserStore()

const serverChannels = ref<ServerChannel[]>([])
const testingId = ref('')
// 单机下网关配置既不展示也不可选：它自己就要连服务端，列出来只会误导
const visibleConfigs = computed(() =>
  userStore.isStandalone
    ? models.configs.filter((c) => c.providerType !== 'gateway')
    : models.configs,
)
const channelHint = ref('读取不到服务端渠道（当前账号可能无 AI 渠道管理权限，可直接用下方 BYOK 或演示模式）')

const form = reactive({
  providerType: 'custom' as ProviderType,
  label: '',
  baseUrl: '',
  apiKey: '',
  modelId: '',
})

const canSave = computed(() => !saveDisabledReason.value)

/** 保存按钮为什么不能点：弹窗内 ElMessage 会被遮罩挡住，原因必须内联显示 */
const saveDisabledReason = computed(() => {
  if (!form.label.trim()) return '填写配置名称（列表里用来区分）。'
  if (form.providerType === 'scripted') return ''
  if (!form.baseUrl.trim()) return '填写接口地址（Base URL）。'
  if (!form.apiKey.trim()) return '填写 API Key。'
  if (!form.modelId.trim()) return '填写模型名。'
  return ''
})

function providerLabel(t: ProviderType): string {
  if (t === 'gateway') return '网关'
  if (t === 'anthropic') return 'Anthropic'
  if (t === 'scripted') return '演示'
  return 'OpenAI 兼容'
}

function onPreference(v: string | number | boolean | undefined) {
  models.setPreference(String(v) as RoutePreference)
}

async function save() {
  const isScripted = form.providerType === 'scripted'
  const modelId = isScripted ? 'scripted-demo' : form.modelId.trim()
  const cfg: ModelConfig = {
    id: `byok-${Date.now()}`,
    vendor: form.providerType === 'anthropic' ? 'anthropic' : 'custom',
    providerType: form.providerType,
    label: form.label.trim(),
    // 演示模式不需要真 key；这里留空，密钥库只保管用户真实填写的
    apiKey: isScripted ? '' : form.apiKey.trim(),
    baseUrl: isScripted ? '' : form.baseUrl.trim().replace(/\/+$/, ''),
    models: [
      {
        id: modelId,
        label: modelId,
        capabilities: { toolUse: true, minContextK: 64 },
        price: { inputPerM: 0, outputPerM: 0 },
        tier: 3,
      },
    ],
    priority: 8,
    enabled: true,
  }
  const problems = await models.upsertConfig(cfg)
  if (problems.length) {
    ElMessage.error(`配置未保存：${problems.map((p) => `${p.field}(${p.problem})`).join('、')}`)
    return
  }
  ElMessage.success(`已保存模型「${cfg.label}」，密钥已存入${models.keyStorageLabel}`)
  form.label = ''
  form.baseUrl = ''
  form.apiKey = ''
  form.modelId = ''
  form.providerType = 'custom'
}

async function loadChannels() {
  // 单机模式：服务端渠道列表属于"要走网关才有的东西"，一条请求都不该发
  if (userStore.isStandalone) {
    serverChannels.value = []
    return
  }
  try {
    const raw = unwrapApi<ServerChannel[]>(await getAiChannels())
    serverChannels.value = Array.isArray(raw) ? raw : []
    if (!serverChannels.value.length) {
      channelHint.value = '服务端未返回任何 AI 渠道，请先在管理后台「AI 渠道管理」创建渠道'
    }
  } catch (e) {
    serverChannels.value = []
    const msg = (e as { message?: string })?.message || '读取失败'
    channelHint.value = `读取服务端渠道失败：${msg}`
  }
}

async function runTest(channelId: string) {  testingId.value = channelId
  try {
    const res = unwrapApi<{ ok?: boolean; message?: string; testedAt?: string }>(
      await testAiChannel(channelId)
    )
    const ok = Boolean(res?.ok)
    const ch = serverChannels.value.find((c) => c.channelId === channelId)
    if (ch) {
      ch.healthStatus = ok ? 'UP' : 'DOWN'
      ch.lastTest = { ok, message: res?.message, testedAt: res?.testedAt }
    }
    if (ok) ElMessage.success('渠道连通性正常，网关对话可用')
    else ElMessage.warning(`渠道不可用：${res?.message || '未知原因'}`)
  } catch (e) {
    ElMessage.error(`测试失败：${(e as { message?: string })?.message || '请求异常'}`)
  } finally {
    testingId.value = ''
  }
}

/** BYOK 连通性测试：只发一条 max_tokens=1 的最小请求，测的就是真实调用所用的地址与密钥。
 *  单机模式没有服务端渠道可测，用户填完配置后必须能当场知道通不通，否则只能等到第一次提问失败。
 *  超时给 30s：实测 LongCat-2.5 单次往返可达 13s，15s 会把「慢但通」误判成超时。 */
const TEST_TIMEOUT_MS = 30_000
const testingCfgId = ref('')
const cfgTests = ref<Record<string, { ok: boolean; message: string; testedAt: string }>>({})

function testedAtText(): string {
  const d = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

async function testByok(cfg: ModelConfig) {
  if (testingCfgId.value) return
  const base = (cfg.baseUrl || '').replace(/\/+$/, '')
  const modelId = cfg.models[0]?.id || ''
  if (!base || !modelId) {
    ElMessage.warning('该配置缺少 Base URL 或模型名，请删除后重新添加')
    return
  }
  testingCfgId.value = cfg.id
  try {
    // 冷启动时密钥是异步补水的：没补上就再补一次，避免拿空 key 去测出假的 401
    if (!cfg.apiKey) await models.hydrateApiKeys()
    const live = models.configs.find((c) => c.id === cfg.id) ?? cfg
    if (!live.apiKey) {
      ElMessage.warning('没读到该配置的密钥：请重新保存一次配置后再测试')
      return
    }
    const isAnthropic = live.providerType === 'anthropic' || live.vendor === 'anthropic'
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), TEST_TIMEOUT_MS)
    const t0 = performance.now()
    try {
      const resp = isAnthropic
        ? await platformFetch(`${base}/v1/messages`, {
            method: 'POST',
            headers: {
              'x-api-key': live.apiKey,
              'anthropic-version': '2023-06-01',
              'Content-Type': 'application/json',
            },
            body: JSON.stringify({
              model: modelId,
              max_tokens: 1,
              messages: [{ role: 'user', content: 'ping' }],
            }),
            signal: controller.signal,
          })
        : await platformFetch(`${base}/chat/completions`, {
            method: 'POST',
            headers: {
              Authorization: `Bearer ${live.apiKey}`,
              'Content-Type': 'application/json',
            },
            body: JSON.stringify({
              model: modelId,
              messages: [{ role: 'user', content: 'ping' }],
              max_tokens: 1,
              temperature: 0,
              stream: false,
            }),
            signal: controller.signal,
          })
      const ms = Math.round(performance.now() - t0)
      const text = await resp.text()
      if (!resp.ok) {
        const msg = `HTTP ${resp.status}：${(text || resp.statusText || '').slice(0, 160)}`
        cfgTests.value[cfg.id] = { ok: false, message: msg, testedAt: testedAtText() }
        ElMessage.error(`测不通：${msg}`)
        return
      }
      let model = modelId
      try {
        const json = JSON.parse(text)
        model = json?.model || json?.message?.model || modelId
      } catch {
        // 非 JSON 响应：HTTP 200 就按连通处理，模型名回落到配置值
      }
      const msg = `连通正常 ${ms}ms · ${model}`
      cfgTests.value[cfg.id] = { ok: true, message: msg, testedAt: testedAtText() }
      ElMessage.success(msg)
    } catch (e) {
      const aborted = e instanceof DOMException && e.name === 'AbortError'
      const raw = (e as Error)?.message || ''
      // 底层报错（Failed to fetch / fetch failed / dns error）对用户没有信息量，
      // 统一翻成可操作的提示；HTTP 层的 401/403/429 已在上面的 !resp.ok 分支处理。
      const msg = aborted
        ? `请求超时（${TEST_TIMEOUT_MS / 1000}s 没响应）`
        : /failed to fetch|fetch failed|network|dns|connect|econn/i.test(raw)
          ? `连不上 ${base}（服务没起 / 地址或端口不对 / 被网络或 CORS 拦住）${raw ? `：${raw}` : ''}`
          : (raw || '网络连接失败')
      cfgTests.value[cfg.id] = { ok: false, message: msg, testedAt: testedAtText() }
      ElMessage.error(`测不通：${msg}`)
    } finally {
      clearTimeout(timer)
    }
  } finally {
    testingCfgId.value = ''
  }
}

function open() {
  // 单机下"演示模式"原本不在选项里；若残留旧值，回到 OpenAI 兼容，避免表单停在一个选不到的状态。
  // 测试版关锁后单机也列演示模式，就不该再把旧值改掉了。
  if (!DISABLE_ALL_LOCKS && userStore.isStandalone && form.providerType === 'scripted') {
    form.providerType = 'custom'
  }
  visible.value = true
  void loadChannels()
}

defineExpose({ open })
</script>

<style scoped lang="scss">
.model-dialog {
  :deep(.el-alert) {
    margin-bottom: 14px;
  }
}

.model-form {
  margin-top: 8px;
}

.save-reason {
  margin-left: 10px;
  font-size: 12px;
  color: var(--el-color-warning);
}

.model-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.model-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}

.model-item-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 600;
}

.model-item-sub {
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.model-item-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: 0 0 auto;
}

.model-item-test {
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-color-success);
  word-break: break-all;
}

.model-item-test.is-error {
  color: var(--el-color-danger);
}

.channel-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.channel-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 12px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}

.channel-main {
  min-width: 0;
}

.channel-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 600;
}

.channel-sub {
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  word-break: break-all;
}

.channel-sub.is-error {
  color: var(--el-color-danger);
}

.channel-empty {
  padding: 6px 2px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
</style>
