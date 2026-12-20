<script setup lang="ts">
// 个人端「模拟盘」：demo 导航第四项，此前只有工作台卡片，没有独立账本页。
// 只动本地纸面账本（quant-desk 的 paper_account），不碰券商通道；不出现任何"能直接下单"的按钮。
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  depositLocalPaper,
  getLocalPaperCanGoLive,
  getLocalPaperSummaryTyped,
  listLocalStrategies,
  resetLocalPaper,
  runLocalBacktest,
  settleLocalPaper,
  withdrawLocalPaper,
  type LocalPaperSummary,
} from '@/api/modules/local'
import { useTradingModeStore } from '@/stores/trading-mode'
import { useUserStore } from '@/stores/user'
import { strategySymbol } from '@/utils/strategy-symbol'
import type { PaperGateLike } from '@/utils/live-gate'
import { resolveLifecycleRoute } from '@/router/modules/quant'
import LiveGateCard from '@/components/quant/LiveGateCard.vue'
import { useEngineStatus } from '@/composables/useEngineStatus'

const tradingMode = useTradingModeStore()
const userStore = useUserStore()
const router = useRouter()

// 信任门槛与模拟门槛是「同时达标才可申请」：本页只读引擎状态单例，
// 不新起轮询；不传 trust 会让达标后仍显示「未解锁」。
const engine = useEngineStatus()
const trust = engine.trust
onBeforeUnmount(() => engine.dispose())

const summary = ref<LocalPaperSummary | null>(null)
const gate = ref<Record<string, unknown> | null>(null)
const winRate = ref<number | null>(null)
const winRateBusy = ref(false)
const loading = ref(false)
const settling = ref(false)
const error = ref('')
const gateError = ref('')

// 资金管理：入金 / 出金 / 重置。此前账本初始资金写死 100 万且无调整入口，
// 用户没法按自己的资金规模做模拟。
const cashFlows = computed(() => (summary.value?.cash_flows ?? []).slice(0, 10))
const flowKindText: Record<string, string> = { deposit: '入金', withdraw: '出金', reset: '重置' }

const fundDialog = ref(false)
const fundMode = ref<'deposit' | 'withdraw'>('deposit')
const fundAmount = ref<number | undefined>(undefined)
const fundNote = ref('')
const fundBusy = ref(false)

const resetDialog = ref(false)
const resetAmount = ref<number>(1_000_000)
const resetNote = ref('')
const resetAck = ref(false)
const resetBusy = ref(false)

const positions = computed(() => {
  const p = summary.value?.positions ?? {}
  return Object.entries(p).map(([symbol, v]) => ({
    symbol,
    qty: v.qty,
    available: v.available,
    avgCost: v.avg_cost,
    cost: v.qty * v.avg_cost,
  }))
})

const usedPct = computed(() => {
  const s = summary.value
  if (!s || !s.initial_cash) return 0
  const cost = positions.value.reduce((acc, p) => acc + p.cost, 0)
  return Math.max(0, Math.min(100, Math.round((cost / s.initial_cash) * 100)))
})

/** 申请转实盘：只跳既有启动页，不在本页直接下单 */
function applyLive() {
  router.push(resolveLifecycleRoute('run', userStore.isStandalone)).catch(() => {})
}

function money(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—'
  // 金额一律两位小数：maximumFractionDigits:2 会把 1,000,000 显示成 1,000,000，
  // 与同一页的 580,228.11 混排时看着像两种口径。
  return v.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

async function load() {
  // 本页固定是模拟账本：实盘态（常见于是从 /agent/paper 深链进来）不拉模拟数据
  if (tradingMode.isLive) {
    summary.value = null
    gate.value = null
    gateError.value = ''
    error.value = ''
    return
  }
  loading.value = true
  error.value = ''
  gateError.value = ''
  try {
    summary.value = await getLocalPaperSummaryTyped()
  } catch (e) {
    summary.value = null
    error.value = (e as Error)?.message || '本机引擎未连接'
  } finally {
    loading.value = false
  }
  try {
    // 还没取过胜率时不能按 0% 传：0% 是"胜率不达标"，未取是"没算过"，两种结论不同
    gate.value = await getLocalPaperCanGoLive(
      winRate.value === null ? { min_days: 20 } : { min_days: 20, backtest_win_rate: winRate.value }
    )
  } catch (e) {
    gate.value = null
    gateError.value = (e as Error)?.message || '接口异常'
  }
}

/** 用本机第一份策略自带的回测参数跑一次，把胜率喂给「可转实盘」门槛判定 */
async function pullWinRate() {
  if (winRateBusy.value) return
  // 回测要拉 K 线，行情源慢时可能十几秒：按钮必须给 loading，否则点了像没反应
  winRateBusy.value = true
  try {
    const list = await listLocalStrategies()
    const first = list.items[0]
    if (!first) {
      ElMessage.warning('本机还没有策略，先去「策略开发」生成一份')
      return
    }
    const params = first.params || {}
    const template = typeof params.template === 'string' ? params.template : ''
    if (!template) {
      // 一句话生成的策略可能没有模板参数：硬套内置模板跑出来的胜率不是这份策略的，宁可不给
      ElMessage.warning(`「${first.name}」没有回测模板参数，先到「回测」页手动跑一次`)
      return
    }
    const r = await runLocalBacktest({
      code: strategySymbol(first) || '600519',
      strategy: template,
      count: 365,
    })
    if (r.error) {
      ElMessage.error(r.error)
      return
    }
    winRate.value = r.trades?.win_rate ?? null
    gateError.value = ''
    try {
      gate.value = await getLocalPaperCanGoLive(
        winRate.value === null ? { min_days: 20 } : { min_days: 20, backtest_win_rate: winRate.value }
      )
    } catch (e) {
      ElMessage.error(`门槛重算失败：${(e as Error)?.message || '接口异常'}`)
      gateError.value = (e as Error)?.message || '接口异常'
      return
    }
    if (winRate.value === null) {
      // 只有成交没有平仓时胜率是"算不出"，不能报成 0.0%
      ElMessage.info('回测没有平仓样本，胜率算不出：门槛已按「未取得胜率」重算')
    } else {
      ElMessage.success(`「${first.name}」回测胜率 ${winRate.value.toFixed(1)}%，门槛已重算`)
    }
  } catch (e) {
    ElMessage.error(`取胜率失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    winRateBusy.value = false
  }
}

async function settle() {
  settling.value = true
  try {
    const r = await settleLocalPaper()
    ElMessage.success(`已刷新，模拟交易日累计 ${r.trading_days} 天（按日历推算）`)
    // 交易日历没同步上时要说清：否则用户以为节假日已被剔除
    if (r.calendar && r.calendar.source !== 'fqgate') {
      ElMessage.info(r.calendar.note || '交易日历未同步，暂按周一~周五计算')
    }
    await load()
  } catch (e) {
    ElMessage.error(`结算失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    settling.value = false
  }
}

function openFund(mode: 'deposit' | 'withdraw') {
  fundMode.value = mode
  fundAmount.value = undefined
  fundNote.value = ''
  fundDialog.value = true
}

async function submitFund() {
  const amount = Number(fundAmount.value ?? 0)
  if (!(amount > 0)) {
    ElMessage.warning('请输入大于 0 的金额')
    return
  }
  fundBusy.value = true
  try {
    const r = fundMode.value === 'deposit'
      ? await depositLocalPaper(amount, fundNote.value)
      : await withdrawLocalPaper(amount, fundNote.value)
    ElMessage.success(
      `${fundMode.value === 'deposit' ? '已入金' : '已出金'} ${money(amount)}，现金 ${money(r.cash)}`
    )
    fundDialog.value = false
    await load()
  } catch (e) {
    // 出金超额等业务拒绝由后端给原因（如「可出金 x 元，不足 y 元」）
    ElMessage.error(`${fundMode.value === 'deposit' ? '入金' : '出金'}失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    fundBusy.value = false
  }
}

function openReset() {
  resetAmount.value = summary.value?.initial_cash ?? 1_000_000
  resetNote.value = ''
  resetAck.value = false
  resetDialog.value = true
}

async function submitReset() {
  if (!resetAck.value) {
    ElMessage.warning('请先勾选确认再重置')
    return
  }
  const amount = Number(resetAmount.value)
  if (!(amount > 0)) {
    ElMessage.warning('初始资金必须大于 0')
    return
  }
  resetBusy.value = true
  try {
    const r = await resetLocalPaper(amount, resetNote.value)
    ElMessage.success(`已重置，本金 ${money(r.initial_cash)}，持仓与成交已清空`)
    resetDialog.value = false
    // 胜率/门槛结论属于旧账本，重置后必须重新取，不能沿用
    winRate.value = null
    gate.value = null
    await load()
  } catch (e) {
    ElMessage.error(`重置失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    resetBusy.value = false
  }
}

// 切回模拟盘时补拉模拟账本；切实盘时清空，避免深链页残留模拟数字
watch(() => tradingMode.isLive, () => {
  void load()
})

onMounted(load)
</script>

<template>
  <div class="paper-page">
    <header class="pp-head">
      <div>
        <div class="pp-date">模拟盘 · 本地纸面账本</div>
        <h2>先在这里亏，别在真账户里亏</h2>
      </div>
      <div v-if="!tradingMode.isLive" class="pp-chips">
        <!-- 在线模式下只有「账户管理」走服务端，模拟盘账本始终在本机：不标注会让人以为网页端也能看到 -->
        <span
          v-if="!userStore.isStandalone"
          class="chip chip-local"
          title="模拟盘账本保存在本机引擎，未同步到服务端；网页端看不到这笔账"
        >本机数据 · 未同步</span>
        <span class="chip">不接真实资金</span>
        <span class="chip">交易 {{ summary?.trades ?? 0 }} 笔</span>
        <span class="chip chip-amber">L2 · 不下真钱</span>
      </div>
    </header>

    <!-- 实盘态：本页是模拟账本专用入口，整页收起，只留说明，杜绝模拟数字出现在实盘视图 -->
    <section v-if="tradingMode.isLive" class="panel panel-note">
      <div class="panel-head"><span class="panel-title">当前为实盘视图</span></div>
      <div class="err-tip">本页是模拟盘账本专用入口，与实盘账户的资金、持仓互相独立，实盘态下不展示模拟数据。实盘资金请到「账户管理」或交易页的「实盘」页签查看；切回模拟盘后本页恢复。</div>
    </section>

    <template v-else>

    <section v-if="error" class="panel panel-error">
      <div class="panel-head"><span class="panel-title">模拟盘读不到</span></div>
      <div class="err-text">{{ error }}</div>
      <div class="err-tip">先确认本机引擎在跑（serve.ps1），健康页应显示「行情正常 + 执行通道就绪」。</div>
      <el-button size="small" @click="load">重试</el-button>
    </section>

    <section class="panel">
      <div class="panel-head">
        <span class="panel-title">账户（{{ (summary?.started_at || '').replace('T', ' ').slice(0, 16) || '—' }} 起）</span>
        <span class="panel-note">持仓按成本价计，不含实时市值；行情不可用时不编价格</span>
      </div>
      <div class="kpis">
        <div class="kpi"><span class="k">初始资金</span><b>{{ money(summary?.initial_cash) }}</b></div>
        <div class="kpi"><span class="k">模拟盘现金</span><b>{{ money(summary?.cash) }}</b></div>
        <div class="kpi"><span class="k">持仓成本</span><b>{{ money(positions.reduce((a, p) => a + p.cost, 0)) }}</b></div>
        <div class="kpi"><span class="k">占用比例</span><b>{{ usedPct }}%</b></div>
        <div class="kpi"><span class="k">模拟交易日</span><b>{{ summary?.trading_days ?? 0 }} 天</b></div>
      </div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <span class="panel-title">资金管理</span>
        <span class="panel-note">只改本机纸面账本：入金抬本金基数，出金只能取可用现金，均不涉及真实资金划转</span>
      </div>
      <div class="actions actions-flat">
        <el-button @click="openFund('deposit')">入金</el-button>
        <el-button @click="openFund('withdraw')">出金</el-button>
        <el-button type="danger" plain @click="openReset">重置模拟盘</el-button>
      </div>
      <div v-if="cashFlows.length" class="flows">
        <div v-for="f in cashFlows" :key="`${f.timestamp}-${f.kind}-${f.amount}`" class="flow-row">
          <span class="flow-time">{{ f.timestamp.replace('T', ' ').slice(5, 16) }}</span>
          <span class="flow-kind" :class="`k-${f.kind}`">{{ flowKindText[f.kind] || f.kind }}</span>
          <span class="flow-amount">{{ money(f.amount) }}</span>
          <span class="flow-cash">余额 {{ money(f.cash_after) }}</span>
          <span class="flow-note">{{ f.note }}</span>
        </div>
      </div>
      <div v-else class="empty-hint">暂无入金/出金记录，当前为本金基数直接起步。</div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <span class="panel-title">持仓（{{ positions.length }}）</span>
        <span class="panel-note">可卖数量为 T+1 后解冻数量</span>
      </div>
      <div v-if="loading" class="empty-hint">读取中…</div>
      <div v-else-if="!positions.length" class="empty-hint">
        还没有持仓。模拟盘由策略信号驱动成交，本页只做账本与结算。
      </div>
      <el-table v-else :data="positions" size="small" style="width: 100%">
        <el-table-column prop="symbol" label="标的" width="120" />
        <el-table-column prop="qty" label="持仓" width="100" />
        <el-table-column prop="available" label="可卖" width="100" />
        <el-table-column label="成本价">
          <template #default="{ row }">{{ row.avgCost.toFixed(2) }}</template>
        </el-table-column>
        <el-table-column label="成本金额">
          <template #default="{ row }">{{ money(row.cost) }}</template>
        </el-table-column>
      </el-table>
    </section>

    <section class="panel">
      <div class="panel-head">
        <span class="panel-title">可转实盘门槛</span>
        <span class="panel-note">模拟满 20 个交易日（按自然交易日自动累计）+ 回测胜率达标才允许升级</span>
      </div>
      <LiveGateCard
        :paper-gate="(gate as PaperGateLike | null)"
        :trust="trust"
        :backtest-win-rate="winRate"
        @go-paper="settle"
        @go-backtest="pullWinRate"
        @apply="applyLive"
      />
      <el-alert v-if="gateError" type="warning" :closable="false" show-icon :title="`可转实盘门槛读取失败：${gateError}`">
        <el-button size="small" plain @click="load">重试</el-button>
      </el-alert>
      <div class="actions">
        <el-button :loading="settling" @click="settle">立即补结算（刷新 T+1 与交易日）</el-button>
        <el-button
          :loading="winRateBusy"
          @click="pullWinRate"
        >用回测胜率重算门槛</el-button>
        <el-button @click="load">刷新</el-button>
      </div>
      <div class="foot-note">
        模拟交易日按账本起始时间自动累计，点按钮不会多算一天；结算只刷新 T+1 可用量与天数，
        不下任何真实委托，实盘交易由策略信号按风控闸门自动触发。
      </div>
    </section>

    </template>

    <el-dialog
      v-model="fundDialog"
      :title="fundMode === 'deposit' ? '模拟盘入金' : '模拟盘出金'"
      width="380px"
    >
      <el-form label-width="64px">
        <el-form-item label="金额">
          <el-input-number
            v-model="fundAmount"
            :min="0"
            :step="10000"
            :controls="false"
            style="width: 100%"
          />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="fundNote" placeholder="可选" maxlength="40" />
        </el-form-item>
      </el-form>
      <div class="dlg-tip">
        {{ fundMode === 'deposit'
          ? '入金会同步抬高本金基数，收益率口径不被稀释；不涉及真实资金。'
          : '只能取可用现金；持仓市值不会被动用，出金失败会给出可出金额。' }}
      </div>
      <template #footer>
        <el-button @click="fundDialog = false">取消</el-button>
        <el-button type="primary" :loading="fundBusy" @click="submitFund">确认</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="resetDialog" title="重置模拟盘" width="420px">
      <el-form label-width="72px">
        <el-form-item label="初始资金">
          <el-input-number
            v-model="resetAmount"
            :min="1"
            :step="100000"
            :controls="false"
            style="width: 100%"
          />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="resetNote" placeholder="可选，会记进资金流水" maxlength="40" />
        </el-form-item>
      </el-form>
      <div class="dlg-tip dlg-danger">
        重置会清空持仓、成交与资金流水，无法恢复；只影响本机模拟账本，不触碰实盘与券商账户。
      </div>
      <el-checkbox v-model="resetAck">我已知晓，继续重置</el-checkbox>
      <template #footer>
        <el-button @click="resetDialog = false">取消</el-button>
        <el-button type="danger" :loading="resetBusy" @click="submitReset">确认重置</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped lang="scss">
.paper-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 14px;
  height: 100%;
  overflow: auto;
}

.pp-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
}
.pp-date {
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-faint);
  letter-spacing: 0.04em;
  margin-bottom: 2px;
}
.pp-head h2 {
  margin: 0;
  font-size: var(--kk-font-size-title);
  font-weight: 500;
  color: var(--kk-text-primary);
}
.pp-chips {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.chip {
  font-size: var(--kk-font-size-xs);
  padding: 2px 8px;
  border-radius: var(--kk-radius-pill);
  border: 1px solid var(--kk-border-card);
  color: var(--kk-text-muted);
  background: var(--kk-bg-card);
}
.chip-amber {
  color: var(--kk-accent);
  border-color: var(--kk-a-xd8a24a-340);
  background: var(--kk-a-xd8a24a-120);
}
/* 未同步标识：虚边 + 问号光标，和「不接真实资金」这类普通说明区分开 */
.chip-local {
  color: var(--kk-accent);
  border-style: dashed;
  border-color: var(--kk-a-xd8a24a-450);
  background: transparent;
  cursor: help;
}

.panel {
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-lg);
  padding: 12px 14px;
}
.panel-error {
  border-color: var(--kk-a-xe0653f-400);
}
.panel-note {
  border-color: var(--kk-a-xe0a458-350);
  background: var(--kk-a-xe0a458-060);
}
.panel-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-bottom: 10px;
}
.panel-title {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-text-primary);
}
.panel-note {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-faint);
}
.kpis {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(110px, 1fr));
  gap: 8px 16px;
}
.kpi {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.kpi .k {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}
.kpi b {
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-md);
  font-weight: 600;
  color: var(--kk-text-primary);
}
.empty-hint {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-faint);
  padding: 4px 0;
}
.actions {
  display: flex;
  gap: 8px;
  margin-top: 12px;
  flex-wrap: wrap;
}
.actions-flat {
  margin-top: 0;
}
.flows {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.flow-row {
  display: flex;
  align-items: baseline;
  gap: 10px;
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}
.flow-time {
  color: var(--kk-text-faint);
  width: 92px;
  flex: none;
}
.flow-kind {
  width: 34px;
  flex: none;
}
.flow-kind.k-deposit {
  color: var(--kk-accent);
}
.flow-kind.k-withdraw,
.flow-kind.k-reset {
  color: var(--kk-chart-2);
}
.flow-amount {
  color: var(--kk-text-primary);
  width: 110px;
  flex: none;
}
.flow-cash {
  width: 150px;
  flex: none;
  color: var(--kk-text-faint);
}
.flow-note {
  color: var(--kk-text-faint);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.dlg-tip {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-faint);
  line-height: 1.6;
  margin-bottom: 8px;
}
.dlg-danger {
  color: var(--kk-chart-2);
}
.foot-note {
  margin-top: 8px;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-faint);
}
.blockers {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 10px;
}
.blocker {
  font-size: var(--kk-font-size-xs);
  padding: 2px 8px;
  border-radius: var(--kk-radius-pill);
  border: 1px solid var(--kk-a-xe0653f-350);
  color: var(--kk-chart-2);
  background: var(--kk-a-xe0653f-080);
}
.err-text {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-chart-2);
  white-space: pre-wrap;
}
.err-tip {
  margin-top: 6px;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-faint);
}
</style>
