<template>
  <div class="realtime-test-page">
    <PageHeader
      title="实盘测试（倍速回放）"
      description="按历史 K 线倍速回放验证策略信号；回放不经过风控、交易通道与下单。"
    />

    <el-row :gutter="16">
      <el-col :span="9">
        <PageCard title="启动测试">
          <el-form label-width="90px">
            <el-form-item label="策略" required>
              <StrategySelect v-model="form.strategyId" placeholder="选择策略" />
            </el-form-item>
            <el-form-item label="起始日期" required>
              <el-date-picker v-model="form.startDate" type="date" value-format="YYYY-MM-DD" />
            </el-form-item>
            <el-form-item label="结束日期" required>
              <el-date-picker v-model="form.endDate" type="date" value-format="YYYY-MM-DD" />
            </el-form-item>
            <el-form-item label="倍速">
              <el-input-number v-model="form.speed" :min="1" :max="100" />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="starting" @click="start">启动</el-button>
            </el-form-item>
          </el-form>
          <el-alert v-if="startResult" type="success" :closable="false" :title="`已启动 testId: ${startResult}`" />
        </PageCard>
      </el-col>

      <el-col :span="15">
        <PageCard title="运行中的测试">
          <StateBlock v-if="sessionsError" type="error" :title="`回放会话加载失败：${sessionsError}`">
            <el-button type="primary" size="small" @click="loadSessions">重试</el-button>
          </StateBlock>
          <DataTable v-else :data="sessions" :loading="sessLoading" stripe>
            <el-table-column prop="testId" label="testId" min-width="140" show-overflow-tooltip />
            <el-table-column prop="strategyId" label="策略ID" width="100" />
            <el-table-column prop="status" label="状态" width="110">
              <template #default="{ row }">
                <StatusTag :status="row.status" :map="REALTIME_STATUS_MAP" />
              </template>
            </el-table-column>
            <el-table-column prop="createdAt" label="创建时间" min-width="160" />
            <el-table-column label="操作" width="180" align="center">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="pick(row)">查看</el-button>
                <el-button link type="danger" size="small" @click="stop(row)">停止</el-button>
              </template>
            </el-table-column>
          </DataTable>
        </PageCard>
      </el-col>
    </el-row>

    <PageCard v-if="activeTestId" :title="`测试实例 ${activeTestId} 信号与追踪`">
      <el-tabs v-model="tab">
        <el-tab-pane label="信号明细" name="signals">
          <StateBlock v-if="signalsError" type="error" :title="`信号明细加载失败：${signalsError}`">
            <el-button type="primary" size="small" @click="loadSignals">重试</el-button>
          </StateBlock>
          <DataTable v-else :data="signals" :loading="sigLoading" stripe @refresh="loadSignals">
            <el-table-column v-for="col in sigCols" :key="col" :prop="col" :label="col" min-width="130" show-overflow-tooltip />
          </DataTable>
        </el-tab-pane>
        <el-tab-pane label="全链路追踪" name="trace">
          <StateBlock v-if="traceError" type="error" :title="`全链路追踪加载失败：${traceError}`">
            <el-button type="primary" size="small" @click="loadTrace">重试</el-button>
          </StateBlock>
          <DataTable v-else :data="traces" :loading="traceLoading" stripe @refresh="loadTrace">
            <el-table-column v-for="col in traceCols" :key="col" :prop="col" :label="col" min-width="130" show-overflow-tooltip />
          </DataTable>
        </el-tab-pane>
      </el-tabs>
    </PageCard>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import ElMessage from 'element-plus/es/components/message/index'
import {
  startRealtimeTest,
  stopRealtimeTest,
  listRealtimeSessions,
  realtimeSignals,
  realtimeTrace,
} from '@/api/modules/quant-tools'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import StrategySelect from '@/components/business/StrategySelect.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { unwrapApi } from '@/utils/api-response'

defineOptions({ name: 'QuantRealtimeTest' })

interface RealtimeSession {
  testId: string
  strategyId: number | string
  status: string
  createdAt: string
}

type SignalRow = Record<string, unknown>
type TraceRow = Record<string, unknown>

const REALTIME_STATUS_MAP: Record<string, { text: string; tone: 'ok' | 'muted' }> = {
  RUNNING: { text: '运行中', tone: 'ok' },
  STOPPED: { text: '已停止', tone: 'muted' },
  FINISHED: { text: '已结束', tone: 'muted' },
}

const form = ref<{ strategyId: string | undefined; startDate: string; endDate: string; speed: number }>({
  strategyId: undefined,
  startDate: '',
  endDate: '',
  speed: 10,
})
const starting = ref(false)
const startResult = ref('')

const sessLoading = ref(false)
const sessions = ref<RealtimeSession[]>([])
const sessionsError = ref('')
const activeTestId = ref('')
const tab = ref('signals')

const sigLoading = ref(false)
const signals = ref<SignalRow[]>([])
const sigCols = ref<string[]>([])
const signalsError = ref('')
const traceLoading = ref(false)
const traces = ref<TraceRow[]>([])
const traceCols = ref<string[]>([])
const traceError = ref('')

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  if (typeof e === 'string' && e) return e
  return fallback
}

function colKeys(rows: Record<string, unknown>[]): string[] {
  return rows.length ? Object.keys(rows[0]) : []
}

async function start() {
  if (!form.value.strategyId || !form.value.startDate || !form.value.endDate) {
    ElMessage.warning('请选择策略并填写起止日期')
    return
  }
  starting.value = true
  try {
    const r = await startRealtimeTest({
      strategyId: form.value.strategyId,
      startDate: form.value.startDate,
      endDate: form.value.endDate,
      speed: Number(form.value.speed),
    })
    const started = unwrapApi<{ testId?: string } | string>(r)
    startResult.value = typeof started === 'string' ? started : started?.testId ?? ''
    ElMessage.success('已启动')
    await loadSessions()
  } catch (e) {
    ElMessage.error('启动失败：' + errTextOf(e, '未知错误'))
  } finally {
    starting.value = false
  }
}

async function loadSessions() {
  sessLoading.value = true
  sessionsError.value = ''
  try {
    const res = await listRealtimeSessions()
    sessions.value = unwrapApi<RealtimeSession[]>(res) || []
  } catch (e) {
    sessions.value = []
    sessionsError.value = errTextOf(e, '未知错误')
  } finally {
    sessLoading.value = false
  }
}

async function pick(row: unknown) {
  const r = row as RealtimeSession
  activeTestId.value = r.testId
  tab.value = 'signals'
  loadSignals()
  loadTrace()
}

async function stop(row: unknown) {
  const r = row as RealtimeSession
  try {
    await stopRealtimeTest(r.testId)
    ElMessage.success('已停止')
    await loadSessions()
  } catch (e) {
    ElMessage.error('停止失败：' + errTextOf(e, '未知错误'))
  }
}

async function loadSignals() {
  if (!activeTestId.value) return
  sigLoading.value = true
  signalsError.value = ''
  try {
    signals.value = unwrapApi<SignalRow[]>(await realtimeSignals(activeTestId.value)) || []
    sigCols.value = colKeys(signals.value)
  } catch (e) {
    signals.value = []
    sigCols.value = []
    signalsError.value = errTextOf(e, '未知错误')
  } finally {
    sigLoading.value = false
  }
}

async function loadTrace() {
  if (!activeTestId.value) return
  traceLoading.value = true
  traceError.value = ''
  try {
    traces.value = unwrapApi<TraceRow[]>(await realtimeTrace(activeTestId.value)) || []
    traceCols.value = colKeys(traces.value)
  } catch (e) {
    traces.value = []
    traceCols.value = []
    traceError.value = errTextOf(e, '未知错误')
  } finally {
    traceLoading.value = false
  }
}

onMounted(loadSessions)
</script>

<style scoped>
.realtime-test-page { padding: 20px; }
</style>
