<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { eventsWs } from '../api'

interface EventItem {
  ts: number
  type: string
  device_id?: string | null
  [k: string]: any
}

const events = ref<EventItem[]>([])
const connected = ref(false)
const paused = ref(false)
const maxKeep = 500

let close: (() => void) | undefined

function fmt(ts: any): string {
  const t = typeof ts === 'number' ? ts : parseFloat(ts)
  if (!t) return ''
  return new Date(t * 1000).toLocaleTimeString('zh-CN', { hour12: false })
}

function typeColor(t: string): string {
  if (t.includes('online')) return '#10b981'
  if (t.includes('offline')) return '#ef4444'
  if (t.includes('order') || t.includes('fill')) return '#6366f1'
  return '#6b7280'
}

function start() {
  close?.()
  connected.value = false
  close = eventsWs(
    (e) => {
      if (paused.value) return
      events.value.unshift(e)
      if (events.value.length > maxKeep) events.value.length = maxKeep
    },
    (hello) => {
      connected.value = true
      if (hello?.sessions) {
        for (const s of hello.sessions) {
          events.value.unshift({ ts: Date.now() / 1000, type: 'session_online', ...s })
        }
      }
    },
  )
}

start()

onBeforeUnmount(() => close?.())
</script>

<template>
  <div class="qd-page">
    <div class="qd-card">
      <div class="qd-row">
        <h3 style="margin:0;flex:1">实时事件流</h3>
        <span class="qd-dot" :class="connected ? 'on' : 'off'" />
        <span class="qd-muted">{{ connected ? '已连接' : '连接中…' }}</span>
        <el-button size="small" @click="paused = !paused">
          {{ paused ? '继续' : '暂停' }}
        </el-button>
        <el-button size="small" @click="events = []">清空</el-button>
        <el-button size="small" @click="start">重连</el-button>
      </div>
      <div class="qd-muted" style="margin-top:6px">
        交易通道上下线、委托变化、RPC 事件实时推送（WebSocket /api/ws/events）。最多保留 {{ maxKeep }} 条。
      </div>
    </div>

    <div class="qd-card" style="max-height:70vh;overflow:auto">
      <div v-if="!events.length" class="qd-muted">暂无事件</div>
      <div v-for="(e, i) in events" :key="i" class="evt-row">
        <span class="qd-mono qd-muted">{{ fmt(e.ts) }}</span>
        <span class="evt-type" :style="{ color: typeColor(e.type) }">{{ e.type }}</span>
        <span v-if="e.device_id" class="qd-mono qd-muted">{{ e.device_id }}</span>
        <span v-if="e.label" class="qd-muted">{{ e.label }}</span>
        <pre v-if="e.payload" class="evt-payload">{{ JSON.stringify(e.payload, null, 0) }}</pre>
      </div>
    </div>
  </div>
</template>

<style scoped>
.qd-dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; margin-right: 4px; }
.qd-dot.on { background: #10b981; }
.qd-dot.off { background: #ef4444; }
.evt-row {
  display: flex; align-items: baseline; gap: 10px;
  padding: 5px 0; border-bottom: 1px solid #f3f4f6;
}
.evt-type { font-weight: 600; font-size: 13px; min-width: 140px; }
.evt-payload {
  margin: 0; font-size: 11px; color: #4b5563;
  white-space: pre-wrap; word-break: break-all; flex: 1;
}
</style>