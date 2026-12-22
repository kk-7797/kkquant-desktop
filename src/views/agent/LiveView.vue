<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { ElMessage } from 'element-plus'
import { getLocalChannelAccount, listLocalRuns, type LocalChannelAccount } from '@/api/modules/local'
import { useTradingModeStore } from '@/stores/trading-mode'
import { resolveLiveChannel, DEFAULT_LIVE_CHANNEL } from '@/utils/live-channel'
import { channelLabelText } from '@/utils/channel-label'

/**
 * 实盘视图（2026-11-22）。
 *
 * 用户反馈：切到实盘后，交易里的「模拟盘」页签应该换成「实盘」，而不是把整个界面刷成红色。
 * 本页只展示**只读**的券商资金账户快照（/api/channel/account，channel 跟随正在跑的实盘 run）：
 * 总资产、可用资金、持仓市值、当日/累计盈亏与持仓明细。
 *
 * 明确不做的事：本页没有任何下单/撤单/改单按钮。实盘的委托仍由「策略运行」按风控闸门发出，
 * 这里只用来核对"真账户里现在是什么样"，避免在实盘视图里误点出真实委托。
 */
const { isLive } = storeToRefs(useTradingModeStore())

const snapshot = ref<LocalChannelAccount | null>(null)
const loading = ref(false)
const error = ref('')
const loadedAt = ref('')
/** 当前实盘口径通道（kktrade / guling），跟着实盘 run 走 */
const liveChannel = ref(DEFAULT_LIVE_CHANNEL)
const channelLabel = computed(() => channelLabelText(liveChannel.value))

const account = computed(() => snapshot.value?.account ?? null)
const ok = computed(() => Boolean(snapshot.value?.ok))

const kpis = computed(() => {
  const a = account.value
  if (!a) return []
  return [
    { key: 'total', label: '总资产', value: a.totalAsset },
    { key: 'available', label: '可用资金', value: a.availableAmount },
    { key: 'market', label: '持仓市值', value: a.marketValue },
    { key: 'day', label: '当日盈亏', value: a.dayProfit },
    { key: 'total-pnl', label: '累计盈亏', value: a.totalProfit }
  ]
})

const positions = computed(() => {
  const rows = account.value?.positions ?? []
  return rows.map((p, i) => ({
    key: String(p['symbol'] ?? p['code'] ?? p['instrument'] ?? i),
    name: String(p['name'] ?? p['symbol'] ?? p['code'] ?? '—'),
    qty: num(p['qty'] ?? p['quantity'] ?? p['volume']),
    available: num(p['available'] ?? p['availableQty'] ?? p['canUseQty']),
    avgCost: num(p['avgCost'] ?? p['avg_cost'] ?? p['costPrice']),
    marketValue: num(p['marketValue'] ?? p['market_value']),
    pnl: num(p['pnl'] ?? p['profit'] ?? p['unrealizedPnl'])
  }))
})

function num(v: unknown): number | null {
  if (v === null || v === undefined || v === '') return null
  const n = Number(v)
  return Number.isNaN(n) ? null : n
}

function money(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—（券商未提供）'
  return v.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function fmtTime(t: string): string {
  if (!t) return ''
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? t : d.toLocaleString('zh-CN', { hour12: false })
}

async function load() {
  // 本页固定是券商实盘快照：模拟态（深链进来）不读券商接口
  if (!isLive.value) {
    snapshot.value = null
    error.value = ''
    loadedAt.value = ''
    return
  }
  loading.value = true
  error.value = ''
  try {
    // 通道跟随实盘 run（KKTrade / guling-trader 都支持），取不到就回落默认实盘通道
    try {
      const runs = await listLocalRuns()
      liveChannel.value = resolveLiveChannel(runs.items ?? [])
    } catch {
      liveChannel.value = DEFAULT_LIVE_CHANNEL
    }
    snapshot.value = await getLocalChannelAccount(liveChannel.value)
    loadedAt.value = snapshot.value?.account?.observedAtUtc || new Date().toISOString()
  } catch (e) {
    snapshot.value = null
    error.value = (e as Error)?.message || `读取${channelLabel.value}实盘资金失败（本机引擎未启动或通道不可用）`
  } finally {
    loading.value = false
  }
}

function goChannels() {
  ElMessage.info(`先到「账户 → 渠道管理」确认${channelLabel.value}已登录并处于可查状态`)
}

// 切到实盘补拉券商快照；切回模拟清空，避免深链页残留券商数字
watch(isLive, () => {
  void load()
})

onMounted(() => {
  void load()
})

</script>

<template>
  <div class="live-view">
    <header class="lv-head">
      <div>
        <div class="lv-kicker">
          <span class="lv-badge">实盘</span>
          <span class="lv-kicker-text">{{ channelLabel }} · 只读快照</span>
        </div>
        <h2>这里看到的是真账户</h2>
        <p class="lv-sub">
          数据由本机引擎向 {{ channelLabel }} 只读回查，字段缺失时显示「券商未提供」，不会用 0 冒充；
          本页没有下单按钮，实盘委托仍由「策略运行」按风控闸门发出。
        </p>
      </div>
      <div v-if="isLive" class="lv-actions">
        <span v-if="loadedAt" class="lv-time">快照 {{ fmtTime(loadedAt) }}</span>
        <el-button size="small" :loading="loading" @click="load">刷新</el-button>
      </div>
    </header>

    <section v-if="!isLive" class="lv-panel">
      <div class="lv-panel-head"><span class="lv-panel-title">当前是模拟盘</span></div>
      <p class="lv-note">切到实盘后本页才展示真实资金；模拟账本请看「模拟盘」。</p>
    </section>

    <section v-if="error" class="lv-panel">
      <div class="lv-panel-head"><span class="lv-panel-title">实盘资金读不到</span></div>
      <p class="lv-err">{{ error }}</p>
      <div class="lv-actions-row">
        <el-button size="small" @click="load">重试</el-button>
        <el-button size="small" @click="goChannels">去渠道管理</el-button>
      </div>
    </section>

    <template v-else-if="snapshot">
      <section v-if="!ok" class="lv-panel">
        <div class="lv-panel-head"><span class="lv-panel-title">通道不可用</span></div>
        <p class="lv-err">{{ snapshot.message || `通道未就绪，先确认 ${channelLabel} 已启动并登录` }}</p>
        <div class="lv-actions-row">
          <el-button size="small" @click="load">重试</el-button>
          <el-button size="small" @click="goChannels">去渠道管理</el-button>
        </div>
      </section>

      <section v-else class="lv-panel">
        <div class="lv-panel-head">
          <span class="lv-panel-title">资金（{{ account?.accountName || account?.accountId || snapshot.channel }}）</span>
          <span class="lv-panel-note">
            {{ account?.loggedIn === false ? '券商端未登录' : '券商端已登录' }}
            <template v-if="account?.partial"> · 部分字段缺失：{{ (account?.missingFields || []).join('、') }}</template>
          </span>
        </div>
        <div class="lv-kpis">
          <div v-for="k in kpis" :key="k.key" class="lv-kpi">
            <span class="lv-kpi-label">{{ k.label }}</span>
            <b
              class="lv-kpi-value font-numeric"
              :class="{
                'is-pnl': k.key === 'day' || k.key === 'total-pnl',
                'pnl-up': (k.key === 'day' || k.key === 'total-pnl') && (k.value ?? 0) > 0,
                'pnl-down': (k.key === 'day' || k.key === 'total-pnl') && (k.value ?? 0) < 0,
              }"
            >
              {{ money(k.value) }}
            </b>
          </div>
        </div>
      </section>

      <section class="lv-panel">
        <div class="lv-panel-head">
          <span class="lv-panel-title">持仓（{{ positions.length }}）</span>
          <span class="lv-panel-note">券商快照，可能滞后于柜台成交</span>
        </div>
        <el-table v-if="positions.length" :data="positions" size="small" stripe>
          <el-table-column prop="name" label="标的" min-width="120" />
          <el-table-column prop="qty" label="持仓" width="100" align="right">
            <template #default="{ row }">{{ row.qty ?? '—' }}</template>
          </el-table-column>
          <el-table-column prop="available" label="可用" width="100" align="right">
            <template #default="{ row }">{{ row.available ?? '—' }}</template>
          </el-table-column>
          <el-table-column prop="avgCost" label="成本价" width="110" align="right">
            <template #default="{ row }">{{ row.avgCost === null ? '—' : row.avgCost }}</template>
          </el-table-column>
          <el-table-column prop="marketValue" label="市值" width="130" align="right">
            <template #default="{ row }">{{ money(row.marketValue) }}</template>
          </el-table-column>
          <el-table-column prop="pnl" label="浮动盈亏" width="130" align="right">
            <template #default="{ row }">
              <span class="font-numeric" :class="{ 'pnl-up': (row.pnl ?? 0) > 0, 'pnl-down': (row.pnl ?? 0) < 0 }">{{ money(row.pnl) }}</span>
            </template>
          </el-table-column>
        </el-table>
        <p v-else class="lv-note">券商快照里没有持仓；空仓也是一种状态，不代表读取失败。</p>
      </section>
    </template>
  </div>
</template>

<style scoped lang="scss">
.live-view {
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: 100%;
  padding: 14px;
  overflow: auto;
}

.lv-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;

  h2 {
    margin: 6px 0 6px;
    font-size: var(--kk-font-size-xl);
    font-weight: 600;
    color: var(--kk-text-primary);
  }
}

.lv-kicker {
  display: flex;
  align-items: center;
  gap: 8px;
}

.lv-badge {
  padding: 1px 7px;
  border-radius: var(--kk-radius-pill);
  background: var(--kk-mode-accent);
  color: var(--kk-text-primary);
  font-size: var(--kk-font-size-xs);
  font-weight: 700;
}

.lv-kicker-text {
  font-size: var(--kk-font-size-dense-sm);
  color: var(--kk-text-muted);
}

.lv-sub {
  margin: 0;
  max-width: 720px;
  font-size: var(--kk-font-size-dense-md);
  line-height: 1.65;
  color: var(--kk-text-tertiary);
}

.lv-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 0 0 auto;
}

.lv-time {
  font-size: var(--kk-font-size-dense-sm);
  color: var(--kk-text-muted);
}

.lv-panel {
  padding: 14px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  background: var(--kk-bg-card);
}

.lv-panel-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-bottom: 12px;
}

.lv-panel-title {
  font-size: var(--kk-font-size-base);
  font-weight: 600;
  color: var(--kk-text-primary);
}

.lv-panel-note {
  font-size: var(--kk-font-size-dense-sm);
  color: var(--kk-text-muted);
}

.lv-kpis {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
}

.lv-kpi {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-sm);
  background: var(--kk-bg-card-hover);
}

.lv-kpi-label {
  font-size: var(--kk-font-size-dense-sm);
  color: var(--kk-text-muted);
}

.lv-kpi-value {
  font-size: var(--kk-font-size-lg);
  font-weight: 600;
  color: var(--kk-text-primary);
}

.lv-note,
.lv-err {
  margin: 0;
  font-size: var(--kk-font-size-dense-md);
  line-height: 1.7;
  color: var(--kk-text-tertiary);
}

.lv-err {
  color: var(--el-color-danger);
}

.lv-actions-row {
  display: flex;
  gap: 8px;
  margin-top: 10px;
}

.ok {
  color: var(--el-color-success);
}

.bad {
  color: var(--el-color-danger);
}

/* 盈亏按 A 股口径：赚红、亏绿 */
.pnl-up {
  color: var(--kk-finance-up);
}

.pnl-down {
  color: var(--kk-finance-down);
}
</style>
