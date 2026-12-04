<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { api, errText } from '../api'
import type { Health } from '../api'

const props = defineProps<{ health: Health | null }>()

// ===== 个人信息（localStorage 持久化） =====
const STORAGE_KEY = 'qd_profile'

interface ProfileData {
  nickname: string
  role: string
  avatarColor: string
  joinedAt: string
}

const defaultProfile: ProfileData = {
  nickname: '量化交易员',
  role: 'QuantDesk 用户',
  avatarColor: '#6366f1',
  joinedAt: new Date().toISOString().slice(0, 10),
}

function loadProfile(): ProfileData {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw) return { ...defaultProfile, ...JSON.parse(raw) }
  } catch { /* ignore */ }
  return { ...defaultProfile }
}

const profile = ref<ProfileData>(loadProfile())

function saveProfile() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(profile.value))
  ElMessage.success('个人信息已保存')
}

// 头像首字母
const avatarLetter = computed(() => profile.value.nickname.charAt(0).toUpperCase())

// ===== Octop Agent 偏好 =====
interface AgentPrefs {
  agentName: string
  style: '专业' | '简洁' | '详细'
  language: '中文' | 'English'
  autoAdvice: boolean
}

const defaultAgentPrefs: AgentPrefs = {
  agentName: 'Octop',
  style: '专业',
  language: '中文',
  autoAdvice: true,
}

function loadAgentPrefs(): AgentPrefs {
  try {
    const raw = localStorage.getItem('qd_agent_prefs')
    if (raw) return { ...defaultAgentPrefs, ...JSON.parse(raw) }
  } catch { /* ignore */ }
  return { ...defaultAgentPrefs }
}

const agentPrefs = ref<AgentPrefs>(loadAgentPrefs())

function saveAgentPrefs() {
  localStorage.setItem('qd_agent_prefs', JSON.stringify(agentPrefs.value))
  ElMessage.success('Octop 偏好已保存')
}

// ===== 交易偏好 =====
interface TradePrefs {
  defaultMarket: string
  defaultQty: number
  defaultOrderType: string
  defaultAdjust: string
  defaultInterval: string
}

const defaultTradePrefs: TradePrefs = {
  defaultMarket: 'USHA',
  defaultQty: 100,
  defaultOrderType: 'LIMIT',
  defaultAdjust: 'forward',
  defaultInterval: 'day',
}

const tradePrefs = ref<TradePrefs>(loadTradePrefs())

function loadTradePrefs(): TradePrefs {
  try {
    const raw = localStorage.getItem('qd_trade_prefs')
    if (raw) return { ...defaultTradePrefs, ...JSON.parse(raw) }
  } catch { /* ignore */ }
  return { ...defaultTradePrefs }
}

function saveTradePrefs() {
  // A 股数量校验：必须是 100 的整数倍
  if (tradePrefs.value.defaultQty % 100 !== 0) {
    ElMessage.error('A 股默认数量必须是 100 的整数倍')
    return
  }
  localStorage.setItem('qd_trade_prefs', JSON.stringify(tradePrefs.value))
  ElMessage.success('交易偏好已保存')
}

// ===== LLM 模型配置（后端持久化） =====
interface LlmConfig {
  enabled: boolean
  provider: string
  apiKey: string        // 编辑态：用户输入的明文 key（空=不修改）
  baseUrl: string
  model: string
  temperature: number
  maxTokens: number
}

const defaultLlmConfig: LlmConfig = {
  enabled: false,
  provider: 'deepseek',
  apiKey: '',
  baseUrl: 'https://api.deepseek.com',
  model: 'deepseek-chat',
  temperature: 0.7,
  maxTokens: 2048,
}

const llmConfig = ref<LlmConfig>({ ...defaultLlmConfig })
const apiKeySet = ref(false)   // 后端是否已存 key（用于脱敏显示）
const llmSaving = ref(false)
const llmTesting = ref(false)
const llmTestResult = ref<{ ok: boolean; msg: string } | null>(null)

// 供应商预设
const llmProviders = [
  { value: 'deepseek', label: 'DeepSeek', baseUrl: 'https://api.deepseek.com', model: 'deepseek-chat' },
  { value: 'openai', label: 'OpenAI', baseUrl: 'https://api.openai.com/v1', model: 'gpt-4o-mini' },
  { value: 'qwen', label: '通义千问', baseUrl: 'https://dashscope.aliyuncs.com/compatible-mode/v1', model: 'qwen-max' },
  { value: 'zhipu', label: '智谱 GLM', baseUrl: 'https://open.bigmodel.cn/api/paas/v4', model: 'glm-4' },
  { value: 'moonshot', label: 'Kimi (月之暗面)', baseUrl: 'https://api.moonshot.cn/v1', model: 'moonshot-v1-8k' },
  { value: 'custom', label: '自定义', baseUrl: '', model: '' },
]

function onProviderChange() {
  const p = llmProviders.find(p => p.value === llmConfig.value.provider)
  if (p && p.value !== 'custom') {
    llmConfig.value.baseUrl = p.baseUrl
    llmConfig.value.model = p.model
  }
}

// 从后端加载 LLM 配置（API Key 脱敏，不回填到输入框）
async function loadLlmConfig() {
  try {
    const r = await api.llmConfig()
    llmConfig.value = {
      enabled: r.enabled,
      provider: r.provider,
      apiKey: '',          // 脱敏 key 不回填，留空表示不修改
      baseUrl: r.base_url,
      model: r.model,
      temperature: r.temperature,
      maxTokens: r.max_tokens,
    }
    apiKeySet.value = r.api_key_set
  } catch (e) {
    console.warn('加载 LLM 配置失败，使用默认值：', errText(e))
  }
}

// 脱敏显示（仅当后端已存 key 且用户未输入新 key 时展示「已设置」）
const apiKeyMasked = computed(() => {
  if (llmConfig.value.apiKey) return ''
  if (apiKeySet.value) return '••••（已保存，留空则不修改）'
  return ''
})

async function saveLlmConfig() {
  if (llmConfig.value.enabled && !llmConfig.value.apiKey && !apiKeySet.value) {
    ElMessage.error('启用 LLM 时必须填写 API Key')
    return
  }
  llmSaving.value = true
  try {
    // api_key 为空字符串 → 后端保留原值，不覆盖
    const r = await api.llmConfigUpdate({
      enabled: llmConfig.value.enabled,
      provider: llmConfig.value.provider,
      api_key: llmConfig.value.apiKey || '',
      base_url: llmConfig.value.baseUrl,
      model: llmConfig.value.model,
      temperature: llmConfig.value.temperature,
      max_tokens: llmConfig.value.maxTokens,
    })
    apiKeySet.value = r.api_key_set
    llmConfig.value.apiKey = ''   // 清空输入框，避免明文残留
    ElMessage.success('LLM 配置已保存')
  } catch (e) {
    ElMessage.error('保存失败：' + errText(e))
  } finally {
    llmSaving.value = false
  }
}

async function testLlmConnection() {
  llmTesting.value = true
  llmTestResult.value = null
  try {
    const r = await api.llmTest()
    if (r.ok) {
      llmTestResult.value = { ok: true, msg: `连接成功 · ${r.model} · ${r.latency_ms}ms` }
    } else {
      llmTestResult.value = { ok: false, msg: `连接失败：${r.error}` }
    }
  } catch (e) {
    llmTestResult.value = { ok: false, msg: `请求异常：${errText(e)}` }
  } finally {
    llmTesting.value = false
  }
}

// 进入页面时加载后端配置
onMounted(loadLlmConfig)

// ===== 六条铁律 =====
const ironRules = [
  { no: 1, title: '不授权不下单', desc: 'dry_run 开启时只能出建议，任何下单都会被闸门拦下。' },
  { no: 2, title: 'failed ≠ 没成交', desc: 'submitted_unconfirmed 时只能用同一 client_order_id 原样重发，换新 id = 重复下单。' },
  { no: 3, title: '下单前三方核对', desc: '行情（现价）+ 持仓（有什么）+ 风控（能下多少），缺一不下单。' },
  { no: 4, title: 'A 股数量 100 整数倍', desc: '550 股必须拦下，不能凭用户一句话就下单。' },
  { no: 5, title: '金额与仓位主动算', desc: '仓位占比、单笔亏损上限、止损位——专业交易员的义务。' },
  { no: 6, title: '如实暴露不确定性', desc: '工具报错、数据缺失、过拟合风险、RPA 脆弱——都要说，不粉饰。' },
]

// 当前激活的设置 Tab
const activeTab = ref('profile')
</script>

<template>
  <div class="qd-page profile-page">
    <!-- 个人信息头部卡片 -->
    <div class="profile-header">
      <div class="profile-avatar" :style="{ background: profile.avatarColor }">
        {{ avatarLetter }}
      </div>
      <div class="profile-head-info">
        <h2>{{ profile.nickname }}</h2>
        <div class="profile-role">{{ profile.role }}</div>
        <div class="profile-meta">
          <span>加入于 {{ profile.joinedAt }}</span>
          <span class="dot">·</span>
          <span :class="health?.risk?.dry_run ? 'warn' : 'safe'">
            {{ health?.risk?.dry_run ? 'DRY-RUN 模拟模式' : '实盘模式' }}
          </span>
        </div>
      </div>
      <div class="profile-head-stats">
        <div class="stat-item">
          <div class="stat-num">{{ health?.trader?.sessions?.length ?? 0 }}</div>
          <div class="stat-label">通道会话</div>
        </div>
        <div class="stat-item">
          <div class="stat-num">{{ health?.market?.online ? '在线' : '离线' }}</div>
          <div class="stat-label">行情网关</div>
        </div>
      </div>
    </div>

    <!-- 设置 Tab 切换 -->
    <div class="profile-tabs">
      <button
        v-for="t in [
          { k: 'profile', label: '👤 个人信息' },
          { k: 'agent', label: '🐙 Octop 设置' },
          { k: 'llm', label: '🤖 LLM 模型' },
          { k: 'trade', label: '⚡ 交易偏好' },
          { k: 'system', label: '🔗 系统连接' },
          { k: 'about', label: '📜 关于铁律' },
        ]"
        :key="t.k"
        class="tab-btn"
        :class="{ active: activeTab === t.k }"
        @click="activeTab = t.k"
      >{{ t.label }}</button>
    </div>

    <!-- 个人信息 -->
    <div v-show="activeTab === 'profile'" class="qd-card">
      <h3>个人信息</h3>
      <el-form label-width="100px" style="max-width:520px">
        <el-form-item label="昵称">
          <el-input v-model="profile.nickname" placeholder="你的昵称" maxlength="20" show-word-limit />
        </el-form-item>
        <el-form-item label="角色">
          <el-input v-model="profile.role" placeholder="如：量化交易员 / 个人投资者" />
        </el-form-item>
        <el-form-item label="头像颜色">
          <div class="color-picker">
            <span
              v-for="c in ['#6366f1','#8b5cf6','#ec4899','#10b981','#f59e0b','#ef4444','#0ea5e9','#14b8a6']"
              :key="c"
              class="color-dot"
              :class="{ selected: profile.avatarColor === c }"
              :style="{ background: c }"
              @click="profile.avatarColor = c"
            />
          </div>
        </el-form-item>
        <el-form-item label="加入日期">
          <el-input :model-value="profile.joinedAt" disabled />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="saveProfile">保存</el-button>
        </el-form-item>
      </el-form>
    </div>

    <!-- Octop 设置 -->
    <div v-show="activeTab === 'agent'" class="qd-card">
      <h3>Octop 智能体设置</h3>
      <el-form label-width="110px" style="max-width:560px">
        <el-form-item label="Agent 名称">
          <el-input v-model="agentPrefs.agentName" placeholder="Octop" />
        </el-form-item>
        <el-form-item label="说话风格">
          <el-radio-group v-model="agentPrefs.style">
            <el-radio-button value="专业">专业严谨</el-radio-button>
            <el-radio-button value="简洁">简洁明了</el-radio-button>
            <el-radio-button value="详细">详尽分析</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="默认语言">
          <el-radio-group v-model="agentPrefs.language">
            <el-radio-button value="中文">中文</el-radio-button>
            <el-radio-button value="English">English</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="自动建议">
          <el-switch v-model="agentPrefs.autoAdvice" active-text="对话时主动给交易建议" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="saveAgentPrefs">保存</el-button>
        </el-form-item>
      </el-form>
      <el-alert type="info" :closable="false" show-icon
        title="这些偏好保存在本地浏览器，不会上传到任何服务器。" />
    </div>

    <!-- LLM 模型配置 -->
    <div v-show="activeTab === 'llm'" class="qd-card">
      <h3>LLM 模型配置</h3>
      <el-form label-width="120px" style="max-width:620px">
        <el-form-item label="启用 LLM">
          <el-switch v-model="llmConfig.enabled"
            active-text="开启后 Octop 将使用真实大模型回复"
            inactive-text="关闭时使用内置规则路由" />
        </el-form-item>
        <el-form-item label="模型供应商">
          <el-select v-model="llmConfig.provider" style="width:240px" @change="onProviderChange">
            <el-option v-for="p in llmProviders" :key="p.value" :label="p.label" :value="p.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="API Key">
          <el-input v-model="llmConfig.apiKey" type="password" show-password
            placeholder="sk-..." autocomplete="off" style="width:380px" />
          <div v-if="apiKeyMasked" class="qd-muted" style="margin-top:4px;font-size:11px">
            当前：{{ apiKeyMasked }}
          </div>
        </el-form-item>
        <el-form-item label="API Base URL">
          <el-input v-model="llmConfig.baseUrl" placeholder="https://api.deepseek.com" style="width:380px" />
        </el-form-item>
        <el-form-item label="模型名称">
          <el-input v-model="llmConfig.model" placeholder="deepseek-chat" style="width:240px" />
        </el-form-item>
        <el-form-item label="Temperature">
          <el-slider v-model="llmConfig.temperature" :min="0" :max="2" :step="0.1"
            show-input style="width:320px" />
        </el-form-item>
        <el-form-item label="最大 Token">
          <el-input-number v-model="llmConfig.maxTokens" :min="128" :max="32768" :step="128" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="llmSaving" @click="saveLlmConfig">保存配置</el-button>
          <el-button :loading="llmTesting" @click="testLlmConnection">测试连接</el-button>
        </el-form-item>
        <div v-if="llmTestResult" style="margin-top:-8px">
          <el-alert :type="llmTestResult.ok ? 'success' : 'error'" :closable="false" show-icon
            :title="llmTestResult.msg" />
        </div>
      </el-form>
      <el-alert type="info" :closable="false" show-icon
        title="API Key 加密保存在本机 ~/.quant-desk/llm_config.json，仅用于本进程调用大模型，不会上传到任何第三方服务器。" />
    </div>

    <!-- 交易偏好 -->
    <div v-show="activeTab === 'trade'" class="qd-card">
      <h3>交易偏好</h3>
      <el-form label-width="120px" style="max-width:600px">
        <el-form-item label="默认市场">
          <el-select v-model="tradePrefs.defaultMarket" style="width:180px">
            <el-option label="沪A (USHA)" value="USHA" />
            <el-option label="深A (USZA)" value="USZA" />
          </el-select>
        </el-form-item>
        <el-form-item label="默认数量">
          <el-input-number v-model="tradePrefs.defaultQty" :min="100" :step="100" />
          <span class="qd-muted" style="margin-left:10px">股（A 股须为 100 整数倍）</span>
        </el-form-item>
        <el-form-item label="默认委托类型">
          <el-select v-model="tradePrefs.defaultOrderType" style="width:200px">
            <el-option label="限价 LIMIT" value="LIMIT" />
            <el-option label="五档即成即撤" value="FIVE_LEVEL_IOC" />
          </el-select>
        </el-form-item>
        <el-form-item label="默认复权">
          <el-select v-model="tradePrefs.defaultAdjust" style="width:160px">
            <el-option label="前复权" value="forward" />
            <el-option label="后复权" value="backward" />
            <el-option label="不复权" value="" />
          </el-select>
        </el-form-item>
        <el-form-item label="默认周期">
          <el-select v-model="tradePrefs.defaultInterval" style="width:140px">
            <el-option label="日线" value="day" />
            <el-option label="1 分钟" value="1m" />
            <el-option label="5 分钟" value="5m" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="saveTradePrefs">保存</el-button>
        </el-form-item>
      </el-form>
    </div>

    <!-- 系统连接 -->
    <div v-show="activeTab === 'system'" class="qd-card">
      <h3>系统连接</h3>
      <el-descriptions :column="1" border size="default">
        <el-descriptions-item label="行情网关 (FQGate)">
          <span :style="{ color: health?.market?.online ? '#10b981' : '#ef4444', fontWeight: 600 }">
            {{ health?.market?.online ? '● 在线' : '● 离线' }}
          </span>
          <span class="qd-mono" style="margin-left:10px">{{ health?.market?.base_url || '-' }}</span>
        </el-descriptions-item>
        <el-descriptions-item label="交易通道 (guling)">
          <span :style="{ color: health?.trader?.online ? '#10b981' : '#ef4444', fontWeight: 600 }">
            {{ health?.trader?.online ? '● 在线' : '● 离线' }}
          </span>
          <span class="qd-muted" style="margin-left:10px">{{ health?.trader?.sessions?.length ?? 0 }} 个会话</span>
        </el-descriptions-item>
        <el-descriptions-item label="交易网关">
          <span class="qd-mono">127.0.0.1:18788</span>
          <span class="qd-muted" style="margin-left:10px">/api/* + /api/trader-tunnel</span>
        </el-descriptions-item>
        <el-descriptions-item label="风控模式">
          <span :class="health?.risk?.dry_run ? 'tag-warn' : 'tag-safe'">
            {{ health?.risk?.dry_run ? 'DRY-RUN（只审计不下单）' : '实盘' }}
          </span>
        </el-descriptions-item>
        <el-descriptions-item label="数据目录">
          <span class="qd-mono">~/.quant-desk/</span>
        </el-descriptions-item>
      </el-descriptions>
      <el-alert type="warning" :closable="false" show-icon style="margin-top:14px"
        title="连接配置通过环境变量设置（QD_KKDATE_URL / QD_KKTRADE_URL / QD_RELAY_PORT / QD_RISK_DRY_RUN 等），修改后需重启后端。" />
    </div>

    <!-- 关于铁律 -->
    <div v-show="activeTab === 'about'" class="qd-card">
      <h3>Octop 六条铁律</h3>
      <p class="qd-muted" style="margin-bottom:16px">
        这些是 Octop 作为首席量化交易员不可违反的底线，违反即事故。
      </p>
      <div class="rules-list">
        <div v-for="r in ironRules" :key="r.no" class="rule-item">
          <div class="rule-no">{{ r.no }}</div>
          <div class="rule-body">
            <div class="rule-title">{{ r.title }}</div>
            <div class="rule-desc">{{ r.desc }}</div>
          </div>
        </div>
      </div>
      <div style="margin-top:20px;padding-top:16px;border-top:1px solid #e5e7eb">
        <div class="qd-row" style="justify-content:space-between">
          <span class="qd-muted">QuantDesk · 首席量化交易员 Octop</span>
          <span class="qd-mono qd-muted">v0.1.0</span>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.profile-page { padding: 18px; }

/* 头部卡片 */
.profile-header {
  display: flex; align-items: center; gap: 20px;
  background: linear-gradient(135deg, #fff, #f5f3ff);
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  padding: 24px;
  margin-bottom: 16px;
}
.profile-avatar {
  width: 72px; height: 72px; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  font-size: 30px; font-weight: 700; color: #fff;
  flex-shrink: 0;
  box-shadow: 0 4px 12px rgba(99,102,241,.3);
}
.profile-head-info { flex: 1; }
.profile-head-info h2 { margin: 0; font-size: 22px; font-weight: 700; color: #1f2937; }
.profile-role { font-size: 13px; color: #6b7280; margin-top: 2px; }
.profile-meta { display: flex; align-items: center; gap: 8px; margin-top: 8px; font-size: 12px; color: #9ca3af; }
.profile-meta .dot { color: #d1d5db; }
.profile-meta .warn { color: #f59e0b; font-weight: 600; }
.profile-meta .safe { color: #10b981; font-weight: 600; }
.profile-head-stats { display: flex; gap: 24px; }
.stat-item { text-align: center; }
.stat-num { font-size: 22px; font-weight: 700; color: #6366f1; }
.stat-label { font-size: 11px; color: #9ca3af; margin-top: 2px; }

/* Tab 切换 */
.profile-tabs {
  display: flex; gap: 4px; margin-bottom: 16px;
  background: #fff; border: 1px solid #e5e7eb; border-radius: 10px; padding: 4px;
  flex-wrap: wrap;
}
.tab-btn {
  flex: 1; min-width: 110px;
  padding: 10px 14px; border: none; background: transparent;
  font-size: 13px; color: #6b7280; cursor: pointer;
  border-radius: 7px; transition: all .2s;
}
.tab-btn:hover { color: #6366f1; background: rgba(99,102,241,.06); }
.tab-btn.active {
  background: linear-gradient(135deg, #6366f1, #8b5cf6);
  color: #fff; font-weight: 600;
  box-shadow: 0 2px 8px rgba(99,102,241,.3);
}

/* 颜色选择器 */
.color-picker { display: flex; gap: 10px; }
.color-dot {
  width: 28px; height: 28px; border-radius: 50%;
  cursor: pointer; transition: all .2s;
  border: 2px solid transparent;
}
.color-dot:hover { transform: scale(1.15); }
.color-dot.selected { border-color: #1f2937; transform: scale(1.15); }

/* 铁律列表 */
.rules-list { display: flex; flex-direction: column; gap: 12px; }
.rule-item { display: flex; gap: 14px; align-items: flex-start; }
.rule-no {
  width: 32px; height: 32px; border-radius: 50%;
  background: linear-gradient(135deg, #6366f1, #8b5cf6);
  color: #fff; font-weight: 700; font-size: 14px;
  display: flex; align-items: center; justify-content: center;
  flex-shrink: 0;
}
.rule-body { flex: 1; }
.rule-title { font-weight: 600; color: #1f2937; font-size: 14px; }
.rule-desc { font-size: 12.5px; color: #6b7280; margin-top: 3px; line-height: 1.6; }

.tag-warn { background: #fef3c7; color: #92400e; padding: 2px 10px; border-radius: 4px; font-size: 12px; font-weight: 600; }
.tag-safe { background: #d1fae5; color: #065f46; padding: 2px 10px; border-radius: 4px; font-size: 12px; font-weight: 600; }
</style>
