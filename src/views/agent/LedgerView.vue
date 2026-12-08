<!--
  个人端「复盘 · 台账」（W3-1）。

  这一页只做一件事：让每一条建议都能被翻出来、点进去、看清后来怎么了。
  两条硬规则：
  1. 没有结算结果时显示「待结算」，绝不显示 0 或空白——空白会被读成"不赚不亏"；
  2. 详情里每个数字都要有出处（谁产生的、什么时间），没有来源就写"无"。
-->
<template>
  <div class="ld-page">
    <!-- 复盘台账是模拟建议的结算链，实盘态不展示，避免被误读成真实资金复盘 -->
    <template v-if="tradingMode.isLive">
      <header class="ld-head">
        <div>
          <h1>复盘台账</h1>
          <p class="ld-sub">本机模拟建议复盘</p>
        </div>
      </header>
      <div class="ld-live-notice">
        <StateBlock
          type="info"
          size="large"
          title="实盘暂无本机复盘台账"
          description="这里的台账记录模拟建议从提出到结算的证据链，不对应真实成交。实盘交易记录请在券商端查询；切回模拟盘后可继续查看本机复盘。"
        />
      </div>
    </template>

    <template v-else>
    <header class="ld-head">
      <div>
        <h1>
          复盘台账
          <!-- 在线模式下账户/策略走服务端，但台账与复盘仍读本机引擎：不标注会被当成云端同一份 -->
          <span
            v-if="!userStore.isStandalone"
            class="ld-local-badge"
            title="台账与复盘数据来自本机引擎，未同步到服务端；网页端看不到这些记录"
          >本机数据 · 未同步</span>
        </h1>
        <p class="ld-sub">
          每条建议从提出到结算都留档。点任意一行看证据链与后来走势。
        </p>
        <p class="ld-sub ld-scope-note">
          上方日/周复盘按自然日、自然周（周一至周日）汇总，下方表格按「日期」筛选且默认全部日期——两处数字不同是统计窗口不同，不是漏记。
        </p>
      </div>
      <div class="ld-sum" v-if="!error">
        <span>共 <b>{{ total }}</b> 条</span>
        <span>已结算 <b>{{ settledCount }}</b></span>
        <span>待结算 <b>{{ pendingCount }}</b></span>
        <span class="ld-scope-chip">{{ filters.date ? filters.date : '全部日期' }}</span>
      </div>
    </header>

    <ReviewCard
      :daily="dailyReview"
      :weekly="weeklyReview"
      :daily-error="dailyReviewError"
      :weekly-error="weeklyReviewError"
    />

    <div class="ld-filters">
      <label class="ld-field">
        <span>日期</span>
        <input
          v-model="filters.date"
          type="date"
          class="ld-input ld-date"
          @change="reload"
        >
      </label>
      <template v-if="showMoreFilters">
        <label class="ld-field">
          <span>状态</span>
          <select v-model="filters.status" class="ld-input ld-status" @change="reload">
            <option value="">全部</option>
            <option
              v-for="(label, value) in STATUS_LABELS"
              :key="value"
              :value="value"
            >{{ label }}</option>
          </select>
        </label>
        <label class="ld-field">
          <span>标的</span>
          <input
            v-model="filters.symbol"
            class="ld-input ld-symbol"
            placeholder="如 600519"
            @keyup.enter="reload"
          >
        </label>
        <label v-if="filters.status === 'rejected'" class="ld-field">
          <span>拒绝原因</span>
          <select v-model="filters.rejectReason" class="ld-input ld-reason" @change="reload">
            <option value="">全部原因</option>
            <option value="too_expensive">太贵</option>
            <option value="disagree_logic">不同意逻辑</option>
            <option value="already_bought">已自己买</option>
            <option value="qty_adjusted">改量作废</option>
          </select>
        </label>
      </template>
      <button class="ld-btn" @click="reload">查询</button>
      <button
        class="ld-btn ld-btn-ghost"
        :title="moreToggleTitle"
        @click="showMoreFilters = !showMoreFilters"
      >
        {{ moreToggleLabel }}
      </button>
      <button v-if="canClearFilters" class="ld-btn ld-btn-ghost" @click="reset">清空筛选</button>
    </div>

    <div v-if="error" class="ld-error">
      <span class="ld-error-title">读不到台账</span>
      <span>{{ error }}</span>
      <button class="ld-btn ld-btn-ghost" @click="reload">重试</button>
    </div>

    <div v-else-if="!loading && rows.length === 0" class="ld-empty">
      <p>{{ emptyText }}</p>
      <button v-if="emptyAction === 'clear'" class="ld-btn" @click="reset">清空筛选，看全部记录</button>
      <button v-else class="ld-btn" @click="goWorkbench">去工作台看看</button>
    </div>

    <table v-else class="ld-table">
      <colgroup>
        <col style="width: 130px">
        <col style="width: 96px">
        <col style="width: 64px">
        <col style="width: 80px">
        <col style="width: 96px">
        <col style="width: 96px">
        <col style="width: 150px">
        <col style="width: 84px">
      </colgroup>
      <thead>
        <tr>
          <th>提出时间</th>
          <th>标的</th>
          <th>方向</th>
          <th class="num">数量</th>
          <th class="num">参考价</th>
          <th>状态</th>
          <th>T+5 结算</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="row.id" class="ld-row" @click="open(row.id)">
          <td class="mono">{{ clockOf(row.created_at) }}</td>
          <td class="mono">{{ row.symbol }}</td>
          <td :class="row.side === 'buy' ? 'buy' : 'sell'">
            {{ row.side === 'buy' ? '买入' : '卖出' }}
          </td>
          <td class="num mono">{{ row.qty }}</td>
          <td class="num mono">{{ row.price_ref === null ? '—' : row.price_ref.toFixed(2) }}</td>
          <td>
            <span class="ld-tag" :class="statusTone(row.status)">
              {{ STATUS_LABELS[row.status] || row.status }}
            </span>
            <span v-if="row.status === 'rejected'" class="ld-reason-text">
              {{ rejectReasonLabel(row.reject_reason) }}
            </span>
          </td>
          <td class="mono settle">
            <template v-if="row.outcome">
              <span :class="pnlTone(row.outcome.pnl_pct)">
                {{ row.outcome.pnl_pct > 0 ? '+' : '' }}{{ row.outcome.pnl_pct.toFixed(2) }}%
              </span>
              <span class="ld-outcome">{{ OUTCOME_LABELS[row.outcome.outcome] || row.outcome.outcome }}</span>
            </template>
            <span v-else class="ld-pending">待结算</span>
          </td>
          <td><button class="ld-link" @click.stop="open(row.id)">查看</button></td>
        </tr>
      </tbody>
    </table>

    <aside v-if="detailOpen" class="ld-detail">
      <header>
        <h2>{{ detailTitle }}</h2>
        <button class="ld-link" @click="detailOpen = false">关闭</button>
      </header>
      <p v-if="detailError" class="ld-error-inline">{{ detailError }}</p>
      <div v-if="detail" class="ld-detail-body">
        <div class="ld-kv">
          <span>状态</span>
          <b>{{ STATUS_LABELS[detail.advice.status] || detail.advice.status }}</b>
        </div>
        <div class="ld-kv">
          <span>提出 / 决策</span>
          <b class="mono">
            {{ detail.advice.created_at.replace('T', ' ') }}
            <template v-if="detail.advice.decided_at">
              → {{ detail.advice.decided_at.replace('T', ' ') }}
            </template>
          </b>
        </div>
        <div class="ld-kv">
          <span>数量 / 仓位</span>
          <b class="mono">
            {{ detail.advice.qty }} 股 ·
            {{ detail.advice.position_pct === null ? '未给占比' : `${detail.advice.position_pct}%` }}
          </b>
        </div>
        <div class="ld-kv">
          <span>置信度</span>
          <b>{{ detail.advice.confidence }}</b>
        </div>
        <div v-if="detail.advice.reject_reason" class="ld-kv">
          <span>拒绝原因</span>
          <b>{{ rejectReasonLabel(detail.advice.reject_reason) }}</b>
        </div>
        <div v-if="detail.advice.order_client_id" class="ld-kv">
          <span>委托号</span>
          <b class="mono">{{ detail.advice.order_client_id }}</b>
        </div>

        <section>
          <h3>理由</h3>
          <p>{{ detail.advice.thesis || '生成时未写理由' }}</p>
        </section>

        <section>
          <h3>证据链</h3>
          <EvidenceList :evidence="detail.advice.evidence" />
        </section>

        <section>
          <h3>T+5 结算</h3>
          <div v-if="detail.outcome" class="ld-outcome-block">
            <div class="ld-kv">
              <span>结算日</span>
              <b class="mono">{{ detail.outcome.settle_date }}</b>
            </div>
            <div class="ld-kv">
              <span>结算价</span>
              <b class="mono">{{ detail.outcome.price_at_settle.toFixed(2) }}</b>
            </div>
            <div class="ld-kv">
              <span>收益</span>
              <b class="mono" :class="pnlTone(detail.outcome.pnl_pct)">
                {{ detail.outcome.pnl_pct > 0 ? '+' : '' }}{{ detail.outcome.pnl_pct.toFixed(2) }}%
                （{{ OUTCOME_LABELS[detail.outcome.outcome] || detail.outcome.outcome }}）
              </b>
            </div>
            <div class="ld-kv">
              <span>止损</span>
              <b>{{ detail.outcome.hit_stop ? '期间触及止损' : '未触及止损' }}</b>
            </div>
          </div>
          <p v-else class="ld-muted">待结算：T+5 收盘后才有结果，现在不做任何推断。</p>
        </section>
      </div>
    </aside>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  getLocalAdviceDetail,
  getLocalDailyReview,
  getLocalWeeklyReview,
  listLocalAdvice,
  type LocalAdvice,
  type LocalAdviceOutcome,
  type LocalDailyReview,
  type LocalWeeklyReview,
} from '@/api/modules/local'
import EvidenceList from '@/views/agent/components/EvidenceList.vue'
import ReviewCard from '@/views/agent/components/ReviewCard.vue'
import { rejectReasonLabel } from '@/utils/personal-workbench'
import {
  clearedLedgerFilters,
  extraFilterCount,
  hasLedgerFilters,
  ledgerEmptyAction,
  ledgerEmptyText,
  moreFiltersToggleLabel,
} from '@/utils/ledger-empty'
import { useUserStore } from '@/stores/user'
import { useTradingModeStore } from '@/stores/trading-mode'
import StateBlock from '@/components/common/StateBlock.vue'

const userStore = useUserStore()
const router = useRouter()
// 复盘台账记录的都是模拟建议的提出→结算链，实盘态不展示、不拉取，避免被读成实盘收益复盘
const tradingMode = useTradingModeStore()

const STATUS_LABELS: Record<string, string> = {
  proposed: '待处理',
  accepted: '已确认',
  rejected: '已拒绝',
  executed: '已执行',
  expired: '已过期',
}

const OUTCOME_LABELS: Record<string, string> = {
  win: '对',
  loss: '错',
  flat: '平',
}

interface LedgerRow extends LocalAdvice {
  outcome?: LocalAdviceOutcome | null
}

const filters = reactive({
  date: '',
  status: '',
  symbol: '',
  rejectReason: '',
})
/** 默认只显示日期；状态 / 标的 / 拒绝原因收进「更多筛选」 */
const showMoreFilters = ref(false)

const rows = ref<LedgerRow[]>([])
const loading = ref(false)
const error = ref('')

const total = computed(() => rows.value.length)
const settledCount = computed(() => rows.value.filter((r) => r.outcome).length)
const pendingCount = computed(() => rows.value.filter((r) => !r.outcome).length)

const emptyText = computed(() => ledgerEmptyText(hasLedgerFilters(filters)))
const emptyAction = computed(() => ledgerEmptyAction(hasLedgerFilters(filters)))
/** 只筛了日期时「更多筛选」是收起的，但清空筛选必须能找到 */
const canClearFilters = computed(() => hasLedgerFilters(filters))
/** 面板收起后仍在生效的额外条件数 */
const hiddenExtraCount = computed(() => extraFilterCount(filters))
const moreToggleLabel = computed(() =>
  moreFiltersToggleLabel(showMoreFilters.value, hiddenExtraCount.value),
)
const moreToggleTitle = computed(() =>
  !showMoreFilters.value && hiddenExtraCount.value > 0
    ? `还有 ${hiddenExtraCount.value} 个条件在生效：展开可以看到并改成「全部」`
    : '',
)

function goWorkbench() {
  router.push('/workbench').catch(() => {})
}

function clockOf(iso: string): string {
  return iso.replace('T', ' ').slice(0, 16)
}

function statusTone(status: string): string {
  if (status === 'accepted' || status === 'executed') return 'ok'
  if (status === 'rejected' || status === 'expired') return 'muted'
  return 'warn'
}

function pnlTone(pct: number): string {
  if (pct > 0) return 'win'
  if (pct < 0) return 'loss'
  return ''
}

async function reload() {
  if (tradingMode.isLive) return
  loading.value = true
  error.value = ''
  try {
    const res = await listLocalAdvice({
      ...(filters.date ? { date: filters.date } : {}),
      ...(filters.status ? { status: filters.status } : {}),
      ...(filters.symbol.trim() ? { symbol: filters.symbol.trim() } : {}),
      ...(filters.rejectReason ? { reject_reason: filters.rejectReason } : {}),
      withOutcome: true,
    })
    rows.value = res.items
  } catch (exc) {
    rows.value = []
    error.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    loading.value = false
  }
}

const dailyReview = ref<LocalDailyReview | null>(null)
const weeklyReview = ref<LocalWeeklyReview | null>(null)
const dailyReviewError = ref('')
const weeklyReviewError = ref('')

async function loadReviews() {
  if (tradingMode.isLive) {
    dailyReview.value = null
    weeklyReview.value = null
    return
  }
  dailyReviewError.value = ''
  weeklyReviewError.value = ''
  try {
    dailyReview.value = await getLocalDailyReview()
  } catch (exc) {
    dailyReview.value = null
    dailyReviewError.value = exc instanceof Error ? exc.message : String(exc)
  }
  try {
    weeklyReview.value = await getLocalWeeklyReview()
  } catch (exc) {
    weeklyReview.value = null
    weeklyReviewError.value = exc instanceof Error ? exc.message : String(exc)
  }
}

function reset() {
  // 清空 = 回到初始那一栏：值归零，展开着的「更多筛选」也收起
  Object.assign(filters, clearedLedgerFilters())
  showMoreFilters.value = false
  void reload()
}

const detailOpen = ref(false)
const detailError = ref('')
const detail = ref<{ advice: LocalAdvice; outcome: LocalAdviceOutcome | null } | null>(null)

const detailTitle = computed(() => {
  if (!detail.value) return '建议详情'
  const a = detail.value.advice
  return `${a.symbol} · ${a.side === 'buy' ? '买入' : '卖出'} ${a.qty} 股`
})

async function open(id: string) {
  detailOpen.value = true
  detail.value = null
  detailError.value = ''
  try {
    detail.value = await getLocalAdviceDetail(id)
  } catch (exc) {
    detailError.value = exc instanceof Error ? exc.message : String(exc)
  }
}

// 模式切换：回模拟盘重新拉台账；切实盘立即清掉模拟数据
watch(() => tradingMode.isLive, () => {
  rows.value = []
  dailyReview.value = null
  weeklyReview.value = null
  if (!tradingMode.isLive) {
    void reload()
    void loadReviews()
  }
})

onMounted(() => {
  void reload()
  void loadReviews()
})
</script>

<style scoped lang="scss">
.ld-page {
  padding: 18px 22px 28px;
  color: var(--kk-text-primary);
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-height: 100%;
  position: relative;
}

.ld-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;

  h1 {
    font-size: var(--kk-font-size-title);
    font-weight: 650;
    margin: 0;
  }
}

.ld-sub {
  margin: 6px 0 0;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-secondary);
}

/* 未同步标识：与「渠道管理」页的降级提示同色系，附在标题右侧不另起一行 */
.ld-local-badge {
  display: inline-block;
  margin-left: 8px;
  padding: 0 6px;
  border-radius: var(--kk-radius-xs);
  border: 1px dashed var(--kk-a-xd8a24a-450);
  color: var(--kk-accent);
  font-size: var(--kk-font-size-xs);
  font-weight: 400;
  line-height: 17px;
  vertical-align: 3px;
  white-space: nowrap;
  cursor: help;
}

.ld-sum {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);

  b {
    color: var(--kk-text-primary);
    font-family: var(--kk-font-mono, ui-monospace, monospace);
  }
}

/* 口径提示：日/周复盘与下方表格窗口不同，用弱化的第三行说清，别让人以为数字算错 */
.ld-scope-note {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary, var(--kk-text-secondary));
  opacity: 0.85;
}

/* 当前表格的筛选窗口：一眼看出「共 N 条」是全量还是某一天 */
.ld-scope-chip {
  padding: 2px 9px;
  border: 1px solid var(--kk-border-highlight);
  border-radius: var(--kk-radius-pill);
  color: var(--kk-text-primary);
}

.ld-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 10px;
  padding: 12px 14px;
  border: 1px solid var(--kk-border-highlight);
  border-radius: var(--kk-radius-card-sm);
  background: var(--kk-bg-card);
}

.ld-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.ld-input {
  height: 30px;
  padding: 0 8px;
  border: 1px solid var(--kk-border-control);
  border-radius: var(--kk-radius-control);
  background: var(--kk-bg-page);
  color: var(--kk-text-primary);
  font-size: var(--kk-font-size-body);
}

.ld-date {
  width: 148px;
}

.ld-status {
  width: 112px;
}

.ld-symbol {
  width: 120px;
  font-family: var(--kk-font-mono, ui-monospace, monospace);
}

.ld-reason {
  width: 132px;
}

.ld-btn {
  height: 30px;
  padding: 0 14px;
  border-radius: var(--kk-radius-control);
  border: 1px solid var(--kk-brand);
  background: var(--kk-brand);
  color: var(--kk-text-primary);
  font-size: var(--kk-font-size-body);
  cursor: pointer;
}

.ld-btn-ghost {
  background: transparent;
  color: var(--kk-text-secondary);
  border-color: var(--kk-border-control);

  &:hover {
    color: var(--kk-text-primary);
    border-color: var(--kk-brand);
  }
}

.ld-table {
  width: 100%;
  table-layout: fixed;
  border-collapse: collapse;
  font-size: var(--kk-font-size-body);

  th {
    text-align: left;
    padding: 8px 10px;
    font-weight: 500;
    font-size: var(--kk-font-size-sm);
    color: var(--kk-text-secondary);
    border-bottom: 1px solid var(--kk-border-highlight);
  }

  td {
    padding: 9px 10px;
    border-bottom: 1px solid var(--kk-border-highlight);
    vertical-align: middle;
  }
}

.ld-row {
  cursor: pointer;

  &:hover {
    background: var(--kk-bg-hover);
  }
}

.num {
  text-align: right;
}

.mono {
  font-family: var(--kk-font-mono, ui-monospace, monospace);
  font-variant-numeric: tabular-nums;
}

.buy {
  color: var(--kk-finance-up);
}

.sell {
  color: var(--kk-finance-down);
}

.ld-tag {
  display: inline-block;
  padding: 1px 7px;
  border-radius: var(--kk-radius-badge);
  font-size: var(--kk-font-size-sm);
  border: 1px solid currentColor;

  &.ok {
    color: var(--kk-color-success);
  }

  &.warn {
    color: var(--kk-color-warning);
  }

  &.muted {
    color: var(--kk-text-secondary);
  }
}

.ld-reason-text {
  margin-left: 6px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.settle .win {
  color: var(--kk-finance-up);
}

.settle .loss {
  color: var(--kk-finance-down);
}

.ld-outcome {
  margin-left: 6px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.ld-pending {
  color: var(--kk-text-secondary);
}

.ld-link {
  height: 24px;
  padding: 0 10px;
  border: 1px solid var(--kk-border-control);
  border-radius: var(--kk-radius-sm);
  background: transparent;
  color: var(--kk-brand);
  font-size: var(--kk-font-size-sm);
  line-height: 22px;
  cursor: pointer;
  transition: border-color 0.15s ease, background 0.15s ease;

  &:hover {
    border-color: var(--kk-brand);
    background: var(--kk-bg-card-hover);
  }
}

.ld-empty,
.ld-error {
  padding: 40px 16px;
  border: 1px dashed var(--kk-border-highlight);
  border-radius: var(--kk-radius-card-sm);
  text-align: center;
  color: var(--kk-text-secondary);
  font-size: var(--kk-font-size-body);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}

.ld-error-title {
  color: var(--kk-color-danger);
}

.ld-detail {
  position: fixed;
  right: 0;
  top: 0;
  bottom: 0;
  width: 420px;
  max-width: 92vw;
  background: var(--kk-bg-card);
  border-left: 1px solid var(--kk-border-highlight);
  box-shadow: -8px 0 24px var(--kk-a-x000000-180);
  padding: 16px 18px 24px;
  overflow-y: auto;
  z-index: 30;

  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    margin-bottom: 12px;

    h2 {
      font-size: var(--kk-font-size-md);
      margin: 0;
    }
  }
}

.ld-detail-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
  font-size: var(--kk-font-size-body);
}

.ld-kv {
  display: flex;
  justify-content: space-between;
  gap: 10px;

  span {
    color: var(--kk-text-secondary);
  }
}

section {
  margin-top: 6px;

  h3 {
    font-size: var(--kk-font-size-sm);
    color: var(--kk-text-secondary);
    font-weight: 600;
    margin: 0 0 6px;
  }

  p {
    margin: 0;
    line-height: 1.6;
  }
}

.ld-muted {
  color: var(--kk-text-secondary);
}

.ld-error-inline {
  color: var(--kk-color-danger);
}

.ld-live-notice {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 320px;
  border: 1px dashed var(--kk-border, var(--el-border-color));
  border-radius: var(--kk-radius-card-sm);
  margin-top: 16px;
}

@media (max-width: 720px) {
  .ld-detail {
    width: 100%;
  }

  .ld-table {
    font-size: var(--kk-font-size-sm);
  }
}
</style>
