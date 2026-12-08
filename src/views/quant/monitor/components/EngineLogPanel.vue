<template>
  <el-card shadow="never" class="logs-row">
    <template #header>
      <div class="card-header-flex">
        <span>引擎日志</span>
        <div class="logs-controls">
          <el-select v-model="logLevel" size="small" style="width: 110px" @change="resetLogs" aria-label="logLevel">
            <el-option label="全部日志" value="ALL" />
            <el-option label="INFO" value="INFO" />
            <el-option label="WARNING" value="WARNING" />
            <el-option label="ERROR" value="ERROR" />
            <el-option label="DEBUG" value="DEBUG" />
          </el-select>
          <el-button size="small" :icon="Refresh" @click="resetLogs">刷新</el-button>
          <el-switch v-model="logAutoScroll" size="small" active-text="自动滚动" />
        </div>
      </div>
    </template>
    <div ref="logsContainer" class="logs-container">
      <div
        v-for="log in engineLogs"
        :key="log.id"
        class="log-line"
        :class="`log-${(log.level ?? '').toLowerCase()}`"
      >
        <span class="log-time">{{ formatLogTime(log.ts) }}</span>
        <span class="log-level" :class="`level-${(log.level ?? '').toLowerCase()}`">{{ log.level }}</span>
        <span class="log-logger">[{{ log.logger }}]</span>
        <span class="log-message">{{ log.message }}</span>
      </div>
      <StateBlock v-if="engineLogs.length === 0" type="empty" title="暂无日志数据" description="引擎运行后将在此实时输出日志流" size="small" />
    </div>
  </el-card>
</template>

<script setup lang="ts">
import { ref, shallowReactive, nextTick } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import { getEngineLogs, type EngineLogEntry } from '@/api/modules/quant'
import { unwrapApi } from '@/utils/api-response'
import StateBlock from '@/components/common/StateBlock.vue'
import { usePolling } from '@/composables/core/usePolling'

const engineLogs = shallowReactive<EngineLogEntry[]>([])
const logLevel = ref('ALL')
const logAutoScroll = ref(true)
const logLastId = ref(0)
const logsContainer = ref<HTMLElement | null>(null)

async function loadLogs() {
  try {
    const res = await getEngineLogs({
      lastId: logLastId.value || undefined,
      level: logLevel.value === 'ALL' ? undefined : logLevel.value,
      limit: 200,
    })
    const data = unwrapApi<{ logs?: EngineLogEntry[]; latest_id?: number }>(res)
    const logs = data.logs ?? []
    const latestId = data.latest_id ?? 0
    if (logs.length > 0) {
      engineLogs.push(...logs)
      if (engineLogs.length > 500) {
        engineLogs.splice(0, engineLogs.length - 500)
      }
      logLastId.value = latestId
      if (logAutoScroll.value) {
        await nextTick()
        if (logsContainer.value) {
          logsContainer.value.scrollTop = logsContainer.value.scrollHeight
        }
      }
    }
  } catch (e) {
    console.warn('[监控] 获取引擎日志失败:', e)
  }
}

function resetLogs() {
  engineLogs.splice(0, engineLogs.length)
  logLastId.value = 0
  loadLogs()
}

function formatLogTime(ts?: number): string {
  if (!ts) return '--'
  const d = new Date(ts * 1000)
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}:${String(d.getSeconds()).padStart(2, '0')}`
}

usePolling(loadLogs, { intervalMs: 3_000 })
</script>

<style scoped>
.card-header-flex { display: flex; justify-content: space-between; align-items: center; }
.logs-row { margin-bottom: 16px; }
.logs-controls { display: flex; align-items: center; gap: 10px; }
.logs-container {
  max-height: 400px;
  overflow-y: auto;
  background: var(--kk-bg-card);
  border-radius: var(--kk-radius-control);
  padding: 8px 12px;
  font-family: 'Monaco', 'Menlo', 'Consolas', monospace;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
}
.log-line { display: flex; gap: 6px; padding: 1px 0; color: var(--kk-text-primary); }
.log-time { color: var(--kk-text-tertiary); flex-shrink: 0; }
.log-level { font-weight: 600; flex-shrink: 0; min-width: 56px; }
.log-logger { color: var(--kk-term-logger); flex-shrink: 0; }
.log-message { color: var(--kk-text-primary); word-break: break-all; }
.level-info { color: var(--kk-term-info); }
.level-warning { color: var(--el-color-warning); }
.level-error { color: var(--el-color-danger); }
.level-debug { color: var(--kk-text-tertiary); }
.log-error .log-message { color: var(--kk-danger); }
.log-warning .log-message { color: var(--kk-term-warn); }
</style>
