<template>
  <!-- 启动层：环境就绪前全屏覆盖业务界面并拦截点击，避免"界面已经出来但点一下就卡死" -->
  <!-- 不用 <Transition>：Vue 的离场流程要先等一帧 rAF 再加 -leave-to，浏览器/窗口
       一旦不给调度 rAF，节点就永久停在 leave-from 上，遮罩挡住整页点击（实测必现）。
       启动层是"安全闸门"，撤层必须是同步的硬卸载，宁可没有淡出。 -->
  <BootOverlay v-if="bootShow" :status="bootStatus" :failed="bootFailed" />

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
    <FirstRunWizard />
    <UpdatePrompt
      v-model="updatePromptVisible"
      :info="updatePromptInfo"
    />
  </template>
  <!-- 无边框窗口的四周缩放热区：任何页面（含启动层 / 免责声明）都要能拖动改窗口大小 -->
  <WindowResizeEdges />
</template>

<script setup lang="ts">
import { ref, onErrorCaptured, onMounted, onUnmounted, watch, computed } from 'vue'
import { useUserStore } from '@/stores/user'
import { useUserCapabilityStore } from '@/stores/user-capability'
import { useSettingsStore } from '@/stores/settings'
import { useUiModeStore } from '@/stores/ui-mode'
import { useTradingModeStore } from '@/stores/trading-mode'
import { startMobileControlAgent, stopMobileControlAgent } from '@/utils/mobile-control-agent'
import { startPresenceHeartbeat, stopPresenceHeartbeat } from '@/api/modules/presence'
import DisclaimerGate from '@/components/legal/DisclaimerGate.vue'
import BootOverlay from '@/components/common/BootOverlay.vue'
import UpdatePrompt from '@/components/layout/UpdatePrompt.vue'
import WindowResizeEdges from '@/components/common/WindowResizeEdges.vue'
import FirstRunWizard from '@/components/guide/FirstRunWizard.vue'
import { isDisclaimerAccepted } from '@/config/legal'
import { isTauri } from '@/composables/useTauri'
import { useUpdate, type UpdateInfo } from '@/composables/useUpdate'
import { ElNotification } from 'element-plus'
import { onRunLeaseLost, releaseAllRunLeases } from '@/utils/run-lease-keeper'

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

/**
 * 启动层门控。
 *
 * 是否"环境就绪"由 Rust 侧的 BootState 判定（本机引擎 healthy / 在线模式跳过引擎），
 * 前端只负责：查询首帧快照 + 订阅后续事件 → 就绪后撤掉启动层。
 * 最短展示 1.2s（避免一闪而过像闪屏），最长 180s（兜底不让用户永远看不到界面）。
 * 启动层期间全屏覆盖并拦截点击：这正是"客户端刚开、点一下就卡死"的那段时间。
 */
const bootShow = ref(true)
const bootStatus = ref('正在初始化客户端…')
const bootFailed = ref(false)
const bootStartedAt = Date.now()
const BOOT_MIN_MS = 2000
const BOOT_MAX_MS = 180_000

/**
 * 每日启动更新检查：启动层撤掉、免责声明确认后各触发一次判断，
 * 真正执行由 `useUpdate.checkOnStartup` 按本地日期做「每天一次」节流。
 * 单机模式也检查——只请求固定版本清单，不携带账号或业务数据。
 */
const updatePromptVisible = ref(false)
const updatePromptInfo = ref<UpdateInfo | null>(null)
let dailyUpdateStarted = false
const { checkOnStartup: checkUpdateOnStartup } = useUpdate()

async function runDailyUpdateCheck(): Promise<void> {
  if (dailyUpdateStarted || bootShow.value || showDisclaimer.value) return
  dailyUpdateStarted = true
  const info = await checkUpdateOnStartup()
  if (info?.available) {
    updatePromptInfo.value = info
    updatePromptVisible.value = true
  }
}

let bootFinished = false
/** 运行租约丢失告警的注销函数 */
let offLeaseLost: (() => void) | null = null
let bootHideTimer: ReturnType<typeof setTimeout> | null = null
let bootMaxTimer: ReturnType<typeof setTimeout> | null = null
let bootPollTimer: ReturnType<typeof setInterval> | null = null
const bootUnlisteners: Array<() => void> = []

function finishBoot(failed = false) {
  if (bootFinished) return
  bootFinished = true
  bootFailed.value = failed
  if (bootPollTimer) {
    clearInterval(bootPollTimer)
    bootPollTimer = null
  }
  // 网页端没有本地引擎要等，强行 2s 最短展示只会让人每次刷新都被遮罩挡一下；
  // 桌面端保留最短展示，避免"闪一下就进主界面"的观感。
  const remain = isTauri() ? Math.max(0, BOOT_MIN_MS - (Date.now() - bootStartedAt)) : 0
  bootHideTimer = setTimeout(() => {
    // 撤层这一刻才是用户"第一次看到并点界面"的时刻。业务页首帧里要建表格、图表、
    // 拉接口，主线程会有几秒的重活，所以先等主线程连续几帧顺滑再撤层；
    // 否则就是用户反馈的那种"启动层一闪就没了，然后点一下卡死"。
    waitForSmoothFrames(isTauri() ? 3_000 : 1_500).then(() => {
      bootShow.value = false
    })
  }, remain)
}

/**
 * 等主线程真正闲下来：连续 4 帧间隔都不超过 24ms（≈40fps 以上）说明首帧重活干完了。
 * rAF 在后台标签页、窗口最小化、无头浏览器里可能一次都不调度，所以除了帧判定再挂一个
 * setTimeout 硬兜底（3s）：到点无论帧状态如何都撤层，避免启动层永久盖住界面。
 */
function waitForSmoothFrames(maxWait = 3_000): Promise<void> {
  return new Promise((resolve) => {
    const started = performance.now()
    let good = 0
    let last = started
    let done = false
    const finish = () => {
      if (done) return
      done = true
      resolve()
    }
    // 兜底：rAF 在后台标签页 / 窗口最小化 / 无头浏览器里可能一次都不回调，
    // 只靠 `good >= 4` 会让启动层永久盖在界面上（网页端实测卡住 20 秒以上）。
    // 定时器不受 rAF 节流影响，到点直接撤层。
    setTimeout(finish, maxWait)
    const step = (now: number) => {
      const gap = now - last
      last = now
      good = gap <= 24 ? good + 1 : 0
      if (good >= 4 || now - started > maxWait) {
        finish()
        return
      }
      requestAnimationFrame(step)
    }
    requestAnimationFrame(step)
  })
}

function wireBootEvents() {
  bootMaxTimer = setTimeout(() => {
    // 环境迟迟不就绪（首次装依赖/下载慢）：先放界面出来，引擎状态条会继续显示"启动中"
    if (!bootFinished) finishBoot(false)
  }, BOOT_MAX_MS)

  if (!isTauri()) {
    finishBoot(false)
    return
  }

  import('@tauri-apps/api/core')
    .then(({ invoke }) =>
      invoke<{ runtime_ready: boolean; failed: boolean; status: string }>('boot_state')
        .then((snapshot) => {
          if (snapshot.status) bootStatus.value = snapshot.status
          if (snapshot.runtime_ready) finishBoot(snapshot.failed)
        })
        .catch(() => finishBoot(false))
    )
    .catch(() => finishBoot(false))

  // 兜底轮询：Tauri 的 emit 是"发完即忘"，如果 `boot:runtime-ready` 正好落在
  // 页面订阅完成之前，事件就永久丢了 —— 真机上出现过一次启动层停在
  // 「正在进入主界面…」不动、只能等 180 秒兜底。这里每 3 秒问一次 Rust 的
  // BootState，就绪就撤层，不依赖事件时序。
  bootPollTimer = setInterval(() => {
    if (bootFinished) {
      if (bootPollTimer) {
        clearInterval(bootPollTimer)
        bootPollTimer = null
      }
      return
    }
    import('@tauri-apps/api/core')
      .then(({ invoke }) =>
        invoke<{ runtime_ready: boolean; failed: boolean }>('boot_state')
          .then((snapshot) => {
            if (snapshot.runtime_ready) finishBoot(snapshot.failed)
          })
          .catch(() => {
            /* 单次查询失败不处理，等下一轮 */
          })
      )
      .catch(() => {
        /* 非 Tauri 环境：上面已经放行 */
      })
  }, 3000)

  import('@tauri-apps/api/event')
    .then(async ({ listen }) => {
      const offStatus = await listen<string>('boot:status', (event) => {
        if (typeof event.payload === 'string' && event.payload) bootStatus.value = event.payload
      })
      const offReady = await listen<boolean>('boot:runtime-ready', (event) => {
        finishBoot(event.payload === false)
      })
      bootUnlisteners.push(offStatus, offReady)
    })
    .catch(() => {
      /* 浏览器环境没有 Tauri 事件，直接放行 */
    })
}

// 本机策略状态上报：登录态下每 30 秒心跳、每 60 秒上报本机策略快照（供 App 展示）；
// 退出登录立即停止，避免拿失效 token 反复请求。
function syncMobileControlAgent(login: boolean) {
  if (login) startMobileControlAgent()
  else stopMobileControlAgent()
}

/** 客户端在线状态代报：只在 ONLINE 会话上报，退出/切单机立即下线。 */
function syncPresenceHeartbeat(online: boolean) {
  if (online) startPresenceHeartbeat()
  else void stopPresenceHeartbeat()
}

// 已登录时拉取能力标签与界面模式偏好：后端为唯一真源，本地缓存仅作离线兜底（跨端一致，FR-A2 / FR-A4）
onMounted(() => {
  wireBootEvents()
  void runDailyUpdateCheck()
  try {
    if (userStore.isLogin) {
      useUserCapabilityStore().initCapability()
      useUiModeStore().initUiMode()
      useTradingModeStore().initTradingMode()
      // 设置水合在应用启动时就发起：等用户点进「设置」再拉，首帧会先摆默认值
      // （sync.memory 之类）再跳成云端值，看起来像"开关被改回去了"。
      void useSettingsStore().hydrate()
    }
  } catch {
    /* 初始化失败不影响渲染，store 内部降级为本地值 */
  }
  syncMobileControlAgent(userStore.isLogin)
  syncPresenceHeartbeat(userStore.isLogin && userStore.sessionMode === 'ONLINE')
  // 运行权被接管/续租失败时必须有感知：用户在"以为还在本机跑"的状态下切走页面，
  // 是最容易把同一策略跑到两处去的时刻
  offLeaseLost = onRunLeaseLost(({ reason }) => {
    ElNotification({
      title: '策略运行权已失效',
      message: `${reason}。请在「策略运行」里重新启动，或先停掉占用方。`,
      type: 'error',
      duration: 0
    })
  })
})

watch(() => userStore.isLogin, (login) => {
  syncMobileControlAgent(login)
  syncPresenceHeartbeat(login && userStore.sessionMode === 'ONLINE')
})
watch(() => userStore.sessionMode, (mode) => {
  syncPresenceHeartbeat(userStore.isLogin && mode === 'ONLINE')
})

// 启动层或免责声明任一变化都可能让「可以弹更新提示」成立；函数内部有一次性门闩
watch([bootShow, showDisclaimer], () => { void runDailyUpdateCheck() }, { flush: 'post' })

onUnmounted(() => {
  stopMobileControlAgent()
  void stopPresenceHeartbeat()
  offLeaseLost?.()
  // 尽力而为：退出前把运行权还回去，省得用户下次启动还要等一个 TTL；
  // 请求发不出去也没关系，租约到期自然失效
  void releaseAllRunLeases()
  if (bootHideTimer) clearTimeout(bootHideTimer)
  if (bootMaxTimer) clearTimeout(bootMaxTimer)
  bootUnlisteners.forEach((off) => {
    try {
      off()
    } catch {
      /* ignore */
    }
  })
})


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

/* 启动层直接同步卸载（见模板注释），这里不再保留 fade 过渡样式 */
</style>
