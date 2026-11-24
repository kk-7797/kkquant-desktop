<script setup lang="ts">
/**
 * 托盘悬浮小窗口（鼠标移到托盘图标时出现，移开即收起）。
 *
 * 2026-11-18 重做：以前这里的「实时连接」取自 Rust 的 `emit_tray_status` 事件，
 * 而那个命令全仓没有任何调用方 —— 小窗口拿不到数据，它既不反映本机引擎，
 * 更不反映 FQGate，用户看到"已连接"时本机 FQGate 可能根本没启动。
 *
 * 现在所有状态都来自 `dependency_snapshot`（Rust 侧探 quant-desk 的 /api/health），
 * 也就是和主界面、底部状态条用的是同一份判据：
 *   - 本机引擎：/api/health 是否可答，附带实测往返耗时；
 *   - 外部依赖 · 行情软件 FQGate：health.market.online（引擎已真去探 17281）；
 *   - 外部依赖 · 下单软件 guling-trader：health.trader.online + 受控端数量；
 *   - 网络状态：webview 的 navigator.onLine（断网/离线模式）。
 * `null` 一律表示"未知"（引擎没连上就谈不上上游），绝不写成绿点。
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { invoke, isTauri } from '@/composables/useTauri'
import { useAppVersion } from '@/composables/useAppVersion'

type Tone = 'ok' | 'warn' | 'error' | 'muted'

interface Snapshot {
  engine: { online: boolean; port: number; latency_ms: number; error: string | null }
  market: {
    online: boolean | null
    base_url: string
    error: string | null
    gateway_reachable: boolean
    quotes_connected: boolean | null
    account: string | null
  }
  trader: { online: boolean | null; sessions: number }
  local_trader: { process_running: boolean | null }
  checked_at_ms: number
}

const POLL_MS = 3000

const snapshot = ref<Snapshot | null>(null)
const probeError = ref('')
const netOnline = ref(typeof navigator === 'undefined' ? true : navigator.onLine)
const checkedAt = ref('')
const theme = ref<'light' | 'dark'>('dark')
const { version, loadVersion } = useAppVersion()

let timer: number | null = null
let busy = false

/** 主题跟随主窗口（同源 localStorage，'theme-mode' 是 themeManager 写的键） */
function resolveTheme(): 'light' | 'dark' {
  try {
    const saved = localStorage.getItem('theme-mode') || localStorage.getItem('theme')
    if (saved === 'light') return 'light'
    if (saved === 'dark') return 'dark'
  } catch {
    /* 无 localStorage（非 Tauri）时按系统 */
  }
  return window.matchMedia?.('(prefers-color-scheme: light)').matches ? 'light' : 'dark'
}

async function refresh(): Promise<void> {
  if (busy) return
  busy = true
  try {
    if (!isTauri()) {
      probeError.value = '非桌面环境，读不到本机依赖状态'
      return
    }
    const snap = await invoke<Snapshot>('dependency_snapshot')
    snapshot.value = snap
    probeError.value = ''
    checkedAt.value = formatClock(snap.checked_at_ms)
  } catch (e) {
    // 命令本身失败（不是"引擎离线" —— 那种由 engine.online=false 表达）：
    // 保留上一份快照但标注探活失败，避免把旧数据当新数据看。
    probeError.value = e instanceof Error ? e.message : String(e)
  } finally {
    busy = false
  }
}

function formatClock(ms: number): string {
  if (!ms) return ''
  const d = new Date(ms)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

function schedule(): void {
  stop()
  timer = window.setInterval(() => {
    // 窗口隐藏时（托盘预览已收起）没有必须刷新的理由，省掉每 3s 一次探活
    if (document.hidden) return
    void refresh()
  }, POLL_MS)
}

function stop(): void {
  if (timer !== null) {
    window.clearInterval(timer)
    timer = null
  }
}

function onVisibility(): void {
  if (!document.hidden) void refresh()
}

function onNetwork(): void {
  netOnline.value = navigator.onLine
  void refresh()
}

function onStorage(e: StorageEvent): void {
  if (e.key === 'theme-mode' || e.key === 'theme') theme.value = resolveTheme()
}

onMounted(() => {
  theme.value = resolveTheme()
  void loadVersion()
  void refresh()
  schedule()
  document.addEventListener('visibilitychange', onVisibility)
  window.addEventListener('online', onNetwork)
  window.addEventListener('offline', onNetwork)
  window.addEventListener('storage', onStorage)
})

onBeforeUnmount(() => {
  stop()
  document.removeEventListener('visibilitychange', onVisibility)
  window.removeEventListener('online', onNetwork)
  window.removeEventListener('offline', onNetwork)
  window.removeEventListener('storage', onStorage)
})

// ── 展示逻辑 ────────────────────────────────────────────────────────────────

const engineState = computed(() => {
  const s = snapshot.value
  if (!s) {
    return probeError.value
      ? { label: '探活失败', tone: 'error' as Tone, sub: probeError.value }
      : { label: '检测中…', tone: 'muted' as Tone, sub: '' }
  }
  if (s.engine.online) {
    return {
      label: `已连接 · ${s.engine.latency_ms}ms`,
      tone: 'ok' as Tone,
      sub: `127.0.0.1:${s.engine.port}（quant-desk 本机引擎）`,
    }
  }
  return {
    label: '未连接',
    tone: 'error' as Tone,
    sub: s.engine.error || `127.0.0.1:${s.engine.port} 无响应`,
  }
})

const netState = computed(() =>
  netOnline.value
    ? { label: '在线', tone: 'ok' as Tone }
    : { label: '离线模式', tone: 'warn' as Tone }
)

/** 外部依赖 · 行情软件：只认引擎对 FQGate 的真实探测结果，未知不涂绿 */
const marketState = computed(() => {
  const s = snapshot.value
  if (!s || !s.engine.online) return { label: '未知', tone: 'muted' as Tone, sub: '本机引擎未连接' }
  const host = (s.market.base_url || '').replace(/^http:\/\//, '') || '17281'
  const account = s.market.account ? `账号 ${s.market.account}` : ''
  if (s.market.online === false) {
    return {
      label: '未启动',
      tone: 'error' as Tone,
      sub: s.market.error || `FQGate 健康端点不可达（${host}）`,
    }
  }
  // 网关在跑但行情没连上：这是最容易骗人的"假绿"，必须单独说清楚
  if (s.market.online === true && s.market.quotes_connected === false) {
    return {
      label: '网关在线 · 行情未连',
      tone: 'warn' as Tone,
      sub: `FQGate 在跑（${account || host}），主行情未连接`,
    }
  }
  if (s.market.online === true) {
    return {
      label: '在线',
      tone: 'ok' as Tone,
      sub: [account || `FQGate 行情网关 ${host}`, s.market.quotes_connected ? '主行情已连' : '']
        .filter(Boolean)
        .join(' · '),
    }
  }
  return { label: '未知', tone: 'muted' as Tone, sub: '引擎未返回行情状态' }
})

/** 外部依赖 · 下单软件：受控端数量区分"没连上"和"连上但无受控端" */
const traderState = computed(() => {
  const s = snapshot.value
  if (!s || !s.engine.online) return { label: '未知', tone: 'muted' as Tone, sub: '本机引擎未连接' }
  if (s.trader.online === true && s.trader.sessions > 0) {
    return { label: `在线 · ${s.trader.sessions} 个受控端`, tone: 'ok' as Tone, sub: 'guling-trader 可接受下单' }
  }
  if (s.trader.online === true) {
    return {
      label: '已连接，无受控端',
      tone: 'warn' as Tone,
      sub: 'guling-trader 在跑，但交易客户端未连入',
    }
  }
  if (s.trader.online === false) {
    return { label: '未连接', tone: 'error' as Tone, sub: '没有在线的 guling-trader 受控端' }
  }
  return { label: '未知', tone: 'muted' as Tone, sub: '引擎未返回交易通道状态' }
})

/** 本机交易端进程：把"软件开了但没连上"与"压根没开"分开说 */
const traderProcessText = computed(() => {
  const s = snapshot.value
  if (!s || !s.engine.online) return ''
  if (s.local_trader.process_running === true) return '本机交易端进程：运行中'
  if (s.local_trader.process_running === false) return '本机交易端进程：未启动'
  return ''
})

const overallTone = computed<Tone>(() => {
  if (!snapshot.value) return 'muted'
  if (!snapshot.value.engine.online) return 'error'
  const marketOk = snapshot.value.market.online === true
  const traderOk = snapshot.value.trader.online === true && snapshot.value.trader.sessions > 0
  return marketOk && traderOk ? 'ok' : 'warn'
})

const footerText = computed(() => {
  if (probeError.value && !snapshot.value) return `探活失败：${probeError.value}`
  if (!checkedAt.value) return '左键点击托盘打开主窗口'
  return `更新于 ${checkedAt.value} · 左键托盘打开主窗口`
})
</script>

<template>
  <div class="tray-popover" :data-theme="theme">
    <div class="tray-popover__header">
      <span class="tray-popover__title">KK量化</span>
      <span class="tray-popover__head-right">
        <i class="tray-popover__dot" :class="`tray-popover__dot--${overallTone}`" />
        <span class="tray-popover__version">v{{ version }}</span>
      </span>
    </div>

    <div class="tray-popover__body">
      <div class="tray-popover__row">
        <span class="tray-popover__label">实时连接</span>
        <span class="tray-popover__value">
          <i class="tray-popover__dot" :class="`tray-popover__dot--${engineState.tone}`" />
          {{ engineState.label }}
        </span>
      </div>
      <div v-if="engineState.sub" class="tray-popover__sub" :title="engineState.sub">
        {{ engineState.sub }}
      </div>

      <div class="tray-popover__row">
        <span class="tray-popover__label">网络状态</span>
        <span class="tray-popover__value">
          <i class="tray-popover__dot" :class="`tray-popover__dot--${netState.tone}`" />
          {{ netState.label }}
        </span>
      </div>

      <div class="tray-popover__section">外部依赖</div>

      <div class="tray-popover__row">
        <span class="tray-popover__label">行情软件 · FQGate</span>
        <span class="tray-popover__value">
          <i class="tray-popover__dot" :class="`tray-popover__dot--${marketState.tone}`" />
          {{ marketState.label }}
        </span>
      </div>
      <div class="tray-popover__sub" :title="marketState.sub">{{ marketState.sub }}</div>

      <div class="tray-popover__row">
        <span class="tray-popover__label">下单软件 · guling</span>
        <span class="tray-popover__value">
          <i class="tray-popover__dot" :class="`tray-popover__dot--${traderState.tone}`" />
          {{ traderState.label }}
        </span>
      </div>
      <div class="tray-popover__sub" :title="traderState.sub">
        {{ traderProcessText || traderState.sub }}
      </div>
    </div>

    <div class="tray-popover__footer" :class="{ 'is-error': Boolean(probeError) }">
      {{ footerText }}
    </div>
  </div>
</template>

<style scoped lang="scss">
/* 双主题：主窗口用 themeManager 写 'theme-mode'，这里读同一份键（同源 localStorage）。
   默认暗色，:data-theme='light' 时切换为浅色，避免和主界面主题打架。 */
.tray-popover {
  box-sizing: border-box;
  width: 100%;
  height: 100%;
  background: #1e1e24;
  border: 1px solid #3a3a44;
  border-radius: 10px;
  color: #e0e0e6;
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Microsoft YaHei', sans-serif;
  font-size: 12px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  user-select: none;

  &[data-theme='light'] {
    background: #f6f7f9;
    border-color: #d6d8de;
    color: #23262d;

    .tray-popover__header { border-bottom-color: #e3e5ea }
    .tray-popover__footer { border-top-color: #e3e5ea; color: #8b909b }
    .tray-popover__label { color: #5f6672 }
    .tray-popover__sub { color: #8b909b }
    .tray-popover__version { color: #8b909b }
    .tray-popover__section { color: #8b909b; border-top-color: #e3e5ea }
    .tray-popover__dot--muted { background: #b9bdc7 }
  }

  &__header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 7px 12px;
    border-bottom: 1px solid #2e2e36;
    flex: 0 0 auto;
  }

  &__title {
    font-weight: 600;
    font-size: 13px;
    letter-spacing: 0.3px;
  }

  &__head-right {
    display: flex;
    align-items: center;
    gap: 6px;
  }

  &__version {
    color: #6b6b76;
    font-size: 11px;
  }

  &__body {
    flex: 1 1 auto;
    padding: 6px 12px;
    display: flex;
    flex-direction: column;
    gap: 3px;
    overflow: hidden;
  }

  &__row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    line-height: 18px;
  }

  &__label {
    color: #9b9ba6;
    white-space: nowrap;
  }

  &__value {
    display: flex;
    align-items: center;
    gap: 5px;
    font-variant-numeric: tabular-nums;
  }

  &__sub {
    color: #75757f;
    font-size: 10.5px;
    line-height: 14px;
    padding-left: 13px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  &__section {
    margin-top: 3px;
    padding-top: 5px;
    border-top: 1px dashed #34343d;
    color: #7d7d88;
    font-size: 10.5px;
    letter-spacing: 0.6px;
  }

  &__dot {
    display: inline-block;
    width: 7px;
    height: 7px;
    border-radius: 50%;
    flex: 0 0 auto;

    &--ok { background: #4fc08d; box-shadow: 0 0 6px rgba(79, 192, 141, 0.55) }
    &--warn { background: #e6a23c }
    &--error { background: #f56c6c }
    &--muted { background: #56565f }
  }

  &__footer {
    padding: 5px 12px;
    border-top: 1px solid #2e2e36;
    color: #6b6b76;
    font-size: 10.5px;
    text-align: center;
    flex: 0 0 auto;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;

    &.is-error { color: #e6a23c }
  }
}
</style>
