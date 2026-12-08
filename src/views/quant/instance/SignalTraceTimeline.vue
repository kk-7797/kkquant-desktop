<template>
  <div class="trace-timeline">
    <div v-if="!traces.length" class="trace-empty">
      <StateBlock type="empty" title="暂无追踪数据" description="信号产生后将实时显示" />
    </div>
    <div v-for="(spans, signalId) in groupedTraces" :key="signalId" class="trace-group">
      <div class="trace-group-header">
        <span class="signal-id mono">{{ signalId }}</span>
        <el-tag :type="finalStatusType(spans)" size="small">{{ finalStatus(spans) }}</el-tag>
        <span class="trace-time">{{ formatTime(spans[0]?.createTime) }}</span>
      </div>
      <div class="trace-spans">
        <div
          v-for="span in spans"
          :key="span.id"
          class="trace-span"
          :class="'span-' + span.status.toLowerCase()"
        >
          <div class="span-bar" :class="'bar-' + span.status.toLowerCase()">
            <span class="span-stage">{{ stageLabel(span.stage) }}</span>
          </div>
          <div class="span-detail">
            <span class="span-status" :class="'text-' + span.status.toLowerCase()">{{ span.status }}</span>
            <span v-if="span.durationMs" class="span-duration">{{ span.durationMs }}ms</span>
            <span v-if="span.message" class="span-message">{{ span.message }}</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { SignalTrace } from '@/api/modules/quant'
import StateBlock from '@/components/common/StateBlock.vue'

const props = defineProps<{ traces: SignalTrace[] }>()

const STAGE_LABELS: Record<string, string> = {
  BAR_RECEIVED: '行情到达',
  SIGNAL_GENERATED: '信号产生',
  NO_SIGNAL: '无信号',
  SIGNAL_RECEIVED: '信号接收',
  RISK_CHECK: '风控校验',
  RELAY_DISPATCH: '通道分发',
  ORDER_SUBMITTED: '委托提交',
  ORDER_FILLED: '已成交',
  ORDER_REJECTED: '已拒绝',
}

function stageLabel(stage: string): string {
  return STAGE_LABELS[stage] || stage
}

function formatTime(ts?: string): string {
  if (!ts) return ''
  const d = new Date(ts)
  if (isNaN(d.getTime())) return ts
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}:${String(d.getSeconds()).padStart(2, '0')}`
}

// 按 signalId 分组，同组内按时间排序
const groupedTraces = computed(() => {
  const map: Record<string, SignalTrace[]> = {}
  const sorted = [...props.traces].sort((a, b) => {
    const ta = new Date(a.createTime || '').getTime()
    const tb = new Date(b.createTime || '').getTime()
    return ta - tb
  })
  for (const t of sorted) {
    if (!map[t.signalId]) map[t.signalId] = []
    map[t.signalId].push(t)
  }
  return map
})

function finalStatus(spans: SignalTrace[]): string {
  if (!spans.length) return '-'
  const last = spans[spans.length - 1]
  return `${last.stage  }: ${  last.status}`
}

function finalStatusType(spans: SignalTrace[]): 'primary' | 'success' | 'warning' | 'info' | 'danger' {
  if (!spans.length) return 'info'
  const last = spans[spans.length - 1]
  if (last.status === 'OK') return 'success'
  if (last.status === 'BLOCKED') return 'danger'
  if (last.status === 'PENDING') return 'warning'
  return 'info'
}
</script>

<style scoped>
.trace-timeline { padding: 8px 0; }
.trace-empty { padding: 20px 0; }
.trace-group {
  margin-bottom: 16px;
  padding: 10px 12px;
  background: var(--kk-bg-card);
  border-radius: var(--kk-radius-control);
  border: 1px solid var(--kk-border);
}
.trace-group-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}
.signal-id { font-size: var(--kk-font-size-xs); color: var(--el-text-color-secondary); }
.trace-time { margin-left: auto; color: var(--el-text-color-disabled); font-size: var(--kk-font-size-xs); }
.trace-spans {
  display: flex;
  flex-wrap: wrap;
  gap: 2px;
}
.trace-span {
  flex: 1;
  min-width: 80px;
  max-width: 160px;
}
.span-bar {
  padding: 4px 8px;
  border-radius: var(--kk-radius-xs) var(--kk-radius-xs) 0 0;
  text-align: center;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.bar-ok { background: var(--el-color-success); }
.bar-blocked { background: var(--el-color-danger); }
.bar-pending { background: var(--el-color-warning); }
.bar-error { background: var(--el-text-color-secondary); }
.span-detail {
  padding: 3px 6px;
  background: var(--kk-text-invert);
  border: 1px solid var(--kk-border);
  border-top: none;
  border-radius: 0 0 6px 6px;
  font-size: var(--kk-font-size-2xs);
  color: var(--el-text-color-secondary);
  line-height: 1.5;
  word-break: break-all;
}
.span-status { font-weight: 600; }
.text-ok { color: var(--el-color-success); }
.text-blocked { color: var(--el-color-danger); }
.text-pending { color: var(--el-color-warning); }
.text-error { color: var(--el-text-color-secondary); }
.span-duration { margin-left: 4px; color: var(--el-text-color-disabled); }
.span-message { display: block; margin-top: 2px; color: var(--el-text-color-disabled); }
.mono { font-family: 'SF Mono', Monaco, monospace; }
</style>
