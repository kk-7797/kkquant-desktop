<template>
  <div class="personal-status-bar" :class="{ 'is-live': isLive }">
    <div class="psb-left">
      <!-- 三项都做成可点：只写"不可用"用户不知道下一步去哪，点开直接落到能看原因/能修的页面 -->
      <button
        type="button"
        class="psb-item as-link"
        :class="market.tone"
        :title="`${market.tip}（点开去渠道管理看原因）`"
        aria-label="行情状态，点开渠道管理"
        @click="go('/agent/channels')"
      >
        <el-icon><Connection /></el-icon>
        {{ market.label }}
      </button>
      <button
        type="button"
        class="psb-item as-link"
        :class="channel.tone"
        :title="`${channel.tip}（点开去渠道管理看原因）`"
        aria-label="执行通道状态，点开渠道管理"
        @click="go('/agent/channels')"
      >
        <el-icon><Link /></el-icon>
        {{ channel.label }}
      </button>
      <button
        type="button"
        class="psb-item as-link"
        :class="trustInfo.tone"
        :title="`${trustInfo.tip}（点开看离下一级还差什么）`"
        aria-label="信任等级，点开工作台"
        @click="go('/workbench')"
      >
        <el-icon><Lock /></el-icon>
        信任 {{ trustInfo.label }}
      </button>
    </div>
    <TradeTapeMarquee :mode="isLive ? 'LIVE' : 'SIM'" />
    <div class="psb-right">
      <!-- 模拟/实盘视图：个人模式下状态栏也要常驻，不能只埋在账户设置页 -->
      <TradingModeSwitch />
      <button
        v-if="engine.engineError.value && !engine.warming.value && !engineIdle"
        type="button"
        class="psb-item error as-link"
        :title="`${engine.engineError.value}（点此重新检测）`"
        @click="retryEngine()"
      >状态刷新失败</button>
      <span class="psb-item">{{ clock }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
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
const router = useRouter()
const { isLive } = storeToRefs(useTradingModeStore())
const clock = ref(clockText(new Date()))

/** 状态项点击：同一路由重复点不报错，失败也不弹错（状态栏不该抢注意力） */
function go(path: string) {
  router.push(path).catch(() => {})
}

/** 「状态刷新失败」点一下立即重测，并把结果说清楚，省得用户以为点了没反应 */
async function retryEngine() {
  ElMessage.info('正在重新检测引擎状态…')
  try {
    await engine.refreshNow()
  } catch {
    // refreshNow 内部已经把失败写进 engineError，这里不再叠加提示
  }
}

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
  font-size: var(--kk-font-size-xs);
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

/* 可点状态项：外观仍是状态文字，但给悬停底色和键盘焦点环，让人知道能点 */
.as-link {
  padding: 2px 4px;
  margin: 0 -4px;
  border: none;
  border-radius: var(--kk-radius-sm);
  background: transparent;
  color: inherit;
  font-size: inherit;
  font-family: inherit;
  cursor: pointer;

  &:hover {
    background: var(--kk-bg-card-hover, rgba(255, 255, 255, 0.06));
  }

  &:focus-visible {
    outline: 1px solid var(--kk-brand);
    outline-offset: 1px;
  }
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
