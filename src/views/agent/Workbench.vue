<template>
  <div class="workbench">
    <div class="wb-head">
      <div class="wb-head-text">
        <span class="wb-date">{{ dateLine }}</span>
        <h2>{{ greeting }}，{{ displayName }}</h2>
        <p class="sub">
          首屏只放今天要决定的事：待处理建议、持仓风险、策略库、最近复盘。右侧策略智能体负责分析与执行。
        </p>
      </div>
      <div class="wb-chips">
        <span class="wb-chip" :class="engineOnline ? (marketOnline ? 'ok' : 'warn') : (engineIdle ? 'muted' : 'warn')">
          <i />{{ !engineOnline ? (engineIdle ? '引擎待启动（按需）' : engineWarming ? '引擎启动中…' : '引擎未连接') : marketOnline ? `行情正常 ${marketBase}` : '行情不可用' }}
        </span>
        <span class="wb-chip" :class="traderSessions ? 'ok' : (engineIdle ? 'muted' : 'warn')">
          <i />{{ !engineOnline ? (engineIdle ? '本机执行通道待启动' : engineWarming ? '引擎启动中…' : '引擎未连接') : traderSessions ? `执行通道 ${traderSessions} 会话` : '执行通道未连接' }}
        </span>
        <span class="wb-chip amber">
          <i />{{ trust ? `${trust.current_level} · ${trust.current_level === 'L2' ? '不下真钱' : '限额执行'}` : '信任等级读取中' }}
        </span>
      </div>
      <div class="wb-head-actions">
        <el-button
          size="small"
          :icon="Refresh"
          :loading="loading"
          @click="load"
        >
          刷新
        </el-button>
        <el-button size="small" @click="router.push('/agent/alerts').catch(() => {})">
          告警中心{{ visibleP0.length ? ` (${visibleP0.length})` : '' }}
        </el-button>
        <el-button
          size="small"
          type="primary"
          :icon="ChatDotRound"
          @click="focusAgent('帮我梳理一下当前账户与策略的整体情况，并给出今天优先要做的事')"
        >
          和策略智能体对话
        </el-button>
      </div>
    </div>

    <el-alert
      v-if="engineWarming"
      class="wb-engine"
      type="info"
      :closable="false"
      show-icon
      title="正在启动本机引擎"
      description="首次启动要装 Python 依赖，通常 10–30 秒；连上后会自动恢复，不用去改环境设置。"
    />

    <el-alert
      v-if="engineError && !engineWarming"
      class="wb-engine"
      type="error"
      :closable="false"
      show-icon
      title="本机量化引擎未连接"
      :description="engineHelp"
    />

    <!-- P0 告警横幅：打断，不藏在卡片里。已恢复的行情告警不进横幅（记录仍在告警中心） -->
    <div v-if="visibleP0.length" class="wb-p0">
      <span class="wb-p0-tag">P0</span>
      <span class="wb-p0-msg">{{ visibleP0[0].message }}</span>
      <span v-if="(visibleP0[0].repeat_count || 1) > 1" class="wb-p0-more">同规则重复 {{ visibleP0[0].repeat_count }} 次</span>
      <span v-else-if="visibleP0.length > 1" class="wb-p0-more">+{{ visibleP0.length - 1 }}</span>
      <span v-if="p0NotifyState === 'denied'" class="wb-p0-note">桌面通知被拒</span>
      <button class="wb-p0-btn primary" type="button" @click="router.push('/agent/alerts').catch(() => {})">
        去处理
      </button>
      <button class="wb-p0-btn" type="button" @click="ackP0(visibleP0[0].id)">确认</button>
    </div>
    <p v-else-if="p0Error" class="wb-note error">
      P0 告警读取失败：{{ p0Error }}
    </p>
    <p v-else-if="hidingRecoveredAlert" class="wb-note">
      有 {{ p0Alerts.length }} 条行情告警已恢复（行情现在可用），已从首屏收起；记录保留在告警中心。
    </p>

    <div class="wb-grid">
      <!-- 1. 待你处理 -->
      <section class="wb-card">
        <header class="wb-card-head">
          <span class="wb-card-title">
            待你处理 <em v-if="advices.length">({{ advices.length }})</em>
          </span>
          <span class="wb-card-hint">五要素齐备才可确认</span>
        </header>

        <div
          v-if="loading"
          class="wb-empty"
        >
          读取中…
        </div>
        <div
          v-else-if="todoError"
          class="wb-empty error"
        >
          {{ todoError }}
        </div>
        <div
          v-else-if="!advices.length"
          class="wb-empty"
        >
          今天没有待处理的建议
        </div>
        <ul
          v-else
          class="wb-list wb-list--scroll"
        >
          <li
            v-for="item in advices"
            :key="item.id"
            class="wb-advice"
          >
            <!-- W2-1：五要素卡；缺字段就只显示「信息不足，无法确认」，确认按钮随之禁用 -->
            <ConfirmCard
              :advice="item"
              :view="cardView(item)"
            />
            <div class="wb-advice-actions">
              <el-button
                size="small"
                type="primary"
                :loading="decidingId === item.id"
                :disabled="!cardView(item).ready || cardView(item).blockers.length > 0 || (decidingId !== null && decidingId !== item.id)"
                :title="confirmDisabledTip(item)"
                @click="decide(item, 'accept')"
              >
                确认
              </el-button>
              <el-button
                size="small"
                :disabled="decidingId !== null"
                title="改量会保留原建议并作废，按新数量生成一条待确认建议"
                @click="startRevise(item)"
              >
                改量
              </el-button>
              <el-button
                size="small"
                :disabled="decidingId !== null"
                @click="startReject(item)"
              >
                拒绝
              </el-button>
            </div>

            <!-- 拒绝原因：三个可选原因落到 reject_reason，台账可筛（W2-2） -->
            <div
              v-if="rejectingId === item.id"
              class="wb-inline"
            >
              <span class="wb-inline-label">拒绝原因</span>
              <el-button
                size="small"
                :loading="decidingId === item.id"
                @click="decide(item, 'reject', 'too_expensive')"
              >
                太贵
              </el-button>
              <el-button
                size="small"
                :loading="decidingId === item.id"
                @click="decide(item, 'reject', 'disagree_logic')"
              >
                不同意逻辑
              </el-button>
              <el-button
                size="small"
                :loading="decidingId === item.id"
                @click="decide(item, 'reject', 'already_bought')"
              >
                已自己买
              </el-button>
              <el-button
                size="small"
                text
                :disabled="decidingId === item.id"
                @click="rejectingId = null"
              >
                取消
              </el-button>
            </div>

            <!-- 改量：不原地改 qty，原建议作废 + 生成新建议（W2-2） -->
            <div
              v-if="revisingId === item.id"
              class="wb-inline"
            >
              <span class="wb-inline-label">数量改为</span>
              <input
                v-model.number="reviseQty"
                class="wb-inline-input"
                type="number"
                min="1"
                step="100"
              >
              <el-button
                size="small"
                type="primary"
                :loading="revising === item.id"
                :disabled="!Number.isFinite(reviseQty) || reviseQty <= 0"
                @click="submitRevise(item)"
              >
                提交改量
              </el-button>
              <el-button
                size="small"
                text
                :disabled="revising === item.id"
                @click="revisingId = null"
              >
                取消
              </el-button>
            </div>
          </li>
        </ul>

        <!-- 回执卡（W2-4）：结果不明时只给"查询委托"，不给重新下单 -->
        <ReceiptCard
          v-if="receipt"
          class="wb-receipt"
          :receipt="receipt"
          :refreshing="receiptBusy"
          @refresh="refreshReceipt"
        />

        <!-- 拒绝记录：默认收起，展开后可筛选三种原因（W2-2 DoD「可在台账筛出」的轻量落地） -->
        <details class="wb-rejected wb-more">
          <summary class="wb-rejected-head">
            <span class="wb-rejected-title">拒绝记录（{{ rejected.length }}）</span>
            <span class="wb-more-hint">展开查看</span>
          </summary>
          <div class="wb-rejected-filters">
            <button
              v-for="chip in rejectChips"
              :key="chip.value"
              class="wb-chip"
              :class="{ 'wb-chip--active': rejectFilter === chip.value }"
              @click="setRejectFilter(chip.value)"
            >
              {{ chip.label }}
            </button>
          </div>
          <div
            v-if="rejectError"
            class="wb-empty error"
          >
            {{ rejectError }}
          </div>
          <div
            v-else-if="!rejected.length"
            class="wb-empty"
          >
            {{ rejectFilter ? '这个原因下还没有拒绝记录' : '还没有拒绝记录' }}
          </div>
          <ul
            v-else
            class="wb-rejected-list"
          >
            <li
              v-for="item in rejected"
              :key="item.id"
              class="wb-rejected-row"
            >
              <span class="wb-rejected-time">{{ shortTime(item.decided_at || item.created_at) }}</span>
              <span class="wb-rejected-symbol">{{ item.symbol }}</span>
              <span class="wb-rejected-side">{{ item.side === 'buy' ? '买入' : '卖出' }} {{ item.qty }} 股</span>
              <span class="wb-rejected-reason">{{ rejectReasonLabel(item.reject_reason) }}</span>
            </li>
          </ul>
        </details>
      </section>

      <!-- 2. 持仓风险 -->
      <section class="wb-card">
        <header class="wb-card-head">
          <span class="wb-card-title">持仓风险</span>
        </header>

        <!-- W1-4：三项指标由 quant-desk `/api/risk/overview` 用同一份持仓快照算，
             前端只负责展示口径；今日浮亏在行情不可用时显示「不可用」，不补 0。 -->
        <div
          v-if="riskView"
          class="wb-metrics"
        >
          <div
            v-for="m in riskView.metrics"
            :key="m.label"
            class="wb-metric"
          >
            <span
              class="wb-metric-value"
              :class="'tone-' + m.tone"
            >{{ m.value }}</span>
            <span class="wb-metric-label">{{ m.label }}</span>
          </div>
        </div>
        <div
          v-else
          class="wb-metrics"
        >
          <div class="wb-metric">
            <span class="wb-metric-value">{{ risk.source === 'none' ? '不可用' : risk.count }}</span>
            <span class="wb-metric-label">持仓只数</span>
          </div>
          <div class="wb-metric">
            <span class="wb-metric-value">{{ risk.maxWeightPct === null ? '—' : risk.maxWeightPct + '%' }}</span>
            <span class="wb-metric-label">最大单只占比</span>
          </div>
          <div class="wb-metric">
            <!-- none 是「读不到」，不是「没有」：写成「无」等于告诉用户持仓被清零了 -->
            <span class="wb-metric-value">{{ risk.source === 'live' ? '实盘' : risk.source === 'paper' ? '模拟' : '不可用' }}</span>
            <span class="wb-metric-label">数据来源</span>
          </div>
        </div>
        <p class="wb-note">
          {{ riskView ? riskView.note : risk.note }}
        </p>
        <p
          v-if="riskView && riskView.metrics.some((m) => m.hint)"
          class="wb-note wb-note--hints"
        >
          <span
            v-for="m in riskView.metrics"
            :key="m.label"
          >{{ m.label }}：{{ m.hint }}</span>
        </p>
      </section>

      <!-- 3. 策略库 -->
      <section class="wb-card">
        <header class="wb-card-head">
          <span class="wb-card-title">
            策略库
            <em v-if="strategies.length">
              (本机 {{ localStrategyCount }}<span v-if="userStore.isStandalone"> · 共享需在线</span><span v-else> · 共享 {{ sharedStrategyCount }}</span>)
            </em>
          </span>
          <button
            class="wb-link"
            @click="go('/agent/strategy')"
          >
            去策略开发
          </button>
        </header>

        <div
          v-if="loading"
          class="wb-empty"
        >
          读取中…
        </div>
        <div
          v-else-if="strategyError"
          class="wb-empty error"
        >
          {{ strategyError }}
        </div>
        <div
          v-else-if="!strategies.length"
          class="wb-empty"
        >
          两个库都还没有策略
          <el-button
            link
            type="primary"
            @click="focusAgent(strategyPrompt)"
          >
            描述一个想法，让 Agent 起草
          </el-button>
        </div>
        <ul
          v-else
          class="wb-list wb-list--compact"
        >
          <li
            v-for="s in strategies.slice(0, 4)"
            :key="s.key"
            class="wb-strategy"
          >
            <span class="wb-strategy-name">{{ s.name }}</span>
            <span class="wb-strategy-origin">{{ s.origin === 'local' ? '本机' : '共享' }}</span>
            <span
              class="wb-strategy-tag"
              :class="strategyStatusText(s.status).tone"
            >
              {{ strategyStatusText(s.status).text }}
            </span>
            <span
              v-if="s.version !== null"
              class="wb-strategy-version"
            >v{{ s.version }}</span>
          </li>
        </ul>
      </section>

      <!-- 4. 最近复盘 -->
      <section class="wb-card">
        <header class="wb-card-head">
          <span class="wb-card-title">最近复盘</span>
          <button
            class="wb-link"
            @click="router.push('/agent/ledger').catch(() => {})"
          >
            看全部台账 →
          </button>
        </header>

        <div
          v-if="loading"
          class="wb-empty"
        >
          读取中…
        </div>
        <div
          v-else-if="statsError"
          class="wb-empty error"
        >
          {{ statsError }}
        </div>
        <template v-else>
          <p class="wb-stats-line">
            {{ adviceStatsLine(stats) }}
          </p>
          <div
            v-if="trust"
            class="wb-trust"
          >
            <div class="wb-trust-head">
              <span>信任 {{ trust.current_level }} → {{ trust.target_level }}</span>
              <span class="wb-trust-progress">样本 {{ trust.samples }}/{{ trust.samples_needed }}</span>
            </div>
            <ul
              v-if="trust.blockers.length"
              class="wb-trust-blockers"
            >
              <li
                v-for="b in trust.blockers.slice(0, 2)"
                :key="b"
              >
                {{ b }}
              </li>
            </ul>
            <p
              v-else
              class="wb-note"
            >
              已满足升级条件，可在设置里确认升级。
            </p>
          </div>
        </template>
      </section>
    </div>

    <div class="wb-quick">
      <div class="wb-quick-title">
        快捷指令
      </div>
      <div class="wb-quick-list">
        <el-button
          v-for="q in quickPrompts"
          :key="q.label"
          round
          size="small"
          @click="focusAgent(q.prompt)"
        >
          {{ q.label }}
        </el-button>
      </div>
    </div>

    <el-alert
      class="wb-tip"
      type="info"
      :closable="false"
      show-icon
      title="工作台数据全部来自本机"
      description="建议、策略、持仓与复盘读的是本机 quant-desk 的本地库；行情不可用时只显示「不可用」，不显示任何价格。实盘下单仍需通过风控闸门与二次确认。"
    />

    <ConfirmPinDialog
      v-model="pinDialog.visible"
      :mode="pinDialog.mode"
      :action-text="pinDialog.actionText"
      :busy="pinDialog.busy"
      :server-error="pinDialog.error"
      @submit="onConfirmSubmit"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ChatDotRound, Refresh } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { useChatStore } from '@/stores/chat'
import { useEngineStatus } from '@/composables/useEngineStatus'
import {
  LocalApiError,
  decideLocalAdvice,
  getLocalAdviceStats,
  getLocalAdviceReceipt,
  getLocalConfirmState,
  getLocalHealth,
  getLocalPaperSummaryTyped,
  getLocalRiskOverview,
  getLocalTraderPosition,
  getLocalTrust,
  listLocalAdvice,
  reviseLocalAdvice,
  type LocalAdvice,
  type LocalAdviceStats,
  type LocalReceipt,
  type LocalTrust,
} from '@/api/modules/local'
import {
  listLibraryStrategies,
  type LibraryStrategy,
} from '@/api/modules/strategy-library'
import {
  adviceStatsLine,
  positionRisk,
  rejectReasonLabel,
  riskOverviewView,
  strategyStatusText,
  type PositionRisk,
  type RiskOverviewView,
} from '@/utils/personal-workbench'
import {
  confirmCardView,
  type ConfirmCardAccount,
  type ConfirmCardLimits,
  type ConfirmCardView,
} from '@/utils/confirm-card'
import ConfirmCard from './components/ConfirmCard.vue'
import ConfirmPinDialog from './components/ConfirmPinDialog.vue'
import ReceiptCard from './components/ReceiptCard.vue'
import { useP0Alerts } from '@/composables/useP0Alerts'

const router = useRouter()
const userStore = useUserStore()
const chatStore = useChatStore()

const displayName = computed(() => userStore.nickname || userStore.username || '交易员')
const greeting = computed(() => {
  const h = new Date().getHours()
  if (h < 6) return '凌晨好'
  if (h < 12) return '早上好'
  if (h < 14) return '中午好'
  if (h < 18) return '下午好'
  return '晚上好'
})

const loading = ref(true)
/** P0 告警横幅（W4-1）：打断视线，不进网格；轮询 60s，同一告警只弹一次桌面通知 */
const {
  alerts: p0Alerts,
  error: p0Error,
  notifyState: p0NotifyState,
  ack: ackP0,
} = useP0Alerts()

/**
 * 告警台账是**历史记录**，而横幅讲的是"现在要处理什么"。
 * 行情网关恢复后，那条"行情网关 离线"的旧告警仍会以 P0 顶在首屏，和右上角
 * 「行情正常」的实时 chip 自相矛盾（真机反馈：下面显示行情在线，却一直提示网关离线）。
 * 所以这里按实时状态把已恢复的行情告警从横幅里摘掉，记录本身仍完整保留在告警中心。
 */
const visibleP0 = computed(() =>
  marketOnline.value
    ? p0Alerts.value.filter((a) => !/行情|网关|fqgate|market/i.test(a.message || ''))
    : p0Alerts.value
)
const hidingRecoveredAlert = computed(() => visibleP0.value.length !== p0Alerts.value.length)
const decidingId = ref<string | null>(null)
/** 拒绝原因选择行展开的 advice id（W2-2） */
const rejectingId = ref<string | null>(null)
/** 改量输入行展开的 advice id 与输入值（W2-2） */
const revisingId = ref<string | null>(null)
const reviseQty = ref<number>(0)
const revising = ref<string | null>(null)
const advices = ref<LocalAdvice[]>([])
const strategies = ref<LibraryStrategy[]>([])
/** 策略库两个来源各自条数（本机可回测 / 共享只读），卡片头部直接标出来 */
const localStrategyCount = ref(0)
const sharedStrategyCount = ref(0)
const stats = ref<LocalAdviceStats | null>(null)
const trust = ref<LocalTrust | null>(null)
/** 头部 chips：行情/执行通道/信任（demo 首屏右上角三枚状态点） */
const engine = useEngineStatus()
/** 冷启动 30s 宽限期：这段时间连不上是「启动中」，不弹「引擎未连接」错误横幅 */
const engineWarming = engine.warming
/** 在线模式下本机引擎按需启动：没响应是「还没被叫起来」，首屏不渲染成故障。
 *  若本机请求真的失败（engineError 有值）就不算 idle，红色横幅照常出现，别把失败藏起来。 */
const engineIdle = computed(
  () => userStore.isOnline && !engine.health.value && !engineWarming.value && !engineError.value,
)
// B5：行情/引擎状态跟随全局单例刷新，不再每页独立轮询 /api/health
watch(
  () => engine.lastUpdatedAt.value,
  () => {
    const h = engine.health.value
    engineOnline.value = h !== null
    marketOnline.value = Boolean(h?.market?.online)
    if (h?.market?.base_url) marketBase.value = String(h.market.base_url).replace(/^http:\/\//, '')
    traderSessions.value = Array.isArray(h?.trader?.sessions) ? h.trader.sessions.length : 0
  }
)
const engineOnline = ref(false)
const marketOnline = ref(false)
const marketBase = ref('')
const traderSessions = ref(0)
const dateLine = computed(() => {
  const now = new Date()
  const week = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][now.getDay()]
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${week} · ${pad(now.getHours())}:${pad(now.getMinutes())}`
})
/**
 * 引擎错误的说明要多一句"上游"——用户把 FQGate 和 guling-trader 都启动了却还看到
 * "未连接"，是因为这两个都是 quant-desk 的上游，中间这层没起来就读不到任何数据。
 */
const engineHelp = computed(
  () => `${engineError.value} —— FQGate 与 guling-trader 是本机引擎的上游：只启动它们、不启动 quant-desk，前端读不到行情与账户。`
)
const risk = ref<PositionRisk>({ source: 'none', count: 0, maxWeightPct: null, note: '尚未读取持仓' })
const riskView = ref<RiskOverviewView | null>(null)
const riskFallbackReason = ref('')
/** 确认卡上下文：账户（模拟盘台账）+ 风控闸门配置 */
const confirmAccount = ref<ConfirmCardAccount | null>(null)
const confirmLimits = ref<ConfirmCardLimits | null>(null)
/** 模拟盘台账里每个标的的持仓（确认卡按标的取） */
const paperSymbols = ref<Record<string, { qty: number; avg_cost: number | null }>>({})

const engineError = ref('')
const todoError = ref('')
const strategyError = ref('')
const statsError = ref('')

const strategyPrompt = '我有一个交易想法，帮我写成可回测的策略，并说明它在赌什么。'

const quickPrompts = [
  { label: '写一个策略', prompt: '帮我写一个均线突破策略：5 日上穿 20 日买入，跌破 5 日卖出，单笔仓位 20%，回测最近一年。' },
  { label: '检查我的持仓风险', prompt: '检查我当前持仓的风险敞口、集中度和最大回撤，指出最需要处理的三个点。' },
  { label: '解释今日信号', prompt: '解释今天策略产生的信号为什么触发，并说明这些信号对应的下单逻辑。' },
  { label: '优化回测参数', prompt: '基于最近一次回测结果，给出两组可验证的参数优化方案，并说明预期影响。' },
]

const confirmCache = new Map<string, ConfirmCardView>()
/** 五要素卡：缺字段就降级成「信息不足，无法确认」，不渲染半张卡 */
function cardView(advice: LocalAdvice): ConfirmCardView {
  const hit = confirmCache.get(advice.id)
  if (hit) return hit
  const created = confirmCardView(advice, {
    account: accountFor(advice.symbol),
    trust: trust.value,
    limits: confirmLimits.value,
  })
  confirmCache.set(advice.id, created)
  return created
}

function numOrNull(value: unknown): number | null {
  const n = typeof value === 'string' ? Number(value) : value
  return typeof n === 'number' && Number.isFinite(n) ? n : null
}

/** 确认按钮为什么不可点：缺字段 / 风控会拒，都写清楚 */
function confirmDisabledTip(advice: LocalAdvice): string {
  const card = cardView(advice)
  if (!card.ready) return card.note
  if (card.blockers.length) return `风控会拒绝：${card.blockers.join('；')}`
  return '确认后进入执行队列；执行通道离线时只进审计，不会真正提交'
}

/** 确认卡需要的账户与风控口径：读不到就当缺，不用 0 或默认值补 */
async function loadConfirmContext() {
  const [healthRes, paperRes] = await Promise.allSettled([
    getLocalHealth(),
    getLocalPaperSummaryTyped(),
  ])

  if (healthRes.status === 'fulfilled') {
    const risk = (healthRes.value.risk ?? {}) as Record<string, unknown>
    const symbols = Array.isArray(risk.allowed_symbols) ? risk.allowed_symbols.map(String) : []
    confirmLimits.value = {
      max_order_value: numOrNull(risk.max_order_value),
      max_qty: numOrNull(risk.max_qty),
      daily_cap: numOrNull(risk.daily_cap),
      daily_used: numOrNull(risk.used_value),
      allowed_symbols: symbols,
      dry_run: Boolean(risk.dry_run),
      trader_online: Boolean(healthRes.value.trader?.online),
    }
  } else {
    confirmLimits.value = null
  }

  if (paperRes.status === 'fulfilled') {
    const paper = paperRes.value
    const cash = numOrNull(paper.cash)
    const holdings = Object.entries(paper.positions ?? {})
    const holdingValue = holdings.reduce((sum, [, p]) => {
      const qty = numOrNull(p.qty) ?? 0
      const cost = numOrNull(p.avg_cost) ?? 0
      return sum + qty * cost
    }, 0)
    confirmAccount.value = {
      source: 'paper',
      cash,
      total_value: cash === null ? null : cash + holdingValue,
      // holding_qty/avg_cost 是"整户"信息，按标的查放在下面的 accountFor()
      holding_qty: 0,
      holding_avg_cost: null,
    }
    paperSymbols.value = Object.fromEntries(
      holdings.map(([symbol, p]) => [symbol, {
        qty: numOrNull(p.qty) ?? 0,
        avg_cost: numOrNull(p.avg_cost),
      }])
    )
  } else {
    confirmAccount.value = null
    paperSymbols.value = {}
  }
  confirmCache.clear()
}

function accountFor(symbol: string): ConfirmCardAccount | null {
  const base = confirmAccount.value
  if (!base) return null
  const holding = paperSymbols.value[symbol]
  return {
    ...base,
    holding_qty: holding?.qty ?? 0,
    holding_avg_cost: holding?.avg_cost ?? null,
  }
}

function errorText(reason: unknown): string {
  return reason instanceof Error ? reason.message : String(reason ?? '未知错误')
}

/**
 * 持仓风险：优先用服务端 `/api/risk/overview`（三项出自同一份持仓快照）。
 * 该接口不可用时退回前端估算，并在 note 里写明"退回报废"——不假装服务端口径。
 */
async function loadRisk() {
  try {
    riskView.value = riskOverviewView(await getLocalRiskOverview())
    return
  } catch (e) {
    riskView.value = null
    riskFallbackReason.value = `指标接口不可用（${errorText(e)}），以下为前端估算`
  }

  let liveRaw: { ok?: boolean; data?: unknown } | null = null
  let liveError = ''
  try {
    liveRaw = await getLocalTraderPosition()
  } catch (e) {
    liveError = errorText(e)
  }
  let paper = null
  try {
    paper = await getLocalPaperSummaryTyped()
  } catch {
    // 模拟盘读不到不影响实盘结论：note 里已经有 liveError/默认原因
  }
  risk.value = positionRisk(liveRaw, paper, liveError)
  risk.value.note = `${riskFallbackReason.value}；${risk.value.note}`
}

/** 拒绝记录筛选（W2-2）：三个用户原因 + 系统原因（改量作废） */
const rejectChips: Array<{ label: string; value: string }> = [
  { label: '全部', value: '' },
  { label: '太贵', value: 'too_expensive' },
  { label: '不同意逻辑', value: 'disagree_logic' },
  { label: '已自己买', value: 'already_bought' },
  { label: '改量作废', value: 'qty_adjusted' },
]
const rejectFilter = ref('')
const rejected = ref<LocalAdvice[]>([])
const rejectError = ref('')

function shortTime(iso?: string | null): string {
  if (!iso) return '—'
  const m = iso.match(/T?(\d{2}:\d{2})/)
  return m ? m[1] : iso
}

async function loadRejected() {
  rejectError.value = ''
  try {
    const res = await listLocalAdvice({
      status: 'rejected',
      ...(rejectFilter.value ? { reject_reason: rejectFilter.value } : {}),
    })
    rejected.value = res.items.slice(0, 8)
  } catch (e) {
    rejected.value = []
    rejectError.value = `拒绝记录读取失败：${errorText(e)}`
  }
}

function setRejectFilter(value: string) {
  rejectFilter.value = value
  void loadRejected()
}

async function load() {
  loading.value = true
  engineError.value = ''
  todoError.value = ''
  strategyError.value = ''
  statsError.value = ''
  confirmCache.clear()

  const [todo, strat, stat, trustRes, healthRes] = await Promise.allSettled([    listLocalAdvice({ status: 'proposed' }),
    listLibraryStrategies(),
    getLocalAdviceStats('week'),
    getLocalTrust(),
    getLocalHealth(),
    loadRisk(),
    loadConfirmContext(),
    loadRejected(),
  ])

  if (todo.status === 'fulfilled') {
    advices.value = todo.value.items
  } else {
    advices.value = []
    todoError.value = errorText(todo.reason)
    engineError.value = todoError.value
  }

  if (strat.status === 'fulfilled') {
    // 聚合两库：本机 quant-desk（可回测）+ 企业 kk-quant 共享库（只读）
    strategies.value = strat.value.items
    localStrategyCount.value = strat.value.localCount
    sharedStrategyCount.value = strat.value.sharedCount
    if (strat.value.errors.length) {
      // 只有某一个库失败时不算整体失败：把原因挂在旁边，另一个库照常显示
      strategyError.value = strat.value.errors.join('；')
    }
  } else {
    strategies.value = []
    localStrategyCount.value = 0
    sharedStrategyCount.value = 0
    strategyError.value = errorText(strat.reason)
    engineError.value = engineError.value || strategyError.value
  }

  if (stat.status === 'fulfilled') {
    stats.value = stat.value
  } else {
    stats.value = null
    statsError.value = errorText(stat.reason)
    engineError.value = engineError.value || statsError.value
  }

  trust.value = trustRes.status === 'fulfilled' ? trustRes.value : null

  if (healthRes.status === 'fulfilled') {
    const h = healthRes.value
    // 引擎活着才谈得上"行情/执行通道"；引擎没起来时上游 FQGate/guling 启动了也读不到，
    // chips 必须说"引擎未连接"，否则用户会以为是自己那两个软件没被识别
    engineOnline.value = true
    marketOnline.value = Boolean(h.market?.online)
    marketBase.value = String(h.market?.base_url ?? '').replace(/^http:\/\//, '')
    traderSessions.value = Array.isArray(h.trader?.sessions) ? h.trader.sessions.length : 0
    // B5：行情预热的自动补查改由全局单例的 10s 刷新接管，本页不再单独起定时器
  } else {
    engineOnline.value = false
    marketOnline.value = false
    marketBase.value = ''
    traderSessions.value = 0
  }
  loading.value = false
}

async function decide(
  advice: LocalAdvice,
  decision: 'accept' | 'reject',
  rejectReason?: 'too_expensive' | 'disagree_logic' | 'already_bought'
) {
  // accept 不能直连接口：必须先过 PIN + 一次性 nonce（W2-3）
  if (decision === 'accept') {
    await openConfirm(advice, 'accept')
    return
  }
  decidingId.value = advice.id
  try {
    await decideLocalAdvice(advice.id, decision, rejectReason)
    ElMessage.success('已拒绝，原因已记录')
    rejectingId.value = null
    await load()
  } catch (e) {
    ElMessage.error(errorText(e))
  } finally {
    decidingId.value = null
  }
}

/** 确认弹层状态：setup=首次设 PIN，verify=输 PIN */
const pinDialog = ref({
  visible: false,
  mode: 'verify' as 'setup' | 'verify',
  actionText: '',
  busy: false,
  error: '',
})
const pendingConfirm = ref<{ advice: LocalAdvice; kind: 'accept' | 'revise'; qty: number } | null>(null)

/** 回执卡：确认后拉一次；"查询委托"再拉一次（状态不明时这是唯一允许的动作） */
const receipt = ref<LocalReceipt | null>(null)
const receiptBusy = ref(false)

async function loadReceipt(adviceId: string) {
  receiptBusy.value = true
  try {
    receipt.value = await getLocalAdviceReceipt(adviceId)
  } catch (e) {
    receipt.value = null
    ElMessage.error(errorText(e))
  } finally {
    receiptBusy.value = false
  }
}

function refreshReceipt() {
  const id = receipt.value?.advice_id
  if (id) void loadReceipt(id)
}

async function openConfirm(advice: LocalAdvice, kind: 'accept' | 'revise', qty = 0) {
  let pinSet = false
  try {
    const state = await getLocalConfirmState()
    pinSet = Boolean(state?.pin_set)
  } catch {
    // 状态读不到不阻塞：直接走 verify，服务端会明确回 pin_not_set，届时再引导设置
    pinSet = true
  }
  pendingConfirm.value = { advice, kind, qty }
  pinDialog.value = {
    visible: true,
    mode: pinSet ? 'verify' : 'setup',
    actionText:
      kind === 'accept'
        ? `${advice.side === 'sell' ? '卖出' : '买入'} ${advice.symbol} · ${advice.qty} 股`
        : `改量为 ${qty} 股（原建议作废）`,
    busy: false,
    error: '',
  }
}

async function onConfirmSubmit(payload: { nonce: string; pin: string }) {
  const pending = pendingConfirm.value
  if (!pending) return
  pinDialog.value.busy = true
  pinDialog.value.error = ''
  decidingId.value = pending.advice.id
  try {
    if (pending.kind === 'accept') {
      const accepted = await decideLocalAdvice(pending.advice.id, 'accept', undefined, payload)
      ElMessage.success('PIN 校验通过，已接受，进入执行队列')
      // 回执是"确认之后发生了什么"的唯一入口；拿不到就明说拿不到
      if (accepted?.id) await loadReceipt(accepted.id)
    } else {
      await reviseLocalAdvice(
        pending.advice.id,
        pending.qty,
        pending.advice.stop_loss ?? undefined,
        payload
      )
      ElMessage.success(`已改量为 ${pending.qty} 股：原建议作废，新建议待确认`)
      revisingId.value = null
    }
    pinDialog.value.visible = false
    pendingConfirm.value = null
    await load()
  } catch (e) {
    // nonce 已在服务端消费：失败后不能拿同一个凭据重试，关掉弹层让用户重来
    pinDialog.value.visible = false
    const code = e instanceof LocalApiError ? e.code : ''
    const tip =
      code === 'pin_wrong' || code === 'pin_locked'
        ? `${errorText(e)}（凭据已作废，请重新点确认）`
        : `${errorText(e)}`
    ElMessage.error(tip)
  } finally {
    pinDialog.value.busy = false
    decidingId.value = null
  }
}

function startReject(advice: LocalAdvice) {
  rejectingId.value = rejectingId.value === advice.id ? null : advice.id
  revisingId.value = null
}

function startRevise(advice: LocalAdvice) {
  revisingId.value = revisingId.value === advice.id ? null : advice.id
  rejectingId.value = null
  reviseQty.value = advice.qty
}

async function submitRevise(advice: LocalAdvice) {
  const qty = Number(reviseQty.value)
  if (!Number.isFinite(qty) || qty <= 0) {
    ElMessage.error('数量必须是正整数')
    return
  }
  // 改量同样要过 PIN + nonce：它等价于"按这个数量去下单"
  await openConfirm(advice, 'revise', qty)
}

function go(path: string) {
  router.push(path).catch(() => {})
}

function focusAgent(prompt: string) {
  // 单机模式也能用智能体：面板跑的是"用户自配模型 + 本机四个工具"（没配模型时面板会自己给配置引导）
  chatStore.setDocked(true)
  chatStore.injectPrompt(prompt)
}

onMounted(() => {
  void load()
})

onUnmounted(() => {
  engine.dispose()
})
</script>

<style scoped lang="scss">
.workbench {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.wb-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  // 首屏头部做成一整块 hero：demo 里日期/问候/状态 chips 都落在一张带暖金氛围的卡上，
  // 不再是散在页面背景里的裸文本
  padding: 16px 20px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  background:
    radial-gradient(560px 220px at 98% 0%, var(--kk-bg-badge), transparent 68%),
    var(--kk-bg-card);
  box-shadow: var(--kk-shadow-card);
  // 窄窗口下允许换行：否则右侧按钮组把标题按到几十像素宽，
  // 问候语会竖排成一列单字（浏览器实测 967×891 就是这样）
  flex-wrap: wrap;

  h2 {
    margin: 0;
    font-size: 20px;
    font-weight: 600;
    letter-spacing: 0.01em;
    color: var(--kk-text-primary);
  }

  .sub {
    margin: 6px 0 0;
    font-size: var(--kk-font-size-sm);
    color: var(--kk-text-muted);
  }
}

/* demo 的 mh-date：等宽小字 + 日期在前、标题在后 */
.wb-date {
  display: block;
  margin-bottom: 4px;
  font-family: var(--kk-font-family-numeric);
  font-size: 12px;
  letter-spacing: 0.02em;
  color: var(--kk-text-tertiary);
}

/* demo 右上角状态 chips（行情 / 执行通道 / 信任） */
.wb-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-content: flex-start;
}

.wb-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 9px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-pill);
  background: rgba(255, 255, 255, 0.02);
  font-size: 11.5px;
  color: var(--kk-text-tertiary);
  white-space: nowrap;

  i {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--kk-text-muted);
  }

  &.ok i {
    background: var(--kk-finance-down);
  }

  &.warn i {
    background: var(--kk-finance-danger);
  }

  &.amber {
    border-color: rgba(216, 162, 74, 0.34);
    color: var(--kk-brand);

    i {
      background: var(--kk-brand);
    }
  }
}

.wb-head-text {
  flex: 1 1 240px;
  min-width: 220px;
}

.wb-head-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  flex-shrink: 0;
  margin-left: auto;
}

.wb-engine {
  margin-bottom: 2px;
}

.wb-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 14px;
  align-items: start;
}

.wb-card {
  display: flex;
  flex-direction: column;
  min-height: 210px;
  padding: 14px 16px 16px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  box-shadow: var(--kk-shadow-sm);
}

.wb-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.wb-card-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--kk-text-primary);

  em {
    font-style: normal;
    font-size: 13px;
    color: var(--kk-text-muted);
  }
}

.wb-card-hint {
  font-size: 12px;
  color: var(--kk-text-muted);
}

.wb-link {
  padding: 0;
  font-size: 12px;
  color: var(--kk-brand);
  background: transparent;
  border: none;
  cursor: pointer;

  &:hover {
    text-decoration: underline;
  }
}

.wb-empty {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  padding: 12px 0;
  font-size: 13px;
  color: var(--kk-text-muted);

  &.error {
    color: var(--el-color-danger);
  }
}

.wb-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.wb-list--compact {
  gap: 8px;
}

/* 待处理建议可能一次来十几条：块内滚动，不把另外三块挤出屏幕 */
.wb-list--scroll {
  max-height: 300px;
  overflow-y: auto;
  padding-right: 4px;
}

.wb-advice {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--kk-border-card);
  border-radius: 10px;
}

.wb-advice-main {
  flex: 1;
  min-width: 0;
}

.wb-advice-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--kk-text-primary);
}

.wb-advice-thesis {
  margin-top: 3px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--kk-text-secondary);
}

.wb-advice-meta {
  margin-top: 4px;
  font-size: 11px;
  color: var(--kk-text-muted);
}

.wb-advice-actions {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
  flex-shrink: 0;
}

.wb-inline {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  padding: 6px 8px;
  border-radius: 6px;
  background: var(--kk-bg-card-hover);
}

.wb-inline-label {
  font-size: 12px;
  color: var(--kk-text-muted);
}

.wb-inline-input {
  width: 96px;
  padding: 2px 6px;
  font-size: 12px;
  color: var(--kk-text-primary);
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border);
  border-radius: 4px;
}

.wb-receipt {
  margin-top: 10px;
}

.wb-rejected {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed var(--kk-border);
}

.wb-rejected-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 6px;
  cursor: pointer;
  list-style: none;

  &::-webkit-details-marker {
    display: none;
  }
}

.wb-more-hint {
  font-size: 11px;
  color: var(--kk-text-faint);
}

.wb-rejected-filters {
  margin-bottom: 6px;
}

.wb-rejected-title {
  font-size: 12px;
  color: var(--kk-text-secondary);
}

.wb-rejected-filters {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
}

.wb-chip {
  padding: 1px 8px;
  font-size: 12px;
  color: var(--kk-text-secondary);
  background: transparent;
  border: 1px solid var(--kk-border);
  border-radius: 10px;
  cursor: pointer;
}

.wb-chip--active {
  color: var(--kk-accent);
  border-color: var(--kk-accent);
}

.wb-rejected-list {
  max-height: 132px;
  overflow-y: auto;
}

.wb-rejected-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 3px 0;
  font-size: 12px;
  color: var(--kk-text-secondary);
}

.wb-rejected-time {
  width: 44px;
  color: var(--kk-text-muted);
}

.wb-rejected-symbol {
  color: var(--kk-text-primary);
  font-variant-numeric: tabular-nums;
}

.wb-rejected-reason {
  margin-left: auto;
  padding: 0 6px;
  border-radius: 4px;
  background: var(--kk-bg-card-hover);
}

.wb-metrics {
  display: flex;
  gap: 22px;
  padding: 6px 0 2px;
}

.wb-metric {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.wb-metric-value {
  font-size: 22px;
  font-weight: 600;
  color: var(--kk-text-primary);

  /* 不可用/未配置要明显区别于真实数值：降到正文色，避免被当成结论 */
  &.tone-warn { color: var(--el-color-warning); }
  &.tone-error { color: var(--el-color-danger); }
  &.tone-muted { color: var(--kk-text-muted); font-size: 16px; font-weight: 500; }
}

.wb-metric-label {
  font-size: 11px;
  color: var(--kk-text-muted);
}

.wb-note {
  margin: 8px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--kk-text-muted);
}

.wb-note--hints {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-top: 6px;
  font-size: 11px;
}

.wb-strategy {
  display: flex;
  align-items: center;
  gap: 8px;
}

.wb-strategy-name {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  color: var(--kk-text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* 来源小标：本机库可回测、共享库只读，两者混排时必须一眼分清 */
.wb-strategy-origin {
  flex: 0 0 auto;
  font-size: 11px;
  line-height: 1;
  padding: 2px 5px;
  border-radius: 4px;
  color: var(--kk-text-muted);
  border: 1px solid var(--kk-border-highlight);
}

.wb-strategy-tag {
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 8px;
  border: 1px solid currentColor;
  flex-shrink: 0;

  &.ok { color: var(--el-color-success); }
  &.warn { color: var(--el-color-warning); }
  &.error { color: var(--el-color-danger); }
  &.muted { color: var(--kk-text-muted); }
}

.wb-strategy-version {
  font-size: 11px;
  color: var(--kk-text-muted);
  flex-shrink: 0;
}

.wb-stats-line {
  margin: 2px 0 0;
  font-size: 13px;
  color: var(--kk-text-secondary);
}

.wb-trust {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px dashed var(--kk-border-card);
}

.wb-trust-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  color: var(--kk-text-primary);
}

.wb-trust-progress {
  color: var(--kk-text-muted);
}

.wb-trust-blockers {
  margin: 8px 0 0;
  padding-left: 16px;
  font-size: 12px;
  line-height: 1.7;
  color: var(--kk-text-muted);
}

.wb-quick-title {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
  margin-bottom: 8px;
}

.wb-quick-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.wb-tip {
  margin-top: 2px;
}

/* P0 告警横幅：只在这一处用红色整条，避免和卡片里的红色小字混在一起 */
.wb-p0 {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  border: 1px solid var(--kk-color-danger);
  background: color-mix(in srgb, var(--kk-color-danger) 10%, transparent);
  border-radius: 8px;
  padding: 8px 12px;
}

.wb-p0-tag {
  font-size: 11px;
  font-weight: 700;
  color: var(--kk-color-danger);
  border: 1px solid currentColor;
  border-radius: 4px;
  padding: 0 5px;
}

.wb-p0-msg {
  flex: 1;
  min-width: 180px;
  font-size: 13px;
  color: var(--kk-text-primary);
}

.wb-p0-more {
  font-size: 12px;
  color: var(--kk-text-secondary);
}

.wb-p0-note {
  font-size: 11px;
  color: var(--kk-color-warning, #d48806);
}

.wb-p0-btn {
  border: 1px solid var(--kk-border-control);
  background: transparent;
  color: var(--kk-text-primary);
  border-radius: 6px;
  padding: 3px 10px;
  font-size: 12px;
  cursor: pointer;

  &.primary {
    border-color: var(--kk-color-danger);
    color: var(--kk-color-danger);
  }
}
</style>
