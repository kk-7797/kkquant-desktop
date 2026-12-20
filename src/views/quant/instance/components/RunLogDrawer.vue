<template>
  <el-drawer
    v-model="showModel"
    :title="`运行日志 — ${logDrawerInstance?.strategyName || logDrawerInstance?.instanceId || ''}`"
    direction="rtl"
    size="60%"
    :append-to-body="true"
    @close="$emit('close')"
  >
    <template v-if="logDrawerInstance">
      <div class="drawer-meta">
        <span class="meta-item">实例：<span class="mono">{{ logDrawerInstance.instanceId }}</span></span>
        <span class="meta-item">状态：{{ logDrawerInstance.status }}</span>
        <el-select :model-value="logLevel" size="small" style="width: 110px; margin-left: auto" @update:model-value="$emit('update:logLevel', $event)" @change="$emit('reset-logs')" aria-label="logLevel">
          <el-option label="全部" value="ALL" />
          <el-option label="INFO" value="INFO" />
          <el-option label="WARNING" value="WARNING" />
          <el-option label="ERROR" value="ERROR" />
        </el-select>
        <el-button size="small" @click="$emit('reset-logs')">刷新</el-button>
      </div>
      <EngineLogFilter
        :instance-id="logDrawerInstance?.instanceId"
        :level="logLevel"
        :include-public-logs="includePublicLogs"
        @update:include-public-logs="$emit('update:includePublicLogs', $event)"
        @clear-level="() => { $emit('update:logLevel', 'ALL'); $emit('reset-logs') }"
      />
      <div ref="containerRef" class="logs-container">
        <el-alert
          v-if="logError"
          type="warning"
          :closable="false"
          show-icon
          :title="`日志读取失败：${logError}（每 3 秒自动重试）`"
          style="margin-bottom: 8px"
        >
          <el-button size="small" plain @click="$emit('retry-logs')">立即重试</el-button>
        </el-alert>
        <div
          v-for="log in engineLogs"
          :key="log.id"
          class="log-line"
          :class="`log-${(log.level ?? '').toLowerCase()}`"
        >
          <span class="log-time">{{ log.ts }}</span>
          <span class="log-level">{{ log.level }}</span>
          <span class="log-logger">[{{ log.logger }}]</span>
          <span class="log-message">{{ log.message }}</span>
        </div>
        <StateBlock v-if="!engineLogs.length && !logError" type="empty" title="暂无日志" description="引擎运行日志将实时显示" />
      </div>
    </template>
  </el-drawer>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import EngineLogFilter from './EngineLogFilter.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import type { EngineLogEntry } from '@/api/modules/quant'
import type { InstanceItemLike } from '../composables/useInstanceOps'

const props = defineProps<{
  modelValue: boolean
  logDrawerInstance: InstanceItemLike | null
  engineLogs: EngineLogEntry[]
  logError?: string
  logLevel: string
  includePublicLogs: boolean
  logContainer: HTMLElement | null
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
  (e: 'update:logLevel', v: string): void
  (e: 'update:includePublicLogs', v: boolean): void
  (e: 'reset-logs'): void
  (e: 'retry-logs'): void
  (e: 'close'): void
  (e: 'update:logContainer', v: HTMLElement | null): void
}>()

const showModel = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const containerRef = ref<HTMLElement | null>(null)
watch(containerRef, (el) => emit('update:logContainer', el))
</script>