<script setup lang="ts">
/**
 * 策略信号台账：本机 quant-desk 的 strategy_signal 表。
 *
 * 与「待确认建议」的关系：信号是源、建议是下游——无冲突的信号自动转 advice
 * （工作台「待你处理」能看到），冲突信号留在这里由用户裁决；实盘实例自动成交的
 * 信号以 auto_executed 落 executed，只做审计、不转建议，避免重复下单。
 *
 * 模式隔离（本轮改造重点）：台账带 is_paper 字段，模拟视图只传 true、实盘只传 false，
 * 绝不在一张表里并列两种口径。实盘信号是券商自动成交的审计记录，只读、不提供裁决
 * （裁决会转出可确认建议，属模拟盘闸门语义）。
 */
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  listLocalSignals,
  resolveLocalSignal,
  type LocalSignal,
  type LocalSignalStatus,
} from '@/api/modules/local'
import StateBlock from '@/components/common/StateBlock.vue'
import { useTradingModeStore } from '@/stores/trading-mode'

const tradingMode = useTradingModeStore()
const isLive = computed(() => tradingMode.isLive)

const signals = ref<LocalSignal[]>([])
const loading = ref(false)
const lastError = ref('')
const filterStatus = ref<string>('')
const resolvingId = ref('')

/** 请求代次：切模式 / 改筛选时，旧请求慢返回不写入，避免上一口径串进当前视图 */
let generation = 0
/** 裁决确认弹窗是异步的：确认期间若切到实盘，必须取消，不能在实盘态转出模拟建议 */
let modeAtOpen = false
/** 上次成功刷新时间：页面从后台切回时，超过阈值才补拉，避免和 15s 定时器重复请求 */
let lastLoadedAt = 0
const STALE_MS = 5_000

const STATUS_META: Record<string, { label: string; tone: string }> = {
  pending: { label: '待处理', tone: 'var(--kk-text-secondary)' },
  converted: { label: '已转建议', tone: 'var(--kk-color-success, #10b981)' },
  conflict: { label: '冲突待裁决', tone: 'var(--kk-color-danger)' },
  merged: { label: '已合并', tone: 'var(--kk-color-warning, #f59e0b)' },
  rejected: { label: '已拒绝', tone: 'var(--kk-text-muted)' },
  executed: { label: '已成交', tone: 'var(--kk-color-info, #0ea5e9)' },
}

function statusMeta(s: LocalSignalStatus) {
  return STATUS_META[s] ?? { label: String(s), tone: 'var(--kk-text-secondary)' }
}

function errText(e: unknown): string {
  return (e as Error)?.message || String(e)
}

/** 金额统一两位小数；null/undefined 显示「—」，不拿 0 冒充。 */
function money(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return '—'
  return Number(value).toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })
}

function priceOf(row: LocalSignal): number | null {
  const value = row.fill_price ?? row.price_ref
  return value === null || value === undefined || !Number.isFinite(Number(value))
    ? null
    : Number(value)
}

function amountOf(row: LocalSignal): number | null {
  if (row.amount !== null && row.amount !== undefined) return Number(row.amount)
  // 未成交信号没有成交金额；只对已成交的历史信号用参考价反算。
  if (row.conflict_status !== 'executed') return null
  const price = priceOf(row)
  return price === null ? null : price * Number(row.qty || 0)
}

function feeOf(row: LocalSignal): number | null {
  if (row.total_fee !== null && row.total_fee !== undefined) return Number(row.total_fee)
  return null
}

function rateLabel(rate: number | null | undefined): string {
  if (!rate || rate <= 0) return '0'
  const wan = Number(rate) * 10_000
  if (wan >= 0.1) return `万${String(Number(wan.toFixed(4)))}`
  return `十万分之${String(Number((Number(rate) * 100_000).toFixed(4)))}`
}

function feeProfileLabel(row: LocalSignal): string {
  const p = row.fee_profile
  if (!p) return '未记录费率快照'
  return [
    `佣金${rateLabel(p.commission_rate)}（最低 ${money(p.min_commission)} 元）`,
    `印花税${rateLabel(p.stamp_duty_rate)}（卖出）`,
    `过户费${rateLabel(p.transfer_fee_rate)}（双边）`,
  ].join(' · ')
}

function feeSourceLabel(row: LocalSignal): string {
  if (row.fee_source === 'paper') return '模拟盘实扣'
  if (row.fee_source === 'estimated') return '按账户费率估算（未取到券商逐笔费用）'
  return '费用口径未记录'
}

function accountLabel(row: LocalSignal): string {
  if (row.account_name) return row.account_name
  if (row.account_slot) return `账户 ${row.account_slot}`
  return '默认账户'
}

const executedTotals = computed(() => {
  const executed = signals.value.filter((s) => s.conflict_status === 'executed')
  return executed.reduce(
    (acc, row) => {
      acc.amount += amountOf(row) ?? 0
      acc.fee += feeOf(row) ?? 0
      acc.stamp += Number(row.stamp_duty ?? 0)
      return acc
    },
    { amount: 0, fee: 0, stamp: 0 }
  )
})

async function load() {
  const gen = ++generation
  loading.value = true
  lastError.value = ''
  try {
    const res = await listLocalSignals({
      is_paper: !isLive.value,
      ...(filterStatus.value ? { conflict_status: filterStatus.value } : {}),
    })
    if (gen !== generation) return
    signals.value = res.items ?? []
  } catch (e) {
    if (gen !== generation) return
    signals.value = []
    lastError.value = errText(e)
  } finally {
    if (gen === generation) {
      loading.value = false
      lastLoadedAt = Date.now()
    }
  }
}

/** 冲突裁决只对模拟盘开放：实盘信号是成交审计，转建议会把模拟闸门套到实盘上 */
async function resolve(sig: LocalSignal, accept: boolean) {
  if (isLive.value || sig.conflict_status !== 'conflict') {
    ElMessage.warning('实盘信号为成交审计记录，不提供裁决')
    return
  }
  modeAtOpen = isLive.value
  const label = accept ? '接受' : '拒绝'
  try {
    await ElMessageBox.confirm(
      `确认${label}该冲突信号？接受会转成待确认建议，仍需 PIN 二次确认才会下单。`,
      '信号裁决',
      { type: 'warning' }
    )
  } catch {
    return // 用户取消
  }
  // 弹窗期间可能已切到实盘：二次校验，不能在实盘态裁决模拟信号
  if (isLive.value || modeAtOpen !== isLive.value) {
    ElMessage.warning('已切到实盘，取消模拟信号裁决')
    return
  }
  resolvingId.value = sig.id
  try {
    await resolveLocalSignal(sig.id, accept)
    ElMessage.success(`已${label}该信号`)
    void load()
  } catch (e) {
    ElMessage.error(`裁决失败：${errText(e)}`)
  } finally {
    resolvingId.value = ''
  }
}

// 切模式先清掉上一口径的数据再重拉，避免切换瞬间闪出对方的信号
watch(isLive, () => {
  signals.value = []
  lastError.value = ''
  void load()
})

// 筛选项变化时同样要走代次保护
watch(filterStatus, () => {
  void load()
})

/**
 * 页面可见性刷新：浏览器会节流后台标签页的定时器，用户切回来时 15s 轮询可能
 * 已经很久没跑。切回可见且距上次刷新超过 5s 就补一次，数据不过期也不重复请求。
 * 这是比接 SSE/WS 更划算的方案——本机引擎的 WS 推送既不覆盖实盘信号、
 * payload 又缺 is_paper/owner，接了也还得保留轮询兜底。
 */
function onVisibilityChange() {
  if (document.visibilityState === 'visible' && !loading.value && Date.now() - lastLoadedAt > STALE_MS) {
    void load()
  }
}

let timer: number | null = null
onMounted(() => {
  void load()
  timer = window.setInterval(() => {
    if (!loading.value) void load()
  }, 15_000)
  document.addEventListener('visibilitychange', onVisibilityChange)
})
onUnmounted(() => {
  generation++
  if (timer) window.clearInterval(timer)
  document.removeEventListener('visibilitychange', onVisibilityChange)
})
</script>

<template>
  <div class="sig-page">
    <header class="sig-head">
      <div>
        <h2>策略信号台账</h2>
        <p class="sig-sub">
          {{ isLive
            ? '实盘信号由运行实例自动成交后写入，仅作审计，不提供裁决。'
            : '策略信号先做冲突检测：无冲突自动转建议，同向合并，反向冲突由你裁决。' }}
        </p>
      </div>
      <div class="sig-actions">
        <el-select
          v-model="filterStatus"
          size="small"
          placeholder="全部状态"
          clearable
          class="sig-select"
        >
          <el-option
            label="待处理 pending"
            value="pending"
          />
          <el-option
            label="已转建议 converted"
            value="converted"
          />
          <el-option
            label="冲突 conflict"
            value="conflict"
          />
          <el-option
            label="已合并 merged"
            value="merged"
          />
          <el-option
            label="已拒绝 rejected"
            value="rejected"
          />
          <el-option
            label="已成交 executed"
            value="executed"
          />
        </el-select>
        <el-button
          size="small"
          :loading="loading"
          @click="load"
        >
          刷新
        </el-button>
      </div>
    </header>

    <div class="sig-scope">
      <span class="sig-scope-badge">{{ isLive ? '实盘 · 只读审计' : '模拟盘 · 可裁决' }}</span>
      <span class="sig-scope-note">本机数据 · 未同步服务端 · 每 15 秒刷新</span>
      <span v-if="signals.length" class="sig-summary">
        已成交 {{ money(executedTotals.amount) }} 元
        · 费用 {{ money(executedTotals.fee) }} 元
        · 其中印花税 {{ money(executedTotals.stamp) }} 元
      </span>
    </div>

    <el-alert
      v-if="lastError"
      type="warning"
      :closable="false"
      show-icon
      :title="lastError"
      class="sig-error"
    />

    <StateBlock
      v-else-if="!loading && signals.length === 0"
      type="empty"
      :title="isLive ? '暂无实盘信号' : '暂无模拟盘信号'"
      :description="isLive
        ? '实盘实例成交后才写入审计信号，未成交或无实盘运行时为空。'
        : '策略运行产生信号后会出现在这里；无冲突的信号会自动转成待确认建议。'"
    />

    <el-table
      v-else
      v-loading="loading"
      :data="signals"
      size="small"
      class="sig-table"
    >
      <el-table-column type="expand" width="30">
        <template #default="{ row }">
          <div class="sig-fee-detail">
            <div class="sig-fee-grid">
              <div><span>佣金</span><b>{{ money(row.commission) }}</b></div>
              <div><span>印花税</span><b>{{ money(row.stamp_duty) }}</b></div>
              <div><span>过户费</span><b>{{ money(row.transfer_fee) }}</b></div>
              <div><span>费用合计</span><b>{{ money(row.total_fee) }}</b></div>
              <div><span>成交金额</span><b>{{ money(amountOf(row as LocalSignal)) }}</b></div>
            </div>
            <p class="sig-fee-note">
              费率快照：{{ feeProfileLabel(row as LocalSignal) }}
              <span class="sig-fee-source">· {{ feeSourceLabel(row as LocalSignal) }}</span>
            </p>
          </div>
        </template>
      </el-table-column>
      <el-table-column
        prop="created_at"
        label="时间"
        width="150"
      />
      <el-table-column
        prop="strategy_id"
        label="策略"
        min-width="120"
        show-overflow-tooltip
      />
      <el-table-column
        prop="symbol"
        label="标的"
        width="100"
      />
      <el-table-column
        label="方向"
        width="64"
      >
        <template #default="{ row }">
          <span :class="row.side === 'buy' ? 'sig-up' : 'sig-down'">
            {{ row.side === 'buy' ? '买' : row.side === 'sell' ? '卖' : row.side }}
          </span>
        </template>
      </el-table-column>
      <el-table-column
        label="价格"
        width="92"
        align="right"
      >
        <template #default="{ row }">
          <span>{{ money(priceOf(row as LocalSignal)) }}</span>
          <span class="sig-price-note">
            {{ row.conflict_status === 'executed' ? '成交' : '参考' }}
          </span>
        </template>
      </el-table-column>
      <el-table-column
        prop="qty"
        label="数量"
        width="72"
        align="right"
      />
      <el-table-column
        label="成交金额"
        width="112"
        align="right"
      >
        <template #default="{ row }">{{ money(amountOf(row as LocalSignal)) }}</template>
      </el-table-column>
      <el-table-column
        label="费用"
        width="96"
        align="right"
      >
        <template #default="{ row }">
          <el-tooltip
            placement="top"
            :content="`佣金 ${money(row.commission)} · 印花税 ${money(row.stamp_duty)} · 过户费 ${money(row.transfer_fee)}`"
          >
            <span class="sig-fee-total">{{ money(feeOf(row as LocalSignal)) }}</span>
          </el-tooltip>
        </template>
      </el-table-column>
      <el-table-column
        label="账户"
        width="108"
        show-overflow-tooltip
      >
        <template #default="{ row }">
          <el-tooltip placement="top" :content="feeProfileLabel(row as LocalSignal)">
            <span>{{ accountLabel(row as LocalSignal) }}</span>
          </el-tooltip>
        </template>
      </el-table-column>
      <el-table-column
        label="状态"
        width="110"
      >
        <template #default="{ row }">
          <span :style="{ color: statusMeta(row.conflict_status).tone, fontWeight: 600 }">
            {{ statusMeta(row.conflict_status).label }}
          </span>
        </template>
      </el-table-column>
      <el-table-column
        label="关联建议"
        min-width="130"
        show-overflow-tooltip
      >
        <template #default="{ row }">
          {{ row.advice_id || '—' }}
        </template>
      </el-table-column>
      <el-table-column
        label="操作"
        width="140"
        fixed="right"
      >
        <template #default="{ row }">
          <template v-if="!isLive && row.conflict_status === 'conflict'">
            <el-button
              size="small"
              type="success"
              :loading="resolvingId === row.id"
              @click="resolve(row as LocalSignal, true)"
            >
              接受
            </el-button>
            <el-button
              size="small"
              type="danger"
              :loading="resolvingId === row.id"
              @click="resolve(row as LocalSignal, false)"
            >
              拒绝
            </el-button>
          </template>
          <span
            v-else
            class="sig-muted"
          >—</span>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<style scoped lang="scss">
.sig-page {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  padding: 14px 16px;
  overflow: auto;
  gap: 10px;
}

.sig-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex: 0 0 auto;

  h2 { margin: 0; font-size: var(--kk-font-size-lg); font-weight: 600; }
}

.sig-sub {
  margin: 4px 0 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.sig-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.sig-select { width: 150px; }

.sig-scope {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 0 0 auto;
}

.sig-scope-badge {
  display: inline-block;
  padding: 2px 8px;
  border: 1px solid var(--kk-border-light, var(--kk-border));
  border-radius: var(--kk-radius-sm);
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-secondary);
}

.sig-scope-note {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}

.sig-error { flex: 0 0 auto; }

.sig-table {
  flex: 1;
  min-height: 120px;
}

.sig-summary {
  margin-left: auto;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
  white-space: nowrap;
}

.sig-price-note {
  margin-left: 3px;
  font-size: var(--kk-font-size-2xs);
  color: var(--kk-text-muted);
}

.sig-fee-total {
  border-bottom: 1px dashed var(--kk-border-light, var(--kk-border));
  cursor: help;
}

.sig-fee-detail {
  padding: 8px 18px 10px;
  background: var(--kk-bg-hover);
}

.sig-fee-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 22px;

  div {
    display: flex;
    align-items: baseline;
    gap: 6px;
    font-size: var(--kk-font-size-sm);
  }

  span { color: var(--kk-text-muted); }
  b { font-weight: 600; }
}

.sig-fee-note {
  margin: 6px 0 0;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}

.sig-fee-source { margin-left: 4px; }

.sig-up { color: var(--kk-finance-up, var(--kk-color-danger)); font-weight: 600; }
.sig-down { color: var(--kk-finance-down, var(--kk-color-success)); font-weight: 600; }
.sig-muted { color: var(--kk-text-muted); }
</style>
