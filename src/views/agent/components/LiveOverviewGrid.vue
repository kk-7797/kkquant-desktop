<!-- 实盘视图三卡（B3-4-1e）：实盘策略运行 / 券商持仓 / 实盘通道。
     纯展示：券商快照与运行数据来自父层/composable，通道摘要/引擎健康来自引擎单例；跳转与数据能力入口经事件上交。 -->
<template>
  <div class="wb-demo-grid">
    <section class="wb-card">
      <header class="wb-card-head">
        <span class="wb-card-title">实盘策略运行</span>
        <span class="wb-card-hint">{{ runs.length ? `${runs.length} 个在跑` : '本机引擎' }}</span>
      </header>
      <div v-if="runsError" class="wb-empty error">{{ runsError }}</div>
      <ul v-else-if="runs.length" class="wb-list wb-list--compact">
        <StrategyRunRow
          v-for="r in runs.slice(0, 4)"
          :key="r.id"
          :run="r"
          :origin="`实盘 · ${r.channel}`"
        />
      </ul>
      <div v-else class="wb-empty">
        当前没有运行中的实盘策略
        <el-button link type="primary" @click="emit('goRuns')">去策略运行</el-button>
      </div>
    </section>

    <section class="wb-card">
      <header class="wb-card-head">
        <span class="wb-card-title">券商持仓</span>
        <span class="wb-card-hint">只读快照 · {{ positionCount }} 只</span>
      </header>
      <ul v-if="positions.length" class="wb-list wb-list--compact">
        <PositionRow
          v-for="p in positions.slice(0, 4)"
          :key="p.symbol"
          :position="p"
        />
      </ul>
      <div v-else class="wb-empty">
        {{ liveLoading ? '券商账户读取中…' : (liveError || '券商未返回持仓') }}
      </div>
    </section>

    <section class="wb-card">
      <header class="wb-card-head">
        <span class="wb-card-title">实盘通道</span>
        <span class="wb-strategy-tag" :class="channelReady ? 'ok' : 'warn'">{{ channelText }}</span>
      </header>
      <div class="wb-health"><span>本机引擎</span><b :class="engineOnline ? 'ok' : 'muted'">{{ engineOnline ? '已连接' : engineWarming ? '启动中' : '未连接' }}</b></div>
      <div class="wb-health"><span>行情源</span><b class="font-numeric" :class="marketOnline ? 'ok' : 'muted'">{{ marketOnline ? 'kkdate 在线' : '不可用' }}</b></div>
      <div class="wb-health wb-health--link" :title="capsHint" @click="emit('openCaps')">
        <span>数据能力</span>
        <b class="font-numeric" :class="capsTone">{{ capsText }}</b>
      </div>
      <div class="wb-health"><span>执行会话</span><b class="font-numeric">{{ traderSessions ? traderSessions + ' 会话' : '未连接' }}</b></div>
      <div class="wb-health"><span>快照时间</span><b class="font-numeric">{{ snapshotTime }}</b></div>
    </section>
  </div>
</template>

<script setup lang="ts">
import type { LocalRun } from '@/api/modules/local'
import StrategyRunRow from './StrategyRunRow.vue'
import PositionRow from './PositionRow.vue'

interface GridPosition {
  symbol: string
  qty: number
  avgCost: number | null
}

defineProps<{
  runs: LocalRun[]
  runsError: string
  positions: GridPosition[]
  positionCount: number
  liveLoading: boolean
  liveError: string
  channelReady: boolean
  channelText: string
  engineOnline: boolean
  engineWarming: boolean
  marketOnline: boolean
  capsText: string
  capsTone: string
  capsHint: string
  traderSessions: number
  snapshotTime: string
}>()

const emit = defineEmits<{
  goRuns: []
  openCaps: []
}>()
</script>

<style scoped lang="scss">
.wb-demo-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 12px;
  align-items: stretch;
}

.wb-card {
  display: flex;
  flex-direction: column;
  min-height: 210px;
  padding: 14px 16px 16px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  box-shadow: var(--kk-shadow-sm);
}

.wb-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.wb-card-title {
  font-size: var(--kk-font-size-md);
  font-weight: 600;
  color: var(--kk-text-primary);
}

.wb-card-hint {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.wb-empty {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  padding: 12px 0;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-muted);

  &.error {
    color: var(--el-color-danger);
  }
}

.wb-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.wb-list--compact {
  gap: 8px;
}

.wb-strategy-tag {
  font-size: var(--kk-font-size-xs);
  padding: 1px 6px;
  border-radius: var(--kk-radius-sm);
  border: 1px solid currentColor;
  flex-shrink: 0;

  &.ok { color: var(--el-color-success); }
  &.warn { color: var(--el-color-warning); }
  &.error { color: var(--el-color-danger); }
  &.muted { color: var(--kk-text-muted); }
}

.wb-health {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 0;
  border-bottom: 1px dashed var(--kk-border);
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary);

  &:last-child { border-bottom: 0; }

  b {
    font-weight: 500;
    color: var(--kk-text-primary);
  }

  b.ok { color: var(--el-color-success); }
  b.muted { color: var(--kk-text-muted); }
  b.warn { color: var(--el-color-warning); }
  b.err { color: var(--el-color-danger); }
}

.wb-health--link {
  cursor: pointer;

  &:hover span {
    color: var(--kk-color-primary);
  }
}
</style>
