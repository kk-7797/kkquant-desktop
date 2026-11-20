<template>
  <!-- 首启风险提示与免责声明：没同意之前不渲染任何业务页面，避免"弹窗后面还能点" -->
  <DisclaimerGate v-if="showDisclaimer" @accepted="onDisclaimerAccepted" />
  <template v-else>
    <template v-if="error">
      <div class="app-error">
        <el-result icon="error" title="页面渲染异常" :sub-title="errorMessage">
          <template #extra>
            <el-button type="primary" @click="handleRetry">重试</el-button>
            <el-button @click="handleReload">刷新页面</el-button>
          </template>
        </el-result>
      </div>
    </template>
    <router-view v-else :key="retryKey" />
  </template>
</template>

<script setup lang="ts">
import { ref, onErrorCaptured, onMounted, onUnmounted, watch, computed } from 'vue'
import { useUserStore } from '@/stores/user'
import { useUserCapabilityStore } from '@/stores/user-capability'
import { useUiModeStore } from '@/stores/ui-mode'
import { useTradingModeStore } from '@/stores/trading-mode'
import { startMobileControlAgent, stopMobileControlAgent } from '@/utils/mobile-control-agent'
import DisclaimerGate from '@/components/legal/DisclaimerGate.vue'
import { isDisclaimerAccepted } from '@/config/legal'

const error = ref<Error | null>(null)
const retryKey = ref(0)
const userStore = useUserStore()

/**
 * 首启免责声明（只第一次）：store 从本机安全存储读，确认后写回。
 * 没确认前 `showDisclaimer` 为 true，业务页面整体不渲染——不是盖一层可穿透的遮罩。
 */
const showDisclaimer = ref(!isDisclaimerAccepted())
function onDisclaimerAccepted() {
  showDisclaimer.value = false
}

// 本机策略状态上报：登录态下每 30 秒心跳、每 60 秒上报本机策略快照（供 App 展示）；
// 退出登录立即停止，避免拿失效 token 反复请求。
function syncMobileControlAgent(login: boolean) {
  if (login) startMobileControlAgent()
  else stopMobileControlAgent()
}

// 已登录时拉取能力标签与界面模式偏好：后端为唯一真源，本地缓存仅作离线兜底（跨端一致，FR-A2 / FR-A4）
onMounted(() => {
  try {
    if (userStore.isLogin) {
      useUserCapabilityStore().initCapability()
      useUiModeStore().initUiMode()
      useTradingModeStore().initTradingMode()
    }
  } catch {
    /* 初始化失败不影响渲染，store 内部降级为本地值 */
  }
  syncMobileControlAgent(userStore.isLogin)
})

watch(() => userStore.isLogin, (login) => syncMobileControlAgent(login))

onUnmounted(() => stopMobileControlAgent())


const errorMessage = computed(() => {
  if (!error.value) return ''
  const msg = error.value.message || '未知错误'
  return import.meta.env.DEV ? `${msg}\n${error.value.stack ?? ''}` : msg
})

onErrorCaptured((err) => {
  console.error('[App ErrorBoundary] 捕获渲染异常：', err)
  error.value = err instanceof Error ? err : new Error(String(err))
  return false
})

function handleRetry() {
  error.value = null
  retryKey.value++
}

function handleReload() {
  window.location.reload()
}
</script>

<style scoped>
.app-error {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 60vh;
}
</style>
