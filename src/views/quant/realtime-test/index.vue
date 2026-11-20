<template>
  <div class="realtime-test-page">
    <TitleArea title="实盘测试（倍速回放）" subtitle="按历史 K 线倍速回放验证策略信号，不经过风控 / 交易通道 / 下单" />

    <el-row :gutter="16">
      <el-col :span="9">
        <el-card shadow="never" header="启动测试">
          <el-form label-width="90px">
            <el-form-item label="策略ID" required><el-input v-model="form.strategyId" /></el-form-item>
            <el-form-item label="起始日期" required><el-date-picker v-model="form.startDate" type="date" value-format="YYYY-MM-DD" /></el-form-item>
            <el-form-item label="结束日期" required><el-date-picker v-model="form.endDate" type="date" value-format="YYYY-MM-DD" /></el-form-item>
            <el-form-item label="倍速"><el-input-number v-model="form.speed" :min="1" :max="100" /></el-form-item>
            <el-form-item><el-button type="primary" :loading="starting" @click="start">启动</el-button></el-form-item>
          </el-form>
          <el-alert v-if="startResult" type="success" :closable="false" :title="'已启动 testId: ' + startResult" />
        </el-card>
      </el-col>

      <el-col :span="15">
        <el-card shadow="never" v-loading="sessLoading" header="运行中的测试">
          <el-table :data="sessions" stripe>
            <el-table-column prop="testId" label="testId" min-width="140" show-overflow-tooltip />
            <el-table-column prop="strategyId" label="策略ID" width="100" />
            <el-table-column prop="status" label="状态" width="110">
              <template #default="{ row }"><el-tag :type="row.status === 'RUNNING' ? 'success' : 'info'" size="small">{{ row.status }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="createdAt" label="创建时间" min-width="160" />
            <el-table-column label="操作" width="180" align="center">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="pick(row)">查看</el-button>
                <el-button link type="danger" size="small" @click="stop(row)">停止</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" style="margin-top:16px" v-if="activeTestId" :header="`测试实例 ${activeTestId} 信号与追踪`">
      <el-tabs v-model="tab">
        <el-tab-pane label="信号明细" name="signals">
          <DataTable :data="signals" :loading="sigLoading" stripe @refresh="loadSignals">
            <el-table-column v-for="col in sigCols" :key="col" :prop="col" :label="col" min-width="130" show-overflow-tooltip />
          </DataTable>
        </el-tab-pane>
        <el-tab-pane label="全链路追踪" name="trace">
          <DataTable :data="traces" :loading="traceLoading" stripe @refresh="loadTrace">
            <el-table-column v-for="col in traceCols" :key="col" :prop="col" :label="col" min-width="130" show-overflow-tooltip />
          </DataTable>
        </el-tab-pane>
      </el-tabs>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import ElMessage from 'element-plus/es/components/message/index'
import { startRealtimeTest, stopRealtimeTest, listRealtimeSessions, realtimeSignals, realtimeTrace } from '@/api/modules/quant-tools'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'

defineOptions({ name: 'QuantRealtimeTest' })

const form = ref({ strategyId: '', startDate: '', endDate: '', speed: 10 })
const starting = ref(false)
const startResult = ref('')

const sessLoading = ref(false)
const sessions = ref<any[]>([])
const activeTestId = ref('')
const tab = ref('signals')

const sigLoading = ref(false)
const signals = ref<any[]>([])
const sigCols = ref<string[]>([])
const traceLoading = ref(false)
const traces = ref<any[]>([])
const traceCols = ref<string[]>([])

function colKeys(rows: any[]) { return rows.length ? Object.keys(rows[0]) : [] }

async function start() {
  if (!form.value.strategyId || !form.value.startDate || !form.value.endDate) { ElMessage.warning('请填写策略ID与起止日期'); return }
  starting.value = true
  try {
    const r = await startRealtimeTest({ ...form.value, speed: Number(form.value.speed) })
    startResult.value = (r as any)?.data?.data?.testId ?? ((r as any)?.data?.data)
    ElMessage.success('已启动'); await loadSessions()
  } catch (e: any) { ElMessage.error('启动失败：' + (e?.message || '')) } finally { starting.value = false }
}
async function loadSessions() {
  sessLoading.value = true
  try { const r = await listRealtimeSessions(); sessions.value = (r as any)?.data?.data || [] } finally { sessLoading.value = false }
}
async function pick(row: any) { activeTestId.value = row.testId; tab.value = 'signals'; loadSignals(); loadTrace() }
async function stop(row: any) { try { await stopRealtimeTest(row.testId); ElMessage.success('已停止'); await loadSessions() } catch (e: any) { ElMessage.error('停止失败：' + (e?.message || '')) } }
async function loadSignals() {
  if (!activeTestId.value) return
  sigLoading.value = true
  try { const r = await realtimeSignals(activeTestId.value); signals.value = (r as any)?.data?.data || []; sigCols.value = colKeys(signals.value) } finally { sigLoading.value = false }
}
async function loadTrace() {
  if (!activeTestId.value) return
  traceLoading.value = true
  try { const r = await realtimeTrace(activeTestId.value); traces.value = (r as any)?.data?.data || []; traceCols.value = colKeys(traces.value) } finally { traceLoading.value = false }
}
onMounted(loadSessions)
</script>

<style scoped>
.realtime-test-page { padding: 20px; }
</style>
