import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { getCurrentWindow } from '@tauri-apps/api/window'
import { themeManager } from './utils/themeManager'
import { isTauri } from './composables/useTauri'
import { reportBuildFingerprint } from './config/build-fingerprint'

// 构建指纹（版权哨兵）：必须真实调用，否则常量会被 tree-shaking 掉、产物里搜不到
reportBuildFingerprint()

import 'element-plus/theme-chalk/dark/css-vars.css'
import 'element-plus/theme-chalk/el-overlay.css'
import 'element-plus/theme-chalk/el-dialog.css'
import 'element-plus/theme-chalk/el-message.css'
import 'element-plus/theme-chalk/el-message-box.css'
import 'element-plus/theme-chalk/el-notification.css'
import 'element-plus/theme-chalk/el-loading.css'
import './styles/index.scss'
import './styles/beginner.css'

function getCurrentWindowLabel(): string | null {
  if (!isTauri()) return null
  try {
    return getCurrentWindow().label
  } catch {
    return null
  }
}

window.addEventListener('unhandledrejection', (e) => {
  console.error('[Global] 未处理的 Promise 异常：', e.reason)
})
window.addEventListener('error', (e) => {
  console.error('[Global] 脚本异常：', e.message, e.filename, e.lineno)
})

/** 启动阶段标记：白屏时能一眼看出卡在哪一步（dev 走查与用户报障都用它） */
declare global {
  interface Window {
    __KK_BOOT__?: { stage: string; error?: string; at: number }
  }
}
function markBoot(stage: string, error?: unknown) {
  window.__KK_BOOT__ = {
    stage,
    at: Date.now(),
    ...(error ? { error: error instanceof Error ? `${error.name}: ${error.message}` : String(error) } : {})
  }
  if (error) console.error('[Boot] ' + stage, error)
}

/**
 * 启动失败时的兜底面板：绝不允许"白屏且没有任何提示"。
 * 真机/浏览器里出现过 #app 永远为空、控制台干净的现场，用户只能看到一片白。
 */
function renderBootFailure(error: unknown) {
  dismissStaticBoot()
  const el = document.querySelector('#app')
  if (!el) return
  const detail = error instanceof Error ? (error.stack || `${error.name}: ${error.message}`) : String(error)
  el.innerHTML = `
    <div style="min-height:100vh;display:flex;align-items:center;justify-content:center;padding:32px;
      font-family:system-ui,-apple-system,'Segoe UI',sans-serif;background:#0f1115;color:#e6e8ee">
      <div style="max-width:760px;width:100%">
        <div style="font-size:20px;font-weight:600;margin-bottom:8px">客户端启动失败</div>
        <div style="color:#9aa3b2;margin-bottom:16px">界面没有加载出来，下面是可以直接复制给开发者的诊断信息。</div>
        <div style="background:#171a21;border:1px solid #262b36;border-radius:8px;padding:12px;
          font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12px;line-height:1.6;
          white-space:pre-wrap;word-break:break-all;max-height:320px;overflow:auto">
阶段：${(window.__KK_BOOT__ && window.__KK_BOOT__.stage) || '未知'}
地址：${location.href}
时间：${new Date().toLocaleString()}
错误：${escapeHtml(detail)}
        </div>
        <div style="margin-top:16px;display:flex;gap:12px">
          <button id="kk-boot-retry" style="padding:8px 18px;border-radius:6px;border:0;background:#c8a05a;color:#101216;font-weight:600;cursor:pointer">重新载入</button>
          <button id="kk-boot-copy" style="padding:8px 18px;border-radius:6px;border:1px solid #333a47;background:transparent;color:#e6e8ee;cursor:pointer">复制诊断信息</button>
        </div>
      </div>
    </div>`
  el.querySelector('#kk-boot-retry')?.addEventListener('click', () => location.reload())
  el.querySelector('#kk-boot-copy')?.addEventListener('click', () => {
    const text = `阶段：${(window.__KK_BOOT__ && window.__KK_BOOT__.stage) || ''}\n错误：${detail}`
    navigator.clipboard?.writeText(text)
  })
}

function escapeHtml(s: string): string {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
}

/**
 * index.html 里的静态启动画面：在任何 JS 初始化（存储、服务地址、模块加载）之前就能看到动画。
 * Vue 首帧渲染完成（App.vue 的 BootOverlay 已挂上）后立刻移除，避免两层启动画面叠在一起。
 */
function dismissStaticBoot() {
  document.getElementById('kk-boot-static')?.remove()
}

const windowLabel = getCurrentWindowLabel()

/**
 * 窗口四角圆角由 CSS 画（body 的 border-radius），最大化时必须归零，
 * 否则窗口贴满工作区后四角会漏出桌面。这里在启动时与每次尺寸变化后同步标记。
 */
async function syncMaximizedClass() {
  try {
    const win = getCurrentWindow()
    const maximized = await win.isMaximized()
    document.documentElement.classList.toggle('is-maximized', maximized)
  } catch {
    /* 非 Tauri 环境或窗口已销毁：忽略 */
  }
}

if (windowLabel === 'main') {
  void syncMaximizedClass()
  void import('@tauri-apps/api/window')
    .then(({ getCurrentWindow }) => getCurrentWindow().onResized(() => void syncMaximizedClass()))
    .catch(() => {})
}

if (windowLabel === 'tray-popover') {
  import('./views/TrayPopover.vue').then(({ default: TrayPopover }) => {
    const app = createApp(TrayPopover)
    app.use(createPinia())
    app.mount('#app')
    dismissStaticBoot()
  })
} else {
  themeManager.init()
  markBoot('importing-modules')

  Promise.all([
    import('./App.vue'),
    import('./router'),
    import('./directives/permission'),
    import('./directives/hasPermi'),
    import('./config/server'),
    import('./utils/storage'),
    import('./locales')
  ]).then(async ([
    { default: App },
    { default: router },
    { vPermission },
    { vHasPermi },
    { initServerConfig },
    { initSecureStorage },
    { setupI18n }
  ]) => {
    markBoot('init-config')
    await Promise.all([initServerConfig(), initSecureStorage()])
    // Agent 内核宿主注入（幂等）：HTTP / 登录态 / 网关地址。首次 Agent 调用前也会再兜一次。
    const { ensureAgentHost } = await import('./agent/host')
    ensureAgentHost()

    const app = createApp(App)
    app.use(createPinia())
    app.use(router)
    // 401 跳转依赖在这里注入：api/base.ts 不直接 import router（P3-3），
    // 否则每个 api/* 的消费者在单测里都会间接加载真实路由。
    const { configureAuthNavigation } = await import('./api/base')
    configureAuthNavigation({
      currentRoute: () => {
        const r = router.currentRoute.value
        return { path: r.path, fullPath: r.fullPath, name: r.name != null ? String(r.name) : null }
      },
      navigate: (path: string) => { void router.push(path) }
    })
    setupI18n(app)
    app.directive('permission', vPermission)
    app.directive('hasPermi', vHasPermi)

    app.config.errorHandler = (err, _instance, info) => {
      console.error(`[Vue ErrorHandler] ${info}：`, err)
    }

    app.mount('#app')
    dismissStaticBoot()
    markBoot('mounted')
    // 启动层由 App.vue 内部根据 Rust 的 BootState 撤下，这里不再向 Rust 发 app:ready。
  }).catch((err: unknown) => {
    // 启动链任何一步失败都不能只是空白窗口：给出阶段 + 错误 + 可复制诊断
    markBoot('failed', err)
    renderBootFailure(err)
  })
}