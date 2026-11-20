import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { getCurrentWindow } from '@tauri-apps/api/window'
import { themeManager } from './utils/themeManager'
import { isTauri } from './composables/useTauri'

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

const windowLabel = getCurrentWindowLabel()

if (windowLabel === 'tray-popover') {
  import('./views/TrayPopover.vue').then(({ default: TrayPopover }) => {
    const app = createApp(TrayPopover)
    app.use(createPinia())
    app.mount('#app')
  })
} else if (windowLabel === 'splash') {
  import('./views/Splash.vue').then(({ default: Splash }) => {
    const app = createApp(Splash)
    app.mount('#app')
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
    setupI18n(app)
    app.directive('permission', vPermission)
    app.directive('hasPermi', vHasPermi)

    app.config.errorHandler = (err, _instance, info) => {
      console.error(`[Vue ErrorHandler] ${info}：`, err)
    }

    app.mount('#app')
    markBoot('mounted')

    // 主窗口挂载后立即通知 Rust 侧收起 splash、显示主窗口。
    // 不能依赖 Layout.vue：未登录时路由跳 /login-entry，Layout 不挂载，窗口会永远停在 splash。
    if (windowLabel === 'main') {
      // 测试版关锁（config/locks.ts）：启动就把引擎侧 fail-closed 打通（内置全量兑换码）。
      // 引擎由客户端拉起，可能比界面慢几秒，所以这里按间隔重试几次；
      // 兑换是幂等的（引擎侧 upsert），重复调用没有副作用。
      const { DISABLE_ALL_LOCKS } = await import('./config/locks')
      if (DISABLE_ALL_LOCKS) {
        const { fetchRewardStatus } = await import('./config/rewards')
        const kick = (attempt: number) => {
          void fetchRewardStatus()
          if (attempt < 6) setTimeout(() => kick(attempt + 1), 3000)
        }
        kick(1)
      }
      import('@tauri-apps/api/event')
        .then(({ emit }) => emit('app:ready'))
        .catch(() => {})
    }
  }).catch((err: unknown) => {
    // 启动链任何一步失败都不能只是空白窗口：给出阶段 + 错误 + 可复制诊断
    markBoot('failed', err)
    renderBootFailure(err)
  })
}