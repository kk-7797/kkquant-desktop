/**
 * 设置页「本机运行环境」展示状态机（B3-4-3a）。
 *
 * 从 Settings.vue 下沉的纯推导：输入当前健康快照、Python 探测结果与各加载/可达标记，
 * 输出左侧徽章 tone / 文案 label / 详情 detail。不含任何 ref、请求或路由副作用，
 * 便于按分支单测锁定旧口径（2026-11-28 走查发现的「标签就绪、详情仍在检测」矛盾文案）。
 *
 * 口径要点：
 * - 探测没出结论前不能先给红：health 为 null 且在加载 / 按需启动时一律 muted；
 * - 引擎应答但能力落后（契约 stale）优先 warn，提示先更新运行时包；
 * - 引擎应答、Python/依赖还没探回来：桌面端记「检测中…」，网页端没有 Tauri 命令、
 *   探测永远为 null，不能卡在「检测中…」，按 health.ok 落 ok / warn；
 * - 有 Python 结果后，依赖未就绪按 warn，不盖章「就绪」。
 */
import type { LocalHealth, PythonChoiceInfo } from '@/api/modules/local'
import type { EngineContractState } from '@/utils/engine-contract'

export type RuntimeTone = 'ok' | 'warn' | 'error' | 'muted'

export interface RuntimeViewInput {
  health: LocalHealth | null
  choice: PythonChoiceInfo | null
  runtimeLoading: boolean
  engineIdle: boolean
  healthReachable: boolean
  desktopShell: boolean
  contract: EngineContractState
  runtimeError: string
}

export interface RuntimeView {
  tone: RuntimeTone
  label: string
  detail: string
}

export function resolveRuntimeView(input: RuntimeViewInput): RuntimeView {
  const { health, choice, runtimeLoading, engineIdle, healthReachable, desktopShell, contract, runtimeError } = input

  // ── tone：徽章颜色 ─────────────────────────────────────────
  let tone: RuntimeTone
  if (!health) {
    // 检测还没出结论时不能先给红：这一栏之前就是这么误报成「未连接」的
    if (runtimeLoading) tone = 'muted'
    else if (engineIdle) tone = 'muted'
    else tone = healthReachable ? 'warn' : 'error'
  } else if (contract.stale) {
    // 引擎能应答但能力落后：这不是「就绪」，必须给 warn 让用户去更新
    tone = 'warn'
  } else if (!choice) {
    // 引擎应答了、但 Python/依赖还没探测回来：这一栏还不能盖章「就绪」
    // D-05：网页端没有 Tauri 命令，getPythonChoice 永远返回 null。
    // 桌面端是「还在探测」，网页端是「探测不了」，不能都停在「检测中…」。
    if (!desktopShell) tone = health.ok ? 'ok' : 'warn'
    else tone = 'muted'
  } else {
    tone = health.ok && choice.venv_ready !== false ? 'ok' : 'warn'
  }

  // ── label：徽章文案 ────────────────────────────────────────
  let label: string
  if (!health) {
    if (runtimeLoading) label = '检测中…'
    else if (tone === 'muted') label = '按需启动'
    else label = healthReachable ? '健康检查超时' : '未连接'
  } else if (contract.stale) {
    label = contract.label
  } else if (!choice && desktopShell) {
    label = '检测中…'
  } else if (tone === 'muted') {
    label = '检测中…'
  } else {
    label = tone === 'ok' ? '就绪' : '待处理'
  }

  // ── detail：详情行说明 ──────────────────────────────────────
  let detail: string
  if (!health) {
    if (runtimeLoading) {
      detail = '正在检测本机运行环境…'
    } else if (engineIdle) {
      detail = '在线模式下本机引擎不常驻：打开策略运行、回测等本机功能时自动拉起'
    } else if (healthReachable) {
      // 健康端点没回来、但轻量接口通：说明引擎在跑，别写「未响应」
      detail = '引擎在响应（本机数据接口可用），健康检查这次没返回，稍后会自动重试'
    } else {
      detail = runtimeError || '本机引擎未响应'
    }
  } else if (contract.stale) {
    // 能力落后优先说：这比「Python 检测到哪一步」重要，用户要先更新再谈别的
    detail = contract.detail
  } else if (!choice) {
    // Python 信息是异步补的：还没回来时只说「在查什么」，不提前报「依赖待安装」，
    // 也不能让左边写着「就绪」、右边写着「正在检测」（2026-11-28 走查发现的矛盾文案）
    if (desktopShell) {
      detail = '引擎已响应 · 正在检测 Python 与依赖…'
    } else {
      // 网页端没有 Tauri 命令，探测拿不到结果：把限制说清，别让人等「检测中」
      detail = '网页端读不到 Python / venv 信息，请用桌面客户端查看本机运行环境'
    }
  } else {
    const py = choice.current_version || 'Python 未检测'
    const deps = choice.venv_ready ? '依赖已就绪' : '依赖待安装'
    detail = `${py} · ${deps}`
  }

  return { tone, label, detail }
}
