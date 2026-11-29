/**
 * 本机运行时域（S3-1a）。
 *
 * 从 `local.ts` 拆出的本机运行时、端口 / token 解析、Python 环境与依赖管理。
 * 对外仍由 `local.ts` 统一 `export *`，调用方 import 路径保持不变。
 */
import { invoke } from '@tauri-apps/api/core'

/** 本机 quant-desk 默认端口（F4：仅绑 127.0.0.1）。运行时优先端口被占用时会换随机端口，故实际地址按下方解析 */
export const LOCAL_AI_PORT = 18788
export const LOCAL_AI_BASE = `http://127.0.0.1:${LOCAL_AI_PORT}`

let tokenCache: string | null = null
let portCache: number | null = null

/** 读运行时信息的 invoke 上限：Rust 侧命令若卡住（线程 panic / 锁中毒），
 *  await 会永远不返回——首屏每个本机请求都先等它，界面就永远停在「未连接」。
 *  超时后按默认端口继续，至少让探活能打出去。 */
const INVOKE_TIMEOUT_MS = 3_000

function withTimeout<T>(p: Promise<T>, ms: number): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`invoke timeout (${ms}ms)`)), ms)
    p.then(
      (v) => {
        clearTimeout(timer)
        resolve(v)
      },
      (e) => {
        clearTimeout(timer)
        reject(e)
      }
    )
  })
}

/**
 * 实际端口以桌面运行时为准（runtime.rs 先试 18788，占用则随机空闲端口）。
 * 只写死 18788 时，端口冲突的机器上游客能力会整片失效。
 *
 * 这里刻意不缓存：运行时可能在首次启动失败后换端口（18788 处于 TIME_WAIT 时
 * Windows 上 bind 会失败），一旦缓存了旧端口，后续所有请求都会打到没人监听的
 * 端口上，界面就永远显示"引擎未连接"。
 */
export async function getLocalBase(): Promise<string> {
  try {
    const port = (await withTimeout(invoke('local_ai_port') as Promise<number>, INVOKE_TIMEOUT_MS)) as number
    if (typeof port === 'number' && port > 0 && port < 65536) {
      portCache = port
      return `http://127.0.0.1:${port}`
    }
  } catch {
    /* 非 Tauri 环境没有这个 command；或运行时响应超时，按默认端口继续 */
  }
  portCache = LOCAL_AI_PORT
  return LOCAL_AI_BASE
}

/** 从桌面运行时取本机 token（与 Python 服务 KK_LOCAL_TOKEN 一致） */
export async function getLocalToken(): Promise<string> {
  if (tokenCache !== null) return tokenCache
  try {
    tokenCache =
      ((await withTimeout(invoke('get_local_ai_token') as Promise<string>, INVOKE_TIMEOUT_MS)) as string) || ''
  } catch {
    tokenCache = ''
  }
  return tokenCache
}

/**
 * 运行环境自检（T16「安装失败有可定位日志」的可见入口）。
 * 引擎起不来时，用户不用翻 %APPDATA% 就能看到：用了哪个解释器、venv 在不在、
 * wheel 在不在、当前端口健康与否、日志多大。
 */
export async function diagnoseLocalRuntime(): Promise<string> {
  try {
    const text = (await invoke('diagnose_local_runtime')) as string
    return typeof text === 'string' && text.trim() ? text : '自检没有返回内容'
  } catch (e) {
    return `自检失败：${e instanceof Error ? e.message : String(e)}`
  }
}

/** 一键修复的阶段进度（Rust 侧经 runtime:repair-progress 事件推送） */
export interface RepairProgress {
  stage: 'stopping' | 'cleaning' | 'rebuilding' | 'done' | 'failed' | string
  message: string
}

/** 一键修复结果。detail 成功时为就绪地址，失败时为含运行环境自检的可定位信息。 */
export interface RepairResult {
  ok: boolean
  detail: string
}

/**
 * 一键修复本机运行环境：停引擎 → 删损坏 venv → 离线重建 → 重新拉起。
 *
 * 必须在 invoke 之前订阅事件：修复全程可能几分钟（首次离线装依赖），
 * Rust 侧按阶段推 `runtime:repair-progress`，界面据此显示当前进度而不是死转圈。
 * 非 Tauri 环境没有该命令，直接返回失败，由调用方展示。
 */
export async function repairLocalRuntime(
  onProgress?: (p: RepairProgress) => void
): Promise<RepairResult> {
  let unlisten: (() => void) | undefined
  try {
    const { listen } = await import('@tauri-apps/api/event')
    unlisten = await listen<RepairProgress>('runtime:repair-progress', (e) => {
      onProgress?.(e.payload)
    })
  } catch {
    /* 非 Tauri 环境没有事件 API，进度退化为无，不影响命令调用 */
  }
  try {
    const msg = (await invoke('repair_local_runtime')) as string
    return { ok: true, detail: String(msg) }
  } catch (e) {
    const reason = e instanceof Error ? e.message : String(e)
    return { ok: false, detail: reason }
  } finally {
    unlisten?.()
  }
}

/** 运行时当前状态（"ready on 127.0.0.1:18788｜端口 18788：健康"），拿不到返回空串 */
export async function getLocalRuntimeStatus(): Promise<string> {
  try {
    return ((await invoke('local_runtime_status')) as string) || ''
  } catch {
    return ''
  }
}

// --- 环境引导 / 依赖管理（Rust runtime.rs 命令）-------------------------------

export type PythonEnvMode = 'bundled' | 'custom'

export interface PythonChoiceInfo {
  mode: PythonEnvMode | string
  custom_path: string
  custom_path_exists: boolean
  bundled_exists: boolean
  venv_ready: boolean
  venv_base: string
  current_interpreter: string
  current_version: string
  runtime_status: string
}

export interface PythonProbeResult {
  ok: boolean
  version: string
  can_venv: boolean
  ready: boolean
  reason: string
}

export interface PipPackageInfo {
  name: string
  version: string
}

/** 环境选择 + 检测现状（向导第①步） */
export async function getPythonChoice(): Promise<PythonChoiceInfo | null> {
  try {
    return (await invoke('get_python_choice')) as PythonChoiceInfo
  } catch {
    return null
  }
}

/** 探测用户指定的 Python 解释器是否可用 */
export async function probePythonInterpreter(path: string): Promise<PythonProbeResult> {
  try {
    return (await invoke('probe_python_interpreter', { path })) as PythonProbeResult
  } catch (e) {
    return { ok: false, version: '', can_venv: false, ready: false, reason: (e as Error)?.message || String(e) }
  }
}

/** 落盘环境模式选择（bundled / custom） */
export async function setPythonChoice(mode: PythonEnvMode, customPath?: string): Promise<string> {
  return (await invoke('set_python_choice', { mode, customPath: customPath ?? null })) as string
}

/** 强制（重）建 venv 并启动引擎 */
export async function installLocalRuntime(): Promise<string> {
  return (await invoke('install_local_runtime')) as string
}

/** 本机 venv 已安装的包 */
export async function listInstalledPackages(): Promise<PipPackageInfo[]> {
  try {
    const list = (await invoke('list_installed_packages')) as PipPackageInfo[]
    return Array.isArray(list) ? list : []
  } catch {
    return []
  }
}

/** 随包离线可装的包名（wheels/ + wheels-extra/），用于标注预设是否可离线装 */
export async function listBundledWheels(): Promise<string[]> {
  try {
    const list = (await invoke('list_bundled_wheels')) as string[]
    return Array.isArray(list) ? list : []
  } catch {
    return []
  }
}

/** 受控安装额外依赖；source=bundled（离线 wheels-extra）或 online（受控镜像） */
export async function pipInstallPackages(names: string[], source: 'bundled' | 'online'): Promise<string> {
  return (await invoke('pip_install_packages', { names, source })) as string
}

/** 卸载额外依赖 */
export async function pipUninstallPackage(name: string): Promise<string> {
  return (await invoke('pip_uninstall_package', { name })) as string
}

/** 兜底重试次数与间隔：首次在线安装耗时较长时，只在后台重试，不打断用户 */
const RUNTIME_RETRY_MAX = 2
const RUNTIME_RETRY_DELAY_MS = 30_000

/**
 * 兜底启动本机引擎（B）。
 *
 * Rust setup 启动期已经自动拉起一次，这里只处理"那次没成功"的情况：
 * 端口还给上一个进程、首次在线安装被打断、或者用户在引擎报错后才打开应用。
 * 失败时把「运行环境自检」一并带回来，用户不用翻 %APPDATA% 就能知道
 * 到底是随包 python 缺失、wheels 为空，还是解释器缺依赖。
 */
export async function ensureLocalRuntimeOnce(): Promise<{ ok: boolean; detail: string }> {
  const status = await getLocalRuntimeStatus()
  if (status.includes('健康')) return { ok: true, detail: status }
  try {
    const msg = (await invoke('start_local_runtime')) as string
    return { ok: true, detail: String(msg) }
  } catch (e) {
    const reason = e instanceof Error ? e.message : String(e)
    const diag = await diagnoseLocalRuntime()
    return { ok: false, detail: `${reason}\n\n运行环境自检：\n${diag}` }
  }
}

/** 启动时兜底：失败后再后台重试两次，最终仍失败才把自检交回界面展示 */
export async function bootstrapLocalRuntime(): Promise<{ ok: boolean; detail: string }> {
  let last = await ensureLocalRuntimeOnce()
  for (let i = 0; i < RUNTIME_RETRY_MAX && !last.ok; i += 1) {
    await new Promise((r) => setTimeout(r, RUNTIME_RETRY_DELAY_MS))
    last = await ensureLocalRuntimeOnce()
  }
  return last
}