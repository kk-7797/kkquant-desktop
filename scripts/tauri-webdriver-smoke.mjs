import assert from 'node:assert/strict'
import { spawn, spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:net'
import { dirname, resolve } from 'node:path'
import process from 'node:process'

/**
 * Tauri/WebView2 真壳 DOM 级冒烟。
 *
 * 设计取舍：
 * - release 壳默认不暴露 DevTools，所以先用 WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS
 *   拉起带远程调试端口的应用；
 * - tauri-driver 只作为 W3C WebDriver 代理，通过 debuggerAddress 附加到已启动的
 *   WebView2，避免它在 Windows 上自己拉起应用时等不到 DevToolsActivePort；
 * - 断言真实 DOM（#app、节点数、页面文案、路由），并在有新手引导时点一次「跳过引导」；
 * - 截图落 test-results/tauri-webdriver.png，失败时同样保留现场。
 */
const ROOT = resolve(import.meta.dirname, '..')
const APP_EXE = resolve(
  process.env.TAURI_E2E_APP || resolve(ROOT, 'src-tauri/target/release/k-desktop-unified.exe')
)
const TAURI_DRIVER = process.env.TAURI_DRIVER || 'tauri-driver'
const MSEDGEDRIVER =
  process.env.MSEDGEDRIVER_PATH ||
  [
    resolve(ROOT, '.tools/webdriver/msedgedriver.exe'),
    resolve(ROOT, 'test-results/webdriver/msedgedriver.exe'),
  ].find((candidate) => existsSync(candidate)) ||
  ''
const WEBDRIVER_PORT = Number(process.env.TAURI_WEBDRIVER_PORT || 4444)
const ARTIFACT_DIR = resolve(ROOT, process.env.TAURI_E2E_ARTIFACT_DIR || 'test-results')

const sleep = (ms) => new Promise((resolvePromise) => setTimeout(resolvePromise, ms))

function freePort() {
  return new Promise((resolvePromise, reject) => {
    const server = createServer()
    server.once('error', reject)
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address()
      server.close(() => resolvePromise(port))
    })
  })
}

async function waitFor(fn, label, timeout = 90_000, interval = 500) {
  const deadline = Date.now() + timeout
  let lastError
  while (Date.now() < deadline) {
    try {
      const value = await fn()
      if (value) return value
    } catch (error) {
      lastError = error
    }
    await sleep(interval)
  }
  throw new Error(`等待超时：${label}${lastError ? `（最后错误：${lastError.message}）` : ''}`)
}

async function webdriver(path, method = 'GET', body) {
  const response = await fetch(`http://127.0.0.1:${WEBDRIVER_PORT}${path}`, {
    method,
    headers: body ? { 'content-type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(30_000),
  })
  const json = await response.json()
  if (!response.ok || json.value?.error) {
    throw new Error(`${method} ${path} 失败：${json.value?.error || response.status} ${json.value?.message || ''}`)
  }
  return json.value
}

function killTree(child) {
  if (!child || child.exitCode !== null) return
  if (process.platform === 'win32') {
    spawnSync('taskkill', ['/PID', String(child.pid), '/T', '/F'], { stdio: 'ignore' })
  } else {
    child.kill('SIGKILL')
  }
}

async function main() {
  mkdirSync(ARTIFACT_DIR, { recursive: true })
  const debugPort = await freePort()
  const screenshotPath = resolve(ARTIFACT_DIR, 'tauri-webdriver.png')

  let driver
  let app
  let sessionId = ''
  const driverLog = []

  try {
    const driverArgs = ['--port', String(WEBDRIVER_PORT)]
    if (MSEDGEDRIVER) driverArgs.push('--native-driver', MSEDGEDRIVER)
    driver = spawn(TAURI_DRIVER, driverArgs, {
      cwd: ROOT,
      stdio: ['ignore', 'pipe', 'pipe'],
      windowsHide: true,
    })
    driver.stdout.on('data', (chunk) => driverLog.push(String(chunk)))
    driver.stderr.on('data', (chunk) => driverLog.push(String(chunk)))
    driver.on('error', (error) => driverLog.push(`spawn error: ${error.message}`))

    await waitFor(
      async () => {
        const response = await fetch(`http://127.0.0.1:${WEBDRIVER_PORT}/status`, {
          signal: AbortSignal.timeout(2_000),
        })
        if (!response.ok) return false
        const json = await response.json()
        return json.value?.ready === true
      },
      `tauri-driver 就绪（${TAURI_DRIVER}）`
    )

    app = spawn(APP_EXE, [], {
      cwd: dirname(APP_EXE),
      env: {
        ...process.env,
        WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: `--remote-debugging-port=${debugPort}`,
      },
      stdio: 'ignore',
      windowsHide: false,
    })
    app.on('error', (error) => driverLog.push(`app spawn error: ${error.message}`))

    await waitFor(
      async () => {
        const response = await fetch(`http://127.0.0.1:${debugPort}/json/list`, {
          signal: AbortSignal.timeout(2_000),
        })
        if (!response.ok) return false
        const targets = await response.json()
        return (
          Array.isArray(targets) &&
          targets.some((target) => !/^http:\/\/tauri\.localhost\/?$/.test(target.url))
        )
      },
      `WebView2 调试端口 ${debugPort} 就绪`
    )

    const session = await webdriver('/session', 'POST', {
      capabilities: {
        alwaysMatch: {
          browserName: 'webview2',
          'ms:edgeChromium': true,
          'ms:edgeOptions': { debuggerAddress: `127.0.0.1:${debugPort}` },
        },
      },
    })
    sessionId = session.sessionId

    const main = await waitFor(
      async () => {
        const list = await webdriver(`/session/${sessionId}/window/handles`)
        if (list.length < 2) return false
        for (const handle of list) {
          await webdriver(`/session/${sessionId}/window`, 'POST', { handle })
          const info = await webdriver(`/session/${sessionId}/execute/sync`, 'POST', {
            script:
              'return { url: location.href, text: (document.body.innerText || "").slice(0, 200) }',
            args: [],
          })
          // 托盘浮层固定是根路径；主窗口会落到 /start、/standalone 或 /login。
          if (!/^http:\/\/tauri\.localhost\/?$/.test(info.url)) return { handle, info }
        }
        return false
      },
      '主窗口与托盘浮层句柄就绪'
    )
    const { handle: mainHandle } = main
    await webdriver(`/session/${sessionId}/window`, 'POST', { handle: mainHandle })

    await waitFor(
      async () => {
        const state = await webdriver(`/session/${sessionId}/execute/sync`, 'POST', {
          script: `
            const app = document.querySelector('#app')
            return {
              url: location.href,
              path: location.pathname,
              nodes: document.querySelectorAll('*').length,
              text: (document.body.innerText || '').trim(),
              hasApp: !!app,
              booting: !!document.querySelector('#kk-boot-static'),
            }
          `,
          args: [],
        })
        return state.hasApp && !state.booting && state.nodes > 50 && state.text.length > 20 ? state : false
      },
      'Vue 主界面挂载完成'
    )

    // 固定从新手引导开始，保证「跳过引导」这条真实点击链路每次都跑到；
    // 只清引导标记，不动登录态/交易模式等其他本地数据。
    await webdriver(`/session/${sessionId}/execute/sync`, 'POST', {
      script: `
        localStorage.removeItem('kk-onboarding-done')
        localStorage.removeItem('kk-desktop-onboarding-done')
        setTimeout(() => location.assign('/start'), 50)
        return true
      `,
      args: [],
    })

    await waitFor(
      async () => {
        const state = await webdriver(`/session/${sessionId}/execute/sync`, 'POST', {
          script: `
            return !document.querySelector('.boot-overlay') &&
              !document.querySelector('#kk-boot-static') &&
              !!document.querySelector('.bk-btn.skip')
          `,
          args: [],
        })
        return state === true
      },
      '引导页启动遮罩消失且按钮可交互'
    )

    const skipElement = await waitFor(
      async () => {
        const element = await webdriver(`/session/${sessionId}/element`, 'POST', {
          using: 'css selector',
          value: '.bk-btn.skip',
        })
        return Object.values(element).find((value) => typeof value === 'string') || false
      },
      '新手引导页「跳过引导」按钮'
    )
    await webdriver(`/session/${sessionId}/element/${skipElement}/click`, 'POST', {})
    const skippedOnboarding = true

    const settled = await waitFor(
      async () => {
        const state = await webdriver(`/session/${sessionId}/execute/sync`, 'POST', {
          script: `
            return {
              url: location.href,
              path: location.pathname,
              nodes: document.querySelectorAll('*').length,
              text: (document.body.innerText || '').trim(),
            }
          `,
          args: [],
        })
        return state.path !== '/start' && state.nodes > 80 && state.text.length > 30 ? state : false
      },
      '跳过引导后进入主界面'
    )

    const title = await webdriver(`/session/${sessionId}/title`)
    // WebDriver 的 /title 读的是 document.title（跟着路由变），原生窗口标题由
    // scripts/tauri-shell-smoke.ps1 另测；这里只要求是有效页面标题。
    assert.ok(title && title.length >= 2 && title.length <= 20, `页面标题异常：${title}`)
    assert.ok(settled.nodes > 80, `DOM 节点过少：${settled.nodes}`)
    assert.ok(settled.text.length > 30, '主界面文案为空')
    assert.ok(settled.url.startsWith('http://tauri.localhost/'), `非 Tauri 源：${settled.url}`)
    if (skippedOnboarding) {
      assert.notEqual(settled.path, '/start', '点击「跳过引导」后仍停留在 /start')
    }

    const screenshot = await webdriver(`/session/${sessionId}/screenshot`)
    const bytes = Buffer.from(screenshot, 'base64')
    writeFileSync(screenshotPath, bytes)
    assert.ok(bytes.length > 10_000, `截图过小：${bytes.length}`)

    console.log(
      JSON.stringify(
        {
          ok: true,
          title,
          url: settled.url,
          path: settled.path,
          nodes: settled.nodes,
          textLength: settled.text.length,
          skippedOnboarding,
          screenshot: screenshotPath,
        },
        null,
        2
      )
    )
  } catch (error) {
    try {
      if (sessionId) {
        const shot = await webdriver(`/session/${sessionId}/screenshot`)
        writeFileSync(screenshotPath, Buffer.from(shot, 'base64'))
      }
    } catch {
      // 失败现场截图拿不到时保留原始错误。
    }
    console.error(error.stack || error.message)
    if (driverLog.length) console.error(driverLog.join('').slice(-4000))
    process.exitCode = 1
  } finally {
    if (sessionId) {
      try {
        await webdriver(`/session/${sessionId}`, 'DELETE')
      } catch {
        // 会话可能已随进程退出。
      }
    }
    killTree(app)
    killTree(driver)
  }
}

await main()
