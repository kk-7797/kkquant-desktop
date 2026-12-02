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
              :disabled="testingForm"
              @click="testByok(cfg)"
            >
              测试
            </el-button>
            <el-button
              v-if="cfg.providerType !== 'gateway'"
              size="small"
              text
              @click="startEdit(cfg)"
            >
              编辑
            </el-button>
            <el-button
              v-if="cfg.providerType !== 'gateway'"
              size="small"
              text
              type="danger"
              @click="removeConfig(cfg.id)"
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

      <el-divider content-position="left">{{ editingId ? '编辑模型' : '添加自有模型（BYOK）' }}</el-divider>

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
            <el-input v-model="form.baseUrl" placeholder="https://api.deepseek.com/v1；也可粘完整 /chat/completions 地址" />
            <div class="field-hint">支持 /v1、/v2；LongCat 的 /openai 会自动补 /v1。粘贴完整 endpoint 也会自动去掉。</div>
          </el-form-item>
          <el-form-item label="API Key">
            <el-input
              v-model="form.apiKey"
              type="password"
              show-password
              :placeholder="editingId ? '留空则保持原密钥' : 'sk-...'"
            />
          </el-form-item>
          <el-form-item label="模型名">
            <el-input v-model="form.modelId" placeholder="deepseek-chat / gpt-4o-mini / claude-3-5-sonnet-20241022" />
          </el-form-item>
        </template>
        <el-form-item>
          <div class="form-actions">
            <el-button type="primary" :disabled="!canSave" @click="save">
              {{ editingId ? '保存修改' : '保存并启用' }}
            </el-button>
            <el-button
              v-if="form.providerType !== 'scripted'"
              :loading="testingForm"
              :disabled="!canTest || testingForm || Boolean(testingCfgId)"
              @click="testForm"
            >
              测试
            </el-button>
            <el-button v-if="editingId" @click="cancelEdit">取消</el-button>
            <span v-if="saveDisabledReason" class="save-reason">{{ saveDisabledReason }}</span>
          </div>
          <div v-if="formTest" class="form-test" :class="{ 'is-error': !formTest.ok }">
            最近测试：{{ formTest.message }}（{{ formTest.testedAt }}）
          </div>
        </el-form-item>
      </el-form>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, reactive, computed, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { useAgentModelStore } from '@/stores/agent'
import { useUserStore } from '@/stores/user'
import { DISABLE_ALL_LOCKS } from '@/config/locks'
import type { ModelConfig, ProviderType } from '@kk/agent-core'
import type { RoutePreference } from '@kk/agent-core'
import { getAiChannels, testAiChannel } from '@/api/modules/ai'
import { platformFetch, ensureOutboundHost } from '@/config/server'
import {
  baseUrlFromEndpoint,
  explainModelHttpError,
  modelChatCandidates,
  modelChatEndpoint,
  normalizeApiKey,
  normalizeModelBaseUrl,
  type ModelProtocol,
} from '@/config/modelEndpoint'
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

/** 正在编辑的配置 id；为空表示新增。 */
const editingId = ref('')
/** 编辑时密钥库里已经有密钥：API Key 留空表示沿用旧密钥。 */
const editingHasKey = ref(false)

type ModelTestResult = { ok: boolean; message: string; testedAt: string; baseUrl?: string }
/** 弹窗内测试结果：ElMessage 会被弹窗遮罩挡住，必须内联显示。 */
const formTest = ref<ModelTestResult | null>(null)
const testingForm = ref(false)
/** 表单测试序号：取消/重开后，旧请求晚到的结果不能再写回表单。 */
let formTestSeq = 0
/** 表单内容版本：测试期间改了地址/Key/模型，旧结果也不能回填。 */
let formRevision = 0
/** 测试成功后回填 Base URL 时，不要让 watch 把刚出的结果清掉。 */
const updatingFormFromTest = ref(false)

// 改了地址、Key 或模型，旧测试结论就失效，避免“测试通过”停在旧配置上误导保存。
watch(
  () => [form.providerType, form.baseUrl, form.apiKey, form.modelId],
  () => {
    if (!updatingFormFromTest.value) {
      formRevision += 1
      formTest.value = null
    }
  },
  { flush: 'sync' }
)

const canSave = computed(() => !saveDisabledReason.value)

/** 表单里的“测试”只验证当前输入，不要求先填名称。 */
const canTest = computed(() => {
  if (form.providerType === 'scripted') return false
  if (!form.baseUrl.trim() || !form.modelId.trim()) return false
  if (!form.apiKey.trim() && !(editingId.value && editingHasKey.value)) return false
  return true
})

/** 保存按钮为什么不能点：弹窗内 ElMessage 会被遮罩挡住，原因必须内联显示 */
const saveDisabledReason = computed(() => {
  if (!form.label.trim()) return '填写配置名称（列表里用来区分）。'
  if (form.providerType === 'scripted') return ''
  if (!form.baseUrl.trim()) return '填写接口地址（Base URL）。'
  if (!form.apiKey.trim() && !(editingId.value && editingHasKey.value)) return '填写 API Key。'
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

function resetForm() {
  formTestSeq += 1
  form.label = ''
  form.baseUrl = ''
  form.apiKey = ''
  form.modelId = ''
  form.providerType = 'custom'
  editingId.value = ''
  editingHasKey.value = false
  formTest.value = null
  testingForm.value = false
}

async function startEdit(cfg: ModelConfig) {
  formTestSeq += 1
  formTest.value = null
  testingForm.value = false
  editingId.value = cfg.id
  form.providerType = cfg.providerType
  form.label = cfg.label
  form.baseUrl = cfg.baseUrl
  form.apiKey = ''
  form.modelId = cfg.models[0]?.id ?? ''
  // 冷启动时密钥是异步补水的；先补一次，编辑时才能判断“留空是否可沿用旧密钥”。
  await models.hydrateApiKeys()
  const live = models.configs.find((c) => c.id === cfg.id)
  editingHasKey.value = Boolean(live?.apiKey)
}

function cancelEdit() {
  resetForm()
}

async function removeConfig(id: string) {
  if (editingId.value === id) resetForm()
  await models.removeConfig(id)
}

async function save() {
  const wasEditing = Boolean(editingId.value)
  const existing = editingId.value
    ? models.configs.find((c) => c.id === editingId.value)
    : undefined
  const isScripted = form.providerType === 'scripted'
  const modelId = isScripted ? 'scripted-demo' : form.modelId.trim()
  const baseUrl = isScripted ? '' : normalizeModelBaseUrl(form.baseUrl)
  const apiKey = isScripted ? '' : normalizeApiKey(form.apiKey) || existing?.apiKey || ''
  const existingModel = existing?.models[0]
  const cfg: ModelConfig = {
    id: existing?.id ?? `byok-${Date.now()}`,
    vendor: form.providerType === 'anthropic' ? 'anthropic' : 'custom',
    providerType: form.providerType,
    label: form.label.trim(),
    // 演示模式不需要真 key；编辑时留空则沿用密钥库里的旧 key
    apiKey,
    baseUrl,
    models: [
      {
        id: modelId,
        label: modelId,
        capabilities: existingModel?.capabilities ?? { toolUse: true, minContextK: 64 },
        price: existingModel?.price ?? { inputPerM: 0, outputPerM: 0 },
        tier: existingModel?.tier ?? 3,
      },
    ],
    priority: existing?.priority ?? 8,
    enabled: existing?.enabled ?? true,
  }
  const problems = await models.upsertConfig(cfg)
  if (problems.length) {
    ElMessage.error(`配置未保存：${problems.map((p) => `${p.field}(${p.problem})`).join('、')}`)
    return
  }
  // 保存动作本身就是用户对该接口地址的授权：把它加入受控出网白名单，
  // 否则测试和真实推理都会被 Rust 侧拦成“目标主机不在允许清单”。
  if (cfg.baseUrl) await ensureOutboundHost(cfg.baseUrl)
  ElMessage.success(
    `已${wasEditing ? '更新' : '保存'}模型「${cfg.label}」，密钥已存入${models.keyStorageLabel}`
  )
  resetForm()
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

async function runTest(channelId: string) {
  testingId.value = channelId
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

/** BYOK 连通性测试：发一条很小的请求，测的就是真实调用所用的地址与密钥。
 *  单机模式没有服务端渠道可测，用户填完配置后必须能当场知道通不通，否则只能等到第一次提问失败。
 *  Base URL 允许填域名、/v1、/v2 或完整 endpoint；测试会在同 host 的 v1/v2 间兜底。
 *  超时给 30s：实测 LongCat-2.5 单次往返可达 13s，15s 会把「慢但通」误判成超时。 */
const TEST_TIMEOUT_MS = 30_000
const testingCfgId = ref('')
const cfgTests = ref<Record<string, ModelTestResult>>({})

function testedAtText(): string {
  const d = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

interface TestByokOptions {
  /** 用表单里刚输入的 Key 覆盖配置里的旧 Key。 */
  key?: string
  /** 表单内测试：直接测传入的草稿，不回读已保存配置，也不自动落库。 */
  preferDraft?: boolean
  /** 结果写进哪个 key；表单测试用独立 key，避免污染列表里的测试结论。 */
  resultId?: string
  /** 表单测试不自动保存修正后的 Base URL，留给用户点保存。 */
  autoCorrect?: boolean
}

async function testByok(
  cfg: ModelConfig,
  opts: TestByokOptions = {}
): Promise<ModelTestResult | null> {
  if (testingCfgId.value) return null
  const modelId = cfg.models[0]?.id || ''
  const normalizedBase = normalizeModelBaseUrl(cfg.baseUrl || '')
  if (!normalizedBase || !modelId) {
    ElMessage.warning('该配置缺少 Base URL 或模型名，请删除后重新添加')
    return null
  }
  const resultId = opts.resultId ?? cfg.id
  testingCfgId.value = cfg.id
  try {
    await ensureOutboundHost(normalizedBase)
    // 冷启动时密钥是异步补水的：没补上就再补一次，避免拿空 key 去测出假的 401
    if (!opts.preferDraft && !cfg.apiKey) await models.hydrateApiKeys()
    const live = opts.preferDraft ? cfg : (models.configs.find((c) => c.id === cfg.id) ?? cfg)
    const liveApiKey = normalizeApiKey(opts.key ?? live.apiKey)
    if (!liveApiKey) {
      ElMessage.warning('没读到该配置的密钥：请重新保存一次配置后再测试')
      return null
    }
    const protocol: ModelProtocol =
      live.providerType === 'anthropic' || live.vendor === 'anthropic' ? 'anthropic' : 'openai'
    const candidates = modelChatCandidates(live.baseUrl, protocol)
    if (!candidates.length) {
      ElMessage.warning('Base URL 无效，请检查是否以 http:// 或 https:// 开头')
      return null
    }

    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), TEST_TIMEOUT_MS)
    let okEndpoint = ''
    let okText = ''
    let okMs = 0
    let lastFail: { status: number; text: string; endpoint: string } | null = null
    // 兜底路径可能返回 404；如果前面已经有 401/403，404 只是“这条路径不存在”，
    // 不能拿它盖掉真正的鉴权失败。
    let firstAuthFail: { status: number; text: string; endpoint: string } | null = null
    try {
      for (const endpoint of candidates) {
        const headers: Record<string, string> =
          protocol === 'anthropic'
            ? {
                'x-api-key': liveApiKey,
                'anthropic-version': '2023-06-01',
                'Content-Type': 'application/json',
                Accept: 'application/json',
              }
            : {
                Authorization: `Bearer ${liveApiKey}`,
                'Content-Type': 'application/json',
                Accept: 'application/json',
              }
        const body: Record<string, unknown> =
          protocol === 'anthropic'
            ? {
                model: modelId,
                max_tokens: 32,
                messages: [{ role: 'user', content: 'ping' }],
              }
            : {
                model: modelId,
                messages: [{ role: 'user', content: 'ping' }],
                // 不要用 max_tokens=1：部分推理模型（LongCat 等）会先花思考 token，
                // 1 个 token 容易被判成参数不合法或直接空响应。32 仍然足够小。
                max_tokens: 32,
                stream: false,
              }

        const t0 = performance.now()
        let resp = await platformFetch(endpoint, {
          method: 'POST',
          headers,
          body: JSON.stringify(body),
          signal: controller.signal,
        })
        let text = await resp.text()
        // 有的 OpenAI 兼容服务不接受 max_tokens（或要求别的字段），
        // 400 时用最小合法体再试一次，不把参数问题误判成网络问题。
        if (!resp.ok && resp.status === 400 && protocol === 'openai') {
          const retryBody = { ...body }
          delete retryBody.max_tokens
          resp = await platformFetch(endpoint, {
            method: 'POST',
            headers,
            body: JSON.stringify(retryBody),
            signal: controller.signal,
          })
          text = await resp.text()
        }
        if (resp.ok) {
          okEndpoint = endpoint
          okText = text
          okMs = Math.round(performance.now() - t0)
          break
        }
        lastFail = { status: resp.status, text, endpoint }
        if ((resp.status === 401 || resp.status === 403) && !firstAuthFail) {
          firstAuthFail = { status: resp.status, text, endpoint }
        }
        // 403/429 是权限或额度问题，换路径也没用，直接停。
        if (resp.status === 403 || resp.status === 429) break
        // 401 只有“apikey not found”才可能是路由问题（讯飞 /v1 对只在 /v2 生效的 Key）。
        // LongCat 的“无效的AppId / invalid_api_key”是 Key 本身无效，继续试 /v2 只会
        // 拿到 404，把真正的 401 原因盖掉。
        if (resp.status === 401 && !/apikey not found/i.test(text)) break
      }
    } finally {
      clearTimeout(timer)
    }

    if (!okEndpoint) {
      const fail =
        lastFail && lastFail.status !== 404 ? lastFail : (firstAuthFail ?? lastFail)
      const msg = fail
        ? explainModelHttpError(fail.status, fail.text, fail.endpoint)
        : '所有候选地址都没有响应'
      const result: ModelTestResult = { ok: false, message: msg, testedAt: testedAtText() }
      cfgTests.value[resultId] = result
      ElMessage.error(`测不通：${msg}`)
      return result
    }

    let model = modelId
    try {
      const json = JSON.parse(okText)
      model = json?.model || json?.message?.model || modelId
    } catch {
      // 非 JSON 响应：HTTP 200 就按连通处理，模型名回落到配置值
    }

    // v1/v2 或 /openai 少写版本段时，测试会自己找到能用的路径；
    // 找到后把 Base URL 自动修正到同一条路径，避免“测试通了、对话还走旧地址”。
    let corrected = ''
    const actualBase = baseUrlFromEndpoint(okEndpoint, protocol)
    const primary = modelChatEndpoint(normalizedBase, protocol)
    const targetBase = okEndpoint === primary ? normalizedBase : actualBase
    const configuredRaw = (live.baseUrl || '').trim().replace(/\/+$/, '')
    if (opts.autoCorrect !== false && !opts.preferDraft && targetBase && targetBase !== configuredRaw) {
      const updated = { ...live, baseUrl: targetBase, apiKey: liveApiKey }
      const problems = await models.upsertConfig(updated)
      if (!problems.length) {
        corrected = `；已自动把 Base URL 修正为 ${targetBase}`
      }
    }

    const usedPath = (() => {
      try {
        return new URL(okEndpoint).pathname
      } catch {
        return okEndpoint
      }
    })()
    const msg = `连通正常 ${okMs}ms · ${model} · ${usedPath}${corrected}`
    const result: ModelTestResult = {
      ok: true,
      message: msg,
      testedAt: testedAtText(),
      baseUrl: targetBase || normalizedBase,
    }
    cfgTests.value[resultId] = result
    ElMessage.success(msg)
    return result
  } catch (e) {
    const aborted = e instanceof DOMException && e.name === 'AbortError'
    const raw = (e as Error)?.message || ''
    // 底层报错（Failed to fetch / fetch failed / dns error）对用户没有信息量，
    // 统一翻成可操作的提示；HTTP 层的 401/403/429 已在上面的 !resp.ok 分支处理。
    const msg = aborted
      ? `请求超时（${TEST_TIMEOUT_MS / 1000}s 没响应）`
      : /failed to fetch|fetch failed|network|dns|connect|econn/i.test(raw)
        ? `连不上 ${normalizedBase}（服务没起 / 地址或端口不对 / 被网络或 CORS 拦住）${raw ? `：${raw}` : ''}`
        : (raw || '网络连接失败')
    const result: ModelTestResult = { ok: false, message: msg, testedAt: testedAtText() }
    cfgTests.value[resultId] = result
    ElMessage.error(`测不通：${msg}`)
    return result
  } finally {
    testingCfgId.value = ''
  }
}

/** 保存按钮旁边的“测试”：用表单当前值直接发请求，不要求先保存。
 *  编辑时 Key 留空则沿用密钥库旧 Key；成功后只把修正后的 Base URL 回填到表单，
 *  仍然要用户点“保存修改”才落库。 */
async function testForm() {
  if (testingForm.value || testingCfgId.value) return
  const existing = editingId.value
    ? models.configs.find((c) => c.id === editingId.value)
    : undefined
  const baseUrl = normalizeModelBaseUrl(form.baseUrl)
  const modelId = form.modelId.trim()
  const apiKey = normalizeApiKey(form.apiKey) || existing?.apiKey || ''
  if (!baseUrl) {
    ElMessage.warning('先填 Base URL 再测试')
    return
  }
  if (!modelId) {
    ElMessage.warning('先填模型名再测试')
    return
  }
  if (!apiKey) {
    ElMessage.warning('先填 API Key 再测试')
    return
  }
  const existingModel = existing?.models[0]
  const draft: ModelConfig = {
    id: '__form_test__',
    vendor: form.providerType === 'anthropic' ? 'anthropic' : 'custom',
    providerType: form.providerType,
    label: form.label.trim() || '未命名配置',
    apiKey,
    baseUrl,
    models: [
      {
        id: modelId,
        label: modelId,
        capabilities: existingModel?.capabilities ?? { toolUse: true, minContextK: 64 },
        price: existingModel?.price ?? { inputPerM: 0, outputPerM: 0 },
        tier: existingModel?.tier ?? 3,
      },
    ],
    priority: existing?.priority ?? 8,
    enabled: existing?.enabled ?? true,
  }
  testingForm.value = true
  const seq = ++formTestSeq
  const revision = formRevision
  try {
    const result = await testByok(draft, {
      key: apiKey,
      preferDraft: true,
      resultId: draft.id,
      autoCorrect: false,
    })
    // 用户已经取消编辑/重开弹窗，或测试期间改了地址、Key、模型：
    // 旧请求的结果不再写回表单。
    if (seq !== formTestSeq || revision !== formRevision) return
    if (result?.ok && result.baseUrl) {
      updatingFormFromTest.value = true
      form.baseUrl = result.baseUrl
      updatingFormFromTest.value = false
    }
    formTest.value = result
  } finally {
    if (seq === formTestSeq) testingForm.value = false
  }
}

function open() {
  // 每次打开都回到新增态，避免上次编辑到一半关闭后，重开仍停在旧配置上。
  resetForm()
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

.field-hint {
  width: 100%;
  margin-top: 2px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}

.save-reason {
  margin-left: 10px;
  font-size: 12px;
  color: var(--el-color-warning);
}

.form-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.form-test {
  width: 100%;
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-color-success);
  word-break: break-all;
}

.form-test.is-error {
  color: var(--el-color-danger);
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
