<script setup lang="ts">
/**
 * 单机模式首页（原"游客体验首页"，PA-02 第一屏钩子）
 *
 * 不绑定账号、零出网：本机 quant-desk 做诊断/分析，建策略 → 回测 → 模拟盘 → 导出 HTML
 * 全部在本机完成。需要账号身份 / 云端算力 / 托管 / 远程的入口按能力矩阵灰显，
 * 并写明"切到在线模式能得到什么"。
 */
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  localChat,
  listLocalStrategyTemplates,
  listLocalBacktestStrategies,
  generateLocalStrategy,
  runLocalBacktest,
  getLocalPaperSummaryTyped,
  diagnoseLocalRuntime,
  repairLocalRuntime,
  type RepairProgress,
  type LocalChatResp,
  type LocalToolCall,
  type LocalStrategyTemplate,
  type LocalGenerateResp,
  type LocalBacktestResult,
  type LocalPaperSummary
} from '@/api/modules/local'
import { STANDALONE_LOCKED_CAPABILITIES, STANDALONE_LOCKED_TIP } from '@/config/capabilities'
import { useAgentModelStore } from '@/stores/agent'
import { useChatStore } from '@/stores/chat'
import EnvironmentSetupDialog from '@/components/business/EnvironmentSetupDialog.vue'
import { useEngineStatus } from '@/composables/useEngineStatus'

const router = useRouter()
const engine = useEngineStatus()
const models = useAgentModelStore()
const chatStore = useChatStore()

/** 打开右侧「策略智能体」：单机也挂载，没配模型时面板自己会换成配置引导 */
function openAgent() {
  chatStore.setDocked(true)
}
function goModelSettings() {
  router.push('/agent/settings').catch(() => {})
}
const input = ref('')
const loading = ref(false)
const error = ref('')
const messages = ref<{ role: 'user' | 'ai'; text: string; calls?: LocalToolCall[] }[]>([])
const engineDown = computed(() => engineOk.value === false)

/* ——— 单机三步闭环：建策略 → 回测 → 模拟盘，全部本机零出网 ——— */
const templates = ref<LocalStrategyTemplate[]>([])
const btStrategies = ref<string[]>([])
const templateName = ref('')
const strategyName = ref('')
const stockCode = ref('')
const genName = ref('单机策略')
const busy = ref<'' | 'gen' | 'bt' | 'paper'>('')
const stepError = ref('')
/** 本机 quant-desk 是否可达（单机模式的能力全部依赖它） */
const engineOk = ref<boolean | null>(null)
const genResult = ref<LocalGenerateResp | null>(null)
const btResult = ref<LocalBacktestResult | null>(null)
const paper = ref<LocalPaperSummary | null>(null)

/** 模拟盘摘要转成用户能读的指标卡，不再把原始 JSON 直接摊在界面上 */
const paperCards = computed(() => {
  const p = paper.value
  if (!p) return []
  const positionCost = Object.values(p.positions ?? {}).reduce(
    (sum, item) => sum + (item.qty ?? 0) * (item.avg_cost ?? 0),
    0
  )
  return [
    { label: '可用资金', value: money(p.cash) },
    { label: '持仓成本', value: money(positionCost) },
    { label: '持仓只数', value: String(Object.keys(p.positions ?? {}).length) },
    { label: '成交笔数', value: String(p.trades ?? 0) },
    { label: '交易天数', value: String(p.trading_days ?? 0) },
    { label: '起始资金', value: money(p.initial_cash) }
  ]
})

function money(v: number | null | undefined): string {
  const n = typeof v === 'number' && Number.isFinite(v) ? v : 0
  return `¥${n.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

const templateDescription = computed(
  () => templates.value.find((t) => t.name === templateName.value)?.description ?? ''
)

onMounted(async () => {
  await loadLocalSources()
  void refreshPaper()
})

// B5：引擎冷启动探活交给全局单例（10s + 指数退避），这里只在单例刷新且引擎恢复时补齐下拉/数据
watch(
  () => engine.lastUpdatedAt.value,
  () => {
    if (engine.engineOnline.value && engineOk.value === false) {
      void loadLocalSources()
      void refreshPaper()
    }
  }
)

onUnmounted(() => engine.dispose())

/** 拉本机模板与可回测策略（引擎可达性就由这两次请求体现） */
async function loadLocalSources() {
  try {
    const r = await listLocalStrategyTemplates()
    templates.value = r.templates
    engineOk.value = true
    if (!templateName.value && r.templates.length) templateName.value = r.templates[0].name
  } catch (e) {
    engineOk.value = false
    stepError.value = e instanceof Error ? e.message : String(e)
  }
  try {
    const r = await listLocalBacktestStrategies()
    btStrategies.value = r.strategies
    engineOk.value = true
    if (!strategyName.value && r.strategies.length) strategyName.value = r.strategies[0]
  } catch (e) {
    // 第二个探活请求失败同样说明引擎不可达：否则会出现"已连接"绿标 + 红字并存的假象
    engineOk.value = false
    stepError.value = e instanceof Error ? e.message : String(e)
  }
  // 引擎已恢复时不保留上一轮的"未连接"红字，否则页面一边显示"已连接"一边挂报错
  if (engineOk.value === true && /引擎|引擎未连接/.test(stepError.value)) stepError.value = ''
}

async function doGenerate() {
  if (!templateName.value || busy.value) return
  stepError.value = ''
  genResult.value = null
  busy.value = 'gen'
  try {
    const r = await generateLocalStrategy({
      name: genName.value.trim() || '单机策略',
      template: templateName.value
    })
    genResult.value = r
    if (r.backtest) btResult.value = r.backtest
    if (!r.ok && r.error) stepError.value = r.error
  } catch (e) {
    stepError.value = e instanceof Error ? e.message : String(e)
  } finally {
    busy.value = ''
  }
}

async function doBacktest() {
  const code = stockCode.value.trim()
  if (!code || !strategyName.value || busy.value) return
  stepError.value = ''
  busy.value = 'bt'
  try {
    btResult.value = await runLocalBacktest({ code, strategy: strategyName.value })
  } catch (e) {
    stepError.value = e instanceof Error ? e.message : String(e)
  } finally {
    busy.value = ''
  }
}

async function refreshPaper() {
  busy.value = 'paper'
  try {
    paper.value = await getLocalPaperSummaryTyped()
  } catch (e) {
    stepError.value = e instanceof Error ? e.message : String(e)
  } finally {
    busy.value = ''
  }
}

/** 导出本次单机模式产出：可读 HTML 报告，不再下载原始 JSON */
function exportResult() {
  const now = new Date()
  const stamp = `${now.getFullYear()}${String(now.getMonth() + 1).padStart(2, '0')}${String(now.getDate()).padStart(2, '0')}-${String(now.getHours()).padStart(2, '0')}${String(now.getMinutes()).padStart(2, '0')}`
  const strategy = genResult.value?.strategy
  const bt = btResult.value
  const rows = paperCards.value
    .map((c) => `<tr><td>${escapeHtml(c.label)}</td><td>${escapeHtml(c.value)}</td></tr>`)
    .join('')
  const backtestRows = bt && !bt.error
    ? [
        ['策略', bt.strategy],
        ['回测 K 线根数', String(bt.bars)],
        ['累计收益', `${bt.return_pct}%`],
        ['最大回撤', `${bt.max_drawdown_pct}%`],
        ['胜率', `${bt.trades?.win_rate ?? 0}%`],
        ['成交笔数', String(bt.trades?.total ?? 0)],
        ['期末权益', money(bt.final_value)],
        ['累计盈亏', money(bt.pnl)]
      ].map(([k, v]) => `<tr><td>${escapeHtml(k)}</td><td>${escapeHtml(v)}</td></tr>`).join('')
    : `<tr><td>回测</td><td>${escapeHtml(bt?.error || '尚未运行回测')}</td></tr>`

  const html = [
    '<!doctype html>',
    '<html lang="zh-CN"><head><meta charset="utf-8">',
    '<title>KKQuant · 单机模式报告</title>',
    '<style>body{font-family:"Microsoft YaHei",Arial,sans-serif;max-width:760px;margin:32px auto;padding:0 20px;color:#222;line-height:1.7}',
    'h1{font-size:24px;margin:0 0 8px}h2{font-size: var(--kk-font-size-lg);margin:24px 0 8px;border-left:4px solid #2f6bff;padding-left:8px}',
    'table{border-collapse:collapse;width:100%;margin:8px 0}td{border:1px solid #ddd;padding:8px}td:first-child{width:38%;color:#555;background:#f7f8fa}',
    '.meta{color:#777;font-size:13px}.note{margin-top:24px;padding:12px;background:#f7f8fa;color:#666;font-size:13px}</style></head><body>',
    '<h1>KKQuant · 单机模式报告</h1>',
    `<p class="meta">生成时间：${escapeHtml(now.toLocaleString('zh-CN'))} · 本机生成，未上传云端</p>`,
    '<h2>策略</h2><table>',
    `<tr><td>策略名称</td><td>${escapeHtml(String(strategy?.name ?? genName.value ?? '未生成'))}</td></tr>`,
    `<tr><td>生成状态</td><td>${genResult.value?.ok ? '已保存到本机' : '尚未通过'}</td></tr>`,
    '</table>',
    '<h2>回测结果</h2><table>', backtestRows, '</table>',
    '<h2>模拟盘账户</h2><table>', rows || '<tr><td>账户摘要</td><td>尚未读取</td></tr>', '</table>',
    '<p class="note">本报告基于本机模拟数据，仅用于体验与功能验证，不构成投资建议。导出文件只写本机，不经过云端。</p>',
    '</body></html>'
  ].join('\n')

  const blob = new Blob([html], { type: 'text/html;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `kk-standalone-report-${stamp}.html`
  a.click()
  URL.revokeObjectURL(url)
}

function escapeHtml(v: string): string {
  return v
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

const SUGGESTIONS = ['诊断 600519', '分析 000858', '帮助']

async function send(text?: string) {
  const msg = (text ?? input.value).trim()
  if (!msg || loading.value) return
  input.value = ''
  error.value = ''
  messages.value.push({ role: 'user', text: msg })
  loading.value = true
  try {
    const resp: LocalChatResp = await localChat(msg)
    messages.value.push({ role: 'ai', text: resp.reply, calls: resp.tool_calls })
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
}

/** 单机完整流程：每一站都是本机能力页（运行策略=模拟/实盘，实盘走本机通道）；云端能力不在这条链路里（要先在线 + 转存） */
const FLOW_STEPS: Array<{ label: string; desc: string; route: string }> = [
  { label: '策略开发', desc: '一句话生成 / 发布 / 版本', route: '/agent/strategy' },
  { label: '回测', desc: '本机 backtrader 跑历史数据', route: '/agent/backtest' },
  { label: '策略运行', desc: '模拟 / 实盘（KKTrade 本机交易网关）', route: '/agent/runs' },
  { label: '策略监控', desc: '盯运行中实例的状态与持仓', route: '/agent/monitor' },
  { label: '模拟盘', desc: '纸面账本 / 持仓与成交', route: '/agent/paper' },
  { label: '复盘', desc: '台账 / 结算 / 归因', route: '/agent/ledger' },
  { label: '告警', desc: '本机规则触发与本机通知', route: '/agent/alerts' }
]

function goFlow(route: string) {
  // Promise.resolve 包一层：测试桩里 push 可能返回 undefined
  void Promise.resolve(router.push(route)).catch(() => {})
}

function goLogin() {
  router.push('/login')
}

/** T16：引擎没起来时，用户能自己看到"装了什么、差什么"，不用翻 %APPDATA% */
const diagLoading = ref(false)
const diagText = ref('')

async function runDiagnose() {
  diagLoading.value = true
  try {
    diagText.value = await diagnoseLocalRuntime()
  } catch (e) {
    diagText.value = `环境自检失败：${(e as Error)?.message || String(e) || '请求异常'}`
  } finally {
    diagLoading.value = false
  }
}

/** 环境引导设置：引擎起不来时用户可自助选择/安装本机 Python */
const envSetupOpen = ref(false)
const envDialogRef = ref<InstanceType<typeof EnvironmentSetupDialog> | null>(null)
function openEnvSetup() {
  envSetupOpen.value = true
}
async function onEnvInstalled() {
  // 环境装好后重新探测本机能力，补齐下拉与数据
  await loadLocalSources()
  void refreshPaper()
}

/** 一键修复：删损坏 venv、离线重建、重新拉起引擎。进度由 Rust 事件逐阶段推送 */
const repairLoading = ref(false)
const repairProgress = ref('')
const repairResult = ref('')
const repairOk = ref<boolean | null>(null)

async function runRepair() {
  if (repairLoading.value) return
  repairLoading.value = true
  repairProgress.value = '准备修复…'
  repairResult.value = ''
  repairOk.value = null
  stepError.value = ''
  try {
    const r = await repairLocalRuntime((p: RepairProgress) => {
      repairProgress.value = p.message
    })
    repairOk.value = r.ok
    repairResult.value = r.detail
    // 修复成功：重新拉一次本机数据，让引擎状态和下拉即时刷新（单例会自动退避刷新）
    if (r.ok) {
      await loadLocalSources()
      void refreshPaper()
      await engine.refreshNow()
    }
  } catch (e) {
    repairOk.value = false
    repairResult.value = e instanceof Error ? e.message : String(e)
  } finally {
    repairLoading.value = false
    repairProgress.value = ''
  }
}
</script>

<template>
  <div class="standalone-home">
    <header class="gh-header">
      <div class="gh-brand">
        单机模式
        <span
          class="gh-engine"
          :class="engineOk === true ? '' : engineOk === false ? 'bad' : 'idle'"
          :title="engineOk === false ? '本机量化引擎（quant-desk）未连接，单机模式的能力全部在本机运行' : ''"
        >
          {{ engineOk === true ? '本地引擎已连接' : engineOk === false ? '本地引擎未连接' : '检测中…' }}
        </span>
        <button class="gh-diag-link" :disabled="diagLoading" @click="runDiagnose">
          {{ diagLoading ? '自检中…' : '环境自检' }}
        </button>
        <button class="gh-diag-link" @click="openEnvSetup">环境设置</button>
        <button class="gh-repair-link" :disabled="repairLoading" @click="runRepair">
          {{ repairLoading ? '修复中…' : '一键修复环境' }}
        </button>
      </div>
      <button class="gh-login-btn" @click="goLogin">登录解锁全部能力</button>
    </header>

    <div v-if="engineDown" class="gh-banner">
      <span>本机量化引擎（quant-desk）未连接</span>
      <span class="gh-banner-sub">单机模式的能力全部在本机运行，不会回退云端网关。引擎仍在启动时会自动重连（最多约 1 分钟）；可点「运行环境设置」自助选择/安装本机 Python，确认启动失败可点「一键修复环境」自动重建本机 Python 运行环境（首次可能几分钟）。</span>
      <div class="gh-banner-actions">
        <button class="gh-diag-btn primary" @click="openEnvSetup">运行环境设置</button>
        <button class="gh-diag-btn" :disabled="repairLoading" @click="runRepair">
          {{ repairLoading ? '修复中…' : '一键修复环境' }}
        </button>
        <button class="gh-diag-btn" :disabled="diagLoading || repairLoading" @click="runDiagnose">
          {{ diagLoading ? '自检中…' : '运行环境自检' }}
        </button>
      </div>
      <pre v-if="diagText" class="gh-diag-text">{{ diagText }}</pre>
    </div>
    <pre v-if="diagText && !engineDown" class="gh-diag-text gh-diag-panel">{{ diagText }}</pre>

    <!-- 一键修复进度/结果：修复会删 venv 重装依赖，必须让用户看到当前阶段，不能只转圈 -->
    <div v-if="repairLoading || repairResult" class="gh-repair-panel">
      <template v-if="repairLoading">
        <span class="gh-repair-progress">{{ repairProgress || '正在准备…' }}</span>
        <span class="gh-repair-sub">这一步只动本机运行环境，不联网、不上传任何数据；请勿关闭窗口。</span>
      </template>
      <template v-else>
        <span :class="repairOk ? 'gh-repair-ok' : 'gh-repair-fail'">
          {{ repairOk ? '修复完成，本机引擎已就绪' : '修复未完成' }}
        </span>
        <pre class="gh-diag-text">{{ repairResult }}</pre>
      </template>
    </div>

    <main class="gh-main">
      <div class="gh-hero">
        <h1>用 AI 诊断你的第一支股票</h1>
        <p>断网也能跑：本地量化引擎实时分析，3 分钟看出一个可回测的策略思路。</p>
        <div class="gh-suggest">
          <button v-for="s in SUGGESTIONS" :key="s" class="gh-chip" @click="send(s)">
            {{ s }}
          </button>
        </div>
      </div>

      <section class="gh-chat">
        <div v-if="error && !engineDown" class="gh-error">{{ error }}</div>
        <div v-for="(m, i) in messages" :key="i" class="gh-msg" :class="m.role">
          <div class="gh-bubble">{{ m.text }}</div>
          <ul v-if="m.calls?.length" class="gh-calls">
            <li v-for="(c, ci) in m.calls" :key="ci">
              <details class="gh-call-detail">
                <summary>
                  <span :class="['gh-call-ok', c.ok ? 'ok' : 'fail']">{{ c.ok ? '✓' : '✗' }}</span>
                  {{ c.name }} · {{ c.duration_ms }}ms
                  <span v-if="c.evidence && Object.keys(c.evidence).length" class="gh-call-evidence-hint">· 数据来源</span>
                </summary>
                <div class="gh-call-result">{{ c.result }}</div>
                <pre v-if="c.evidence && Object.keys(c.evidence).length" class="gh-call-evidence">{{ JSON.stringify(c.evidence, null, 2) }}</pre>
              </details>
            </li>
          </ul>
        </div>
        <div v-if="loading" class="gh-msg ai"><div class="gh-bubble">本地引擎分析中…</div></div>

        <div class="gh-input">
          <textarea
            v-model="input"
            rows="2"
            placeholder="说点什么：诊断 600519 / 分析某只股票 / 帮助"
            @keydown.enter.exact.prevent="send()"
          />
          <button :disabled="loading" @click="send()">发送</button>
        </div>
        <p class="gh-note">单机模式可在本机完成「建策略 → 回测 → 模拟盘 → 导出」，不返回交易建议卡片、不访问云端。切到在线模式并登录后解锁云端存储、云端简报、下单建议、复盘与扫描。</p>
      </section>

      <section class="gs-steps">
        <h2>三步起手（全部在本机运行，零出网）</h2>
        <div v-if="stepError && !engineDown" class="gh-error">{{ stepError }}</div>
        <div class="gs-grid">
          <div class="gs-card">
            <h3>1 · 建策略</h3>
            <label class="gs-label">模板</label>
            <select v-model="templateName" class="gs-field">
              <option v-for="t in templates" :key="t.name" :value="t.name">{{ t.label }}</option>
            </select>
            <p v-if="templateDescription" class="gs-desc">{{ templateDescription }}</p>
            <label class="gs-label">策略名</label>
            <input v-model="genName" class="gs-field" placeholder="给策略起个名字" />
            <button class="gs-btn" :disabled="busy === 'gen' || !templateName" @click="doGenerate">
              {{ busy === 'gen' ? '生成中…' : '生成并自动回测' }}
            </button>
            <div v-if="genResult" class="gs-result">
              <span :class="['gs-ok', genResult.ok ? 'ok' : 'fail']">{{ genResult.ok ? '✓ 已保存' : '✗ 未通过' }}</span>
              <span v-if="genResult.strategy?.name"> · {{ genResult.strategy.name }}</span>
            </div>
          </div>

          <div class="gs-card">
            <h3>2 · 回测</h3>
            <label class="gs-label">股票代码</label>
            <input v-model="stockCode" class="gs-field" placeholder="600519" />
            <label class="gs-label">策略</label>
            <select v-model="strategyName" class="gs-field">
              <option v-for="s in btStrategies" :key="s" :value="s">{{ s }}</option>
            </select>
            <button class="gs-btn" :disabled="busy === 'bt' || !strategyName" @click="doBacktest">
              {{ busy === 'bt' ? '回测中…' : '运行回测' }}
            </button>
            <div v-if="btResult?.error" class="gh-error">{{ btResult.error }}</div>
            <div v-if="btResult && !btResult.error" class="gs-metrics">
              <div><span>收益</span><b :class="btResult.return_pct >= 0 ? 'up' : 'down'">{{ btResult.return_pct }}%</b></div>
              <div><span>最大回撤</span><b>{{ btResult.max_drawdown_pct }}%</b></div>
              <div><span>胜率</span><b>{{ btResult.trades?.win_rate ?? 0 }}%</b></div>
              <div><span>成交笔数</span><b>{{ btResult.trades?.total ?? 0 }}</b></div>
            </div>
          </div>

          <div class="gs-card">
            <h3>3 · 模拟盘</h3>
            <button class="gs-btn" :disabled="busy === 'paper'" @click="refreshPaper">
              {{ busy === 'paper' ? '读取中…' : '刷新账户摘要' }}
            </button>
            <div v-if="paperCards.length" class="gs-metrics gs-paper-metrics">
              <div v-for="c in paperCards" :key="c.label">
                <span>{{ c.label }}</span>
                <b>{{ c.value }}</b>
              </div>
            </div>
            <p v-else class="gs-desc">还没有模拟盘记录，点击上方按钮读取本机账户摘要。</p>
          </div>
        </div>
        <div class="gs-actions">
          <button class="gs-btn ghost" @click="exportResult">导出体验报告（HTML）</button>
          <span class="gs-hint">报告只写本机文件，不经过云端。</span>
        </div>
      </section>

      <!-- A 路线：单机也能用策略智能体，但模型由用户自己配（BYOK）、自己付费 -->
      <section class="gs-agent" data-testid="standalone-agent-entry">
        <h2>策略智能体（本机）</h2>
        <p class="gs-desc">
          单机模式没有内置模型：填一条你自己的模型服务（接口地址 + 密钥）即可，<strong>不需要在本机安装或运行模型</strong>，
          token 费用由你直接付给该服务方。智能体只能用本机四个工具——引擎诊断、本机策略列表、按模板生成草稿、本机回测。
        </p>
        <div class="gs-agent-row">
          <button class="gs-btn" @click="openAgent">
            {{ models.standaloneReady ? '和策略智能体对话' : '配置模型后对话' }}
          </button>
          <button v-if="!models.standaloneReady" class="gs-btn ghost" @click="goModelSettings">
            设置 → 模型设置
          </button>
          <span class="gs-hint">
            {{ models.standaloneReady
              ? `已配模型：${models.standaloneConfigs.map((c) => c.label).join('、')}`
              : '当前未配模型，面板会先给配置引导' }}
          </span>
        </div>
      </section>

      <!-- 本机完整流程（2026-11-17）：单机不只是"体验三步"，整条研究链路都在本机跑完 -->
      <section class="gs-flow" data-testid="standalone-full-flow">
        <h2>本机完整流程（全部离线可用，不收费）</h2>
        <div class="gs-flow-grid">
          <button
            v-for="(s, i) in FLOW_STEPS"
            :key="s.route"
            class="gs-flow-card"
            :data-flow-route="s.route"
            type="button"
            @click="goFlow(s.route)"
          >
            <span class="gs-flow-idx">{{ i + 1 }}</span>
            <span class="gs-flow-name">{{ s.label }}</span>
            <span class="gs-flow-desc">{{ s.desc }}</span>
          </button>
        </div>
        <p class="gs-hint">
          以上本机全流程均免费开放；云端运行 / 云端回测 / 托管 / 手机直控云端策略需要在在线模式里先把策略转存到云端，客户端不收费。
        </p>
      </section>

      <!-- T23：单机模式灰显。入口仍列出，但不可点，并写清为什么——不是直接藏掉 -->
      <section class="gh-locked">
        <h2>在线模式可用</h2>
        <div class="gh-locked-grid">
          <div
            v-for="c in STANDALONE_LOCKED_CAPABILITIES"
            :key="c.key"
            class="gh-locked-card"
            :data-capability="c.key"
            aria-disabled="true"
            role="link"
          >
            <span class="gh-locked-name">{{ c.name }}</span>
            <span class="gh-locked-reason">{{ c.reason }}</span>
          </div>
        </div>
        <p class="gh-locked-tip">{{ STANDALONE_LOCKED_TIP }}</p>
      </section>
    </main>

    <EnvironmentSetupDialog
      ref="envDialogRef"
      :open="envSetupOpen"
      @update:open="envSetupOpen = $event"
      @installed="onEnvInstalled"
    />
  </div>
</template>
<style scoped>

.standalone-home {
  height: 100%;
  display: flex;
  flex-direction: column;
  color: var(--kk-text-primary);
  background: var(--kk-bg-content);
}

.gf-header,
.gh-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 20px;
  border-bottom: 1px solid var(--kk-border);
}

.gh-brand { font-weight: 600; display: flex; align-items: center; gap: 10px; }

.gh-engine {
  font-size: var(--kk-font-size-sm);
  font-weight: 400;
  padding: 2px 8px;
  border-radius: var(--kk-radius-pill);
  border: 1px solid var(--kk-border-control);
  color: var(--kk-text-accent);
  background: var(--kk-bg-card);
}

.gh-engine.bad {
  border-color: color-mix(in srgb, var(--kk-color-danger) 45%, transparent);
  color: var(--kk-color-danger);
}

.gh-engine.idle {
  border-color: var(--kk-border);
  color: var(--kk-text-muted);
}

.gh-login-btn {
  background: var(--kk-bg-button-primary);
  color: var(--kk-text-on-primary);
  border: 1px solid transparent;
  padding: 6px 14px;
  border-radius: var(--kk-radius-sm);
  cursor: pointer;
  font-weight: 600;
}

.gh-login-btn:hover { background: var(--kk-bg-button-primary-hover); }

.gh-banner {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 20px;
  background: color-mix(in srgb, var(--kk-color-danger) 14%, transparent);
  border-bottom: 1px solid color-mix(in srgb, var(--kk-color-danger) 32%, transparent);
  color: var(--kk-text-primary);
  font-size: var(--kk-font-size-sm);
}

.gh-banner-sub { color: var(--kk-text-tertiary); }
.gh-banner-actions { display: flex; gap: 8px; margin-top: 6px; }

.gh-diag-btn.primary {
  background: var(--kk-bg-button-primary);
  border-color: var(--kk-bg-button-primary);
  color: var(--kk-text-on-primary);
}

.gh-main {
  flex: 1;
  overflow: auto;
  padding: 24px;
  max-width: 880px;
  margin: 0 auto;
  width: 100%;
}

.gh-hero h1 { font-size: var(--kk-font-size-xxl); margin: 8px 0; color: var(--kk-text-primary); }
.gh-hero p { color: var(--kk-text-tertiary); }

.gh-suggest { margin: 16px 0; display: flex; gap: 8px; flex-wrap: wrap; }

.gh-chip {
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border);
  color: var(--kk-text-secondary);
  padding: 6px 12px;
  border-radius: var(--kk-radius-pill);
  cursor: pointer;
}

.gh-chip:hover { border-color: var(--kk-border-hover); background: var(--kk-bg-card-hover); }

.gh-chat { margin-top: 12px; }
.gh-error { color: var(--kk-color-danger); margin-bottom: 8px; }
.gh-msg { display: flex; margin: 8px 0; }
.gh-msg.user { justify-content: flex-end; }

.gh-bubble {
  max-width: 80%;
  padding: 10px 12px;
  border-radius: var(--kk-radius-md);
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border);
  color: var(--kk-text-primary);
  white-space: pre-wrap;
}

.gh-msg.user .gh-bubble {
  background: var(--kk-bg-button-primary);
  border-color: var(--kk-bg-button-primary);
  color: var(--kk-text-on-primary);
}

.gh-calls { list-style: none; padding-left: 0; margin: 6px 0 0; font-size: var(--kk-font-size-sm); color: var(--kk-text-tertiary); }
.gh-call-ok.ok { color: var(--kk-color-success); }
.gh-call-ok.fail { color: var(--kk-color-danger); }
.gh-call-result { color: var(--kk-text-secondary); margin-top: 2px; }
/* P2 审计：工具调用可展开核对数据来源，失败也照样展开（失败显性） */
.gh-call-detail summary { cursor: pointer; list-style: none; }
.gh-call-detail summary::-webkit-details-marker { display: none; }
.gh-call-evidence-hint { color: var(--kk-color-primary); margin-left: 4px; }
.gh-call-evidence {
  margin: 4px 0 0;
  padding: 6px 8px;
  background: var(--kk-bg-page);
  border-radius: var(--kk-radius-xs);
  font-size: var(--kk-font-size-xs, 11px);
  color: var(--kk-text-secondary);
  white-space: pre-wrap;
  word-break: break-all;
}

.gh-input { display: flex; gap: 8px; margin-top: 12px; }

.gh-input textarea {
  flex: 1;
  resize: none;
  background: var(--kk-bg-card);
  color: var(--kk-text-primary);
  border: 1px solid var(--kk-border-control);
  border-radius: var(--kk-radius-sm);
  padding: 8px;
}

.gh-input button {
  background: var(--kk-bg-button-primary);
  color: var(--kk-text-on-primary);
  border: 1px solid transparent;
  padding: 0 18px;
  border-radius: var(--kk-radius-sm);
  cursor: pointer;
}

.gh-input button:hover { background: var(--kk-bg-button-primary-hover); }
.gh-note { color: var(--kk-text-muted); font-size: var(--kk-font-size-sm); margin-top: 8px; }

/* 单机模式三步起手 */
.gs-agent { margin-top: 28px; border-top: 1px solid var(--kk-border); padding-top: 20px; }
.gs-agent h2 { font-size: var(--kk-font-size-lg); margin: 0 0 8px; color: var(--kk-text-primary); }
.gs-agent-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-top: 10px; }
.gs-steps { margin-top: 28px; border-top: 1px solid var(--kk-border); padding-top: 20px; }
.gs-steps h2 { font-size: var(--kk-font-size-lg); margin: 0 0 14px; color: var(--kk-text-primary); }
.gs-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 12px; }

.gs-card {
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.gs-card h3 { font-size: var(--kk-font-size-base); margin: 0 0 4px; color: var(--kk-text-secondary); }
.gs-label { font-size: var(--kk-font-size-sm); color: var(--kk-text-muted); margin-top: 4px; }

.gs-field {
  background: var(--kk-bg-card);
  color: var(--kk-text-primary);
  border: 1px solid var(--kk-border-control);
  border-radius: var(--kk-radius-sm);
  padding: 7px 9px;
  font-size: var(--kk-font-size-body);
}

.gs-desc { font-size: var(--kk-font-size-sm); color: var(--kk-text-muted); margin: 2px 0 0; }

.gs-btn {
  margin-top: 8px;
  background: var(--kk-bg-button-primary);
  color: var(--kk-text-on-primary);
  border: 1px solid transparent;
  padding: 8px 12px;
  border-radius: var(--kk-radius-sm);
  cursor: pointer;
  font-size: var(--kk-font-size-body);
  font-weight: 600;
}

.gs-btn:hover { background: var(--kk-bg-button-primary-hover); }
.gs-btn[disabled] { opacity: 0.55; cursor: not-allowed; }

.gs-btn.ghost {
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-control);
  color: var(--kk-text-secondary);
  font-weight: 500;
}

.gs-btn.ghost:hover { background: var(--kk-bg-card-hover); }
.gs-result { font-size: var(--kk-font-size-sm); color: var(--kk-text-tertiary); margin-top: 6px; }
.gs-ok.ok { color: var(--kk-color-success); }
.gs-ok.fail { color: var(--kk-color-danger); }
.gs-metrics { display: grid; grid-template-columns: 1fr 1fr; gap: 4px 10px; margin-top: 8px; font-size: var(--kk-font-size-sm); color: var(--kk-text-tertiary); }
.gs-metrics b { color: var(--kk-text-primary); margin-left: 4px; }

/* 涨跌跟随 A 股口径：涨红跌绿，与工作台/回测一致 */
.gs-metrics b.up { color: var(--kk-finance-up); }
.gs-metrics b.down { color: var(--kk-finance-down); }

.gs-actions { display: flex; align-items: center; gap: 10px; margin-top: 12px; }
.gs-hint { font-size: var(--kk-font-size-sm); color: var(--kk-text-muted); }

/* 本机完整流程卡：点一下就去那一站，全部在本机跑 */
.gs-flow { margin-top: 28px; border-top: 1px solid var(--kk-border); padding-top: 20px; }
.gs-flow h2 { font-size: var(--kk-font-size-lg); margin: 0 0 12px; color: var(--kk-text-primary); }
.gs-flow-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; }

.gs-flow-card {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 12px 14px;
  border-radius: var(--kk-radius-md);
  text-align: left;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border);
  color: var(--kk-text-secondary);
  cursor: pointer;
}

.gs-flow-card:hover {
  border-color: color-mix(in srgb, var(--kk-brand) 40%, transparent);
  background: var(--kk-bg-card-hover);
}

.gs-flow-idx { font-size: var(--kk-font-size-xs); color: var(--kk-text-muted); }
.gs-flow-name { font-size: var(--kk-font-size-body); font-weight: 600; color: var(--kk-text-primary); }
.gs-flow-desc { font-size: var(--kk-font-size-dense-sm); color: var(--kk-text-tertiary); line-height: 1.45; }

/* T23 单机模式灰显：看得见、按不下去、说明在旁边 */
.gh-locked { margin-top: 28px; border-top: 1px solid var(--kk-border); padding-top: 20px; }
.gh-locked h2 { font-size: var(--kk-font-size-lg); margin: 0 0 6px; color: var(--kk-text-primary); }
.gh-locked-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px; margin-top: 10px; }

.gh-locked-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 12px 14px;
  border-radius: var(--kk-radius-md);
  background: var(--kk-bg-card);
  border: 1px dashed var(--kk-border);
  color: var(--kk-text-muted);
  cursor: not-allowed;
  user-select: none;
}

.gh-locked-card .gh-locked-name { font-size: var(--kk-font-size-body); color: var(--kk-text-tertiary); }
.gh-locked-card .gh-locked-reason { font-size: var(--kk-font-size-sm); color: var(--kk-text-muted); }
.gh-locked-tip { margin-top: 10px; font-size: var(--kk-font-size-sm); color: var(--kk-text-muted); }

/* T16 运行环境自检：失败时用户能自己看到差什么 */
.gh-diag-link {
  background: none;
  border: none;
  color: var(--kk-text-accent);
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
  padding: 0 4px;
}

.gh-diag-link:hover { text-decoration: underline; }
.gh-diag-link[disabled] { opacity: 0.6; cursor: progress; }

.gh-diag-btn {
  margin-top: 6px;
  align-self: flex-start;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-control);
  color: var(--kk-text-secondary);
  padding: 5px 10px;
  border-radius: var(--kk-radius-sm);
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
}

.gh-diag-btn:hover { background: var(--kk-bg-card-hover); }
.gh-diag-btn[disabled] { opacity: 0.6; cursor: progress; }

.gh-diag-text {
  margin: 8px 0 0;
  padding: 10px 12px;
  background: var(--kk-bg-content);
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-sm);
  font-size: var(--kk-font-size-xs);
  line-height: 1.6;
  color: var(--kk-text-secondary);
  white-space: pre-wrap;
}

.gh-diag-panel { margin: 8px 20px 0; }

/* 一键修复：头部入口 + 阶段进度面板 */
.gh-repair-link {
  background: none;
  border: none;
  color: var(--kk-color-success);
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
  padding: 0 4px;
}

.gh-repair-link:hover { text-decoration: underline; }
.gh-repair-link[disabled] { opacity: 0.6; cursor: progress; }

.gh-repair-panel {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 8px 20px 0;
  padding: 10px 12px;
  background: color-mix(in srgb, var(--kk-color-success) 10%, transparent);
  border: 1px solid color-mix(in srgb, var(--kk-color-success) 30%, transparent);
  border-radius: var(--kk-radius-sm);
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-primary);
}

.gh-repair-progress { color: var(--kk-color-success); }
.gh-repair-sub { color: var(--kk-text-tertiary); font-size: var(--kk-font-size-xs); }
.gh-repair-ok { color: var(--kk-color-success); }
.gh-repair-fail { color: var(--kk-color-danger); }
.gh-repair-panel .gh-diag-text { margin: 4px 0 0; }
</style>

