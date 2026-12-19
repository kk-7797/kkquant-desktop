<!--
  告警中心（W4-1）：三档分流。
  P0 打断——置顶、未确认时用红色横幅拦住视线；
  P1 进中心——正常列表；
  P2 进简报——折成一行行的简报，不占注意力。

  一条产品纪律：告警的"空"与"读不到"必须分开。读不到就报错，不能显示"暂无告警"。
-->
<template>
  <div class="ac-page">
    <header class="ac-head">
      <div>
        <h2>告警中心 <span class="ac-count mono">{{ unackedCount }} 个事件未确认</span></h2>
        <p class="ac-sub">
          P0 立即处理、P1 留在中心、P2 只进简报。巡检引擎每 30 秒评估一次规则；同一规则（rule_id + 标的 + 级别）的重复触发已折叠为一个事件<template v-if="rawCount > rows.length">（折叠前共 {{ rawCount }} 条记录）</template>。
        </p>
      </div>
      <div class="ac-head-actions">
        <button
          v-if="unackedCount > 0"
          class="ac-bulk-ack"
          type="button"
          :disabled="bulkAcking"
          @click="ackAll"
        >
          {{ bulkAcking ? '归档中…' : `归档 ${unackedCount} 个未确认` }}
        </button>
        <button class="ac-refresh" type="button" :disabled="loading" @click="load">
          {{ loading ? '读取中…' : '刷新' }}
        </button>
      </div>
    </header>

    <p v-if="notifyHint" class="ac-notify" :class="notifyTone">
      {{ notifyHint }}
    </p>

    <div v-if="error" class="ac-error">
      <strong>读取告警失败</strong>
      <span>{{ error }}</span>
      <button type="button" class="ac-retry" @click="load">重试</button>
    </div>

    <div class="ac-tiers">
      <button
        v-for="tier in tiers"
        :key="tier.level"
        class="ac-tier"
        :class="{ active: filter === tier.level }"
        type="button"
        @click="filter = tier.level"
      >
        <span class="ac-tier-label" :class="`lv-${tier.level.toLowerCase()}`">{{ tier.label }}</span>
        <span class="ac-tier-count mono">{{ tier.count }}</span>
      </button>
      <label class="ac-acked">
        <input v-model="onlyUnacked" type="checkbox" />
        只看未确认
      </label>
    </div>

    <div v-if="!loading && !error && !visibleRows.length" class="ac-empty">
      <template v-if="onlyUnacked">没有未确认告警——历史记录仍在，取消勾选「只看未确认」可回看。</template>
      <template v-else>{{ filter === 'ALL' ? '还没有任何告警记录。' : `${tierLabel(filter)} 档没有符合条件的告警。` }}</template>
    </div>

    <ul v-if="visibleRows.length" class="ac-list">
      <li
        v-for="row in visibleRows"
        :key="row.id"
        class="ac-row"
        :class="[`lv-${row.level.toLowerCase()}`, { acked: row.ack_at }]"
      >
        <div class="ac-row-main">
          <span class="ac-badge" :class="`lv-${row.level.toLowerCase()}`">{{ row.level }}</span>
          <span class="ac-msg">{{ row.message }}</span>
        </div>
        <div class="ac-row-meta">
          <span class="mono">{{ clock(row.latest_triggered_at || row.triggered_at) }}</span>
          <span v-if="row.symbol" class="mono">{{ row.symbol }}</span>
          <span class="ac-rule">{{ row.rule_id }}</span>
          <span v-if="repeatText(row)" class="ac-repeat">{{ repeatText(row) }}</span>
          <span v-if="row.ack_at" class="ac-acked-tag">已确认 {{ clock(row.ack_at) }}</span>
        </div>
        <div class="ac-row-actions">
          <button
            v-if="!row.ack_at"
            class="ac-ack"
            type="button"
            @click="ack(row)"
          >
            确认处理
          </button>
          <button
            class="ac-why-btn"
            type="button"
            :disabled="whyLoading === row.id"
            @click="toggleWhy(row.id)"
          >
            {{ whyOpen === row.id ? '收起原因' : '为什么推给我' }}
          </button>
        </div>

        <!-- W6-3：一条推送必须能回答"为什么推给我"；解释拿不到就直说 -->
        <div v-if="whyOpen === row.id" class="ac-why">
          <div v-if="whyLoading === row.id" class="ac-why-loading">
            正在取这条告警的推送原因…
          </div>
          <div v-else-if="whyError" class="ac-why-error">
            解释拿不到：{{ whyError }}
          </div>
          <template v-else-if="why">
            <p class="ac-why-summary">
              {{ why.summary }}
            </p>
            <p v-if="!why.rule_exists" class="ac-why-warn">
              规则 {{ why.rule_id }} 已不存在，阈值无法追溯——这里只还原当时的触发值。
            </p>
            <dl class="ac-why-trace">
              <template
                v-for="step in why.trace"
                :key="step.step"
              >
                <dt>{{ step.step }}</dt>
                <dd>{{ step.detail }}</dd>
              </template>
            </dl>
            <p v-if="why.values.length" class="ac-why-values mono">
              <span
                v-for="v in why.values"
                :key="v.key"
              >{{ v.label }} {{ v.value }}</span>
            </p>
          </template>
        </div>
      </li>
    </ul>

    <p v-if="digest.length" class="ac-digest">
      <span class="ac-digest-title">P2 简报</span>
      {{ digest.map((d) => `${clock(d.triggered_at)} ${d.message}`).join('；') }}
    </p>

    <!-- 告警规则（2026-11-18 W2 接线）：后端 /api/alerts/rules CRUD 已实现。
         读不到报错、空就是空，与上方告警列表同一纪律，不编造规则。 -->
    <section class="ac-rules">
      <button class="ac-rules-toggle" type="button" @click="toggleRules">
        {{ rulesOpen ? '收起' : '展开' }}告警规则（{{ ruleCount }}）
      </button>
      <p v-if="rulesError" class="ac-rules-error">读取规则失败：{{ rulesError }}</p>
      <template v-if="rulesOpen && !rulesError">
        <p v-if="!ruleRows.length" class="ac-rules-empty">当前没有配置任何告警规则。</p>
        <ul v-else class="ac-rules-list">
          <li v-for="rule in ruleRows" :key="String(rule.id ?? rule.rule_id ?? '')" class="ac-rules-row">
            <span class="ac-rules-name">{{ rule.name ?? rule.id ?? rule.rule_id }}</span>
            <span class="ac-rules-meta">
              {{ rule.enabled === false ? '已停用' : '启用中' }}
              <template v-if="rule.level"> · {{ rule.level }}</template>
              <template v-if="rule.metric"> · {{ rule.metric }}</template>
            </span>
          </li>
        </ul>
      </template>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  ackAllLocalAlerts,
  ackLocalAlert,
  ackLocalAlertGroup,
  getLocalAlertWhy,
  listAlertRules,
  listLocalAlerts,
  type LocalAlert,
  type LocalAlertWhy,
} from '@/api/modules/local'
import { ElMessage, ElMessageBox } from 'element-plus'
import { notifyDesktop } from '@/utils/desktop-notify'

const rows = ref<LocalAlert[]>([])
/** 折叠前的原始记录条数：同一规则巡检一次写一条，原始数会远大于事件数 */
const rawCount = ref(0)
const loading = ref(false)
/** 批量归档进行中：避免连点造成重复请求 */
const bulkAcking = ref(false)
const error = ref('')
/** W6-3：展开"为什么推给我"的那一行，以及它的解释/错误 */
const whyOpen = ref<string | null>(null)
const whyLoading = ref<string | null>(null)
const whyError = ref('')
const why = ref<LocalAlertWhy | null>(null)
type TierLevel = 'ALL' | 'P0' | 'P1' | 'P2'
const filter = ref<TierLevel>('ALL')
const onlyUnacked = ref(true)
const notifyHint = ref('')
const notifyTone = ref('')

// 告警规则面板（W2 接线）：默认收起，展开时才加载；读不到明确报错而非空列表
const rulesOpen = ref(false)
const rulesLoaded = ref(false)
const ruleRows = ref<Record<string, unknown>[]>([])
const rulesError = ref('')
const ruleCount = computed(() => (rulesLoaded.value ? ruleRows.value.length : 0))

const LEVEL_TEXT: Record<string, string> = { P0: 'P0 需打断', P1: 'P1 通知', P2: 'P2 简报' }

const unackedCount = computed(() => rows.value.filter((r) => !r.ack_at).length)

const tiers = computed<{ level: TierLevel; label: string; count: number }[]>(() => [
  { level: 'ALL', label: '全部', count: countOf('ALL') },
  { level: 'P0', label: LEVEL_TEXT.P0, count: countOf('P0') },
  { level: 'P1', label: LEVEL_TEXT.P1, count: countOf('P1') },
  { level: 'P2', label: LEVEL_TEXT.P2, count: countOf('P2') },
])

const visibleRows = computed(() =>
  rows.value
    .filter((r) => (filter.value === 'ALL' ? true : r.level === filter.value))
    .filter((r) => (onlyUnacked.value ? !r.ack_at : true))
    // P2 不占主列表，进简报
    .filter((r) => (filter.value === 'ALL' ? r.level !== 'P2' : true)),
)

const digest = computed(() =>
  rows.value.filter((r) => r.level === 'P2' && !r.ack_at).slice(0, 5),
)

function tierLabel(level: string): string {
  return LEVEL_TEXT[level] ?? level
}

function countOf(level: 'ALL' | 'P0' | 'P1' | 'P2'): number {
  return rows.value
    .filter((r) => (level === 'ALL' ? true : r.level === level))
    .filter((r) => (onlyUnacked.value ? !r.ack_at : true))
    .length
}

function clock(iso: string | null): string {
  if (!iso) return ''
  return iso.replace('T', ' ').slice(5, 16)
}

/** 「同规则重复 N 次，首次 hh:mm」——重复本身是信息，不能因为折叠就丢掉 */
function repeatText(row: LocalAlert): string {
  const n = row.repeat_count ?? 1
  if (n <= 1) return ''
  const first = row.first_triggered_at && row.first_triggered_at !== row.triggered_at
    ? `，首次 ${clock(row.first_triggered_at)}`
    : ''
  return `同规则重复 ${n} 次${first}`
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    // 同一规则重复触发折叠成一个事件；rawCount 保留折叠前的原始条数
    const res = await listLocalAlerts({ dedup: true })
    rows.value = res.items
    rawCount.value = res.raw_count ?? rows.value.length
  } catch (exc) {
    rows.value = []
    rawCount.value = 0
    error.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    loading.value = false
  }
}

async function ack(row: LocalAlert) {
  try {
    // 折叠出来的行代表整组事件：只确认最新一条，组里其余历史行仍是未确认，
    // 60s 轮询会把同一事件重新查回来，用户会以为"确认了还在弹"。
    if ((row.repeat_count ?? 1) > 1) {
      await ackLocalAlertGroup({
        rule_id: row.rule_id, symbol: row.symbol, level: row.level,
      })
    } else {
      await ackLocalAlert(row.id)
    }
    row.ack_at = new Date().toISOString()
    // 侧栏徽标按 60s 轮询，确认后立刻通知它重算，别让用户看着红点没消
    window.dispatchEvent(new CustomEvent('kk:alerts-changed'))
  } catch (exc) {
    error.value = `确认告警失败：${exc instanceof Error ? exc.message : String(exc)}`
  }
}

/** 一次性归档：只写 ack_at，不删历史；用于清掉积压几天的未确认计数 */
async function ackAll() {
  const n = unackedCount.value
  try {
    await ElMessageBox.confirm(
      `把当前 ${n} 个未确认告警全部标记为已确认？\n\n记录不会删除，仍可在取消「只看未确认」后回看；只是红点与未确认计数归零。`,
      '一键归档未确认告警',
      { type: 'warning', confirmButtonText: '归档', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  bulkAcking.value = true
  error.value = ''
  try {
    const res = await ackAllLocalAlerts()
    ElMessage.success(`已归档 ${res.acked} 条告警`)
    window.dispatchEvent(new CustomEvent('kk:alerts-changed'))
    await load()
  } catch (exc) {
    error.value = `归档失败：${exc instanceof Error ? exc.message : String(exc)}`
  } finally {
    bulkAcking.value = false
  }
}

/** 展开/收起告警规则；首次展开时拉取，读不到显示错误而非空列表 */
async function toggleRules() {
  rulesOpen.value = !rulesOpen.value
  if (!rulesOpen.value || rulesLoaded.value) return
  rulesError.value = ''
  try {
    const res = await listAlertRules()
    ruleRows.value = res.rules ?? []
    rulesLoaded.value = true
  } catch (exc) {
    rulesError.value = exc instanceof Error ? exc.message : String(exc)
  }
}

/** 展开/收起"为什么推给我"。展开时才去取，取不到就显示错误，不编原因 */
async function toggleWhy(id: string) {
  if (whyOpen.value === id) {
    whyOpen.value = null
    return
  }
  whyOpen.value = id
  why.value = null
  whyError.value = ''
  whyLoading.value = id
  try {
    why.value = await getLocalAlertWhy(id)
  } catch (exc) {
    whyError.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    whyLoading.value = null
  }
}

onMounted(async () => {
  await load()
  // 顺便探一次桌面通知能力：P0 通知发不出去时必须当面说清楚
  const result = await notifyDesktop('告警中心已就绪', 'P0 告警会在这里弹出桌面通知')
  if (result === 'denied') {
    notifyHint.value = '桌面通知被系统拒绝：P0 现在只会出现在本页和顶部横幅，不会弹桌面通知。'
    notifyTone.value = 'warn'
  } else if (result === 'unavailable') {
    notifyHint.value = '当前环境不支持桌面通知（浏览器预览或通知插件未启用）：P0 只会出现在本页。'
    notifyTone.value = 'muted'
  }
})
</script>

<style scoped lang="scss">
.ac-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 4px 2px;
}

.ac-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;

  h2 {
    margin: 0;
    font-size: var(--kk-font-size-xl-plus);
    font-weight: 650;
  }
}

.ac-count {
  margin-left: 8px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
  font-weight: 400;
}

.ac-sub {
  margin: 4px 0 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.ac-head-actions {
  display: flex;
  gap: 8px;
  flex: none;
}

.ac-bulk-ack {
  border: 1px solid var(--kk-brand);
  background: color-mix(in srgb, var(--kk-brand) 10%, transparent);
  color: var(--kk-text-primary);
  border-radius: var(--kk-radius-control);
  padding: 4px 12px;
  font-size: var(--kk-font-size-sm);
  cursor: pointer;

  &:hover:not(:disabled) {
    background: color-mix(in srgb, var(--kk-brand) 18%, transparent);
  }

  &:disabled {
    opacity: 0.6;
    cursor: default;
  }
}

.ac-refresh {
  border: 1px solid var(--kk-border-control);
  background: transparent;
  color: var(--kk-text-secondary);
  border-radius: var(--kk-radius-control);
  padding: 4px 12px;
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
}

.ac-notify {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  border-radius: var(--kk-radius-sm);
  padding: 6px 10px;

  &.warn {
    color: var(--kk-color-warning);
    border: 1px solid currentColor;
  }

  &.muted {
    color: var(--kk-text-secondary);
    border: 1px dashed var(--kk-border-highlight);
  }
}

.ac-error {
  border: 1px solid var(--kk-color-danger);
  background: color-mix(in srgb, var(--kk-color-danger) 8%, transparent);
  border-radius: var(--kk-radius-sm);
  padding: 8px 10px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-color-danger);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.ac-retry {
  align-self: flex-start;
  border: 1px solid var(--kk-color-danger);
  background: transparent;
  color: var(--kk-color-danger);
  border-radius: var(--kk-radius-sm);
  padding: 2px 10px;
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
}

.ac-tiers {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.ac-tier {
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  border: 1px solid var(--kk-border-highlight);
  background: transparent;
  border-radius: var(--kk-radius-sm);
  padding: 5px 10px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
  cursor: pointer;

  &.active {
    border-color: var(--kk-color-primary);
    color: var(--kk-text-primary);
  }
}

.ac-tier-count {
  color: var(--kk-text-primary);
}

.ac-acked {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
  margin-left: auto;
}

.ac-empty {
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-secondary);
  padding: 16px 0;
}

.ac-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.ac-row {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 4px 12px;
  border: 1px solid var(--kk-border-highlight);
  border-left-width: 3px;
  border-radius: var(--kk-radius-sm);
  padding: 8px 12px;

  &.lv-p0 {
    border-left-color: var(--kk-color-danger);
    background: color-mix(in srgb, var(--kk-color-danger) 6%, transparent);
  }

  &.lv-p1 {
    border-left-color: var(--kk-color-warning);
  }

  &.lv-p2 {
    border-left-color: var(--kk-border-highlight);
  }

  &.acked {
    opacity: 0.72;
  }
}

.ac-row-main {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.ac-badge {
  font-size: var(--kk-font-size-xs);
  font-weight: 700;
  border-radius: var(--kk-radius-half);
  padding: 0 6px;
  border: 1px solid currentColor;

  &.lv-p0 {
    color: var(--kk-color-danger);
  }

  &.lv-p1 {
    color: var(--kk-color-warning);
  }

  &.lv-p2 {
    color: var(--kk-text-secondary);
  }
}

.ac-msg {
  font-size: var(--kk-font-size-body);
  line-height: 1.5;
}

.ac-row-meta {
  grid-column: 1;
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-secondary);
}

.ac-rule {
  font-family: var(--kk-font-mono, ui-monospace, monospace);
}

/* 折叠后的重复计数：一眼看出这是「一条规则响了很多次」，不是很多条不同故障 */
.ac-repeat {
  color: var(--kk-text-secondary);
  border: 1px dashed var(--kk-border, var(--kk-a-b-180));
  border-radius: var(--kk-radius-xs);
  padding: 0 4px;
}

.ac-acked-tag {
  color: var(--kk-color-success);
}

.ac-row-actions {
  grid-row: 1 / span 2;
  grid-column: 2;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 6px;
}

.ac-why-btn {
  border: 1px solid var(--kk-border-control);
  background: transparent;
  color: var(--kk-text-secondary);
  border-radius: var(--kk-radius-control);
  padding: 3px 10px;
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
  white-space: nowrap;

  &:disabled {
    opacity: 0.6;
    cursor: progress;
  }
}

/* 解释块跨两列，独占一行，避免把右侧按钮区挤变形 */
.ac-why {
  grid-column: 1 / -1;
  margin-top: 6px;
  padding: 8px 10px;
  border-top: 1px dashed var(--kk-border-highlight);
  font-size: var(--kk-font-size-sm);
  line-height: 1.7;
  color: var(--kk-text-secondary);
}

.ac-why-summary {
  margin: 0 0 6px;
  color: var(--kk-text-primary);
}

.ac-why-warn,
.ac-why-error {
  margin: 0 0 6px;
  color: var(--kk-color-warning);
}

.ac-why-error {
  color: var(--kk-color-danger);
}

.ac-why-trace {
  display: grid;
  grid-template-columns: 64px 1fr;
  gap: 2px 8px;
  margin: 0;

  dt {
    margin: 0;
    color: var(--kk-text-secondary);
  }

  dd {
    margin: 0;
    color: var(--kk-text-primary);
  }
}

.ac-why-values {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin: 6px 0 0;
  font-size: var(--kk-font-size-xs);
}

.ac-ack {
  border: 1px solid var(--kk-border-control);
  background: transparent;
  color: var(--kk-text-primary);
  border-radius: var(--kk-radius-control);
  padding: 3px 10px;
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
  white-space: nowrap;
}

.ac-digest {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
  line-height: 1.7;
  border-top: 1px dashed var(--kk-border-highlight);
  padding-top: 8px;
}

.ac-digest-title {
  color: var(--kk-text-primary);
  margin-right: 6px;
}

.ac-rules {
  border-top: 1px dashed var(--kk-border-highlight);
  padding-top: 10px;
}

.ac-rules-toggle {
  background: none;
  border: 1px solid var(--kk-border-control);
  border-radius: var(--kk-radius-control);
  padding: 4px 12px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
  cursor: pointer;
}

.ac-rules-toggle:hover {
  color: var(--kk-text-primary);
  border-color: var(--kk-text-secondary);
}

.ac-rules-error {
  margin: 8px 0 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-danger);
}

.ac-rules-empty,
.ac-rules-list {
  margin: 8px 0 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.ac-rules-list {
  list-style: none;
  padding: 0;
}

.ac-rules-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 5px 0;
  border-bottom: 1px solid var(--kk-border-highlight);
}

.ac-rules-name {
  color: var(--kk-text-primary);
}

.ac-rules-meta {
  color: var(--kk-text-secondary);
  white-space: nowrap;
}

.mono {
  font-family: var(--kk-font-mono, ui-monospace, monospace);
  font-variant-numeric: tabular-nums;
}
</style>
