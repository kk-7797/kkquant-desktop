<template>
  <div class="instance-card" :class="`card-${inst.status?.toLowerCase()}`">
    <!-- 卡片头部 -->
    <div class="card-header">
      <div class="card-title">
        <span class="instance-name">{{ inst.strategyName }}</span>
        <el-tag :type="(statusTagType(inst.status) as any)" size="small">
          {{ statusText(inst.status) }}
        </el-tag>
      </div>
      <div class="card-actions">
        <!-- 信号记录（所有状态可查看历史） -->
        <el-button size="small" link @click="$emit('open-signal', inst)">信号记录</el-button>
        <!-- 运行日志 -->
        <el-button size="small" link @click="$emit('open-log', inst)">日志</el-button>
        <!-- 终端 -->
        <el-button size="small" link type="primary" @click="$emit('go-terminal', inst)">终端</el-button>
        <!-- RUNNING: 停止/暂停按钮 -->
        <template v-if="inst.status === 'RUNNING'">
          <el-button
            v-permission="['quant:instance:stop_live']"
            type="danger"
            size="small"
            plain
            :loading="stoppingIds.has(inst.instanceId)"
            @click="$emit('stop', inst)"
          >停止</el-button>
          <el-button
            v-permission="['quant:instance:pause']"
            type="warning"
            size="small"
            plain
            :loading="pauseIds.has(inst.instanceId)"
            @click="$emit('pause', inst)"
          >暂停</el-button>
        </template>
        <!-- STOPPED/PAUSED/ERROR: 启动 + 删除按钮 -->
        <template v-else-if="inst.status !== 'INIT'">
          <el-button
            v-permission="['quant:instance:start_live']"
            type="success"
            size="small"
            :loading="startingIds.has(inst.instanceId)"
            @click="$emit('start', inst)"
          >启动</el-button>
          <el-button
            v-permission="['quant:instance:delete']"
            type="danger"
            size="small"
            link
            :loading="deletingIds.has(inst.instanceId)"
            @click="$emit('delete', inst)"
          >删除</el-button>
        </template>
        <!-- INIT: 启动中（乐观状态，失败会自动回滚） -->
        <template v-else>
          <span class="init-hint">
            <el-icon aria-hidden="true" class="is-loading" size="16"><Loading /></el-icon>
            启动中…
          </span>
        </template>
      </div>
    </div>

    <!-- 基本信息 -->
    <div class="card-body">
      <div class="info-row">
        <span class="info-label">实例ID</span>
        <span class="info-value mono">{{ inst.instanceId }}</span>
      </div>
      <div class="info-row">
        <span class="info-label">策略名称</span>
        <span class="info-value">{{ inst.strategyName || '-' }}</span>
      </div>
      <div class="info-row">
        <span class="info-label">策略版本</span>
        <span class="info-value">v{{ inst.version }}</span>
      </div>
      <div class="info-row">
        <span class="info-label">账户</span>
        <span class="info-value">{{ inst.accountId || '默认账户' }}</span>
      </div>
      <div class="info-row">
        <span class="info-label">交易渠道</span>
        <span class="info-value">
          <el-tag size="small" :type="CHANNEL_TAG[channelMeta.tone]" :title="channelMeta.desc">
            {{ channelMeta.label }}
          </el-tag>
        </span>
      </div>
      <div class="info-row">
        <span class="info-label">最后活动</span>
        <span class="info-value">{{ inst.lastBarTs ? formatTs(inst.lastBarTs) : '-' }}</span>
      </div>
      <div v-if="inst.startedAt" class="info-row">
        <span class="info-label">启动时间</span>
        <span class="info-value">{{ inst.startedAt }}</span>
      </div>
      <div v-if="inst.message" class="info-row error-row">
        <span class="info-label">状态信息</span>
        <span class="info-value error-text">{{ inst.message }}</span>
      </div>
      <!-- P0 加固 2.4：行情流状态提示（engine 落库 market_state，Java 侧只读消费） -->
      <div v-if="marketStateText(inst.instanceId)" class="info-row" :class="marketStateRowClass(inst.instanceId)">
        <span class="info-label">行情状态</span>
        <span class="info-value" :class="marketStateTextClass(inst.instanceId)">{{ marketStateText(inst.instanceId) }}</span>
      </div>
    </div>

    <!-- 性能指标（RUNNING 时显示心跳数据） -->
    <div v-if="inst.status === 'RUNNING' && heartbeats[inst.instanceId]" class="card-metrics">
      <div class="metric-item">
        <span class="metric-label">CPU</span>
        <el-progress :percentage="Math.round(((heartbeats[inst.instanceId]?.cpu ?? 0) * 100))" :stroke-width="4" :show-text="false" />
        <span class="metric-value">{{ ((heartbeats[inst.instanceId].cpu ?? 0) * 100).toFixed(0) }}%</span>
      </div>
      <div class="metric-item">
        <span class="metric-label">内存</span>
        <el-progress :percentage="Math.round(((heartbeats[inst.instanceId]?.mem ?? 0) * 100))" :stroke-width="4" :show-text="false" color="#67c23a" />
        <span class="metric-value">{{ ((heartbeats[inst.instanceId].mem ?? 0) * 100).toFixed(0) }}%</span>
      </div>
      <div class="metric-item">
        <span class="metric-label">延迟</span>
        <span class="metric-value highlight">{{ heartbeats[inst.instanceId].latencyMs ?? 0 }}ms</span>
      </div>
      <div class="metric-item">
        <span class="metric-label">今日信号</span>
        <span class="metric-value">{{ heartbeats[inst.instanceId].signalCount ?? 0 }}</span>
      </div>
    </div>

    <!-- 持仓快照 -->
    <div v-if="inst.positions?.length" class="positions-section">
      <div class="section-title">持仓快照</div>
      <div class="position-row header">
        <span>标的</span><span>数量</span><span>成本</span><span>市值</span><span>盈亏</span>
      </div>
      <div v-for="pos in inst.positions" :key="pos.symbol" class="position-row">
        <span class="mono">{{ pos.symbol }}</span>
        <span>{{ pos.quantity }}</span>
        <span>¥{{ pos.cost.toFixed(2) }}</span>
        <span>¥{{ pos.marketValue.toFixed(2) }}</span>
        <span :style="{ color: pos.pnl >= 0 ? 'var(--kk-finance-up)' : 'var(--kk-finance-down)' }">
          {{ pos.pnl >= 0 ? '+' : '' }}{{ pos.pnlRate.toFixed(2) }}%
        </span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Loading } from '@element-plus/icons-vue'
import type { InstanceHeartbeatPayload, InstanceStatusPayload } from '@/types/quant-stream'
import { statusText, statusTagType, formatTs } from '../composables/useInstanceOps'
import { channelLabel, type ChannelLabel } from '@/utils/channel-label'
import type { Tone } from '@/utils/personal-workbench'

const props = defineProps<{
  inst: InstanceStatusPayload
  heartbeats: Record<string, InstanceHeartbeatPayload>
  startingIds: Set<string>
  stoppingIds: Set<string>
  pauseIds: Set<string>
  deletingIds: Set<string>
  marketStateText: (instanceId: string) => string
  marketStateTextClass: (instanceId: string) => string
  marketStateRowClass: (instanceId: string) => string
}>()

const CHANNEL_TAG: Record<Tone, 'success' | 'warning' | 'danger' | 'info'> = {
  ok: 'success',
  warn: 'warning',
  error: 'danger',
  muted: 'info',
}

/** 渠道人话标签：空值显示「未指定」，不再缺省回退 relay */
const channelMeta = computed<ChannelLabel>(() => channelLabel(props.inst.brokerName))

defineEmits<{
  (e: 'open-signal', inst: InstanceStatusPayload): void
  (e: 'open-log', inst: InstanceStatusPayload): void
  (e: 'go-terminal', inst: InstanceStatusPayload): void
  (e: 'stop', inst: InstanceStatusPayload): void
  (e: 'pause', inst: InstanceStatusPayload): void
  (e: 'start', inst: InstanceStatusPayload): void
  (e: 'delete', inst: InstanceStatusPayload): void
}>()
</script>