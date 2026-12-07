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
    <div class="statusbar-center">
      <!-- 委托播报：哪条策略买了/卖了哪个标的（个人模式用的是 PersonalStatusBar，同一组件） -->
      <TradeTapeMarquee :mode="isLive ? 'LIVE' : 'SIM'" />
    </div>
    <div class="statusbar-right">
      <!-- 模拟/实盘视图：常驻状态栏，解决"开关埋在账户设置页里看不见" -->
      <span class="status-item mode-switch">
        <TradingModeSwitch />
      </span>
      <!-- 模拟余额只在模拟盘显示：实盘态不该在状态栏看到任何模拟账本数字 -->
      <span v-if="!isLive" class="status-item">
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
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { Connection, Cloudy, Coin, Clock } from '@element-plus/icons-vue'
import { storeToRefs } from 'pinia'
import { useDesktopStore } from '@/stores/desktop'
import { useTradingModeStore } from '@/stores/trading-mode'
import { useUserStore } from '@/stores/user'
import { useAppVersion } from '@/composables/useAppVersion'
import { getMonitorRelayStatus, getMonitorPortfolio } from '@/api/modules/quant'
import { getLocalPaperSummaryTyped } from '@/api/modules/local'
import TradingModeSwitch from './TradingModeSwitch.vue'
import TradeTapeMarquee from './TradeTapeMarquee.vue'

const desktopStore = useDesktopStore()
const userStore = useUserStore()
const isOnline = computed(() => !desktopStore.offline)
const tradingMode = useTradingModeStore()
const { isLive } = storeToRefs(tradingMode)
const { version, loadVersion } = useAppVersion()

// 行情延时（ms），无数据时显示 —
const marketLatency = ref<string>('—')
// 模拟余额
const simBalance = ref<string>('0.00')
// 离线模式提示：单机模式本来就不连服务端，别把"断网"渲染成离线模式
const offlineModeText = computed(() => {
  if (userStore.isStandalone) return '单机模式（本机运行）'
  return desktopStore.offline ? '离线模式已启用' : '在线模式'
})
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
  // 实盘态不读模拟余额：清掉残留，避免切回模拟前闪出上一次的模拟数字
  if (isLive.value) {
    simBalance.value = '0.00'
    return
  }
  if (userStore.isStandalone) {
    // 单机模式的模拟盘账本在本机引擎里（云端余额接口在单机模式必然被拦），
    // 不接这段的话状态栏会恒显 ¥0.00，看上去像"模拟资金丢了"
    try {
      const s = await getLocalPaperSummaryTyped()
      simBalance.value = formatBalance(s?.cash)
    } catch {
      // 引擎还没被按需拉起：保持上一帧，不报错
    }
    return
  }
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
  // 单机模式零出网：relay 延时是云端网关接口，打出去只会被拦（每 10s 一条噪声）；
  // 但模拟余额在本机引擎里（loadSimBalance 内部分支），必须照常刷，否则恒显 0.00
  await Promise.allSettled([
    userStore.isStandalone ? Promise.resolve() : loadRelayStatus(),
    loadSimBalance(),
  ])
}

// 切回模拟盘立即补一次余额；切到实盘清空显示（loadSimBalance 内已按 isLive 拦截）
watch(isLive, () => {
  if (!isLive.value) void loadSimBalance()
})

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
.statusbar-right {
  display: flex;
  align-items: center;
  gap: 16px;
}

/* 中间播报区：占据剩余宽度，两侧状态项不能被挤走 */
.statusbar-center {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  margin: 0 14px;
}


.status-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  .el-icon {
    font-size: var(--kk-font-size-body);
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
