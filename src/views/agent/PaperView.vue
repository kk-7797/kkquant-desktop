<script setup lang="ts">
// 个人端「模拟盘」：demo 导航第四项，此前只有工作台卡片，没有独立账本页。
// 只动本地纸面账本（quant-desk 的 paper_account），不碰券商通道；不出现任何"能直接下单"的按钮。
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  getLocalPaperCanGoLive,
  getLocalPaperSummaryTyped,
  listLocalStrategies,
  runLocalBacktest,
  settleLocalPaper,
  type LocalPaperSummary,
} from '@/api/modules/local'
import { useTradingModeStore } from '@/stores/trading-mode'
import { useUserStore } from '@/stores/user'
import { strategySymbol } from '@/utils/strategy-symbol'

const tradingMode = useTradingModeStore()
const userStore = useUserStore()

const summary = ref<LocalPaperSummary | null>(null)
const gate = ref<Record<string, unknown> | null>(null)
const winRate = ref<number | null>(null)
const winRateBusy = ref(false)
const loading = ref(false)
const settling = ref(false)
const error = ref('')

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

const daysLeft = computed(() => {
  const need = 20
  const done = summary.value?.trading_days ?? 0
  return Math.max(0, need - done)
})

const blockers = computed<string[]>(() => {
  const b = gate.value?.['blockers']
  return Array.isArray(b) ? (b as string[]) : []
})

const gateText = computed(() => {
  if (!gate.value) return '—'
  return gate.value['can_go_live'] ? '可以转实盘' : '还不行'
})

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
    error.value = ''
    return
  }
  loading.value = true
  error.value = ''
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
  } catch {
    gate.value = null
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
    gate.value = await getLocalPaperCanGoLive(
      winRate.value === null ? { min_days: 20 } : { min_days: 20, backtest_win_rate: winRate.value }
    )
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
    ElMessage.success(`已结算，模拟交易日累计 ${r.trading_days} 天`)
    await load()
  } catch (e) {
    ElMessage.error(`结算失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    settling.value = false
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
        <span class="panel-note">模拟满 20 个交易日 + 回测胜率达标才允许升级，两个条件都写在这里</span>
      </div>
      <div class="kpis">
        <div class="kpi"><span class="k">模拟天数</span><b>{{ summary?.trading_days ?? 0 }} / 20</b></div>
        <div class="kpi"><span class="k">还差</span><b>{{ daysLeft }} 天</b></div>
        <div class="kpi">
          <span class="k">回测胜率</span>
          <b>{{ winRate === null ? '未取' : `${winRate.toFixed(1)}%` }}</b>
        </div>
        <div class="kpi">
          <span class="k">结论</span>
          <b>{{ gateText }}</b>
        </div>
      </div>
      <div v-if="blockers.length" class="blockers">
        <span v-for="b in blockers" :key="b" class="blocker">{{ b }}</span></div>
      <div class="actions">
        <el-button :loading="settling" @click="settle">收盘结算（推进一个交易日）</el-button>
        <el-button
          :loading="winRateBusy"
          @click="pullWinRate"
        >用回测胜率重算门槛</el-button>
        <el-button @click="load">刷新</el-button>
      </div>
      <div class="foot-note">
        结算只推进模拟交易日与 T+5 记账，不下任何真实委托；实盘交易由策略信号按风控闸门自动触发。
      </div>
    </section>

    </template>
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
  font-size: 11px;
  color: var(--kk-text-faint);
  letter-spacing: 0.04em;
  margin-bottom: 2px;
}
.pp-head h2 {
  margin: 0;
  font-size: 20px;
  font-weight: 500;
  color: var(--kk-text-primary);
}
.pp-chips {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.chip {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid var(--kk-border-card);
  color: var(--kk-text-muted);
  background: var(--kk-bg-card);
}
.chip-amber {
  color: var(--kk-accent);
  border-color: rgba(216, 162, 74, 0.34);
  background: rgba(216, 162, 74, 0.12);
}
/* 未同步标识：虚边 + 问号光标，和「不接真实资金」这类普通说明区分开 */
.chip-local {
  color: var(--kk-accent);
  border-style: dashed;
  border-color: rgba(216, 162, 74, 0.45);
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
  border-color: rgba(224, 101, 63, 0.4);
}
.panel-note {
  border-color: rgba(224, 164, 88, 0.35);
  background: rgba(224, 164, 88, 0.06);
}
.panel-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-bottom: 10px;
}
.panel-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--kk-text-primary);
}
.panel-note {
  font-size: 11px;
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
  font-size: 11px;
  color: var(--kk-text-muted);
}
.kpi b {
  font-family: var(--kk-font-mono);
  font-size: 15px;
  font-weight: 600;
  color: var(--kk-text-primary);
}
.empty-hint {
  font-size: 12px;
  color: var(--kk-text-faint);
  padding: 4px 0;
}
.actions {
  display: flex;
  gap: 8px;
  margin-top: 12px;
  flex-wrap: wrap;
}
.foot-note {
  margin-top: 8px;
  font-size: 11px;
  color: var(--kk-text-faint);
}
.blockers {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 10px;
}
.blocker {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid rgba(224, 101, 63, 0.35);
  color: #e0653f;
  background: rgba(224, 101, 63, 0.08);
}
.err-text {
  font-size: 12px;
  color: #e0653f;
  white-space: pre-wrap;
}
.err-tip {
  margin-top: 6px;
  font-size: 11px;
  color: var(--kk-text-faint);
}
</style>
