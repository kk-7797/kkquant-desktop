<template>
  <div class="personal-status-bar" :class="{ 'is-live': isLive }">
    <div class="psb-left">
      <span
        class="psb-item"
        :class="market.tone"
        :title="market.tip"
      >
        <el-icon><Connection /></el-icon>
        {{ market.label }}
      </span>
      <span
        class="psb-item"
        :class="channel.tone"
        :title="channel.tip"
      >
        <el-icon><Link /></el-icon>
        {{ channel.label }}
      </span>
      <span
        class="psb-item"
        :class="trustInfo.tone"
        :title="trustInfo.tip"
      >
        <el-icon><Lock /></el-icon>
        信任 {{ trustInfo.label }}
      </span>
    </div>
    <TradeTapeMarquee :mode="isLive ? 'LIVE' : 'SIM'" />
    <div class="psb-right">
      <!-- 模拟/实盘视图：个人模式下状态栏也要常驻，不能只埋在账户设置页 -->
      <TradingModeSwitch />
      <span
        v-if="engine.engineError.value && !engine.warming.value && !engineIdle"
        class="psb-item error"
        :title="engine.engineError.value"
      >状态刷新失败</span>
      <span class="psb-item">{{ clock }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { Connection, Link, Lock } from '@element-plus/icons-vue'
import TradingModeSwitch from '@/components/layout/TradingModeSwitch.vue'
import TradeTapeMarquee from '@/components/layout/TradeTapeMarquee.vue'
import { useEngineStatus } from '@/composables/useEngineStatus'
import { useUserStore } from '@/stores/user'
import { useTradingModeStore } from '@/stores/trading-mode'
import { storeToRefs } from 'pinia'
import {
  channelStatusText,
  clockText,
  marketStatusText,
  trustStatusText,
} from '@/utils/personal-workbench'

// B5：不再自己轮询 /api/health + /api/trust，订阅全局单例
const engine = useEngineStatus()
const userStore = useUserStore()
const { isLive } = storeToRefs(useTradingModeStore())
const clock = ref(clockText(new Date()))

/** 在线模式下本机引擎按需启动：没响应是「还没被叫起来」，不是故障 */
const engineIdle = computed(() => userStore.isOnline && !engine.health.value)

const market = computed(() =>
  marketStatusText(
    engine.health.value,
    engine.engineError.value,
    engine.warming.value,
    engineIdle.value,
  ))
const channel = computed(() => channelStatusText(engine.health.value, engine.detecting.value))
const trustInfo = computed(() => trustStatusText(engine.trust.value))

let clockTimer: number | null = null

onMounted(() => {
  clockTimer = window.setInterval(() => {
    clock.value = clockText(new Date())
  }, 1000)
})

onUnmounted(() => {
  if (clockTimer !== null) window.clearInterval(clockTimer)
  clockTimer = null
  engine.dispose()
})
</script>

<style scoped lang="scss">
.personal-status-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: var(--kk-statusbar-h);
  flex: 0 0 auto;
  padding: 0 14px;
  font-size: 11px;
  color: var(--kk-text-muted);
  background: var(--kk-bg-statusbar);
  border-top: 1px solid var(--kk-border);
  transition: background-color var(--kk-transition-base), border-color var(--kk-transition-base);

  /* 实盘：只加一条红线与极淡红底，不把整条状态栏染红（整站换色反馈不好看） */
  &.is-live {
    border-top: 2px solid var(--kk-mode-accent, #e5484d);
    background: linear-gradient(0deg, var(--kk-mode-accent-soft, rgba(229, 72, 77, 0.08)), var(--kk-bg-card));
  }
}

.psb-left,
.psb-right {
  display: flex;
  align-items: center;
  gap: 16px;
  min-width: 0;
  flex: 0 0 auto;
}

.psb-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  white-space: nowrap;
  max-width: 46vw;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ok {
  color: var(--el-color-success);
}

.warn {
  color: var(--el-color-warning);
}

.error {
  color: var(--el-color-danger);
}

.muted {
  color: var(--kk-text-muted);
}
</style>
