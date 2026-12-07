<template>
  <div class="engine-page">
    <TitleArea title="用户引擎管理" :subtitle="`隔离模式：${isolationMode || '未知'}`" />

    <el-card shadow="never" v-loading="loading">
      <template #header>
        <div class="card-head">
          <span>引擎状态</span>
          <div>
            <el-button size="small" :type="state === 'RUNNING' ? 'danger' : 'success'" @click="toggle">{{ state === 'RUNNING' ? '停止' : '启动' }}</el-button>
            <el-button size="small" @click="restart">重启</el-button>
            <el-button size="small" :icon="Refresh" @click="load">刷新</el-button>
          </div>
        </div>
      </template>

      <el-descriptions :column="3" border v-if="status">
        <el-descriptions-item label="状态">
          <el-tag :type="state === 'RUNNING' ? 'success' : 'info'" size="small">{{ state }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="gRPC 端口">{{ status.grpcPort }}</el-descriptions-item>
        <el-descriptions-item label="HTTP 端口">{{ status.httpPort }}</el-descriptions-item>
        <el-descriptions-item label="进程 PID">{{ status.processPid }}</el-descriptions-item>
        <el-descriptions-item label="CPU 限额">{{ status.cpuLimit }}</el-descriptions-item>
        <el-descriptions-item label="内存限额(MB)">{{ status.memoryLimitMb }}</el-descriptions-item>
        <el-descriptions-item label="启动时间">{{ status.startedAt || '-' }}</el-descriptions-item>
        <el-descriptions-item label="最后心跳">{{ status.lastHeartbeat || '-' }}</el-descriptions-item>
        <el-descriptions-item label="错误信息">{{ status.errorMsg || '-' }}</el-descriptions-item>
      </el-descriptions>
      <el-alert v-if="state === 'SHARED'" type="warning" :closable="false" title="当前为共享模式，不支持启停操作" />
    </el-card>

    <el-card shadow="never" style="margin-top: 16px">
      <el-tabs v-model="tab">
        <el-tab-pane label="资源指标" name="metrics">
          <pre class="box" v-if="metrics">{{ JSON.stringify(metrics, null, 2) }}</pre>
          <el-empty v-else description="引擎未运行" />
        </el-tab-pane>
        <el-tab-pane label="运行实例" name="instances">
          <DataTable :data="instances" :loading="instLoading" stripe @refresh="loadInstances">
            <el-table-column prop="instanceId" label="实例ID" width="120" />
            <el-table-column prop="strategyName" label="策略" min-width="160" />
            <el-table-column prop="state" label="状态" width="120" />
            <el-table-column prop="runningTime" label="运行时长" width="140" />
          </DataTable>
        </el-tab-pane>
        <el-tab-pane label="引擎日志" name="logs">
          <pre class="box log" v-loading="logLoading">{{ logText || '暂无日志' }}</pre>
        </el-tab-pane>
      </el-tabs>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, watch } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { getEngineStatus, startEngine, stopEngine, restartEngine, engineMetrics, engineInstances, engineLogs } from '@/api/modules/quant-tools'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'

defineOptions({ name: 'QuantEngine' })

const loading = ref(false)
const status = ref<any>(null)
const isolationMode = ref('')
const state = ref('')
const tab = ref('metrics')
const metrics = ref<any>(null)
const instances = ref<any[]>([])
const instLoading = ref(false)
const logText = ref('')
const logLoading = ref(false)

async function load() {
  loading.value = true
  try {
    const res = await getEngineStatus()
    const d = (res as any)?.data?.data
    status.value = d
    isolationMode.value = d?.isolationMode || ''
    state.value = d?.state || ''
    if (state.value === 'RUNNING') { loadMetrics(); loadInstances() }
  } finally { loading.value = false }
}
async function loadMetrics() { try { const r = await engineMetrics(); metrics.value = (r as any)?.data?.data } catch { /* ignore */ } }
async function loadInstances() { instLoading.value = true; try { const r = await engineInstances(); instances.value = (r as any)?.data?.data || [] } finally { instLoading.value = false } }
async function loadLogs() {
  logLoading.value = true
  try { const r = await engineLogs(1, 50); const d = (r as any)?.data?.data; logText.value = d?.lines ? d.lines.join('\n') : JSON.stringify(d || {}) } finally { logLoading.value = false }
}
async function toggle() { try { if (state.value === 'RUNNING') await stopEngine(); else await startEngine(); ElMessage.success('操作成功'); await load() } catch { /* ignore */ } }
async function restart() { try { await restartEngine(); ElMessage.success('已重启'); await load() } catch { /* ignore */ } }

watch(tab, v => { if (v === 'logs' && !logText.value) loadLogs() })
onMounted(load)
</script>

<style scoped>
.engine-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.box { background: var(--el-fill-color-light); padding: 12px; border-radius: var(--kk-radius-xs); font-size: var(--kk-font-size-sm); max-height: 360px; overflow: auto; }
.log { white-space: pre-wrap; }
</style>
