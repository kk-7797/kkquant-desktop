<template>
  <div class="engine-page">
    <PageHeader title="用户引擎管理" :description="`隔离模式：${isolationMode || '未知'}`" />

    <PageCard title="引擎状态">
      <template #actions>
        <el-button size="small" :type="state === 'RUNNING' ? 'danger' : 'success'" @click="toggle">
          {{ state === 'RUNNING' ? '停止' : '启动' }}
        </el-button>
        <el-button size="small" @click="restart">重启</el-button>
        <el-button size="small" :icon="Refresh" @click="load">刷新</el-button>
      </template>

      <StateBlock v-if="statusError" type="error" :title="`引擎状态加载失败：${statusError}`">
        <el-button type="primary" size="small" @click="load">重试</el-button>
      </StateBlock>
      <el-descriptions v-else-if="status" :column="3" border>
        <el-descriptions-item label="状态">
          <StatusTag :status="state" :map="ENGINE_STATE_MAP" />
        </el-descriptions-item>
        <el-descriptions-item label="gRPC 端口">{{ status.grpcPort ?? '-' }}</el-descriptions-item>
        <el-descriptions-item label="HTTP 端口">{{ status.httpPort ?? '-' }}</el-descriptions-item>
        <el-descriptions-item label="进程 PID">{{ status.processPid ?? '-' }}</el-descriptions-item>
        <el-descriptions-item label="CPU 限额">{{ status.cpuLimit ?? '-' }}</el-descriptions-item>
        <el-descriptions-item label="内存限额(MB)">{{ status.memoryLimitMb ?? '-' }}</el-descriptions-item>
        <el-descriptions-item label="启动时间">{{ status.startedAt || '-' }}</el-descriptions-item>
        <el-descriptions-item label="最后心跳">{{ status.lastHeartbeat || '-' }}</el-descriptions-item>
        <el-descriptions-item label="错误信息">{{ status.errorMsg || '-' }}</el-descriptions-item>
      </el-descriptions>
      <el-alert v-if="state === 'SHARED'" type="warning" :closable="false" title="当前为共享模式，不支持启停操作" />
    </PageCard>

    <PageCard style="margin-top: 16px">
      <el-tabs v-model="tab">
        <el-tab-pane label="资源指标" name="metrics">
          <StateBlock v-if="metricsError" type="error" :title="`资源指标加载失败：${metricsError}`">
            <el-button type="primary" size="small" @click="loadMetrics">重试</el-button>
          </StateBlock>
          <ResultFields v-else :data="metrics" empty-text="引擎未运行" />
        </el-tab-pane>
        <el-tab-pane label="运行实例" name="instances">
          <StateBlock v-if="instancesError" type="error" :title="`运行实例加载失败：${instancesError}`">
            <el-button type="primary" size="small" @click="loadInstances">重试</el-button>
          </StateBlock>
          <DataTable v-else :data="instances" :loading="instLoading" stripe @refresh="loadInstances">
            <el-table-column prop="instanceId" label="实例ID" width="120" />
            <el-table-column prop="strategyName" label="策略" min-width="160" />
            <el-table-column prop="state" label="状态" width="120" />
            <el-table-column prop="runningTime" label="运行时长" width="140" />
          </DataTable>
        </el-tab-pane>
        <el-tab-pane label="引擎日志" name="logs">
          <el-alert v-if="logError" type="error" :closable="false" class="log-error">
            {{ logError }}
            <el-button link type="primary" @click="loadLogs">重试</el-button>
          </el-alert>
          <pre v-else class="box log" v-loading="logLoading">{{ logText || '暂无日志' }}</pre>
        </el-tab-pane>
      </el-tabs>
    </PageCard>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, watch } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import {
  getEngineStatus,
  startEngine,
  stopEngine,
  restartEngine,
  engineMetrics,
  engineInstances,
  engineLogs,
} from '@/api/modules/quant-tools'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import ResultFields from '@/components/business/ResultFields.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { unwrapApi } from '@/utils/api-response'

defineOptions({ name: 'QuantEngine' })

interface EngineStatus {
  isolationMode?: string
  state?: string
  grpcPort?: number | string
  httpPort?: number | string
  processPid?: number | string
  cpuLimit?: number | string
  memoryLimitMb?: number | string
  startedAt?: string
  lastHeartbeat?: string
  errorMsg?: string
}

interface EngineInstance {
  instanceId: string
  strategyName: string
  state: string
  runningTime: string
}

interface EngineLogResp {
  lines?: string[]
}

const ENGINE_STATE_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  RUNNING: { text: '运行中', tone: 'ok' },
  SHARED: { text: '共享模式', tone: 'warn' },
  STOPPED: { text: '已停止', tone: 'muted' },
  ERROR: { text: '异常', tone: 'error' },
}

const loading = ref(false)
const statusError = ref('')
const metricsError = ref('')
const instancesError = ref('')
const logError = ref('')
const status = ref<EngineStatus | null>(null)
const isolationMode = ref('')
const state = ref('')
const tab = ref('metrics')
const metrics = ref<Record<string, unknown> | null>(null)
const instances = ref<EngineInstance[]>([])
const instLoading = ref(false)
const logText = ref('')
const logLoading = ref(false)

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  if (typeof e === 'string' && e) return e
  return fallback
}

async function load() {
  loading.value = true
  statusError.value = ''
  try {
    const d = unwrapApi<EngineStatus>(await getEngineStatus())
    status.value = d
    isolationMode.value = d?.isolationMode || ''
    state.value = d?.state || ''
    if (state.value === 'RUNNING') {
      loadMetrics()
      loadInstances()
    }
  } catch (e) {
    status.value = null
    state.value = ''
    statusError.value = errTextOf(e, '未知错误')
  } finally {
    loading.value = false
  }
}

async function loadMetrics() {
  metricsError.value = ''
  try {
    metrics.value = unwrapApi<Record<string, unknown>>(await engineMetrics())
  } catch (e) {
    metrics.value = null
    metricsError.value = errTextOf(e, '未知错误')
  }
}

async function loadInstances() {
  instLoading.value = true
  instancesError.value = ''
  try {
    instances.value = unwrapApi<EngineInstance[]>(await engineInstances()) || []
  } catch (e) {
    instances.value = []
    instancesError.value = errTextOf(e, '未知错误')
  } finally {
    instLoading.value = false
  }
}

async function loadLogs() {
  logLoading.value = true
  logError.value = ''
  try {
    const d = unwrapApi<EngineLogResp>(await engineLogs(1, 50))
    logText.value = d?.lines?.length ? d.lines.join('\n') : '暂无日志行'
  } catch (e) {
    logText.value = ''
    logError.value = '日志加载失败：' + errTextOf(e, '未知错误')
  } finally {
    logLoading.value = false
  }
}

async function toggle() {
  try {
    if (state.value === 'RUNNING') await stopEngine()
    else await startEngine()
    ElMessage.success('操作成功')
    await load()
  } catch (e) {
    ElMessage.error('操作失败：' + errTextOf(e, '未知错误'))
  }
}

async function restart() {
  try {
    await restartEngine()
    ElMessage.success('已重启')
    await load()
  } catch (e) {
    ElMessage.error('重启失败：' + errTextOf(e, '未知错误'))
  }
}

watch(tab, (v) => {
  if (v === 'logs' && !logText.value) loadLogs()
})
onMounted(load)
</script>

<style scoped>
.engine-page { padding: 20px; }
.box { background: var(--el-fill-color-light); padding: 12px; border-radius: var(--kk-radius-xs); font-size: var(--kk-font-size-sm); max-height: 360px; overflow: auto; }
.log { white-space: pre-wrap; }
</style>
