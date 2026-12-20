<template>
  <div
    class="layout"
    :class="uiModeClass"
  >
    <TitleBar />
    <!-- 实盘常驻警示条：切到实盘整站转红（tokens.scss 的 data-trading-mode），
         这条横条保证任何页面顶部都能看到"现在动的是真钱" -->
    <LiveTradingBanner />

    <div class="main-body">
      <!-- 个人端：带标签的六区左导航（工作台/策略/交易/分析/设置 + 通知中心）；企业端沿用图标活动栏 -->
      <PersonalNav
        v-if="userStore.isPersonalMode"
        :activities="visibleActivities"
        :active-id="activeActivity"
        @select="onActivitySelect"
      />
      <ActivityBar
        v-else
        :activities="visibleActivities"
        :active-id="activeActivity"
        @select="onActivitySelect"
      />

      <!-- Agent 形态不渲染后端菜单侧栏，中间整块留给工作区 -->
      <Sidebar v-if="!userStore.isPersonalMode" />

      <div class="content-area">
        <TabsView
          v-if="uiModeStore.isPro && !userStore.isPersonalMode"
          :tabs="app.tabs"
          :active-path="app.activeTabPath"
          @activate="onTabActivate"
          @close="onTabClose"
        />
        <main class="content-panel">
          <!-- 新手主链路步骤条：仅个人端简洁模式展示，专业模式由各页高密度布局承担 -->
          <LinkStepper v-if="userStore.isPersonalMode" />
          <!-- 页面切换不再用 <transition mode="out-in">：离场过渡依赖 rAF/transitionend，
               一旦浏览器把帧回调挂起（后台标签页、系统繁忙），旧页会永久卡在 page-leave-active，
               新页永远不挂载、内容区停在上一页（表现为「URL 变了、内容没换」）。
               改为普通替换 + CSS animation 入场上浮，入场动画失败也不会阻塞渲染。 -->
          <router-view v-slot="{ Component, route }">
            <component :is="Component" :key="route.fullPath" class="page-view" />
          </router-view>
        </main>

        <!-- Agent 形态：底部数据面板（行情快照 / 持仓 / 风控事件 / 回测日志）。
             个人端不用它：五区 IA 里主区只放业务页，持仓/风控由工作台卡片承担，
             再挂一条 IDE 式面板会变成「两套入口说着两套话」。 -->
        <AgentDataPanel v-if="isAgentZone && !userStore.isPersonalMode" />
      </div>

      <!-- Agent 形态：策略智能体面板常驻右侧（浮窗模式下会自动 teleport 回 body，不占位）。
           单机模式也挂载：本机智能体（用户自配模型 + 本机四个工具）在这里跑，
           没配模型时组件自己会换成"先配模型"的引导面板，不会去打网关。 -->
      <AiChatWindow />
    </div>

    <!-- 底部状态条：个人端看行情/通道/信任/本地时间（本机引擎口径）；
         企业量化页仍用原状态条（中继 + 模型 + Token） -->
    <PersonalStatusBar v-if="userStore.isPersonalMode" />
    <AgentStatusBar v-else-if="isAgentZone" />
    <StatusBar v-else-if="uiModeStore.isPro" />

    <CommandPalette />
    <NewUserTour />
    <!-- 面板收起后统一用悬浮球再次打开；停靠/浮窗只是展示形态。
         以前停靠态不挂载悬浮球，而面板又因 docked 强制常显，关掉后没有任何重开入口。 -->
    <AiFloatingButton />
    <RiskConfirmDialog ref="riskDialogRef" />
    <!-- T22：登录后发现单机模式下的数据就在这里提示，用户点「导入」才复制 -->
    <GuestDataAdoptDialog
      v-model:open="adoptOpen"
      :preview="adoptPreview"
      @done="onGuestAdopted"
      @dismiss="onGuestAdoptDismissed"
    />
  </div>
</template>

<script setup lang="ts">
import { onMounted, watch, onUnmounted, computed, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'
import TitleBar from '@/components/layout/TitleBar.vue'
import LiveTradingBanner from '@/components/layout/LiveTradingBanner.vue'
import Sidebar from '@/components/layout/Sidebar.vue'
import StatusBar from '@/components/layout/StatusBar.vue'
import ActivityBar from '@/components/layout/ActivityBar.vue'
import TabsView from '@/components/layout/TabsView.vue'
import { useGlobalShortcut } from '@/composables/useGlobalShortcut'
import { useOffline } from '@/composables/useOffline'
import { useGuestDataAdopt } from '@/composables/useGuestDataAdopt'
import { useUpdate } from '@/composables/useUpdate'
import { useActivityNav } from '@/composables/useActivityNav'
import { useTabs } from '@/composables/useTabs'
import { useWindow } from '@/composables/useWindow'
import { useAppStore } from '@/stores/app'
import CommandPalette from '@/components/business/CommandPalette.vue'
import NewUserTour from '@/components/business/NewUserTour.vue'
import RiskConfirmDialog from '@/components/business/RiskConfirmDialog.vue'
import GuestDataAdoptDialog from '@/components/business/GuestDataAdoptDialog.vue'
import AiFloatingButton from '@/components/ai-gen/AiFloatingButton.vue'
import AiChatWindow from '@/components/ai-gen/AiChatWindow.vue'
import PersonalNav from '@/components/layout/PersonalNav.vue'
import LinkStepper from '@/components/agent/LinkStepper.vue'
import AgentDataPanel from '@/views/agent/components/AgentDataPanel.vue'
import AgentStatusBar from '@/views/agent/components/AgentStatusBar.vue'
import PersonalStatusBar from '@/views/agent/components/PersonalStatusBar.vue'
import { bootstrapLocalRuntime, syncLocalOrderReceiptsToCloud } from '@/api/modules/local'
import { pushLocalBusinessChanges } from '@/api/modules/business-sync'
import { useUserStore } from '@/stores/user'
import { useSettingsStore } from '@/stores/settings'
import { useChatStore } from '@/stores/chat'
import { useUiModeStore } from '@/stores/ui-mode'
import { isTauriEnv } from '@/config/server'
import { listen, invoke, type UnlistenFn } from '@/composables/useTauri'

const isTauri = isTauriEnv()

const route = useRoute()
const router = useRouter()
const app = useAppStore()
const userStore = useUserStore()
const settingsStore = useSettingsStore()
const chatStore = useChatStore()
const uiModeStore = useUiModeStore()
const uiModeClass = computed(() => 'ui-mode-' + uiModeStore.mode)

// 本机库两态隔离：quant-desk 的「单机行」与「账号行」共用一个 sqlite 文件，
// 本地请求必须带归属，否则个人端工作台读到的是单机数据（反之亦然）。
// 归属上下文只由 user store 写（见 config/ownerContext.ts），这里只负责在
// 登录态/账号变化后触发一次同步，不直接写值。
// 在线态定时补传：上面只在「进入登录态」补一次，若当时本机引擎没起 / 云端抖动，
// 这批单机成交就要等到下次切模式才重试——用户整天在线时账本会一直漏算。
// 这里按固定间隔重试（补传内部并发去重，成功有 ack 才清历史），失败静默。
/** 定时器心跳：实际补传节奏由设置项 sync.interval 决定，这里只做"到点没有"的判定 */
const RECEIPT_SYNC_TICK_MS = 60 * 1000
let receiptSyncTimer: ReturnType<typeof setInterval> | null = null
let lastReceiptSyncAt = 0

/** 设置里的补传周期（秒）；性能吃紧时用户可以在设置页调大，本机自行降频 */
function receiptSyncIntervalMs(): number {
  const seconds = Number(settingsStore.get('sync.interval') || 180)
  const safe = Number.isFinite(seconds) ? Math.min(86_400, Math.max(30, seconds)) : 180
  return safe * 1000
}

function shouldRetryReceiptSync(): boolean {
  if (userStore.sessionMode !== 'ONLINE' || !userStore.isPersonalMode || !userStore.userId) return false
  // 设置页关掉"自动补传"：不再定时出网（手动切模式/登录时的那一次仍会补）
  if (!settingsStore.isOn('sync.auto')) return false
  // 明确离线（断网）时不做无用请求，恢复 online 后定时器下一轮自然接上。
  return typeof navigator === 'undefined' || navigator.onLine
}

function startReceiptSyncTimer() {
  if (receiptSyncTimer) return
  receiptSyncTimer = setInterval(() => {
    if (!shouldRetryReceiptSync()) return
    if (Date.now() - lastReceiptSyncAt < receiptSyncIntervalMs()) return
    lastReceiptSyncAt = Date.now()
    void syncLocalOrderReceiptsToCloud()
    void pushLocalBusinessChanges()
  }, RECEIPT_SYNC_TICK_MS)
}

// T22：进入登录态只查数量并提示，绝不自动导入（导入必须用户点确认）
// 弹窗状态放在 composable 里，设置页的手动入口复用同一份（见 useGuestDataAdopt）
const {
  open: adoptOpen,
  preview: adoptPreview,
  probeGuestData,
  dismissGuestAdopt,
  finishGuestAdopt
} = useGuestDataAdopt()

// 「稍后」要跨刷新记忆：只写 sessionStorage 时，用户没点按钮、只是刷新一下就又弹出来
// （实测网页端每次 F5 都被这块弹层挡一次）。改记 localStorage，并按 userId 分 key，
// 换账号登录时仍会各自提示一次；导入完成由后端 already_adopted 兜底不再弹。
const ADOPT_DISMISS_KEY = 'kk.guestAdopt.dismissed'
function adoptDismissed(uid: string): boolean {
  const key = `${ADOPT_DISMISS_KEY}.${uid}`
  try {
    return localStorage.getItem(key) === '1' || sessionStorage.getItem(ADOPT_DISMISS_KEY) === '1'
  } catch {
    return false
  }
}
function markAdoptDismissed(uid: string) {
  const key = `${ADOPT_DISMISS_KEY}.${uid}`
  try {
    localStorage.setItem(key, '1')
    sessionStorage.setItem(ADOPT_DISMISS_KEY, '1')
  } catch { /* 隐私模式不可写：忽略去重 */ }
}

// 归属/登录态联动必须放在 useGuestDataAdopt() 解构之后：watch 带 immediate，
// 写在解构之前会先触发回调，此时 probeGuestData 仍在 TDZ，
// 浏览器控制台实测报 "Cannot access 'probeGuestData' before initialization"。
watch(
  () => [userStore.sessionMode, userStore.isPersonalMode, userStore.userId] as const,
  ([mode, personal, userId]) => {
    userStore.syncOwnerContext()
    if (mode === 'ONLINE' && personal && userId) {
      // 换账号/重新登录：设置必须按新归属重新水合（6.2.9.9），不沿用上一归属的值
      settingsStore.reset()
      void settingsStore.hydrate(true)
      void maybePromptGuestAdopt()
      // 双模式账本同步：进入登录态时静默补传一次单机成交回执。
      // 失败不提示（可能还没连上本地引擎/云端），下次进入登录态会再试；
      // Java 侧按 client_order_id 幂等，重复补传不会重复入账。
      void syncLocalOrderReceiptsToCloud()
      // 业务事件（建议等）同批推送：走另一条契约（mobile-sync 批次），
      // 与成交回执分开，混批会被云端整批拒。失败同样静默，下一轮再补。
      void pushLocalBusinessChanges()
    }
  },
  { immediate: true }
)

async function maybePromptGuestAdopt() {
  const uid = userStore.userId || ''
  // 登录态尚未就绪时不弹，等 userId 到位后 watch 再触发，避免空归属误判
  if (!uid || adoptDismissed(uid)) return
  // 失败（本机服务没起）时静默：这条提示不能反过来挡住主界面
  await probeGuestData()
}

function onGuestAdopted(count: number) {
  finishGuestAdopt(count)
}

function onGuestAdoptDismissed() {
  dismissGuestAdopt()
  markAdoptDismissed(userStore.userId || 'guest')
}
// Agent 形态：个人/社区空间全站常驻；企业账号在 Agent 首页与量化业务页同样挂上
// （量化页本身就是个人交易面），只留系统管理类页面用原状态栏。
const isAgentZone = computed(
  () => userStore.isPersonalMode || route.path.startsWith('/workbench') || route.path.startsWith('/quant')
)

const { init: initShortcut, destroy: destroyShortcut } = useGlobalShortcut((r: string) => {
  router.push(r).catch(() => {})
})
useOffline()
const { checkOnStartup: checkUpdateOnStartup, checkUpdate } = useUpdate()

const { visibleActivities, activeActivity, setActive, syncFromRoute } = useActivityNav()
const { closeTab, activateTab, restoreTabs } = useTabs()
const { saveWindowState, getWindowState } = useWindow()

const riskDialogRef = ref<InstanceType<typeof RiskConfirmDialog> | null>(null)

watch(() => route.path, (path) => {
  syncFromRoute(path)
  // immediate：整页直达（如刷新落在 /agent/settings）也要对齐活动栏高亮，否则恒停在「工作台」
}, { flush: 'post', immediate: true })

function onActivitySelect(id: string) {
  setActive(id)
}

function onTabActivate(path: string) {
  activateTab(path)
  router.push(path).catch(() => {})
}

function onTabClose(path: string) {
  const nextPath = closeTab(path)
  if (nextPath) {
    router.push(nextPath).catch(() => {})
  }
}

onMounted(async () => {
  initShortcut()
  checkUpdateOnStartup()
  // 设置先水合：单机只读本机缓存；在线拉云端覆盖。补传节奏/开关都读这份值，
  // 必须早于第一次定时补传，否则第一轮会按默认值空跑一次。
  void settingsStore.hydrate()
  startReceiptSyncTimer()
  if (userStore.menuLoaded) {
    restoreTabs()
  }
  if (isTauri) {
    // 模式 → 引擎意图：单机必起（保底），在线按需（启动期不白起本机引擎）。
    // 先落意图再兜底启动，否则在线模式启动时这次兜底会把引擎又拉起来。
    invoke('configure_local_runtime', { enabled: userStore.isStandalone }).catch(() => {})
    if (userStore.isStandalone) {
      // B：兜底启动本机引擎。setup 已自动起过一次，这里只补"那次失败"的情况；
      // 重试在后台跑，只有最终仍失败才把「运行环境自检」弹给用户看。
      // 在线模式不兜底：本机运行策略时由本机请求层按需拉起（local.ts 的 kickLocalRuntime）。
      bootstrapLocalRuntime().then((r) => {
        if (!r.ok) {
          ElMessageBox.alert(r.detail, '本机量化引擎启动失败', {
            type: 'error',
            confirmButtonText: '知道了'
          }).catch(() => {})
        }
      })
    }
  }
  if (isTauri) {
    try {
      const { load } = await import('@tauri-apps/plugin-store')
      const store = await load('app-state.json', { autoSave: false })
      const accepted = await store.get<boolean>('riskAccepted')
      if (!accepted) {
        await riskDialogRef.value?.open()
      }
    } catch (e) {
      // fail-closed：读不到同意状态时按未同意处理，仍展示风险声明，不静默绕过
      console.warn('[Layout] 读取风险声明同意状态失败，按未同意处理并展示声明', e)
      await riskDialogRef.value?.open()
    }
  }
})

let windowStateUnlisten: (() => void) | null = null
const menuUnlistenFns: UnlistenFn[] = []

// 窗口状态的最小可用尺寸：再小就是异常值（隐藏/最小化时的残留）
const MIN_WINDOW_W = 900
const MIN_WINDOW_H = 600

/**
 * 保存下来的窗口状态还能不能直接用。
 *
 * 最小化或隐藏到托盘时，Windows 会把窗口的坐标改成 (-32000, -32000) 并把尺寸
 * 压到极小；这些值一旦被持久化，下次启动就会把窗口摆到屏幕外，用户看到的是
 * "双击没反应 / 点几下窗口就没了"。所以恢复前必须校验，坏值一律丢弃走默认。
 */
function isUsableWindowState(s: { x: number; y: number; width: number; height: number }): boolean {
  if (!Number.isFinite(s.x) || !Number.isFinite(s.y)) return false
  if (s.width < MIN_WINDOW_W || s.height < MIN_WINDOW_H) return false
  if (s.x < -100 || s.y < -100) return false
  const maxX = (window.screen?.availWidth || 1920) + 100
  const maxY = (window.screen?.availHeight || 1080) + 100
  if (s.x > maxX || s.y > maxY) return false
  return true
}

onMounted(async () => {
  if (!isTauri) return

  const { getCurrentWindow, PhysicalPosition, PhysicalSize } = await import('@tauri-apps/api/window')
  const win = getCurrentWindow()
  const saved = await getWindowState()

  if (saved) {
    if (saved.maximized) {
      await win.maximize()
    } else if (isUsableWindowState(saved)) {
      await win.setPosition(new PhysicalPosition(saved.x, saved.y))
      await win.setSize(new PhysicalSize(saved.width, saved.height))
    }
  }

  let saveTimer: ReturnType<typeof setTimeout> | null = null
  const scheduleSave = async () => {
    if (saveTimer) clearTimeout(saveTimer)
    saveTimer = setTimeout(async () => {
      const maximized = await win.isMaximized()
      // 最小化/隐藏时窗口坐标会被系统改写，这时存下来就是上面说的坏状态
      if (maximized || (await win.isMinimized()) || !(await win.isVisible())) return
      const factor = await win.scaleFactor()
      const pos = await win.outerPosition()
      const size = await win.outerSize()
      const next = {
        x: pos.x / factor,
        y: pos.y / factor,
        width: size.width / factor,
        height: size.height / factor,
        maximized: false
      }
      if (!isUsableWindowState(next)) return
      await saveWindowState(next)
    }, 500)
  }
  const unlistenMoved = await win.onMoved(() => scheduleSave())
  const unlistenResized = await win.onResized(() => scheduleSave())
  windowStateUnlisten = () => {
    unlistenMoved()
    unlistenResized()
  }
})

onMounted(async () => {
  if (!isTauri) return
  if (userStore.isStandalone) return

  menuUnlistenFns.push(await listen('menu:check-update', () => checkUpdate()))
  menuUnlistenFns.push(await listen('menu:toggle-theme', () => app.toggleTheme()))
  menuUnlistenFns.push(await listen<string>('menu:ui-mode', (mode) => {
    if (mode === 'PRO' || mode === 'STANDARD') uiModeStore.setMode(mode)
  }))
})

// 菜单异步加载完成时再恢复已开标签（深链刷新场景下 menuLoaded 初始为 false）
watch(() => userStore.menuLoaded, (loaded) => {
  if (loaded) restoreTabs()
})

onUnmounted(() => {
  destroyShortcut()
  if (receiptSyncTimer) {
    clearInterval(receiptSyncTimer)
    receiptSyncTimer = null
  }
  windowStateUnlisten?.()
  menuUnlistenFns.forEach((fn) => fn())
})
</script>

<style scoped lang="scss">
.layout {
  display: flex;
  flex-direction: column;
  height: 100vh;
  overflow: hidden;
  // 透明：让 body 的极光氛围层透出来，磨砂玻璃才有内容可模糊
  background: transparent;
}

.main-body {
  flex: 1;
  display: flex;
  flex-direction: row;
  min-height: 0;
}

.content-area {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.content-panel {
  flex: 1;
  overflow-y: auto;
  overflow-x: auto;
  padding: 16px 18px;
  // 大面板不用毛玻璃（同 Sidebar.vue 说明）：无 GPU 合成的环境里 backdrop-filter
  // 会让整块子树一条都不绘制，表现为「进主页后一片空白」
  background: var(--kk-bg-content);
}

// 路由切换入场动画：用 CSS animation（不依赖 transitionend 回调），
// 帧回调被挂起时最多是不播动画，页面本身照常渲染。
//
// 这里刻意不用 `both`、也完全不改 opacity：动画时钟一旦被挂起（后台标签、
// 系统繁忙、远程/无头渲染器），动画会停在第一帧，`both` 会把这帧保留下来，
// 于是 DOM 有内容、computed opacity 却是 0 —— 表现就是「URL 变了、整页空白」。
// 只动 transform：默认 fill-mode 在动画未推进时不应用首帧样式，元素按普通样式
// 正常显示；即便停帧，也只是整体下移 6px，不影响可读性与点击。
.page-view {
  animation: page-in 180ms cubic-bezier(0.22, 1, 0.36, 1);
}

@keyframes page-in {
  from {
    transform: translateY(6px);
  }
  to {
    transform: none;
  }
}

@media (prefers-reduced-motion: reduce) {
  .page-view { animation: none; }
}
</style>
