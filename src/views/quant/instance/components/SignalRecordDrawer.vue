<template>
  <el-drawer
    v-model="showModel"
    :title="`信号记录 — ${drawerInstance?.strategyName || drawerInstance?.instanceId || ''}`"
    direction="rtl"
    size="62%"
    :append-to-body="true"
    @close="$emit('close')"
  >
    <template v-if="drawerInstance">
      <div class="drawer-meta">
        <span class="meta-item">实例：<span class="mono">{{ drawerInstance.instanceId }}</span></span>
        <span class="meta-item">策略：{{ drawerInstance.strategyName || '-' }}</span>
        <span class="meta-item">版本：v{{ drawerInstance.version }}</span>
        <span class="meta-item">账户：{{ drawerInstance.accountId || '默认账户' }}</span>
      </div>
      <el-tabs v-model="localTab" class="drawer-tabs">
        <el-tab-pane label="信号记录" name="signals">
          <el-table :data="drawerSignals" stripe size="small" max-height="560" style="width:100%">
            <el-table-column prop="ts" label="时间" width="90">
              <template #default="{ row }">{{ formatTs(row.ts) }}</template>
            </el-table-column>
            <el-table-column prop="action" label="方向" width="70">
              <template #default="{ row }">
                <el-tag :type="row.action === 'BUY' ? 'success' : row.action === 'SELL' ? 'danger' : 'info'" size="small">{{ row.action }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="symbol" label="标的" width="100" />
            <el-table-column prop="quantity" label="数量" width="70" />
            <el-table-column label="风控" width="80">
              <template #default="{ row }">
                <el-tag
                  :type="row.riskDecision === 'PASS' ? 'success' : row.riskDecision === 'REJECT' ? 'danger' : 'warning'"
                  size="small"
                >{{ row.riskDecision || '-' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="成交状态" width="90">
              <template #default="{ row }">
                <el-tag :type="fillStatusType(row.fillStatus)" size="small">{{ row.fillStatus || '待成交' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="relayOrderId" label="通道单号" width="140" show-overflow-tooltip>
              <template #default="{ row }"><span class="mono">{{ row.channelOrderId || row.relayOrderId || '-' }}</span></template>
            </el-table-column>
            <el-table-column prop="fillPrice" label="成交价" width="80">
              <template #default="{ row }">{{ row.fillPrice ?? '-' }}</template>
            </el-table-column>
            <el-table-column label="原因/拒绝理由" min-width="160" show-overflow-tooltip>
              <template #default="{ row }">{{ row.fillStatus === 'REJECTED' ? (row.rejectReason || row.reason) : row.reason }}</template>
            </el-table-column>
          </el-table>
          <StateBlock v-if="!drawerSignals.length" type="empty" title="暂无信号" description="运行中实例的信号将实时推送" />
        </el-tab-pane>
        <el-tab-pane label="信号追踪" name="trace">
          <el-alert
            v-if="drawerTraceError"
            type="error"
            :closable="false"
            show-icon
            :title="`历史追踪读取失败：${drawerTraceError}`"
            style="margin-bottom: 12px"
          >
            <el-button size="small" plain @click="$emit('retry-trace')">重试</el-button>
          </el-alert>
          <SignalTraceTimeline v-if="!drawerTraceError || drawerTraces.length" :traces="drawerTraces" />
        </el-tab-pane>
      </el-tabs>
    </template>
  </el-drawer>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import SignalTraceTimeline from '../SignalTraceTimeline.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { formatTs, type InstanceItemLike } from '../composables/useInstanceOps'
import { fillStatusType, type DrawerSignalRow } from '../composables/useSignalDrawer'
import type { SignalTrace } from '@/api/modules/quant'

const props = defineProps<{
  modelValue: boolean
  drawerInstance: InstanceItemLike | null
  drawerSignals: DrawerSignalRow[]
  drawerTraces: SignalTrace[]
  drawerTraceError?: string
  traceActiveTab: 'signals' | 'trace'
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
  (e: 'update:traceActiveTab', v: 'signals' | 'trace'): void
  (e: 'retry-trace'): void
  (e: 'close'): void
}>()

const showModel = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const localTab = computed({
  get: () => props.traceActiveTab,
  set: (v) => emit('update:traceActiveTab', v as 'signals' | 'trace'),
})
</script>