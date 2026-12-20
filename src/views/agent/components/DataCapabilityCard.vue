<template>
  <section ref="rootRef" class="st-card span-2" :class="{ 'dc-card--focus': focus }">
    <header class="st-card-head">
      <span>数据能力</span>
      <span class="st-pill" :class="`pill--${dataCapsTone}`">
        {{ dataCaps ? `可用 ${dataCapsOk}/${dataCapsTotal}` : '读取中' }}
      </span>
      <el-button link type="primary" class="dc-help-btn" @click="capHelpOpen = true">说明</el-button>
    </header>
    <div class="st-row">
      <div class="row-main">
        <div class="row-title">本机行情数据清单</div>
        <div class="row-desc">
          <template v-if="dataCapsError">{{ dataCapsError }}</template>
          <template v-else-if="!dataCaps">正在读取本机能力…</template>
          <template v-else>
            可用 {{ dataCaps.summary.ok }} 项 · 异常 {{ dataCaps.summary.error ?? 0 }} 项 ·
            该源不支持 {{ dataCaps.summary.unsupported ?? 0 }} 项 · 待生成
            {{ dataCaps.summary.empty ?? 0 }} 项<template
              v-if="dataCaps.summary.unavailable"
            > · 网关不可用 {{ dataCaps.summary.unavailable }} 项</template> · 规划中
            {{ dataCaps.summary.planned }} 项。实时行情统一来自 kkdate；回测可优先读本地仓。缺失项不会被静默替代；{{ dataCaps.gateEnabled ? '数据门禁已开启，依赖缺失能力的策略会在运行前被拦下。' : '数据门禁未开启（下方开关或 QD_DATA_GATE=1 可开启），缺失只在回测/启动前提示。' }}
          </template>
        </div>
        <div v-if="dataCapsHint" class="row-desc dc-hint">{{ dataCapsHint }}</div>
      </div>
      <div class="row-action">
        <el-button
          size="small"
          plain
          :icon="Refresh"
          :loading="dataCapsLoading && !dataCaps"
          @click="emit('refresh')"
        >
          刷新
        </el-button>
        <el-button size="small" type="primary" plain :loading="dataCapsProbing" @click="emit('reprobe')">
          重新探测
        </el-button>
      </div>
    </div>
    <div class="st-row">
      <div class="row-main">
        <div class="row-title">策略数据门禁</div>
        <div class="row-desc">
          开启后，依赖缺失能力的策略在运行/运行实例启动前被直接拦下（fail-closed）；关闭时只提示不拦截。
          该开关只在本机生效，不同步到云端。
        </div>
      </div>
      <div class="row-action">
        <el-switch
          :model-value="gateOn"
          :loading="settingsSaving"
          @change="(v) => emit('toggle-data', 'data.gate', Boolean(v))"
        />
      </div>
    </div>
    <div class="st-row">
      <div class="row-main">
        <div class="row-title">启动时自动探测数据源</div>
        <div class="row-desc">
          每次启动引擎顺手探一轮 kkdate（约 8 秒，后台跑），首屏能力清单直接有结论；
          关掉后要手动点「重新探测」。
        </div>
      </div>
      <div class="row-action">
        <el-switch
          :model-value="probeAutoOn"
          :loading="settingsSaving"
          @change="(v) => emit('toggle-data', 'data.probe.auto', Boolean(v))"
        />
      </div>
    </div>
    <div class="st-row">
      <div class="row-main">
        <div class="row-title">公共研究源（财报 / 一致预期 / 估值历史 / 公告）</div>
        <div class="row-desc">
          开启后可按需抓取东方财富公开接口的四类研究数据：财报摘要、机构一致预期、
          市盈率历史、公告索引。默认关闭；抓取结果只落在本机数据仓，仅供自用，
          不得再分发或对外提供。该开关只在本机生效，不同步到云端。
        </div>
      </div>
      <div class="row-action">
        <el-switch
          :model-value="publicSourcesOn"
          :loading="settingsSaving"
          @change="(v) => emit('toggle-data', 'data.public_sources', Boolean(v))"
        />
      </div>
    </div>
    <div
      v-if="publicSourcesOn"
      class="st-row"
    >
      <div class="row-main">
        <div class="row-title">市场宽度（涨跌分布 / 成交额榜）</div>
        <div class="row-desc">
          涨跌分布来自东财 push2ex（只给家数），成交额榜来自新浪 hs_a（单位元、来源不给交易日期）。
          两家统计范围不同，不能拼在一起算；这两条只用于看当日市场，不进策略数据线。
        </div>
        <div v-if="marketBreadth?.summary.total" class="mw-bars">
          <span
            v-for="seg in breadthSegments(marketBreadth.summary)"
            :key="seg.key"
            class="mw-seg"
            :class="`mw-seg--${seg.key}`"
            :style="{ width: `${seg.pct}%` }"
            :title="`${seg.key} ${seg.count}`"
          />
        </div>
        <div class="mw-text">{{ breadthHeadline(marketBreadth?.summary) }}</div>
        <div v-if="limitHeadline(marketBreadth?.summary)" class="mw-text mw-text--muted">
          {{ limitHeadline(marketBreadth?.summary) }}
          <span v-if="marketBreadth?.asOf"> · {{ marketBreadth.asOf }}</span>
        </div>
        <div v-if="marketTurnover?.items.length" class="dc-list">
          <div v-for="row in marketTurnover.items.slice(0, 5)" :key="row.symbol" class="dc-row">
            <span class="dc-label">{{ row.symbol }}</span>
            <span class="dc-source">{{ turnoverLine(row) }}</span>
          </div>
        </div>
        <div class="dc-note">{{ marketCaveat() }}</div>
      </div>
      <div class="row-action">
        <el-button size="small" plain :loading="marketLoading" @click="emit('fetch-market')">
          取一次
        </el-button>
      </div>
    </div>
    <div v-if="capGroups.ready.length" class="dc-list">
      <el-popover
        v-for="cap in capGroups.ready"
        :key="cap.id"
        placement="right"
        :width="330"
        trigger="hover"
        :show-after="120"
        popper-class="dc-popover"
      >
        <template #reference>
          <div class="dc-row" :title="`${cap.label}：悬停查看详情`">
            <span class="dc-dot" :class="`dc-dot--${capTone(cap.status)}`" />
            <span class="dc-label">{{ cap.label }}</span>
            <span class="dc-source">{{ capSource(cap) }}</span>
            <span class="dc-state" :class="`dc-state--${capTone(cap.status)}`">{{ cap.statusLabel }}</span>
            <span v-if="deliveryBadge(cap)" class="dc-state dc-state--muted">{{ deliveryBadge(cap)?.text }}</span>
          </div>
        </template>
        <div class="dc-pop">
          <div class="dc-pop-head">
            <span class="dc-pop-name">{{ cap.label }}</span>
            <code class="dc-pop-id">{{ cap.id }}</code>
            <span class="dc-pop-state" :class="`dc-state--${capTone(cap.status)}`">{{ cap.statusLabel }}</span>
          </div>
          <p class="dc-pop-desc">{{ cap.description }}</p>
          <div class="dc-pop-meta">
            <div><span>频率</span><b>{{ cap.frequency }}</b></div>
            <div><span>历史</span><b>{{ capHistoryText(cap) }}</b></div>
            <div><span>时点</span><b>{{ cap.pitRequired ? '需发布时点（PIT）' : '无要求' }}</b></div>
            <div v-if="deliveryBadge(cap)"><span>运行时</span><b>{{ deliveryText(cap) }}</b></div>
            <div><span>字段</span><b>{{ capFieldsText(cap) }}</b></div>
            <div v-if="cap.sourceLabel"><span>来源</span><b>{{ cap.sourceLabel }}</b></div>
            <div><span>最近成功</span><b>{{ capLastOk(cap) || '尚无成功记录' }}</b></div>
          </div>
          <p v-if="capError(cap)" class="dc-pop-error">失败原因：{{ capError(cap) }}</p>
          <p v-if="capDetail(cap)" class="dc-pop-error">{{ capDetail(cap) }}</p>
          <p v-if="capCompliance(cap)" class="dc-pop-error">使用限制：{{ capCompliance(cap) }}</p>
          <div class="dc-pop-actions">
            <el-button size="small" :loading="dataCapsProbing" @click="emit('reprobe')">重新探测</el-button>
            <el-button
              v-if="capActionKey(cap)"
              size="small"
              type="primary"
              plain
              @click="emitCapAction(cap)"
            >
              {{ CAP_ACTION_LABELS[capActionKey(cap)!] }}
            </el-button>
          </div>
        </div>
      </el-popover>
    </div>

    <button
      v-if="capGroups.planned.length"
      type="button"
      class="dc-planned-toggle"
      @click="showPlanned = !showPlanned"
    >
      <span>后续规划（{{ capGroups.planned.length }}）· 当前不可用</span>
      <span class="dc-planned-chevron" :class="{ 'is-open': showPlanned }">▾</span>
    </button>
    <div v-if="showPlanned && capGroups.planned.length" class="dc-list dc-list--planned">
      <div v-for="cap in capGroups.planned" :key="cap.id" class="dc-row">
        <span class="dc-dot dc-dot--muted" />
        <span class="dc-label">{{ cap.label }}</span>
        <span class="dc-source">{{ cap.description }}</span>
        <span class="dc-state">未接入</span>
      </div>
    </div>
    <DataCapHelpDrawer :open="capHelpOpen" @update:open="capHelpOpen = $event" />
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import type {
  CapabilityItem,
  DataCapabilitiesResponse,
  MarketBreadthResponse,
  MarketTurnoverResponse
} from '@/api/modules/data-capability'
import { capabilityGroups, capabilityHint, capabilityTone } from '@/utils/data-caps-view'
import { breadthHeadline, breadthSegments, limitHeadline, marketCaveat, turnoverLine } from '@/utils/market-breadth'
import { deliveryBadge, deliveryText } from '@/utils/runtime-modes'
import { CAP_ACTION_LABELS, capDetailText, resolveCapAction, type CapActionKey } from '@/utils/capability-action'
import {
  capCompliance,
  capError,
  capFieldsText,
  capHistoryText,
  capLastOk,
  capSource,
  capTone
} from '@/utils/capability-format'
import DataCapHelpDrawer from './DataCapHelpDrawer.vue'

const props = defineProps<{
  dataCaps: DataCapabilitiesResponse | null
  dataCapsLoading: boolean
  dataCapsProbing: boolean
  dataCapsError: string
  gateOn: boolean
  probeAutoOn: boolean
  publicSourcesOn: boolean
  settingsSaving: boolean
  marketBreadth: MarketBreadthResponse | null
  marketTurnover: MarketTurnoverResponse | null
  marketLoading: boolean
  focus: boolean
}>()

const emit = defineEmits<{
  (e: 'refresh'): void
  (e: 'reprobe'): void
  (e: 'toggle-data', key: string, value: boolean): void
  (e: 'fetch-market'): void
  (e: 'cap-action', key: CapActionKey, cap: CapabilityItem): void
}>()

const rootRef = ref<HTMLElement | null>(null)
const capHelpOpen = ref(false)
const showPlanned = ref(false)

const dataCapsHint = computed(() => capabilityHint(props.dataCaps))
const capGroups = computed(() => capabilityGroups(props.dataCaps?.capabilities ?? []))
const dataCapsOk = computed(() => props.dataCaps?.summary.ok ?? 0)
const dataCapsTotal = computed(() => props.dataCaps?.summary.total ?? 0)
const dataCapsTone = computed(() => capabilityTone(props.dataCaps?.summary, props.dataCaps?.lastProbe))
const capDetail = capDetailText

function capActionKey(cap: CapabilityItem): CapActionKey | null {
  return resolveCapAction(cap)
}

function emitCapAction(cap: CapabilityItem) {
  const key = resolveCapAction(cap)
  if (key) emit('cap-action', key, cap)
}

defineExpose({
  scrollIntoView: () => rootRef.value?.scrollIntoView({ behavior: 'smooth', block: 'center' })
})
</script>

<style scoped lang="scss">
.st-card {
  container-type: inline-size;
  margin-bottom: 14px;
  overflow: hidden;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

@container (max-width: 340px) {
  .st-card .st-row {
    gap: 10px;
  }

  .st-card .row-action {
    width: 100%;
    margin-left: 0;
    justify-content: flex-start;
  }

  .st-card .dc-list {
    grid-template-columns: 1fr;
  }
}

.st-card-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 11px 16px;
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-text-primary);
  border-bottom: 1px solid var(--kk-border-card);

  .st-pill {
    margin-left: auto;
  }
}

.st-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 16px;
  padding: 12px 16px;

  & + .st-row {
    border-top: 1px solid var(--kk-a-xffffff-045);
  }
}

.row-main {
  flex: 1;
  min-width: 0;
}

.row-title {
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-primary);
}

.row-desc {
  margin-top: 3px;
  font-size: var(--kk-font-size-sm);
  line-height: 1.55;
  color: var(--kk-text-muted);
}

.row-action {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-start;
  gap: 8px;

  .el-button + .el-button {
    margin-left: 0;
  }
}

.st-pill {
  padding: 1px 9px;
  font-size: var(--kk-font-size-xs);
  line-height: 18px;
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-card-sm);
}

.pill--ok {
  color: var(--el-color-success);
  border-color: var(--kk-a-x4caf50-400);
}

.pill--warn {
  color: var(--el-color-warning);
  border-color: var(--kk-a-xe0a458-400);
}

.pill--error {
  color: var(--el-color-danger);
  border-color: var(--kk-a-xe5484d-400);
}

.pill--muted {
  color: var(--kk-text-muted);
  border-color: var(--kk-border-card);
}

/* 数据能力：12 项能力两列铺开，避免设置页被一条长竖列拉得过高 */
.dc-hint {
  color: var(--el-color-warning);
}

.dc-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  border-top: 1px solid var(--kk-border-card);
}

.dc-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  padding: 8px 16px;
  font-size: var(--kk-font-size-sm);

  &:nth-child(odd) {
    border-right: 1px solid var(--kk-a-xffffff-045);
  }

  &:nth-child(n + 3) {
    border-top: 1px solid var(--kk-a-xffffff-045);
  }
}

.dc-dot {
  flex: none;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--kk-text-muted);
}

.dc-dot--ok {
  background: var(--el-color-success);
}

.dc-dot--warn {
  background: var(--el-color-warning);
}

.dc-dot--error {
  background: var(--el-color-danger);
}

.dc-label {
  flex: none;
  color: var(--kk-text-primary);
  white-space: nowrap;
}

.dc-source {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  color: var(--kk-text-muted);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dc-state {
  flex: none;
  color: var(--kk-text-muted);
}

.dc-state--ok {
  color: var(--el-color-success);
}

.dc-state--warn {
  color: var(--el-color-warning);
}

.dc-state--error {
  color: var(--el-color-danger);
}

@media (max-width: 720px) {
  .dc-list {
    grid-template-columns: 1fr;
  }

  .dc-row:nth-child(odd) {
    border-right: none;
  }

  .dc-row:nth-child(n + 2) {
    border-top: 1px solid var(--kk-a-xffffff-045);
  }
}

/* 数据能力明细：行内只看状态，内容/最近成功/失败原因放悬停，避免一行塞成小作文 */
.dc-help-btn {
  margin-left: auto;
  font-size: var(--kk-font-size-sm);
}

.dc-card--focus {
  box-shadow: 0 0 0 2px var(--kk-color-primary, var(--el-color-primary));
  transition: box-shadow 0.3s ease;
}

.dc-planned-toggle {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 8px 16px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
  cursor: pointer;
  background: transparent;
  border: none;
  border-top: 1px solid var(--kk-border-card);

  &:hover {
    color: var(--kk-text-secondary);
  }
}

.dc-planned-chevron {
  transition: transform 0.2s ease;

  &.is-open {
    transform: rotate(180deg);
  }
}

.dc-list--planned {
  opacity: 0.72;
}

.dc-dot--muted {
  background: var(--kk-text-muted);
}

.dc-note {
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-xs);
  line-height: 1.5;
}

/* 涨/平/跌 三段堆叠条：只表达占比，不加图例——下面一行文字给家数 */
.mw-bars {
  display: flex;
  gap: 2px;
  height: 6px;
  margin: 8px 0 6px;
  border-radius: var(--kk-radius-3xs);
  overflow: hidden;
  background: var(--kk-bg-sunken);
}

.mw-seg {
  display: block;
  height: 100%;
}

.mw-seg--up {
  background: var(--kk-finance-up);
}

.mw-seg--flat {
  background: var(--kk-text-muted);
}

.mw-seg--down {
  background: var(--kk-finance-down);
}

.mw-text {
  color: var(--kk-text-primary);
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
}

.mw-text--muted {
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-xs);
}

.dc-pop {
  display: flex;
  flex-direction: column;
  gap: 8px;
  font-size: var(--kk-font-size-sm);
}

.dc-pop-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.dc-pop-name {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-text-primary);
}

.dc-pop-id {
  padding: 1px 6px;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
  background: var(--kk-bg-card-hover);
  border-radius: var(--kk-radius-2xs);
}

.dc-pop-state {
  margin-left: auto;
}

.dc-pop-desc {
  margin: 0;
  line-height: 1.6;
  color: var(--kk-text-secondary);
}

.dc-pop-meta {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px 12px;

  div {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }

  span {
    font-size: var(--kk-font-size-xs);
    color: var(--kk-text-muted);
  }

  b {
    font-weight: 500;
    color: var(--kk-text-primary);
    word-break: break-word;
  }
}

.dc-pop-error {
  margin: 0;
  line-height: 1.5;
  color: var(--el-color-danger);
}

.dc-pop-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>