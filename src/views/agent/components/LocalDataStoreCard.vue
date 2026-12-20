<template>
  <section class="st-card span-2">
    <header class="st-card-head">
      <span>本地数据仓</span>
      <span class="st-pill" :class="`pill--${dataStoreTone}`">
        {{ dataStoreInfo ? `已缓存 ${dataStoreInfo.summary.symbols} 个标的` : '读取中' }}
      </span>
    </header>
    <div class="st-row">
      <div class="row-main">
        <div class="row-title">断网回测缓存</div>
        <div class="row-desc">
          <template v-if="dataStoreError">{{ dataStoreError }}</template>
          <template v-else-if="!dataStoreInfo">正在读取本地仓…</template>
          <template v-else-if="dataStoreInfo.summary.symbols === 0">
            还没有缓存。在线回测成功后会自动写穿；也可以点「同步日线」按代码预暖。缓存够数的标的断网也能复现同一份结果。
          </template>
          <template v-else>
            已缓存 {{ dataStoreInfo.summary.bars }} 根日线（各复权口径合计，{{ dataStoreInfo.summary.startDate }} ~
            {{ dataStoreInfo.summary.endDate }}），最近写入
            {{ (dataStoreInfo.summary.lastIngested || '').replace('T', ' ') || '—' }}。回测优先读本地，不再依赖 FQGate/kkdate 在线。
          </template>
        </div>
      </div>
      <div class="row-action">
        <el-button size="small" type="primary" plain :loading="dataStoreSyncing" @click="$emit('sync-local-bars')">
          同步日线
        </el-button>
        <el-button size="small" plain @click="$emit('open-data-import')">导入文件</el-button>
        <el-button size="small" plain :icon="Refresh" :loading="dataStoreLoading" @click="$emit('load-data-store')">
          刷新
        </el-button>
      </div>
    </div>
    <div v-if="dataStoreInfo?.summary.symbols" class="st-row">
      <div class="row-main">
        <div class="row-title">涨停池 / 证券画像（派生）</div>
        <div class="row-desc">
          <template v-if="dataStoreInfo.derived?.rows">
            已派生 {{ dataStoreInfo.derived.rows }} 行、{{ dataStoreInfo.derived.capabilities }} 类，规则
            {{ dataStoreInfo.derived.ruleVersion || 'cn-limit-1' }}，覆盖
            {{ dataStoreInfo.derived.startDate }} ~ {{ dataStoreInfo.derived.endDate }}。只读本地仓，不出网；
            策略可用 self.data.limit_up / limit_down / limit_streak / first_board / limit_broken / limit_pct / lot_size 读取。
          </template>
          <template v-else>
            尚未派生。按本地日线与板块规则推导涨停/跌停/炸板、连板与首板，只读本地仓，不出网。
          </template>
        </div>
      </div>
      <div class="row-action">
        <el-button size="small" plain :loading="dataDeriving" @click="$emit('derive-limit-pool')">
          生成涨停池
        </el-button>
        <el-button size="small" plain :loading="dataDeriving" @click="$emit('derive-profile')">
          生成画像
        </el-button>
      </div>
    </div>
    <div v-if="dataStoreInfo?.adjFactors" class="st-row">
      <div class="row-main">
        <div class="row-title">复权因子（独立表）</div>
        <div class="row-desc">
          <template v-if="dataStoreInfo.adjFactors?.rows">
            已生成 {{ dataStoreInfo.adjFactors.rows }} 条，覆盖
            {{ dataStoreInfo.adjFactors.symbols }} 个标的（{{ dataStoreInfo.adjFactors.startDate }} ~
            {{ dataStoreInfo.adjFactors.endDate }}）；按复权口径读日线时直接使用。
          </template>
          <template v-else>
            尚未生成。先导入「除权除息（复权因子来源）」，再按事件换算累计因子；不会臆造除权事件。
          </template>
        </div>
      </div>
      <div class="row-action">
        <el-button size="small" plain @click="$emit('open-data-import', 'adj.factor')">
          导入除权除息
        </el-button>
        <el-button size="small" plain :loading="dataDeriving" @click="$emit('derive-adj-factor')">
          生成复权因子
        </el-button>
        <el-button size="small" plain :loading="adjustChecking" @click="$emit('check-forward')">
          校验前复权
        </el-button>
      </div>
    </div>
    <div v-if="adjustCheckResult" class="dc-list">
      <div class="dc-row">
        <span
          class="dc-dot"
          :class="adjustCheckResult.check.status === 'differs' ? 'dc-dot--warn' : 'dc-dot--ok'"
        />
        <span class="dc-label">{{ adjustCheckResult.symbol }}</span>
        <span class="dc-source">{{ adjustHeadline(adjustCheckResult.check) }}</span>
      </div>
      <div
        v-for="jump in adjustCheckResult.check.jumps.slice(0, 3)"
        :key="`${adjustCheckResult.symbol}-${jump.date}`"
        class="dc-row"
      >
        <span class="dc-dot dc-dot--warn" />
        <span class="dc-label">{{ jump.date }}</span>
        <span class="dc-source">{{ jumpText(jump) }}</span>
      </div>
      <div class="dc-row dc-note">{{ adjustCaveat() }}</div>
    </div>
    <div class="st-row">
      <div class="row-main">
        <div class="row-title">交易日历（本机快照）</div>
        <div class="row-desc">
          <template v-if="calendarInfo?.snapshot.days">
            已缓存 {{ calendarInfo.snapshot.days }} 个交易日（{{ calendarInfo.snapshot.firstDay }} ~
            {{ calendarInfo.snapshot.lastDay }}），来源 {{ calendarSourceText }}，最近写入
            {{ (calendarInfo.snapshot.updatedAt || '').replace('T', ' ') || '—' }}。区间缺口按这份日历判断
            「哪天该开市」，休市日不再算缺口；同步时会顺带把休市日写进节假日文件，交易时段与报价时效
            判定都按它认假期。
            <span v-if="calendarInfo.sourceKind === 'index'" class="dc-note">{{ calendarInfo.note }}</span>
            <span v-else-if="calendarInfo.sourceKind === 'mixed'" class="dc-note">{{ calendarInfo.note }}</span>
          </template>
          <template v-else>
            尚未同步：缺口判定暂用本机日线并集，整段休市（谁都没数据）看不出来。同步一次即可，只写本机日历，
            不拉任何标的行情。
          </template>
        </div>
      </div>
      <div class="row-action">
        <el-button size="small" plain :loading="calendarSyncing" @click="$emit('sync-calendar')">
          同步日历
        </el-button>
      </div>
    </div>
    <div v-if="dataStoreCoverage.length" class="dc-list">
      <div v-for="item in dataStoreCoverage" :key="`${item.symbol}-${item.adjust}`" class="dc-row">
        <span class="dc-dot dc-dot--ok" />
        <span class="dc-label">{{ item.symbol }}</span>
        <span class="dc-source">{{ item.adjust }} · {{ item.bars }} 根 · 至 {{ item.endDate }}</span>
        <span class="dc-state dc-state--ok">已缓存</span>
      </div>
    </div>
    <div v-if="dataStoreEvents.length || dataStoreGaps.length" class="dc-list">
      <div v-for="event in dataStoreEvents" :key="event.id" class="dc-row">
        <span class="dc-dot dc-dot--warn" />
        <span class="dc-label">{{ event.symbol || event.capability }}</span>
        <span class="dc-source">{{ qualityEventText(event) }}</span>
        <span class="dc-state dc-state--warn">{{ event.asOf || event.createdAt.slice(0, 10) }}</span>
      </div>
      <div v-for="gap in dataStoreGaps" :key="`${gap.symbol}-${gap.createdAt}`" class="dc-row">
        <span class="dc-dot dc-dot--warn" />
        <span class="dc-label">{{ gap.symbol }}</span>
        <span class="dc-source">{{ gap.startDate }} ~ {{ gap.endDate }}</span>
        <span class="dc-state dc-state--warn">{{ gapReasonText(gap.reason) }}</span>
      </div>
    </div>
    <DataImportDialog
      :open="dataImportOpen"
      :initial-capability="dataImportCapability"
      @update:open="$emit('update:dataImportOpen', $event)"
      @imported="$emit('imported')"
    />

    <!-- 数据能力说明：应用内自查，不要求用户去翻仓库文档 -->
    <DataCapHelpDrawer :open="capHelpOpen" @update:open="$emit('update:capHelpOpen', $event)" />
  </section>
</template>

<script setup lang="ts">
import { Refresh } from '@element-plus/icons-vue'
import type {
  AdjustCheckResponse,
  DataCalendarResponse,
  DataStoreResponse,
} from '@/api/modules/data-capability'
import type { DataQualityResponse } from '@/api/modules/data-capability'
import { adjustCaveat, adjustHeadline, jumpText } from '@/utils/adjust-check'
import { qualityEventText, gapReasonText } from '@/utils/data-quality-text'
import DataImportDialog from '@/components/business/DataImportDialog.vue'
import DataCapHelpDrawer from './DataCapHelpDrawer.vue'

defineProps<{
  dataStoreTone: string
  dataStoreInfo: DataStoreResponse | null
  dataStoreError: string
  dataStoreSyncing: boolean
  dataStoreLoading: boolean
  dataDeriving: boolean
  adjustChecking: boolean
  adjustCheckResult: AdjustCheckResponse | null
  calendarInfo: DataCalendarResponse | null
  calendarSourceText: string
  calendarSyncing: boolean
  dataStoreCoverage: NonNullable<DataStoreResponse['coverage']>
  dataStoreEvents: NonNullable<DataQualityResponse['events']>
  dataStoreGaps: NonNullable<DataQualityResponse['gaps']>
  dataImportOpen: boolean
  dataImportCapability: string
  capHelpOpen: boolean
}>()

defineEmits<{
  (e: 'sync-local-bars'): void
  (e: 'open-data-import', capability?: string): void
  (e: 'load-data-store'): void
  (e: 'derive-limit-pool'): void
  (e: 'derive-profile'): void
  (e: 'derive-adj-factor'): void
  (e: 'check-forward'): void
  (e: 'sync-calendar'): void
  (e: 'imported'): void
  (e: 'update:dataImportOpen', v: boolean): void
  (e: 'update:capHelpOpen', v: boolean): void
}>()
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

.dc-note {
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-xs);
  line-height: 1.5;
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

@container (max-width: 340px) {
  .st-row {
    gap: 10px;
  }

  .row-action {
    width: 100%;
    margin-left: 0;
    justify-content: flex-start;
  }

  .dc-list {
    grid-template-columns: 1fr;
  }
}
</style>