<!-- 运行详情抽屉（B3-4-4e）：只读展示运行参数网格 + 事件时间线；open 由父层 v-model 控制，数据全部经 props 传入。 -->
<script setup lang="ts">
import type { LocalAccount, LocalRun, LocalRunEvent } from '@/api/modules/local'
import StateBlock from '@/components/common/StateBlock.vue'
import {
  accountLabel,
  channelText,
  eventTagOf,
  eventText,
  modeMeta,
  moneyText,
  statusMeta,
  symbolText,
} from '@/utils/runs-view'

defineProps<{
  open: boolean
  run: LocalRun | null
  accounts: LocalAccount[]
  events: LocalRunEvent[]
  loading: boolean
  refreshError?: string
}>()

const emit = defineEmits<{ (e: 'update:open', v: boolean): void; (e: 'retry'): void }>()
</script>

<template>
  <el-drawer
    :model-value="open"
    title="运行详情"
    size="460px"
    @update:model-value="(v) => emit('update:open', v)"
  >
    <div v-if="run" class="detail">
      <div class="detail-grid">
        <div><span>策略</span><b>{{ run.strategyName }}</b></div>
        <div><span>模式</span><b>{{ modeMeta(run.mode).label }}</b></div>
        <div><span>通道</span><b>{{ channelText(run) }}</b></div>
        <div><span>执行账户</span><b>{{ accountLabel(accounts, run.accountSlot) }}</b></div>
        <div><span>运行额度</span><b>{{ moneyText(run.capital) }}</b></div>
        <div><span>标的</span><b>{{ symbolText(run) }}</b></div>
        <div>
          <span>状态</span>
          <b>
            {{ statusMeta(run.status).label }}
            <template v-if="run.status === 'running' && run.phase === 'waiting_open'">
              · 等待开盘 {{ (run.nextOpenAt || '').slice(11, 16) || '09:30' }}
            </template>
            <template v-else-if="run.status === 'running' && run.phase === 'trading'">
              · 盯盘中
            </template>
          </b>
        </div>
        <div><span>tick 次数</span><b>{{ run.tickCount }}</b></div>
        <div><span>启动时间</span><b>{{ run.createdAt?.slice(0, 19) || '—' }}</b></div>
        <div>
          <span>本 run 持仓</span>
          <b>
            {{ Object.entries(run.positions || {}).map(([k, v]) => `${k}×${v}`).join('、') || '无' }}
          </b>
        </div>
      </div>
      <el-alert
        v-if="run.lastError"
        type="warning"
        :closable="false"
        show-icon
        class="confirm-card"
        :title="run.lastError"
      />
      <el-alert
        v-if="refreshError"
        type="warning"
        :closable="false"
        show-icon
        :title="`详情读取失败：${refreshError}`"
      >
        <el-button size="small" plain @click="emit('retry')">重试</el-button>
      </el-alert>
      <h4>事件记录（最近 {{ events.length }} 条）</h4>
      <div v-if="loading" class="muted">加载中…</div>
      <el-timeline v-else-if="events.length">
        <el-timeline-item
          v-for="ev in events"
          :key="ev.id"
          :type="eventTagOf(ev.kind)"
          :timestamp="ev.ts?.slice(0, 19)"
        >
          <div class="ev-line">
            <el-tag v-if="ev.symbol" size="small" effect="plain">{{ ev.symbol }}</el-tag>
            <span>{{ eventText(ev, run || {}) }}</span>
          </div>
        </el-timeline-item>
      </el-timeline>
      <StateBlock
        v-else
        type="empty"
        size="small"
        title="还没有事件"
        description="交易时段内产生信号后会在这里记录；也可以点列表里的「手动执行」验证链路"
      />
    </div>
  </el-drawer>
</template>

<style scoped lang="scss">
.detail-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px 16px;
  margin-bottom: 14px;

  div {
    display: flex;
    flex-direction: column;

    span {
      color: var(--el-text-color-secondary);
      font-size: var(--kk-font-size-sm);
    }

    b {
      font-size: var(--kk-font-size-body);
      word-break: break-all;
    }
  }
}

h4 {
  margin: 16px 0 8px;
  font-size: var(--kk-font-size-body);
}

.ev-line {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--kk-font-size-sm);
}

.confirm-card {
  margin: 10px 0 4px;
}

.muted {
  margin-top: 10px;
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-sm);
}
</style>
