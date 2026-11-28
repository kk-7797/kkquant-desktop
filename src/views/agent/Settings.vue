<script setup lang="ts">
// 个人端「设置」：只放用户真正需要配置的项（模式/账号、AI 模型、本机环境、外观），
// 服务端渠道、接入令牌、MCP 等低频能力收进「高级设置」，默认折叠，避免首屏噪音。
import { ref, computed, onMounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Setting, Tools, Star } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { useAppStore } from '@/stores/app'
import { useSettingsStore } from '@/stores/settings'
import { useAgentModelStore } from '@/stores/agent'
import { useChatStore } from '@/stores/chat'
import { getAiChannels, testAiChannel } from '@/api/modules/ai'
import {
  listAgentTokens,
  createAgentToken,
  revokeAgentToken,
  rotateAgentToken,
  type AgentTokenRow,
  type CreatedAgentToken
} from '@/api/modules/agent-token'
import { unwrapApi } from '@/utils/api-response'
import { SPONSOR_CARDS } from '@/constants/sponsor'
import { syncMcpMode, mcpClient } from '@/agent/runtime'
import { hasRealLogin } from '@/agent/auth-bridge'
import { advancedSectionHint, describeCloudLoadError, mcpFailureHint, mcpSuccessLabel, type CloudLoadError } from '@/utils/settings-advanced'
import { getBaseURL } from '@/api/base'
import { getLocalHealth, getLocalTrust, getPythonChoice, type LocalHealth, type PythonChoiceInfo } from '@/api/modules/local'
import { isTauri } from '@/composables/useTauri'
import { engineContractState } from '@/utils/engine-contract'
import { marketStatusText } from '@/utils/personal-workbench'
import AiModelDialog from '@/components/ai-gen/AiModelDialog.vue'
import GuestDataAdoptDialog from '@/components/business/GuestDataAdoptDialog.vue'
import { useGuestDataAdopt } from '@/composables/useGuestDataAdopt'
import { adoptEntryDesc, adoptProbeFeedback } from '@/utils/standalone-adopt'
import MemoryPanel from '@/views/agent/components/MemoryPanel.vue'
import EnvironmentSetupDialog from '@/components/business/EnvironmentSetupDialog.vue'

interface ChannelVO {
  channelId?: string
  channelName?: string
  providerCode?: string
  model?: string
  healthStatus?: string
  hasApiKey?: boolean
  apiKeyMasked?: string
  scenes?: string[]
  lastTest?: { testedAt?: string; message?: string; ok?: boolean }
}

const router = useRouter()
const user = useUserStore()
const app = useAppStore()
const settingsStore = useSettingsStore()
const models = useAgentModelStore()
const chat = useChatStore()

const modelDialogRef = ref<{ open: () => void } | null>(null)

function openModelDialog() {
  modelDialogRef.value?.open()
}

// 单机模式数据：登录后弹过一次「稍后」就再不出现的那个弹窗，这里给常驻入口
const {
  open: adoptOpen,
  preview: adoptPreview,
  checking: adoptChecking,
  probeGuestData,
  dismissGuestAdopt,
  finishGuestAdopt
} = useGuestDataAdopt()

async function openStandaloneAdopt() {
  const result = await probeGuestData()
  const fb = adoptProbeFeedback(result)
  if (fb) ElMessage({ type: fb.type, message: fb.text, duration: 4000 })
}

function onAdoptDismissed() {
  // 设置页是手动入口，不写「以后不再提示」的标记；只是关掉这次的窗
  dismissGuestAdopt()
}

// 本机运行环境（Python / 依赖 / 引擎）
const envSetupOpen = ref(false)
function openEnvSetup() {
  envSetupOpen.value = true
}
function onEnvOpenChange(open: boolean) {
  envSetupOpen.value = open
  // 环境安装/修复会改 Python、依赖与引擎状态，关闭对话框后重新检测一次
  if (!open) void loadRuntime()
}

const health = ref<LocalHealth | null>(null)
const choice = ref<PythonChoiceInfo | null>(null)
const runtimeLoading = ref(false)
const runtimeError = ref('')
/** 健康端点失败、但轻量数据接口能通：引擎活着，只是 /api/health 这次没回来 */
const healthReachable = ref(false)
/** 是否桌面客户端：网页端拿不到 Tauri 命令，Python/venv 探测永远不会有结果 */
const desktopShell = isTauri()

async function loadRuntime() {
  runtimeLoading.value = true
  // P1（2026-11-25 真机）：getPythonChoice 要探解释器与 venv，实测能把整轮检测拖到
  // 40–60 秒。之前两个 invoke 用 Promise.allSettled 一起等，健康结果早就到了，
  // 页面却一直按「health 为 null」渲染成红色的「未连接 / 本机引擎未响应 /
  // 工作台数据不可用」。现在健康先行出结果，Python 信息异步补上。
  const [h] = await Promise.allSettled([getLocalHealth()])
  if (h.status === 'fulfilled') {
    health.value = h.value
    healthReachable.value = true
    runtimeError.value = ''
  } else {
    health.value = null
    // 健康端点失败一次不代表引擎死了：用 /api/trust 这条轻量读二次确认，
    // 只要它通就是「健康检查超时」，不能报成「引擎未响应」。
    const ping = await Promise.allSettled([getLocalTrust()])
    healthReachable.value = ping[0].status === 'fulfilled'
    runtimeError.value = h.reason instanceof Error ? h.reason.message : '本机引擎未响应'
  }
  runtimeLoading.value = false
  void loadPythonChoice()
}

/** Python / venv 信息单独拉：慢，但不该拖住健康状态 */
async function loadPythonChoice() {
  const [c] = await Promise.allSettled([getPythonChoice()])
  choice.value = c.status === 'fulfilled' ? c.value : null
}

/** 在线模式本机引擎按需启动：没响应不是故障，别在这一页判成红色「未连接」 */
const engineIdle = computed(() => user.isOnline && !health.value && !runtimeLoading.value)

/** 引擎能力契约对照：旧运行时包（缺二期冲突拦截）要在这里显式提示，见 D-03 */
const contract = computed(() => engineContractState(health.value))

const runtimeTone = computed(() => {
  if (!health.value) {
    // 检测还没出结论时不能先给红：这一栏之前就是这么误报成「未连接」的
    if (runtimeLoading.value) return 'muted'
    if (engineIdle.value) return 'muted'
    return healthReachable.value ? 'warn' : 'error'
  }
  // 引擎能应答但能力落后：这不是「就绪」，必须给 warn 让用户去更新
  if (contract.value.stale) return 'warn'
  // 引擎应答了、但 Python/依赖还没探测回来：这一栏还不能盖章「就绪」
  if (!choice.value) {
    // D-05：网页端没有 Tauri 命令，getPythonChoice 永远返回 null。
    // 桌面端是「还在探测」，网页端是「探测不了」，不能都停在「检测中…」。
    if (!desktopShell) return health.value.ok ? 'ok' : 'warn'
    return 'muted'
  }
  return health.value.ok && choice.value.venv_ready !== false ? 'ok' : 'warn'
})
const runtimeLabel = computed(() => {
  if (!health.value) {
    if (runtimeLoading.value) return '检测中…'
    if (runtimeTone.value === 'muted') return '按需启动'
    return healthReachable.value ? '健康检查超时' : '未连接'
  }
  if (contract.value.stale) return contract.value.label
  if (!choice.value && desktopShell) return '检测中…'
  if (runtimeTone.value === 'muted') return '检测中…'
  return runtimeTone.value === 'ok' ? '就绪' : '待处理'
})
const runtimeDetail = computed(() => {
  if (!health.value) {
    if (runtimeLoading.value) return '正在检测本机运行环境…'
    if (engineIdle.value) {
      return '在线模式下本机引擎不常驻：打开策略运行、回测等本机功能时自动拉起'
    }
    // 健康端点没回来、但轻量接口通：说明引擎在跑，别写「未响应」
    return healthReachable.value
      ? '引擎在响应（本机数据接口可用），健康检查这次没返回，稍后会自动重试'
      : runtimeError.value || '本机引擎未响应'
  }
  // 能力落后优先说：这比「Python 检测到哪一步」重要，用户要先更新再谈别的
  if (contract.value.stale) return contract.value.detail
  // Python 信息是异步补的：还没回来时只说「在查什么」，不提前报「依赖待安装」，
  // 也不能让左边写着「就绪」、右边写着「正在检测」（2026-11-28 走查发现的矛盾文案）
  if (!choice.value) {
    if (desktopShell) return '引擎已响应 · 正在检测 Python 与依赖…'
    // 网页端没有 Tauri 命令，探测拿不到结果：把限制说清，别让人等「检测中」
    return '网页端读不到 Python / venv 信息，请用桌面客户端查看本机运行环境'
  }
  const py = choice.value.current_version || 'Python 未检测'
  const deps = choice.value.venv_ready ? '依赖已就绪' : '依赖待安装'
  return `${py} · ${deps}`
})
const market = computed(() =>
  marketStatusText(
    health.value,
    runtimeError.value,
    !health.value && runtimeLoading.value,
    engineIdle.value,
    healthReachable.value
  ))

const spaceLabel = computed(() => {
  const t = user.spaceType
  if (t === 'PERSONAL') return '个人空间'
  if (t === 'COMMUNITY') return '社区空间'
  if (t === 'ENTERPRISE') return '企业空间'
  // 空间类型为空有两种完全不同的原因，不能都写成"未识别"：
  // · 单机模式：本来就没接服务端空间；
  // · 在线模式：登录响应 activeSpace 为空（个人账号/单租户常见），前端按个人空间形态渲染。
  // 旧文案"未识别（按个人端处理）"会让在线用户以为登录出了问题。
  return user.isStandalone
    ? '单机模式（未接空间）'
    : '服务端未下发空间类型（按个人空间处理）'
})

// ── 高级设置：服务端渠道 / 接入令牌 / MCP ──────────────────────
const advancedOpen = ref<string[]>([])

const testing = ref('')
const channels = ref<ChannelVO[]>([])
const channelsErr = ref<CloudLoadError | null>(null)
const healthLoading = ref(false)

async function loadChannels() {
  healthLoading.value = true
  try {
    const raw = unwrapApi<ChannelVO[]>(await getAiChannels())
    channels.value = Array.isArray(raw) ? raw : []
    channelsErr.value = null
  } catch (e) {
    channels.value = []
    channelsErr.value = describeCloudLoadError('channels', e, getBaseURL())
  } finally {
    healthLoading.value = false
  }
}

async function runChannelTest(id?: string) {
  if (!id) return
  testing.value = id
  try {
    const r = unwrapApi<{ ok?: boolean; message?: string; testedAt?: string }>(
      await testAiChannel(id)
    )
    ElMessage[r?.ok ? 'success' : 'warning'](r?.message || (r?.ok ? '连通正常' : '渠道不可用'))
    await loadChannels()
  } catch (e) {
    ElMessage.error(`测试失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    testing.value = ''
  }
}

const mcpChecking = ref(false)
/** 最近一次 MCP 自检结果：null = 还没测过 */
const mcpResult = ref<{ ok: boolean; text: string } | null>(null)

async function testMcp() {
  mcpChecking.value = true
  try {
    // 工具目录本身是常量（local/backend 两种模式共用），所以只读目录永远"成功"。
    // 真正要验的是执行通道：拿一个只读工具真调一次。
    const tools = await mcpClient.listTools()
    const probe = await mcpClient.callTool({ tool: 'deploy.get_positions', arguments: {} })
    if (probe?.result == null) throw new Error(`探针返回空结果：${JSON.stringify(probe).slice(0, 80)}`)
    mcpResult.value = {
      ok: true,
      text: `${mcpSuccessLabel(tools.length)}，执行通道已响应（${hasRealLogin() ? '后端 REST' : '本机引擎'}）`
    }
    ElMessage.success(`执行通道正常：${tools.length} 个工具可用`)
  } catch (e) {
    mcpResult.value = { ok: false, text: mcpFailureHint(hasRealLogin(), getBaseURL()) }
    ElMessage.error(`连接失败：${(e as Error)?.message || e}`)
  } finally {
    mcpChecking.value = false
  }
}

// ── 支持作者（打赏收款码）────────────────────────────────────
// 卡片配置与「打赏作者」页共用 src/constants/sponsor.ts，避免两处各写一份后漂移。
const sponsorCards = SPONSOR_CARDS
const sponsorOpen = ref(false)
function openSponsor() {
  sponsorOpen.value = true
}

function logout() {
  chat.close()
  user.resetToken()
  ElMessage.info('已退出登录')
  // 退出后模式已回落单机，停在 /login 会显得"单机模式却在登录"
  router.push('/login-entry').catch(() => {})
  if (location.pathname !== '/login-entry') location.replace('/login-entry')
}

const tokens = ref<AgentTokenRow[]>([])
const tokensLoading = ref(false)
const tokenErr = ref<CloudLoadError | null>(null)
const tokenForm = ref<{ name: string; scopes: string[]; days: number }>({ name: '', scopes: ['R'], days: 90 })
const creating = ref(false)
const created = ref<CreatedAgentToken | null>(null)
const createdVisible = ref(false)

async function loadTokens() {
  if (!hasRealLogin()) {
    tokenErr.value = { kind: 'auth', title: '需要在线账号', hint: '接入令牌要在登录在线模式后管理。' }
    tokens.value = []
    return
  }
  tokensLoading.value = true
  tokenErr.value = null
  try {
    const raw = unwrapApi<{ items?: AgentTokenRow[] }>(await listAgentTokens({ limit: 50, offset: 0 }))
    tokens.value = Array.isArray(raw?.items) ? raw.items : []
  } catch (e) {
    tokenErr.value = describeCloudLoadError('tokens', e, getBaseURL())
    tokens.value = []
  } finally {
    tokensLoading.value = false
  }
}

async function submitToken() {
  if (!tokenForm.value.name.trim()) {
    ElMessage.warning('请填写令牌名称')
    return
  }
  if (!tokenForm.value.scopes.length) {
    ElMessage.warning('至少选择一个权限范围')
    return
  }
  creating.value = true
  try {
    // 只传日期（yyyy-MM-dd）：后端按当日 23:59:59 计算，避免时区偏差
    const expiresAt = tokenForm.value.days > 0
      ? new Date(Date.now() + tokenForm.value.days * 86400000).toISOString().slice(0, 10)
      : undefined
    const data = unwrapApi<CreatedAgentToken>(
      await createAgentToken({
        name: tokenForm.value.name.trim(),
        scopes: tokenForm.value.scopes,
        expiresAt
      })
    )
    created.value = data
    createdVisible.value = true
    tokenForm.value = { name: '', scopes: ['R'], days: 90 }
    await loadTokens()
  } catch (e) {
    ElMessage.error(`签发失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    creating.value = false
  }
}

async function copyToken() {
  const text = created.value?.token
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制到剪贴板')
  } catch {
    ElMessage.warning('复制失败，请手动选中复制')
  }
}

async function removeToken(row: AgentTokenRow) {
  try {
    await revokeAgentToken(row.tokenId)
    ElMessage.success(`已吊销 ${row.name}`)
    await loadTokens()
  } catch (e) {
    ElMessage.error(`吊销失败：${(e as Error)?.message || '接口异常'}`)
  }
}

async function rotateToken(row: AgentTokenRow) {
  try {
    await ElMessageBox.confirm(
      `轮换后「${row.name}」的旧密钥立刻失效，正在用它的 Agent 需要换成新密钥。继续？`,
      '轮换令牌',
      { type: 'warning', confirmButtonText: '轮换', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    const data = unwrapApi<CreatedAgentToken>(await rotateAgentToken(row.tokenId))
    created.value = data
    createdVisible.value = true
    await loadTokens()
  } catch (e) {
    ElMessage.error(`轮换失败：${(e as Error)?.message || '接口异常'}`)
  }
}

function scopeText(row: AgentTokenRow) {
  const names = Array.isArray(row.scopeNames) ? row.scopeNames.join('/') : ''
  return row.tradeEnabled ? `${names}（含交易）` : names || '—'
}

// ── 同步与提醒（F09）─────────────────────────────────────────
// 开关点了先落本机并即时生效，再整体 PUT 云端；保存失败不回滚（6.2.9.9），
// 只把状态标成「云端未同步」，用户再点一次就是重试。
async function toggleSetting(key: string, value: boolean) {
  try {
    const result = await settingsStore.set(key, value ? '1' : '0')
    if (!result.synced && !user.isStandalone) {
      ElMessage.warning(settingsStore.lastError || '已在本机生效，云端未同步')
    }
  } catch (e) {
    ElMessage.warning((e as Error)?.message || '设置项不合法')
  }
}

async function changeInterval(value: number | undefined) {
  if (!value) return
  try {
    const result = await settingsStore.set('sync.interval', value)
    if (!result.synced && !user.isStandalone) {
      ElMessage.warning(settingsStore.lastError || '已在本机生效，云端未同步')
    }
  } catch (e) {
    ElMessage.warning((e as Error)?.message || '补传周期不合法')
  }
}

async function retrySettingSync() {
  const ok = await settingsStore.push()
  if (ok) ElMessage.success('设置已同步到云端')
  else ElMessage.warning(settingsStore.lastError || '云端仍不可用，已保留本机设置')
}

async function restoreDefaultSettings() {
  const result = await settingsStore.resetToDefaults()
  if (result.synced) ElMessage.success('已恢复默认并同步到云端')
  else ElMessage.info('已恢复默认，仅本机生效')
}

/** 切模式/重新登录必须重新水合，不沿用上一归属的缓存（6.2.9.9） */
watch(
  () => [user.isStandalone, user.isLogin] as const,
  () => {
    settingsStore.reset()
    void settingsStore.hydrate(true)
  }
)

onMounted(() => {
  syncMcpMode()
  void settingsStore.hydrate()
  void loadRuntime()
  // 单机模式没有账号，云端两块（AI 渠道 / 接入令牌）一律不发请求：
  // 否则云侧回 401，全局 401 处理会把用户踢到 /login——而单机模式下根本没有登录入口
  if (!hasRealLogin()) {
    channels.value = []
    tokens.value = []
    return
  }
  void loadChannels()
  void loadTokens()
})
</script>

<template>
  <div class="st-page">
    <header class="st-head">
      <div>
        <h2>设置</h2>
        <p class="st-sub">常用配置都在这里，其余保持默认即可</p>
      </div>
      <el-tag size="small" effect="plain" :type="user.isStandalone ? 'info' : 'success'">
        {{ user.isStandalone ? '单机模式' : '在线模式' }}
      </el-tag>
    </header>

    <!-- 宽屏两列：模式/账号、AI 模型、高级设置、打赏这类跨列，短卡两列并排 -->
    <div class="st-body">
    <!-- 模式 / 账号 -->
    <section class="st-card span-2">
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">
            {{ user.isStandalone ? '当前为单机模式' : user.isLogin ? (user.nickname || user.username) : '未登录' }}
          </div>
          <div class="row-desc">
            <template v-if="user.isStandalone">
              策略、回测、模拟盘、复盘都在本机运行，不联网。需要云端账号与模型时再切到在线模式。
            </template>
            <template v-else-if="user.isLogin">
              空间 {{ spaceLabel }} · 租户 {{ user.tenantId || '—' }}
            </template>
            <template v-else>登录后可同步策略、使用云端模型渠道。</template>
          </div>
        </div>
        <div class="row-action">
          <el-button v-if="user.isStandalone" size="small" type="primary" plain @click="router.push('/login-entry')">
            切换模式
          </el-button>
          <el-button v-else-if="user.isLogin" size="small" type="danger" plain @click="logout">退出登录</el-button>
          <el-button v-else size="small" type="primary" @click="router.push('/login')">去登录</el-button>
        </div>
      </div>
    </section>

    <!-- AI 模型 -->
    <section class="st-card">
      <header class="st-card-head">
        <span>AI 模型</span>
        <span class="st-pill" :class="models.enabledCount ? 'pill--ok' : 'pill--warn'">
          {{ models.enabledCount ? `已启用 ${models.enabledCount} 个` : '未配置' }}
        </span>
      </header>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">模型配置</div>
          <div class="row-desc">
            {{ models.hasByok ? '使用自有密钥（加密存本机，不上传）' : '使用服务端网关渠道' }}
          </div>
        </div>
        <div class="row-action">
          <el-button size="small" type="primary" :icon="Setting" @click="openModelDialog">管理模型</el-button>
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">选路偏好</div>
          <div class="row-desc">在回答质量、响应速度与成本之间取舍</div>
        </div>
        <div class="row-action">
          <el-radio-group :model-value="models.preference" size="small" @change="(v: any) => models.setPreference(v)">
            <el-radio-button value="quality">质量优先</el-radio-button>
            <el-radio-button value="balanced">均衡</el-radio-button>
            <el-radio-button value="cost">成本优先</el-radio-button>
          </el-radio-group>
        </div>
      </div>
    </section>

    <!-- 本机运行环境 -->
    <section class="st-card">
      <header class="st-card-head">
        <span>本机运行环境</span>
        <span class="st-pill" :class="`pill--${runtimeTone}`">{{ runtimeLabel }}</span>
      </header>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">Python 与依赖</div>
          <div class="row-desc">{{ runtimeDetail }} · 引擎{{ health?.ok ? '已响应' : runtimeLoading ? '检测中' : engineIdle ? '待启动' : healthReachable ? '在响应（健康检查超时）' : '未响应' }}</div>
        </div>
        <div class="row-action">
          <el-button size="small" plain :icon="Tools" @click="openEnvSetup">环境设置</el-button>
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">行情连接（仅行情）</div>
          <div class="row-desc">{{ market.tip }} 能不能实盘下单，请到「账户 → 通道管理」查看交易通道状态。</div>
        </div>
        <div class="row-action">
          <el-button size="small" plain :icon="Refresh" :loading="runtimeLoading" @click="loadRuntime">
            重新检测
          </el-button>
        </div>
      </div>
    </section>

    <!-- 外观 -->
    <section class="st-card">
      <header class="st-card-head"><span>外观</span></header>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">主题</div>
          <div class="row-desc">「黑金」为默认主题，跟随系统时随操作系统深浅色自动切换</div>
        </div>
        <div class="row-action">
          <el-radio-group :model-value="app.themeMode" size="small" @change="(v: any) => app.setThemeMode(v)">
            <el-radio-button value="ink">黑金</el-radio-button>
            <el-radio-button value="system">跟随系统</el-radio-button>
            <el-radio-button value="dark">暗色</el-radio-button>
            <el-radio-button value="light">亮色</el-radio-button>
          </el-radio-group>
        </div>
      </div>
    </section>

    <!-- 同步与提醒（F09：云端为准，本机兜底） -->
    <section class="st-card">
      <header class="st-card-head">
        <span>同步与提醒</span>
        <span class="st-pill" :class="`sync-pill--${settingsStore.status}`">
          {{ settingsStore.statusText }}
        </span>
      </header>
      <div class="sync-rows">
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">建议与预警提醒</div>
          <div class="row-desc">开启后交给你的建议与预警会正常提示；换设备登录保持一致</div>
        </div>
        <div class="row-action">
          <el-switch
            :model-value="settingsStore.isOn('notify.advice')"
            @change="(v: any) => toggleSetting('notify.advice', !!v)"
          />
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">预警弹窗</div>
          <div class="row-desc">价格/风控告警到点时是否弹窗（关闭后只进告警中心）</div>
        </div>
        <div class="row-action">
          <el-switch
            :model-value="settingsStore.isOn('notify.alert')"
            @change="(v: any) => toggleSetting('notify.alert', !!v)"
          />
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">同步 AI 记忆</div>
          <div class="row-desc">默认关闭：记忆只留本机，不随账号上云</div>
        </div>
        <div class="row-action">
          <el-switch
            :model-value="settingsStore.isOn('sync.memory')"
            @change="(v: any) => toggleSetting('sync.memory', !!v)"
          />
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">自动补传</div>
          <div class="row-desc">在线窗口自动把待补传的成交/业务事件推给云端；性能吃紧时可在本机临时关掉</div>
        </div>
        <div class="row-action">
          <el-switch
            :model-value="settingsStore.isOn('sync.auto')"
            @change="(v: any) => toggleSetting('sync.auto', !!v)"
          />
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">补传周期</div>
          <div class="row-desc">两次自动补传之间的间隔（秒，30–86400）</div>
        </div>
        <div class="row-action">
          <el-input-number
            :model-value="Number(settingsStore.get('sync.interval') || 180)"
            :min="30"
            :max="86400"
            :step="30"
            size="small"
            controls-position="right"
            @change="(v: any) => changeInterval(Number(v))"
          />
        </div>
      </div>
      </div><!-- /sync-rows -->
      <div class="sync-foot">
        <span class="sync-dot" :class="`sync-dot--${settingsStore.status}`" />
        <span class="sync-state">{{ settingsStore.statusText }}</span>
        <span v-if="settingsStore.syncedAt && !user.isStandalone" class="sync-at">
          最近同步 {{ settingsStore.syncedAt.slice(0, 16).replace('T', ' ') }}
        </span>
        <el-button
          v-if="settingsStore.dirty && !user.isStandalone"
          link
          type="primary"
          size="small"
          :loading="settingsStore.saving"
          @click="retrySettingSync"
        >
          立即重试
        </el-button>
        <el-button link size="small" @click="restoreDefaultSettings">恢复默认</el-button>
        <span class="sync-private">券商账号、密钥、引擎端口只存本机，不上云</span>
      </div>
    </section>

    <!-- 高级设置（默认折叠） -->
    <el-collapse v-model="advancedOpen" class="st-advanced span-2">
      <el-collapse-item name="advanced">
        <template #title>
          <span class="adv-title">高级设置</span>
          <span class="adv-hint">{{ advancedSectionHint(hasRealLogin()) }}</span>
        </template>

        <div class="adv-body">
          <div class="adv-row">
            <div class="row-main">
              <div class="row-title">
                工具执行模式（MCP）
                <el-tag
                  v-if="mcpResult"
                  size="small"
                  :type="mcpResult.ok ? 'success' : 'danger'"
                  class="mcp-tag"
                >
                  {{ mcpResult.ok ? '正常' : '连不上' }}
                </el-tag>
              </div>
              <div class="row-desc">
                当前：{{ hasRealLogin() ? '后端（直连网关 REST）' : '本地（内置工具，不出网）' }}
              </div>
              <div v-if="mcpResult" class="row-desc mcp-result" :class="{ 'is-bad': !mcpResult.ok }">
                {{ mcpResult.text }}
              </div>
            </div>
            <div class="row-action">
              <el-button size="small" plain :loading="mcpChecking" @click="testMcp">
                {{ mcpResult && !mcpResult.ok ? '重试' : '测试连接' }}
              </el-button>
            </div>
          </div>

          <template v-if="hasRealLogin()">
            <div class="adv-block">
              <div class="adv-block-head">
                <span>服务端 AI 渠道健康</span>
                <el-button size="small" plain :loading="healthLoading" @click="loadChannels">刷新</el-button>
              </div>
              <div v-if="channelsErr" class="adv-empty">
                <div class="row-main">
                  <div class="row-title">{{ channelsErr.title }}</div>
                  <div class="row-desc">{{ channelsErr.hint }}</div>
                </div>
                <div class="row-action">
                  <el-button size="small" plain :loading="healthLoading" @click="loadChannels">重试</el-button>
                </div>
              </div>
              <el-table v-else :data="channels" size="small" empty-text="暂无渠道">
                <el-table-column label="渠道" min-width="150">
                  <template #default="{ row }">
                    <div class="ch-name">{{ row.channelName || row.channelId }}</div>
                    <div class="ch-sub">{{ row.model || row.providerCode }}</div>
                  </template>
                </el-table-column>
                <el-table-column label="健康 / 测试" width="130">
                  <template #default="{ row }">
                    <div class="health-cell">
                      <el-tag size="small" :type="row.healthStatus === 'UP' ? 'success' : 'danger'">
                        {{ row.healthStatus || '—' }}
                      </el-tag>
                      <el-button
                        size="small"
                        link
                        type="primary"
                        :loading="testing === (row.channelId || '')"
                        @click="runChannelTest(row.channelId)"
                      >
                        测试
                      </el-button>
                    </div>
                  </template>
                </el-table-column>
                <el-table-column label="密钥" width="130">
                  <template #default="{ row }">
                    <el-tag v-if="row.hasApiKey && row.apiKeyMasked" size="small" type="info">
                      {{ row.apiKeyMasked }}
                    </el-tag>
                    <el-tag v-else size="small" type="warning">未配置密钥</el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="最近测试" min-width="180" show-overflow-tooltip>
                  <template #default="{ row }">
                    <span v-if="row.lastTest?.testedAt" class="ch-sub">
                      {{ row.lastTest.testedAt }} · {{ row.lastTest.message || (row.lastTest.ok ? 'OK' : '失败') }}
                    </span>
                    <span v-else class="ch-sub">未测试</span>
                  </template>
                </el-table-column>
              </el-table>
            </div>

            <div class="adv-block">
              <div class="adv-block-head">
                <span>Agent 接入令牌</span>
                <el-button size="small" plain :loading="tokensLoading" @click="loadTokens">刷新</el-button>
              </div>
              <p class="muted">
                供外部 Agent / 脚本调用量化工具的 Bearer 令牌，明文只在签发时显示一次。
              </p>
              <div v-if="tokenErr" class="adv-empty">
                <div class="row-main">
                  <div class="row-title">{{ tokenErr.title }}</div>
                  <div class="row-desc">{{ tokenErr.hint }}</div>
                </div>
                <div class="row-action">
                  <el-button size="small" plain :loading="tokensLoading" @click="loadTokens">重试</el-button>
                </div>
              </div>
              <el-table v-if="!tokenErr" :data="tokens" size="small" empty-text="还没有令牌" class="token-table">
                <el-table-column prop="name" label="名称" min-width="120" />
                <el-table-column prop="tokenPrefix" label="前缀" min-width="130" />
                <el-table-column label="权限" min-width="110">
                  <template #default="{ row }">{{ scopeText(row as AgentTokenRow) }}</template>
                </el-table-column>
                <el-table-column label="状态" width="86">
                  <template #default="{ row }">
                    <el-tag size="small" :type="row.active ? 'success' : 'info'">{{ row.active ? '生效' : '已吊销' }}</el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="到期" min-width="110">
                  <template #default="{ row }">{{ row.expiresAt ? row.expiresAt.slice(0, 10) : '—' }}</template>
                </el-table-column>
                <el-table-column label="操作" width="140">
                  <template #default="{ row }">
                    <template v-if="row.active">
                      <el-button size="small" @click="rotateToken(row as AgentTokenRow)">轮换</el-button>
                      <el-button size="small" type="danger" plain @click="removeToken(row as AgentTokenRow)">吊销</el-button>
                    </template>
                    <span v-else class="muted">—</span>
                  </template>
                </el-table-column>
              </el-table>

              <div v-if="!tokenErr" class="token-create">
                <el-input v-model="tokenForm.name" size="small" placeholder="令牌名称，如：桌面客户端" class="tok-name" />
                <el-checkbox-group v-model="tokenForm.scopes" size="small">
                  <el-checkbox value="R">只读 R</el-checkbox>
                  <el-checkbox value="W">写入 W</el-checkbox>
                  <el-checkbox value="B">账单 B</el-checkbox>
                </el-checkbox-group>
                <el-select v-model="tokenForm.days" size="small" class="tok-days">
                  <el-option :value="30" label="30 天" />
                  <el-option :value="90" label="90 天" />
                  <el-option :value="180" label="180 天" />
                </el-select>
                <el-button type="primary" size="small" :loading="creating" @click="submitToken">签发</el-button>
              </div>
            </div>
          </template>

          <div v-else class="adv-login-tip">
            <div class="row-main">
              <div class="row-title">服务端 AI 渠道与接入令牌</div>
              <div class="row-desc">
                这两项属于在线能力：渠道健康、渠道测试、Agent 令牌签发都要连服务端。单机模式下本机的模型与工具照常可以用。
              </div>
            </div>
            <div class="row-action">
              <el-button size="small" type="primary" plain @click="router.push('/login-entry')">
                去登录
              </el-button>
            </div>
          </div>
        </div>
      </el-collapse-item>
    </el-collapse>

    <!-- 本机数据（导入到账号）：入口常驻，不再只在登录后弹一次 -->
    <section class="st-card span-2">
      <header class="st-card-head">
        <span>本机数据</span>
        <span class="st-pill">只在本机</span>
      </header>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">单机模式数据</div>
          <div class="row-desc">{{ adoptEntryDesc(!user.isStandalone) }}</div>
        </div>
        <div class="row-action">
          <el-button
            size="small"
            :loading="adoptChecking"
            :disabled="user.isStandalone"
            @click="openStandaloneAdopt"
          >
            查看并导入
          </el-button>
        </div>
      </div>
    </section>

    <!-- 支持作者（打赏） -->
    <section class="st-card sponsor-card span-2">
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">支持作者</div>
          <div class="row-desc">
            本工具免费开放；若对你有帮助，可扫码打赏。所得款项将用于云端线上部署与服务维护。
          </div>
        </div>
        <div class="row-action">
          <el-button size="small" type="primary" plain :icon="Star" @click="openSponsor">查看收款码</el-button>
        </div>
      </div>
    </section>

    <div class="st-memory span-2">
      <MemoryPanel />
    </div>
    </div><!-- /st-body -->

    <GuestDataAdoptDialog
      v-model:open="adoptOpen"
      :preview="adoptPreview"
      @done="finishGuestAdopt"
      @dismiss="onAdoptDismissed"
    />

    <el-dialog v-model="sponsorOpen" title="支持作者" width="420px" align-center>
      <p class="sponsor-note">
        打赏纯属自愿，不影响任何功能使用。所得款项将用于云端线上部署、服务器与模型网关等服务维护。
      </p>
      <div class="sponsor-grid">
        <figure v-for="card in sponsorCards" :key="card.key" class="sponsor-item">
          <div class="sponsor-qr">
            <img v-if="card.src" :src="card.src" :alt="`${card.label}收款码`" class="sponsor-img" />
            <div v-else class="sponsor-placeholder">
              <span class="sp-placeholder-tip">收款码待添加</span>
              <span class="sp-placeholder-sub">{{ card.label }} · {{ card.hint }}</span>
            </div>
          </div>
          <figcaption>{{ card.label }}</figcaption>
        </figure>
      </div>
      <p class="sponsor-footnote">扫码前请核对收款主体；打赏后不提供发票与订单凭证。</p>
    </el-dialog>

    <el-dialog v-model="createdVisible" title="令牌已签发（只显示这一次）" width="520px">
      <p class="muted">请立即复制保存；关闭本窗口后无法再查看明文，丢失只能吊销重签。</p>
      <el-input :model-value="created?.token" readonly>
        <template #append>
          <el-button @click="copyToken">复制</el-button>
        </template>
      </el-input>
      <p class="muted" v-if="created?.expiresAt">到期时间：{{ created.expiresAt }}</p>
    </el-dialog>

    <AiModelDialog ref="modelDialogRef" />
    <EnvironmentSetupDialog :open="envSetupOpen" @update:open="onEnvOpenChange" />
  </div>
</template>

<style scoped lang="scss">
.st-page {
  max-width: 760px;
  padding: 20px 24px 40px;
}

/*
 * 宽屏两列：默认单列（窄窗口/小屏靠一列读着舒服），≥1200px 时把「本机运行环境」「外观」
 * 「同步与提醒」这类短卡并排，模式/账号、AI 模型、高级设置、打赏保持通栏——否则窗口
 * 1280 宽时右边会空掉半屏。
 */
@media (min-width: 1200px) {
  .st-page {
    max-width: 1180px;
  }

  .st-body {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0 18px;
    /*
     * 同行两卡拉成等高（而不是各自按内容高度顶到上沿）：
     * 左列「外观」只有一行、右列「同步与提醒」内容更多，等高后左列那块空白被卡片
     * 边框圈在里面，页面上不再是一块“漏掉的白板”，滚动到底也不会错位。
     */
    align-items: stretch;
  }

  .st-body > * {
    min-width: 0;
  }

  .st-body > .span-2 {
    grid-column: 1 / -1;
  }

  /*
   * 同步与提醒这张卡五行开关，撑得比左列「外观」高出一大截，
   * 两列并排时左列下面就空出一块。宽屏把这五行摊成两小列，卡高直接砍半，
   * 左列空白基本消失；窄屏（默认单列）仍按行堆，一行一句读着更顺。
   */
  .sync-rows {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    column-gap: 18px;
  }

  /*
   * 第五行「补传周期」只有一行输入框，落在左半格会让右下角空着一格。
   * 让它跨两列，和其它四行（左标题右开关）保持同一套读法。
   */
  .sync-rows > .st-row:nth-child(5) {
    grid-column: 1 / -1;
  }
}

.st-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 18px;

  h2 {
    margin: 0;
    font-size: 20px;
    color: var(--kk-text-primary);
  }
}

.st-sub {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--kk-text-muted);
}

.st-card {
  margin-bottom: 14px;
  overflow: hidden;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.st-card-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 11px 16px;
  font-size: 13px;
  font-weight: 600;
  color: var(--kk-text-primary);
  border-bottom: 1px solid var(--kk-border-card);

  .st-pill {
    margin-left: auto;
  }
}

.st-row {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 12px 16px;

  & + .st-row {
    border-top: 1px solid rgba(255, 255, 255, 0.045);
  }
}

.row-main {
  flex: 1;
  min-width: 0;
}

.row-title {
  font-size: 13px;
  color: var(--kk-text-primary);
}

.row-desc {
  margin-top: 3px;
  font-size: 12px;
  line-height: 1.55;
  color: var(--kk-text-muted);
}

.row-action {
  display: flex;
  flex: none;
  align-items: center;
  gap: 8px;
}

.st-pill {
  padding: 1px 9px;
  font-size: 11px;
  line-height: 18px;
  border: 1px solid var(--kk-border-card);
  border-radius: 12px;
}

.pill--ok {
  color: var(--el-color-success);
  border-color: rgba(76, 175, 80, 0.4);
}

.pill--warn {
  color: var(--el-color-warning);
  border-color: rgba(224, 164, 88, 0.4);
}

.pill--error {
  color: var(--el-color-danger);
  border-color: rgba(229, 72, 77, 0.4);
}

.pill--muted {
  color: var(--kk-text-muted);
  border-color: var(--kk-border-card);
}

.st-advanced {
  margin-bottom: 14px;
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  overflow: hidden;

  :deep(.el-collapse-item__header) {
    height: auto;
    padding: 11px 16px;
    font-size: 13px;
    font-weight: 600;
    line-height: 1.4;
    color: var(--kk-text-primary);
    background: var(--kk-bg-card);
    border-bottom-color: var(--kk-border-card);
  }

  :deep(.el-collapse-item__wrap) {
    background: var(--kk-bg-card);
    border-bottom: none;
  }

  :deep(.el-collapse-item__content) {
    padding: 0 16px 14px;
  }
}

.adv-title {
  margin-right: 8px;
}

.adv-hint {
  font-size: 11px;
  font-weight: 400;
  color: var(--kk-text-muted);
}

.adv-row {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 10px 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.045);
}

.adv-block {
  padding-top: 12px;
}

.adv-block + .adv-block {
  margin-top: 12px;
  border-top: 1px solid rgba(255, 255, 255, 0.045);
}

.adv-block-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--kk-text-secondary);
}

.adv-login-tip {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid rgba(255, 255, 255, 0.045);
}

/* 云端区块读不到数据时的空态：结论 + 地址 + 重试，别只甩一行接口原文 */
.adv-empty {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 12px 14px;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid rgba(255, 255, 255, 0.07);
}

.adv-empty .row-title {
  font-size: 13px;
}

.adv-empty .row-desc {
  margin-top: 2px;
  line-height: 1.5;
}

.mcp-tag {
  margin-left: 8px;
  font-weight: 400;
}

/* 自检结论：连不上时用警示色，正常时保持次要色 */
.mcp-result {
  margin-top: 2px;
  line-height: 1.5;
}

.mcp-result.is-bad {
  color: var(--kk-warning, #e6a23c);
}

.st-memory {
  margin-top: 22px;
}

/* 支持作者 */
.sponsor-card {
  border-color: var(--kk-border-card);
}

.sponsor-note {
  margin: 0 0 16px;
  font-size: 12.5px;
  line-height: 1.65;
  color: var(--kk-text-muted);
}

.sponsor-grid {
  display: flex;
  justify-content: center;
  gap: 24px;
  flex-wrap: wrap;
}

.sponsor-item {
  margin: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;

  figcaption {
    font-size: 12px;
    color: var(--kk-text-secondary);
  }
}

.sponsor-qr {
  width: 188px;
  height: 188px;
  border-radius: var(--kk-radius-md);
  border: 1px solid var(--kk-border-card);
  background: var(--kk-bg-card);
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}

.sponsor-img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.sponsor-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  color: var(--kk-text-muted);
}

.sp-placeholder-tip {
  font-size: 13px;
  font-weight: 600;
}

.sp-placeholder-sub {
  font-size: 11px;
  color: var(--kk-text-faint, var(--kk-text-muted));
}

.sponsor-footnote {
  margin: 16px 0 0;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--kk-text-faint, var(--kk-text-muted));
  text-align: center;
}

.health-cell {
  display: flex;
  align-items: center;
  gap: 4px;
}

.ch-name {
  font-size: 12px;
  color: var(--kk-text-primary);
}

.ch-sub {
  font-size: 11px;
  color: var(--kk-text-muted);
}

.muted {
  margin: 0;
  font-size: 12px;
  color: var(--kk-text-muted);
}

.token-table {
  margin: 10px 0 12px;
}

.token-create {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.tok-name {
  width: 220px;
}

.tok-days {
  width: 110px;
}

/* 设置同步状态（F09）：三态之一，禁止把"本机生效"画成"已同步" */
.sync-pill--local {
  color: var(--kk-text-muted);
  border-color: var(--kk-border-card);
}

.sync-pill--syncing {
  color: var(--kk-text-secondary, var(--kk-text-muted));
}

.sync-pill--synced {
  color: var(--kk-up, #2fbf71);
}

.sync-pill--dirty {
  color: var(--kk-warn, #e6a23c);
}

.sync-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px dashed var(--kk-border-card);
  font-size: 12px;
  color: var(--kk-text-muted);
}

.sync-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--kk-text-faint, var(--kk-text-muted));
}

.sync-dot--synced {
  background: var(--kk-up, #2fbf71);
}

.sync-dot--dirty {
  background: var(--kk-warn, #e6a23c);
}

.sync-state {
  color: var(--kk-text-secondary, var(--kk-text-muted));
}

.sync-at {
  color: var(--kk-text-faint, var(--kk-text-muted));
}

.sync-private {
  margin-left: auto;
  color: var(--kk-text-faint, var(--kk-text-muted));
}
</style>
