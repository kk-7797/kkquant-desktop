<!--
  盘后复盘卡 + 周报「说过 vs 做过」（W3-3）。

  这张卡只在一种情况下为空：今天真的没有建议，且已经把这句话写出来。
  数据没读到时不装正常——直接列出哪个数据源失败。
-->
<template>
  <section class="rv">
    <header class="rv-head">
      <div>
        <h2>盘后复盘 <span class="rv-date mono">{{ date }}</span></h2>
        <p class="rv-schedule">
          {{ scheduleText }}
        </p>
      </div>
      <span class="rv-status" :class="statusTone">{{ statusText }}</span>
    </header>

    <div v-if="dailyError" class="rv-error">
      <strong>复盘生成失败</strong>
      <span>{{ dailyError }}</span>
    </div>
    <div v-else-if="!daily" class="rv-loading">读取中…</div>
    <template v-else>
      <div v-if="daily.errors.length" class="rv-error">
        <strong>部分数据没读到</strong>
        <ul>
          <li v-for="err in daily.errors" :key="err">{{ err }}</li>
        </ul>
      </div>

      <p class="rv-headline">{{ daily.headline }}</p>

      <div class="rv-counts">
        <span
          v-for="item in countChips"
          :key="item.key"
          class="rv-chip"
        >
          <em>{{ item.value }}</em>
          <label>{{ item.label }}</label>
        </span>
      </div>

      <ul v-if="daily.notes.length" class="rv-notes">
        <li v-for="note in daily.notes" :key="note">{{ note }}</li>
      </ul>

      <div v-if="weeklyError" class="rv-error">
        <strong>周报生成失败</strong>
        <span>{{ weeklyError }}</span>
      </div>
      <div v-else-if="weekly" class="rv-week">
        <div class="rv-week-head">
          <span class="rv-week-title">本周「说过 vs 做过」</span>
          <span class="rv-week-range mono">{{ weekly.week.from }} ~ {{ weekly.week.to }}</span>
        </div>
        <div v-if="weekly.errors.length" class="rv-error compact">
          <ul>
            <li v-for="err in weekly.errors" :key="err">{{ err }}</li>
          </ul>
        </div>
        <p class="rv-headline">{{ weekly.headline }}</p>
        <div class="rv-week-grid">
          <div class="rv-week-cell">
            <span class="rv-week-label">说过</span>
            <b class="mono">{{ weekly.said.total }}</b>
            <span class="rv-week-sub">买 {{ weekly.said.buy }} · 卖 {{ weekly.said.sell }}</span>
          </div>
          <div class="rv-week-cell">
            <span class="rv-week-label">真下单</span>
            <b class="mono">{{ weekly.did.ordered }}</b>
            <span class="rv-week-sub">确认未下单 {{ weekly.did.accepted_not_ordered }}</span>
          </div>
          <div class="rv-week-cell">
            <span class="rv-week-label">胜率</span>
            <b class="mono">{{ weekly.win_rate === null ? '—' : `${weekly.win_rate}%` }}</b>
            <span class="rv-week-sub">
              结算 {{ weekly.settled }} 条 · 均收益
              {{ weekly.avg_pnl_pct === null ? '—' : `${weekly.avg_pnl_pct}%` }}
            </span>
          </div>
        </div>
        <ul class="rv-gaps">
          <li v-for="gap in weekly.gaps" :key="gap.key">
            <span>{{ gap.label }}</span>
            <b class="mono">{{ gap.count }}</b>
          </li>
        </ul>
        <ul v-if="weekly.notes.length" class="rv-notes">
          <li v-for="note in weekly.notes" :key="note">{{ note }}</li>
        </ul>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { LocalDailyReview, LocalWeeklyReview } from '@/api/modules/local'

const props = defineProps<{
  daily: LocalDailyReview | null
  weekly: LocalWeeklyReview | null
  dailyError?: string
  weeklyError?: string
}>()

const date = computed(() => props.daily?.date ?? '—')

const scheduleText = computed(() => {
  const s = props.daily?.schedule
  if (!s) return '盘后 15:10 生成'
  return `${s.at} 生成 · ${s.note}`
})

const statusTone = computed(() => {
  if (props.dailyError) return 'bad'
  if (!props.daily) return 'muted'
  return props.daily.status === 'ok' ? 'ok' : 'warn'
})

const statusText = computed(() => {
  if (props.dailyError) return '生成失败'
  if (!props.daily) return '读取中'
  return props.daily.status === 'ok' ? '数据齐备' : '部分缺失'
})

const countChips = computed(() => {
  const c = props.daily?.counts
  if (!c) return []
  return [
    { key: 'total', label: '建议', value: c.total },
    { key: 'accepted', label: '确认', value: c.accepted },
    { key: 'rejected', label: '拒绝', value: c.rejected },
    { key: 'proposed', label: '待处理', value: c.proposed },
    { key: 'expired', label: '过期', value: c.expired },
  ]
})
</script>

<style scoped lang="scss">
.rv {
  border: 1px solid var(--kk-border-highlight);
  border-radius: var(--kk-radius-md);
  background: var(--kk-bg-card);
  padding: 14px 16px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.rv-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;

  h2 {
    margin: 0;
    font-size: var(--kk-font-size-md);
    font-weight: 650;
  }
}

.rv-date {
  color: var(--kk-text-secondary);
  font-weight: 400;
  font-size: var(--kk-font-size-body);
  margin-left: 6px;
}

.rv-schedule {
  margin: 4px 0 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.rv-status {
  font-size: var(--kk-font-size-sm);
  padding: 2px 8px;
  border-radius: var(--kk-radius-badge);
  border: 1px solid currentColor;
  flex-shrink: 0;

  &.ok {
    color: var(--kk-color-success);
  }

  &.warn {
    color: var(--kk-color-warning);
  }

  &.bad {
    color: var(--kk-color-danger);
  }

  &.muted {
    color: var(--kk-text-secondary);
  }
}

.rv-error {
  border: 1px solid var(--kk-color-danger);
  background: color-mix(in srgb, var(--kk-color-danger) 8%, transparent);
  border-radius: var(--kk-radius-sm);
  padding: 8px 10px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-color-danger);
  display: flex;
  flex-direction: column;
  gap: 4px;

  &.compact {
    padding: 6px 8px;
  }

  ul {
    margin: 0;
    padding-left: 16px;
  }
}

.rv-loading {
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-secondary);
}

.rv-headline {
  margin: 0;
  font-size: var(--kk-font-size-body);
  line-height: 1.6;
}

.rv-counts {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.rv-chip {
  display: inline-flex;
  align-items: baseline;
  gap: 5px;
  padding: 4px 10px;
  border-radius: var(--kk-radius-sm);
  background: var(--kk-bg-hover);
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);

  em {
    font-style: normal;
    font-family: var(--kk-font-mono, ui-monospace, monospace);
    font-size: var(--kk-font-size-base);
    color: var(--kk-text-primary);
  }
}

.rv-notes {
  margin: 0;
  padding-left: 16px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
  line-height: 1.7;
}

.rv-week {
  border-top: 1px dashed var(--kk-border-highlight);
  padding-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.rv-week-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.rv-week-title {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
}

.rv-week-range {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.rv-week-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.rv-week-cell {
  border: 1px solid var(--kk-border-highlight);
  border-radius: var(--kk-radius-sm);
  padding: 8px 10px;
  display: flex;
  flex-direction: column;
  gap: 2px;

  b {
    font-size: var(--kk-font-size-xl);
    font-weight: 650;
  }
}

.rv-week-label {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.rv-week-sub {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-secondary);
}

.rv-gaps {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: var(--kk-font-size-sm);

  li {
    display: flex;
    justify-content: space-between;
    gap: 10px;
    color: var(--kk-text-secondary);
  }

  b {
    color: var(--kk-text-primary);
  }
}

.mono {
  font-family: var(--kk-font-mono, ui-monospace, monospace);
  font-variant-numeric: tabular-nums;
}

@media (max-width: 720px) {
  .rv-week-grid {
    grid-template-columns: 1fr;
  }
}
</style>
