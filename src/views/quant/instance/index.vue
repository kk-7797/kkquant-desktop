<template>
  <div class="page-container">
    <BreadcrumbNav />

    <PageHeader title="实盘实例">
      <template #actions>
        <!-- SSE 连接状态 -->
        <div class="stream-indicator">
          <span class="stream-dot" :class="streamStatusClass" />
          <span class="stream-label">{{ streamStatusText }}</span>
        </div>
      </template>
    </PageHeader>

    <!-- 操作栏 -->
    <div class="toolbar">
      <div class="toolbar-left">
        <el-button v-permission="['quant:instance:start']" type="primary" :icon="Plus" @click="showStartDialog = true">
          启动实例
        </el-button>
      </div>
      <div class="toolbar-right">
        <el-button :icon="Refresh" @click="loadInstances">刷新</el-button>
      </div>
    </div>

    <el-alert v-if="marketStatesError" type="warning" :closable="false" show-icon :title="`行情流状态读取失败（实例行情降级标识可能缺失）：${marketStatesError}`" style="margin-bottom: 12px">
      <el-button size="small" plain @click="loadMarketStates">重试</el-button>
    </el-alert>

    <!-- 实例总览图表 -->
    <InstanceOverviewCharts :instances="instances" :heartbeats="heartbeats" />

    <!-- 实例卡片列表 -->
    <div v-if="instances.length" class="instance-grid">
      <InstanceCard
        v-for="inst in instances"
        :key="inst.instanceId"
        :inst="inst"
        :heartbeats="heartbeats"
        :starting-ids="startingIds"
        :stopping-ids="stoppingIds"
        :pause-ids="pauseIds"
        :deleting-ids="deletingIds"
        :market-state-text="marketStateText"
        :market-state-text-class="marketStateTextClass"
        :market-state-row-class="marketStateRowClass"
        @open-signal="(inst: any) => openSignalDrawer(inst)"
        @open-log="(inst: any) => openLogDrawer(inst)"
        @go-terminal="goTerminal"
        @stop="handleStop"
        @pause="handlePause"
        @start="handleStart"
        @delete="handleDelete"
      />
    </div>

    <StateBlock v-else-if="loadError" type="error" :title="`实例加载失败：${loadError}`">
      <el-button type="primary" @click="loadInstances">重试</el-button>
    </StateBlock>

    <StateBlock v-else-if="!loading" type="empty" title="暂无运行实例">
      <el-button type="primary" @click="router.push('/quant/strategy')">去发布策略</el-button>
      <el-button @click="router.push('/quant/dev-studio')">策略开发</el-button>
    </StateBlock>

    <div v-if="loading" class="loading-mask">
      <el-icon aria-hidden="true" class="is-loading" size="32"><Loading /></el-icon>
    </div>

    <!-- 启动实例对话框 -->
    <StartInstanceDialog
      v-model="showStartDialog"
      :starting-new="startingNew"
      :start-form="startForm"
      @update:start-form="Object.assign(startForm, $event)"
      :start-dialog="startDialog"
      :published-strategies="publishedStrategies"
      :strategies-error="publishedStrategiesError"
      :config-status-error="configStatusError"
      :selected-strategy-version="selectedStrategyVersion"
      :relay-accounts="relayAccounts"
      :relay-accounts-loading="relayAccountsLoading"
      :relay-accounts-error="relayAccountsError"
      @open="onStartDialogOpen"
      @strategy-change="onStrategyChange"
      @account-change="recomputeStartDialogCanStart"
      @refresh-config="loadStartDialogConfigStatus"
      @refresh-strategies="loadPublishedStrategies"
      @refresh-accounts="loadRelayAccounts"
      @start-new="handleStartNew"
    />

    <!-- 启动确认对话框（强制确认机制） -->
    <ConfirmStartDialog
      v-model="showConfirmDialog"
      :confirm-target="confirmTarget"
      @confirm="confirmStart"
    />

    <!-- 信号记录抽屉（按实例查看信号+成交回报） -->
    <SignalRecordDrawer
      v-model="signalDrawerVisible"
      :drawer-instance="drawerInstance"
      :drawer-signals="drawerSignals"
      :drawer-traces="drawerTraces"
      :drawer-trace-error="drawerTraceError"
      :trace-active-tab="traceActiveTab"
      @update:trace-active-tab="traceActiveTab = $event"
      @retry-trace="reloadDrawerTrace"
      @close="closeSignalDrawer"
    />

    <!-- 运行日志抽屉 -->
    <RunLogDrawer
      v-model="logDrawerVisible"
      :log-drawer-instance="logDrawerInstance"
      :engine-logs="engineLogs"
      :log-error="logError"
      :log-level="logLevel"
      :include-public-logs="includePublicLogs"
      :log-container="logContainer"
      @update:log-level="logLevel = $event"
      @update:include-public-logs="includePublicLogs = $event"
      @update:log-container="logContainer = $event"
      @reset-logs="resetEngineLogs"
      @retry-logs="loadEngineLogs"
      @close="closeLogDrawer"
    />

  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, shallowReactive } from 'vue'
import { Plus, Refresh, Loading } from '@element-plus/icons-vue'
import { useQuantStream } from '@/composables/useQuantStream'
import {
  getInstanceList, resumeInstance, stopInstance, pauseInstance, deleteInstance,
} from '@/api/modules/quant'
import type {
  InstanceStatusPayload,
  InstanceHeartbeatPayload,
} from '@/types/quant-stream'
import PageHeader from '@/components/business/PageHeader.vue'
import BreadcrumbNav from '@/components/business/BreadcrumbNav.vue'
import { useRoute, useRouter } from 'vue-router'
import InstanceOverviewCharts from './components/InstanceOverviewCharts.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import InstanceCard from './components/InstanceCard.vue'
import StartInstanceDialog from './components/StartInstanceDialog.vue'
import ConfirmStartDialog from './components/ConfirmStartDialog.vue'
import SignalRecordDrawer from './components/SignalRecordDrawer.vue'
import RunLogDrawer from './components/RunLogDrawer.vue'
import {
  runInstanceOp, confirmRiskOp, requiresTypedConfirm,
  type InstanceItemLike,
} from './composables/useInstanceOps'
import { useMarketStates } from './composables/useMarketStates'
import { useSignalDrawer } from './composables/useSignalDrawer'
import { useLogDrawer } from './composables/useLogDrawer'
import { useStartDialog } from './composables/useStartDialog'

const router = useRouter()
const route = useRoute()

// ==================== SSE 实时流 ====================
const stream = useQuantStream({ autoConnect: true })

const streamStatusText = computed(() => {
  const map: Record<string, string> = {
    idle: '流未连接', connecting: '连接中', connected: '实时流已连接',
    reconnecting: '重连中', error: '连接异常', closed: '流已关闭'
  }
  return map[stream.status.value] ?? '未知'
})
const streamStatusClass = computed(() => {
  const map: Record<string, string> = {
    idle: 'dot-idle', connecting: 'dot-connecting', connected: 'dot-connected',
    reconnecting: 'dot-reconnecting', error: 'dot-error', closed: 'dot-closed'
  }
  return map[stream.status.value] ?? 'dot-idle'
})

// ==================== 页面数据 ====================

interface InstanceItem extends InstanceStatusPayload {
  initialCapital?: number
  remark?: string
}

const loading = ref(false)
const loadError = ref('')
const instances = ref<InstanceItem[]>([])
const heartbeats = shallowReactive<Record<string, InstanceHeartbeatPayload>>({})

// 启动/停止/暂停/删除操作中状态
const startingIds = reactive(new Set<string>())
const stoppingIds = reactive(new Set<string>())
const pauseIds = reactive(new Set<string>())
const deletingIds = reactive(new Set<string>())

// ==================== 行情流状态 ====================
const {
  marketStateText, marketStateTextClass, marketStateRowClass, marketStatesError, loadMarketStates,
} = useMarketStates()

// ==================== 信号记录抽屉 ====================
const {
  signalDrawerVisible, drawerInstance, drawerSignals, drawerTraces, drawerTraceError, traceActiveTab,
  openSignalDrawer, reloadDrawerTrace, closeSignalDrawer,
} = useSignalDrawer(stream)

// ==================== 运行日志抽屉 ====================
const {
  logDrawerVisible, logDrawerInstance, engineLogs, logError, logLevel, includePublicLogs,
  logContainer, openLogDrawer, closeLogDrawer, resetEngineLogs, loadEngineLogs,
} = useLogDrawer()

// ==================== 启动实例对话框 ====================
const {
  showStartDialog, startingNew, startForm, startDialog,
  publishedStrategies, publishedStrategiesError, selectedStrategyVersion,
  relayAccounts, relayAccountsLoading, relayAccountsError, configStatusError,
  showConfirmDialog, confirmTarget,
  recomputeStartDialogCanStart, loadStartDialogConfigStatus, onStartDialogOpen,
  loadPublishedStrategies, loadRelayAccounts, onStrategyChange,
  handleStartNew, confirmStart,
} = useStartDialog({
  instances: instances as unknown as { value: InstanceItemLike[] },
  startingIds,
  loadInstances: () => loadInstances(),
})

// ==================== SSE 事件订阅 ====================

function subscribeInstance(instanceId: string) {
  // 实例状态变更
  stream.subscribeInstanceStatus(instanceId, (p: InstanceStatusPayload) => {
    const idx = instances.value.findIndex(i => i.instanceId === instanceId)
    if (idx >= 0) {
      // 替换而不是整体赋值（保持响应式）
      Object.assign(instances.value[idx], p)
    } else {
      instances.value.push(p as InstanceItem)
    }
    if (p.status === 'STOPPED' || p.status === 'ERROR') {
      delete heartbeats[instanceId]
    }
  })
  // 心跳
  stream.subscribeHeartbeat(instanceId, (h: InstanceHeartbeatPayload) => {
    heartbeats[instanceId] = h
  })
}

function goTerminal(inst: InstanceItem) {
  router.push(`/quant/instance/${inst.instanceId}/terminal`)
}

// ==================== 加载实例列表 ====================

async function loadInstances() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getInstanceList({ pageSize: 100 })
    const raw = res.data?.data ?? res.data
    const list = Array.isArray(raw) ? raw : (raw?.records ?? [])
    // 列表接口不返回 strategyName，按 strategyId 用已发布策略补全
    if (!publishedStrategies.value.length) await loadPublishedStrategies()
    list.forEach((inst: InstanceItem) => {
      if (!inst.strategyName && inst.strategyId) {
        inst.strategyName = publishedStrategies.value.find(s => s.strategyId === inst.strategyId)?.strategyName ?? ''
      }
      if (inst.instanceId) subscribeInstance(inst.instanceId)
    })
    instances.value = list
    // P0 加固 2.4：并行拉实例状态快照（含 market_state），供卡片显示行情降级/恢复提示
    void loadMarketStates()
  } catch (e) {
    // 加载失败不能落成“暂无实例”，否则用户会以为实例被清空/重复启动
    instances.value = []
    loadError.value = (e as Error).message || '未知错误'
  } finally {
    loading.value = false
  }
}

// ==================== 实例操作 ====================

async function handleStart(inst: InstanceItem) {
  startingIds.add(inst.instanceId)
  try {
    // 乐观置为 INIT（启动中），失败自动回滚
    await runInstanceOp(inst as unknown as InstanceItemLike, '启动', 'INIT', () => resumeInstance(inst.instanceId), {
      instances: instances as unknown as { value: InstanceItemLike[] },
      loadInstances: () => loadInstances(),
    })
    subscribeInstance(inst.instanceId)
  } finally {
    startingIds.delete(inst.instanceId)
  }
}

async function handleStop(inst: InstanceItem) {
  const holdings = inst.positions?.length ?? 0
  const signalCount = heartbeats[inst.instanceId]?.signalCount ?? 0
  const ok = await confirmRiskOp({
    op: '停止',
    title: '停止实盘实例',
    inst: inst as unknown as InstanceItemLike,
    impacts: [
      '停止后策略不再产生新的交易信号',
      holdings > 0
        ? `当前持有 ${holdings} 个标的，停止不会自动平仓，需手动处理持仓`
        : '当前无持仓',
      signalCount ? `本次运行已产生 ${signalCount} 个信号` : '',
      '已发出的委托不会被撤销，仍可能成交',
    ],
    requireTypedConfirm: requiresTypedConfirm(inst as unknown as InstanceItemLike),
  })
  if (!ok) return

  stoppingIds.add(inst.instanceId)
  try {
    await runInstanceOp(inst as unknown as InstanceItemLike, '停止', 'STOPPED', () => stopInstance(inst.instanceId), {
      instances: instances as unknown as { value: InstanceItemLike[] },
      loadInstances: () => loadInstances(),
    })
    delete heartbeats[inst.instanceId]
  } finally {
    stoppingIds.delete(inst.instanceId)
  }
}

async function handlePause(inst: InstanceItem) {
  pauseIds.add(inst.instanceId)
  try {
    await runInstanceOp(inst as unknown as InstanceItemLike, '暂停', 'PAUSED', () => pauseInstance(inst.instanceId), {
      instances: instances as unknown as { value: InstanceItemLike[] },
      loadInstances: () => loadInstances(),
    })
  } finally {
    pauseIds.delete(inst.instanceId)
  }
}

async function handleDelete(inst: InstanceItem) {
  const running = inst.status === 'RUNNING' || inst.status === 'PAUSED'
  const ok = await confirmRiskOp({
    op: '删除',
    title: '删除实盘实例',
    inst: inst as unknown as InstanceItemLike,
    impacts: [
      '实例配置与运行记录将被删除，且不可恢复',
      '关联的信号与成交记录会保留',
      running ? '实例仍在运行中，建议先停止再删除' : '',
    ],
    requireTypedConfirm: requiresTypedConfirm(inst as unknown as InstanceItemLike),
  })
  if (!ok) return

  deletingIds.add(inst.instanceId)
  try {
    await runInstanceOp(inst as unknown as InstanceItemLike, '删除', undefined, () => deleteInstance(inst.instanceId), {
      instances: instances as unknown as { value: InstanceItemLike[] },
      loadInstances: () => loadInstances(),
    })
    instances.value = instances.value.filter(i => i.instanceId !== inst.instanceId)
  } finally {
    deletingIds.delete(inst.instanceId)
  }
}

onMounted(async () => {
  loadPublishedStrategies()
  loadRelayAccounts()
  await loadInstances()
  // B3-6 实体深链：命令面板带 instanceId 进入时直达该实例终端
  const iid = route.query.instanceId
  if (typeof iid === 'string' && iid) {
    const hit = instances.value.find((inst) => inst.instanceId === iid)
    if (hit) goTerminal(hit)
  }
})
</script>

<style scoped lang="scss">
@use './styles/index.scss';
</style>
