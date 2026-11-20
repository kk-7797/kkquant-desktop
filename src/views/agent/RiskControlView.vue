<script setup lang="ts">
// 本机风控 + 强制平仓：规则口径对齐 Vue 端系统级兜底平仓。
// 未打赏解锁时只展示锁定卡；解锁后由引擎每 30 秒扫描模拟盘持仓，也可手动全部强平。
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  forceCloseLocalRisk,
  getLocalRiskControl,
  updateLocalRiskControl,
  type LocalRiskEvent,
  type LocalRiskRule,
  type LocalRiskStatus
} from '@/api/modules/local'
import RewardUnlockDialog from '@/components/business/RewardUnlockDialog.vue'
import StateBlock from '@/components/common/StateBlock.vue'

const status = ref<LocalRiskStatus | null>(null)
const loading = ref(false)
const saving = ref(false)
const lastError = ref('')
const rewardDialogVisible = ref(false)
const closing = ref(false)

const unlocked = computed(() => Boolean(status.value?.unlocked))
const positions = computed(() => status.value?.positions ?? [])
const rules = computed(() => status.value?.rules ?? [])
const events = computed(() => status.value?.events ?? [])
const enabled = computed({
  get: () => Boolean(status.value?.enabled),
  set: (v: boolean) => {
    if (status.value) status.value.enabled = v
  }
})

async function load() {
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

function paramHint(type: string): string {
  if (type === 'STOP_LOSS' || type === 'TAKE_PROFIT' || type === 'TRAILING_STOP') {
    return '小数：0.08 = 8%'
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

async function confirmForceClose() {
  // B15：实盘全平要求输入式确认，并展示将影响的标的与金额（口径按成本价估算）
  const affected = status.value?.positions.length ?? 0
  const amount = (status.value?.positions ?? []).reduce(
    (sum, p) => sum + (p.qty ?? 0) * (p.avgCost ?? 0), 0
  )
  let input = ''
  try {
    const { value } = await ElMessageBox.prompt(
      `本次将按最新价卖出全部可卖持仓：共 ${affected} 只标的，成本金额约 ¥${amount.toLocaleString('zh-CN', { maximumFractionDigits: 2 })}。此操作立即生效且不可撤销。\n请输入「全平」确认：`,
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
    if (unlocked.value && enabled.value) void load()
  }, 15_000)
})

onUnmounted(() => {
  if (timer) window.clearInterval(timer)
})
</script>

<template>
  <div class="risk-page">
    <div class="head">
      <div>
        <h2>风控强平</h2>
        <p class="sub">系统级兜底平仓：硬止损与最大亏损默认开启，命中后用最新价卖出可卖持仓。</p>
      </div>
      <div class="head-actions">
        <el-button size="small" :loading="loading" @click="load">刷新</el-button>
        <el-button
          v-if="unlocked"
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

    <section v-if="!unlocked" class="lock-panel">
      <StateBlock
        type="degraded"
        title="风控强平需打赏解锁"
        description="打赏后会获得兑换码；输入兑换码即可开启自动风控与手动强平。"
        action-text="输入兑换码解锁"
        action-type="primary"
        @action="rewardDialogVisible = true"
      />
    </section>

    <template v-else>
      <section class="panel">
        <div class="panel-head">
          <span class="panel-title">总开关</span>
          <el-switch
            :model-value="enabled"
            :loading="saving"
            active-text="自动风控已开启"
            inactive-text="自动风控已关闭"
            @change="(v: string | number | boolean) => toggleEnabled(Boolean(v))"
          />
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
              <span class="unit">{{ paramHint(r.type) }}</span>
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

    <RewardUnlockDialog
      v-model="rewardDialogVisible"
      feature="risk_control"
      @unlocked="load"
    />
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
    font-size: 18px;
  }

  .sub {
    margin: 0;
    color: var(--el-text-color-secondary);
    font-size: 12px;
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
  font-size: 13px;
  font-weight: 600;
  color: var(--kk-text-primary);
}

.panel-note {
  font-size: 11px;
  color: var(--kk-text-faint);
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
  font-size: 12px;

  &.rule-head {
    background: transparent;
    color: var(--kk-text-faint);
    font-size: 11px;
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
  font-size: 11px;
}

.up {
  color: var(--kk-finance-up);
}

.down {
  color: var(--kk-finance-down);
}
</style>
