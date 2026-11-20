<template>
  <footer class="statusbar" :class="{ 'is-live': isLive }">
    <div class="statusbar-left">
      <span class="status-item mode-state" :class="{ live: isLive }">
        <span
          class="status-dot"
          :class="{ offline: !isOnline && !isLive, live: isLive }"
        />
        {{ isLive ? '当前：实盘（真实资金）' : '当前：模拟盘' }}
      </span>
      <span class="status-item">
        <el-icon><Connection /></el-icon>
        行情延时 <span class="font-numeric">{{ marketLatency }}</span>
      </span>
      <span class="status-item">
        <el-icon><Cloudy /></el-icon>
        {{ offlineModeText }}
      </span>
    </div>
    <div class="statusbar-center" />
    <div class="statusbar-right">
      <!-- 模拟/实盘视图：常驻状态栏，解决"开关埋在账户设置页里看不见" -->
      <span class="status-item mode-switch">
        <TradingModeSwitch />
      </span>
      <span class="status-item">
        <el-icon><Coin /></el-icon>
        模拟余额: <span class="font-numeric">¥ {{ simBalance }}</span>
      </span>
      <span class="status-item">
        <el-icon><Clock /></el-icon>
        <span class="font-numeric">{{ currentTime }}</span>
      </span>
      <span class="status-item">v{{ version }}</span>
    </div>
  </footer>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { Connection, Cloudy, Coin, Clock } from '@element-plus/icons-vue'
import { storeToRefs } from 'pinia'
import { useDesktopStore } from '@/stores/desktop'
import { useTradingModeStore } from '@/stores/trading-mode'
import { useAppVersion } from '@/composables/useAppVersion'
import { getMonitorRelayStatus, getMonitorPortfolio } from '@/api/modules/quant'
import TradingModeSwitch from './TradingModeSwitch.vue'

const desktopStore = useDesktopStore()
const isOnline = computed(() => !desktopStore.offline)
const tradingMode = useTradingModeStore()
const { isLive } = storeToRefs(tradingMode)
const { version, loadVersion } = useAppVersion()

// 行情延时（ms），无数据时显示 —
const marketLatency = ref<string>('—')
// 模拟余额
const simBalance = ref<string>('0.00')
// 离线模式提示
const offlineModeText = computed(() => desktopStore.offline ? '离线模式已启用' : '离线模式未启用')
// 实时时钟 HH:mm:ss
const currentTime = ref<string>('')

function updateClock() {
  const d = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  currentTime.value = `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

function formatBalance(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return '0.00'
  return Number(n).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

// 轮询刷新行情延时与模拟余额（10s）
let pollTimer: ReturnType<typeof setInterval> | null = null
let clockTimer: ReturnType<typeof setInterval> | null = null

async function loadRelayStatus() {
  try {
    const resp = await getMonitorRelayStatus()
    const data = (resp as any)?.data ?? resp
    if (!data) return
    if (data.latencyMs != null) {
      marketLatency.value = `${data.latencyMs}ms`
    } else if (data.connected === false) {
      marketLatency.value = '断开'
    }
  } catch {
    // 忽略
  }
}

async function loadSimBalance() {
  try {
    const resp = await getMonitorPortfolio()
    const data = (resp as any)?.data ?? resp
    if (!data) return
    simBalance.value = formatBalance(data.totalAsset ?? data.balance)
  } catch {
    // 忽略
  }
}

async function refresh() {
  await Promise.allSettled([loadRelayStatus(), loadSimBalance()])
}

onMounted(() => {
  loadVersion()
  updateClock()
  refresh()
  clockTimer = setInterval(updateClock, 1000)
  pollTimer = setInterval(refresh, 10000)
})

onUnmounted(() => {
  if (pollTimer) clearInterval(pollTimer)
  if (clockTimer) clearInterval(clockTimer)
})
</script>

<style scoped lang="scss">
.statusbar {
  height: var(--kk-statusbar-h);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 16px;
  // 大面板不用毛玻璃（同 Sidebar.vue 说明）
  background: var(--kk-bg-card);
  border-top: 1px solid var(--kk-border-highlight);
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-secondary);
  transition: background-color var(--kk-transition-base), border-color var(--kk-transition-base);
  flex-shrink: 0;

  &.is-live {
    border-top: 2px solid var(--kk-color-danger, #e0653f);
    background: linear-gradient(0deg, rgba(224, 101, 63, 0.06), var(--kk-bg-card));
  }
}

.statusbar-left,
.statusbar-center,
.statusbar-right {
  display: flex;
  align-items: center;
  gap: 16px;
}

.status-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  .el-icon {
    font-size: 13px;
    color: var(--kk-text-tertiary);
  }
}

.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--kk-color-success);
  animation: pulse 2s ease-in-out infinite;

  &.offline {
    background: var(--kk-color-warning);
    animation: none;
  }

  &.live {
    background: var(--kk-color-danger, #e0653f);
  }
}

.mode-state {
  font-weight: 600;

  &.live {
    color: var(--kk-color-danger, #e0653f);
  }
}

/* 模式切换：控件本身在 TradingModeSwitch.vue 里，这里只管它在状态栏里的占位 */
.mode-switch {
  display: inline-flex;
  align-items: center;
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.4; }
}
</style>
