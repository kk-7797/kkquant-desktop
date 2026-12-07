<script setup lang="ts">
// 本机风控 + 强制平仓：规则口径对齐 Vue 端系统级兜底平仓。
// 兑换门槛已于 2026-11-20 取消：引擎每 30 秒扫描模拟盘持仓，也可手动全部强平。
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  forceCloseLocalRisk,
  getLocalRiskControl,
  updateLocalRiskControl,
  type LocalRiskEvent,
  type LocalRiskLivePosition,
  type LocalRiskRule,
  type LocalRiskStatus
} from '@/api/modules/local'
import { useTradingModeStore } from '@/stores/trading-mode'
import StateBlock from '@/components/common/StateBlock.vue'

// 本页在模拟盘承载手动强平与规则编辑；实盘态只读展示"后台兜底守护的实盘持仓"。
// 实盘自动兜底平仓由引擎后台扫描执行（不以本页按钮为入口），这里再做一道守卫，
// 杜绝"实盘页面平模拟仓"的口径错位。
const tradingMode = useTradingModeStore()

const status = ref<LocalRiskStatus | null>(null)
const loading = ref(false)
const saving = ref(false)
const savingLive = ref(false)
const lastError = ref('')
const closing = ref(false)

const positions = computed(() => status.value?.positions ?? [])
const livePositions = computed<LocalRiskLivePosition[]>(
  () => status.value?.livePositions ?? []
)
const liveEnabled = computed(() => Boolean(status.value?.liveEnabled))
const rules = computed(() => status.value?.rules ?? [])
const events = computed(() => status.value?.events ?? [])
const enabled = computed({
  get: () => Boolean(status.value?.enabled),
  set: (v: boolean) => {
    if (status.value) status.value.enabled = v
  }
})

async function load() {
  // 实盘态也要读状态，但只展示 livePositions（后台兜底守护的实盘持仓）；
  // 模拟盘 positions/rules/手动强平入口一律不渲染，避免口径错位。
  loading.value = true
  lastError.value = ''
  try {
    status.value = await getLocalRiskControl()
  } catch (e) {
    lastError.value = (e as Error)?.message || '读取风控状态失败，先确认本机引擎已启动'
  } finally {
    loading.value = false
  }
}

function paramKey(type: string): string {
  if (type === 'STOP_LOSS') return 'stop_loss_pct'
  if (type === 'MAX_LOSS_AMOUNT') return 'max_loss_amount'
  if (type === 'TAKE_PROFIT') return 'take_profit_pct'
  if (type === 'MAX_HOLDING_TIME') return 'max_holding_minutes'
  if (type === 'TRAILING_STOP') return 'trailing_pct'
  return 'eod_close_time'
}

/** 百分比参数按当前值格式化：0.2 → 20%，避免三项都显示"0.08 = 8%"的误导说明 */
function fmtPct(v: number): string {
  return `${Number((v * 100).toFixed(2))}%`
}

function paramHint(type: string, value?: number): string {
  if (type === 'STOP_LOSS' || type === 'TAKE_PROFIT' || type === 'TRAILING_STOP') {
    const n = Number(value ?? 0)
    return n > 0 ? `当前 ${fmtPct(n)}（小数 ${n}）` : '小数：0.08 = 8%'
  }
  if (type === 'MAX_LOSS_AMOUNT') return '元'
  if (type === 'MAX_HOLDING_TIME') return '分钟'
  return 'HH:mm'
}

function numericParam(rule: LocalRiskRule): number {
  const raw = rule.params[paramKey(rule.type)]
  return typeof raw === 'number' ? raw : Number(raw) || 0
}

function textParam(rule: LocalRiskRule): string {
  return String(rule.params[paramKey(rule.type)] ?? '')
}

async function saveRules() {
  if (!status.value) return
  saving.value = true
  try {
    await updateLocalRiskControl({
      enabled: status.value.enabled,
      rules: rules.value.map((r) => ({
        type: r.type,
        enabled: r.enabled,
        params: r.params,
        priority: r.priority,
        scope: r.scope
      }))
    })
    ElMessage.success('风控设置已保存')
  } catch (e) {
    ElMessage.error((e as Error)?.message || '保存失败')
    await load()
  } finally {
    saving.value = false
  }
}

async function setParam(rule: LocalRiskRule, value: number | string) {
  rule.params[paramKey(rule.type)] = value
  await saveRules()
}

async function toggleEnabled(value: boolean) {
  if (!status.value) return
  status.value.enabled = value
  await saveRules()
}

/** 实盘兜底是独立开关：只提交它，不连带改模拟盘规则 */
async function toggleLiveFallback(value: boolean) {
  if (!status.value) return
  status.value.liveEnabled = value
  savingLive.value = true
  try {
    const r = await updateLocalRiskControl({ liveEnabled: value })
    status.value.liveEnabled = r.liveEnabled ?? value
    ElMessage.success(value ? '已开启实盘兜底强平' : '已关闭实盘兜底强平')
  } catch (e) {
    status.value.liveEnabled = !value
    ElMessage.error((e as Error)?.message || '切换实盘兜底失败')
  } finally {
    savingLive.value = false
  }
}

async function confirmForceClose() {
  // 安全闸：强平走的是本机模拟引擎（forceCloseLocalRisk），实盘态下即使按钮被
  // 误触/旧定时器调用也不能执行，否则顶部"真实资金"警示与实际动作自相矛盾。
  if (tradingMode.isLive) {
    ElMessage.warning('手动全平只作用于模拟盘；实盘兜底强平在后台执行，也可到券商端操作')
    return
  }
  // B15：实盘全平要求输入式确认，并展示将影响的标的与金额（口径按成本价估算）
  const affected = status.value?.positions.length ?? 0
  const amount = (status.value?.positions ?? []).reduce(
    (sum, p) => sum + (p.qty ?? 0) * (p.avgCost ?? 0), 0
  )
  let input = ''
  try {
    const { value } = await ElMessageBox.prompt(
      `本次将按最新价卖出全部可卖持仓：共 ${affected} 只标的，成本金额约 ¥${amount.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}。此操作立即生效且不可撤销。\n请输入「全平」确认：`,
      '手动全部强平？',
      {
        type: 'warning',
        inputPlaceholder: '输入「全平」',
        confirmButtonText: '全部强平',
        cancelButtonText: '取消',
        confirmButtonClass: 'el-button--danger',
        inputValidator: (v: string | null) => (v?.trim() === '全平' ? true : '请输入「全平」两个字确认')
      }
    )
    input = value
  } catch {
    return
  }
  if (input?.trim() !== '全平') return
  // 二次检查：确认弹窗是异步的，用户可能在弹窗期间切到实盘。此刻再放行就等于
  // 在实盘视图里平了模拟仓——必须与入口那道闸同样严格。
  if (tradingMode.isLive) {
    ElMessage.warning('已切到实盘，本机强平已取消；实盘持仓请到券商端操作')
    return
  }
  closing.value = true
  try {
    const r = await forceCloseLocalRisk()
    status.value = r.status
    const n = r.closed.length
    if (n) {
      ElMessage.success(`已强平 ${n} 只标的`)
    } else {
      ElMessage.info(r.skipped[0]?.reason || '当前没有可平仓的持仓')
    }
  } catch (e) {
    ElMessage.error((e as Error)?.message || '强平失败')
  } finally {
    closing.value = false
  }
}

function eventType(ev: LocalRiskEvent): 'success' | 'danger' | 'warning' {
  if (!ev.ok) return 'warning'
  return ev.rule === 'MANUAL' ? 'danger' : 'success'
}

function eventRule(ev: LocalRiskEvent): string {
  if (ev.rule === 'MANUAL') return '手动强平'
  return rules.value.find((r) => r.type === ev.rule)?.name || ev.rule
}

/** el-table 插槽的 row 是 DefaultRow，入口处统一收窄 */
function asEvent(row: unknown): LocalRiskEvent {
  return row as LocalRiskEvent
}

let timer: number | undefined

onMounted(() => {
  void load()
  timer = window.setInterval(() => {
    // 自动风控开启时后台才会扫描，两种模式都需要刷新（实盘态刷新的是守护持仓）
    if (enabled.value) void load()
  }, 15_000)
})

// 模式切换：两种模式都要重新读状态（实盘态只展示 livePositions）
watch(() => tradingMode.isLive, () => {
  void load()
})

onUnmounted(() => {
  if (timer) window.clearInterval(timer)
})
</script>

<template>
  <div class="risk-page">
    <!-- 实盘态：手动全平只作用于模拟盘账本；实盘由后台兜底扫描按规则自动平仓 -->
    <template v-if="tradingMode.isLive">
      <div class="head">
        <div>
          <h2>风控强平</h2>
          <p class="sub">手动强平仅作用于模拟盘；实盘由后台兜底按运行实例成本价自动执行</p>
        </div>
        <div class="head-actions">
          <el-button size="small" :loading="loading" @click="load">刷新</el-button>
        </div>
      </div>

      <el-alert
        v-if="lastError"
        type="warning"
        :closable="false"
        show-icon
        :title="lastError"
        class="note"
      />

      <section class="panel">
        <div class="panel-head">
          <span class="panel-title">实盘兜底守护（{{ livePositions.length }}）</span>
          <el-switch
            :model-value="liveEnabled"
            :loading="savingLive"
            @change="(v: string | number | boolean) => toggleLiveFallback(Boolean(v))"
          />
          <span class="switch-state" :class="{ on: liveEnabled }">
            {{ liveEnabled ? '自动兜底已开启' : '自动兜底已关闭' }}
          </span>
          <span class="panel-note">
            {{ !liveEnabled
              ? '后台不会自动平实盘仓位，仅运行实例 tick 内止损止盈'
              : (enabled ? '命中规则由后台自动卖出实盘持仓' : '总开关未开：后台仍不会自动卖出') }}
          </span>
        </div>
        <el-table :data="livePositions" size="small">
          <template #empty>
            <StateBlock
              type="empty"
              title="当前没有实盘持仓"
              description="实盘运行实例有持仓后，这里显示后台兜底守护的标的、成本与浮动盈亏"
            />
          </template>
          <el-table-column prop="symbol" label="标的" width="110" />
          <el-table-column prop="channel" label="通道" width="90" />
          <el-table-column prop="qty" label="持仓" width="80" />
          <el-table-column label="成本 / 最新" min-width="140">
            <template #default="{ row }">
              {{ row.costMissing ? '缺少成本' : row.avgCost.toFixed(2) }} /
              {{ row.lastPrice ? row.lastPrice.toFixed(2) : '—' }}
            </template>
          </el-table-column>
          <el-table-column label="浮动盈亏" min-width="140">
            <template #default="{ row }">
              <span v-if="row.costMissing" class="muted">成本缺失，只告警不平仓</span>
              <span v-else :class="row.pnl >= 0 ? 'up' : 'down'">
                {{ row.pnl >= 0 ? '+' : '' }}{{ row.pnl.toFixed(2) }}（{{ row.pnlPct.toFixed(2) }}%）
              </span>
            </template>
          </el-table-column>
        </el-table>
      </section>

      <div class="panel">
        <StateBlock
          type="info"
          size="large"
          title="实盘持仓请到券商端强平"
          description="本页不提供实盘一键全平：手动按钮只扫描模拟盘成交持仓，不会触及真实资金。实盘运行实例的止损/止盈由本机风控后台兜底执行（成本缺失时只告警）；需要一次清空真实仓位时请在券商端操作。"
        />
      </div>
    </template>

    <template v-else>
    <div class="head">
      <div>
        <h2>风控强平</h2>
        <p class="sub">系统级兜底平仓：硬止损与最大亏损默认开启，命中后用最新价卖出可卖持仓。</p>
      </div>
      <div class="head-actions">
        <el-button size="small" :loading="loading" @click="load">刷新</el-button>
        <el-button
          size="small"
          type="danger"
          plain
          :loading="closing"
          @click="confirmForceClose"
        >
          全部强平
        </el-button>
      </div>
    </div>

    <el-alert
      v-if="lastError"
      type="warning"
      :closable="false"
      show-icon
      :title="lastError"
      class="note"
    />

    <section class="panel">
      <div class="panel-head">
          <span class="panel-title">总开关</span>
          <el-switch
            :model-value="enabled"
            :loading="saving"
            @change="(v: string | number | boolean) => toggleEnabled(Boolean(v))"
          />
          <span class="switch-state" :class="{ on: enabled }">
            {{ enabled ? '自动风控已开启' : '自动风控已关闭' }}
          </span>
          <span class="panel-note">
            {{ status?.trading ? '当前在交易时段，引擎每 30 秒扫描一次' : '当前非交易时段，引擎不扫描' }}
          </span>
        </div>
        <div class="rule-table">
          <div class="rule-row rule-head">
            <span>规则</span>
            <span>启用</span>
            <span>阈值</span>
            <span>说明</span>
          </div>
          <div v-for="r in rules" :key="r.type" class="rule-row">
            <span class="rule-name">{{ r.name }}</span>
            <el-switch
              v-model="r.enabled"
              size="small"
              :disabled="saving"
              @change="saveRules"
            />
            <span>
              <el-input-number
                v-if="r.type !== 'EOD_CLOSE'"
                :model-value="numericParam(r)"
                :min="0"
                :step="r.type === 'MAX_LOSS_AMOUNT' ? 100 : 0.01"
                :precision="r.type === 'MAX_LOSS_AMOUNT' || r.type === 'MAX_HOLDING_TIME' ? 0 : 2"
                size="small"
                controls-position="right"
                style="width: 130px"
                @change="(v: number | undefined) => setParam(r, v ?? 0)"
              />
              <el-input
                v-else
                :model-value="textParam(r)"
                size="small"
                style="width: 90px"
                @change="(v: string) => setParam(r, v || '14:55')"
              />
              <span class="unit">{{ paramHint(r.type, numericParam(r)) }}</span>
            </span>
            <span class="rule-desc">{{ r.scope === 'SYSTEM' ? '系统级' : '单标的' }}</span>
          </div>
        </div>
      </section>

      <section class="panel">
        <div class="panel-head">
          <span class="panel-title">模拟盘持仓（{{ positions.length }}）</span>
          <span class="panel-note">{{ status?.liveNote }}</span>
        </div>
        <el-table :data="positions" size="small">
          <template #empty>
            <StateBlock
              type="empty"
              title="当前没有模拟盘持仓"
              description="持仓来自策略运行的模拟成交；有持仓后这里会显示浮盈亏与是否触发风控"
            />
          </template>
          <el-table-column prop="symbol" label="标的" width="100" />
          <el-table-column prop="qty" label="持仓" width="80" />
          <el-table-column prop="available" label="可卖" width="80" />
          <el-table-column label="成本 / 最新" min-width="130">
            <template #default="{ row }">
              {{ row.avgCost.toFixed(2) }} / {{ row.lastPrice.toFixed(2) }}
            </template>
          </el-table-column>
          <el-table-column label="浮动盈亏" min-width="130">
            <template #default="{ row }">
              <span :class="row.pnl >= 0 ? 'up' : 'down'">
                {{ row.pnl >= 0 ? '+' : '' }}{{ row.pnl.toFixed(2) }}（{{ row.pnlPct.toFixed(2) }}%）
              </span>
            </template>
          </el-table-column>
          <el-table-column label="价格来源" width="90">
            <template #default="{ row }">
              {{ row.priceSource === 'market' ? '行情' : '成本价' }}
            </template>
          </el-table-column>
        </el-table>
      </section>

      <section class="panel">
        <div class="panel-head">
          <span class="panel-title">风控事件（{{ events.length }}）</span>
          <span class="panel-note">自动命中与手动强平都会记录，T+1 不可卖也会说明</span>
        </div>
        <el-table :data="events" size="small">
          <template #empty>
            <StateBlock type="empty" title="还没有风控事件" description="开启自动风控后，命中规则或手动强平会写入这里" />
          </template>
          <el-table-column prop="ts" label="时间" width="160">
            <template #default="{ row }">{{ String(row.ts).replace('T', ' ').slice(0, 19) }}</template>
          </el-table-column>
          <el-table-column label="类型" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="eventType(asEvent(row))" effect="plain">{{ eventRule(asEvent(row)) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="symbol" label="标的" width="100" />
          <el-table-column label="数量 / 价格" width="130">
            <template #default="{ row }">
              {{ row.qty || '—' }} / {{ row.price ? row.price.toFixed(2) : '—' }}
            </template>
          </el-table-column>
          <el-table-column prop="reason" label="原因" min-width="240" show-overflow-tooltip />
        </el-table>
      </section>
    </template>
  </div>
</template>

<style scoped lang="scss">
.risk-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 14px;
  height: 100%;
  overflow: auto;
}

.head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;

  h2 {
    margin: 0 0 4px;
    font-size: var(--kk-font-size-xl);
  }

  .sub {
    margin: 0;
    color: var(--el-text-color-secondary);
    font-size: var(--kk-font-size-sm);
  }
}

.head-actions {
  display: flex;
  gap: 8px;
}

.note {
  margin-bottom: 4px;
}

.lock-panel {
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-lg);
  padding: 20px;
}

.panel {
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-lg);
  padding: 12px 14px;
}

.panel-head {
  display: flex;
  align-items: center;
  gap: 12px;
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

/* 开关状态用单行文字表达：原来 active/inactive 两段同时显示，关闭时也能看到"已开启" */
.switch-state {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);

  &.on {
    color: var(--kk-color-success, #12b76a);
  }
}

.rule-table {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.rule-row {
  display: grid;
  grid-template-columns: 120px 70px 230px 1fr;
  align-items: center;
  gap: 10px;
  padding: 7px 8px;
  border-radius: var(--kk-radius-md);
  background: var(--kk-bg-card-hover);
  font-size: var(--kk-font-size-sm);

  &.rule-head {
    background: transparent;
    color: var(--kk-text-faint);
    font-size: var(--kk-font-size-xs);
  }
}

.rule-name {
  font-weight: 600;
  color: var(--kk-text-primary);
}

.rule-desc {
  color: var(--kk-text-faint);
}

.unit {
  margin-left: 6px;
  color: var(--kk-text-faint);
  font-size: var(--kk-font-size-xs);
}

.up {
  color: var(--kk-finance-up);
}

.down {
  color: var(--kk-finance-down);
}

.muted {
  color: var(--kk-text-faint);
  font-size: var(--kk-font-size-xs);
}
</style>
