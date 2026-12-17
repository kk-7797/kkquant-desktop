/**
 * 首次启动向导（Phase1-C）状态机。
 *
 * 设计口径（对齐产品哲学「失败必须显性」）：
 *  - 4 步：环境自检 → 一键修复 → 渠道就绪(kkdate/kktrade) → 首次回测入口；
 *  - 复用已有能力，不重造：getLocalHealth / getPythonChoice / diagnoseLocalRuntime /
 *    repairLocalRuntime / startMarketApp，以及 personal-workbench 的人话文案；
 *  - 每一步未就绪都给出「具体原因 + 可执行修法」，绝不静默跳过、绝不显示"暂无"假装成功；
 *  - 用户可跳过，且把选择落到本机存储，只在首次启动或主动重开时出现。
 *
 * 为什么状态机放在 composable 而不是组件里：步骤推进与失败显性判定要能被 vitest
 * 直接锁住（mock 掉 API 层），不依赖真实后端，也不依赖 DOM 渲染。
 */
import { computed, ref, type Ref } from 'vue'
import { secureStorage } from '@/utils/storage'
import {
  getLocalHealth,
  getPythonChoice,
  diagnoseLocalRuntime,
  repairLocalRuntime,
  type LocalHealth,
  type PythonChoiceInfo,
  type RepairProgress,
  type RepairResult
} from '@/api/modules/local'
import { startMarketApp } from '@/api/modules/market-app'
import { marketStatusText, channelStatusText } from '@/utils/personal-workbench'

// ────────────────────────────── 持久化 ──────────────────────────────

/** 版本：口径变更就升版，老用户的旧记录不会误命中新向导 */
export const FIRST_RUN_WIZARD_VERSION = 'v1'
const STORAGE_KEY = `first_run_wizard_${FIRST_RUN_WIZARD_VERSION}`

export type WizardFinishReason = 'done' | 'skipped'
export interface WizardFinishRecord {
  at: string
  reason: WizardFinishReason
  version: string
}

/** 是否已完成或跳过（换机 / 清数据会重新提示一次，这是预期） */
export function isWizardFinished(): boolean {
  const rec = secureStorage.getJSON<WizardFinishRecord>(STORAGE_KEY)
  return Boolean(rec && rec.at && (rec.reason === 'done' || rec.reason === 'skipped'))
}

/** 写完成/跳过记录：时间戳 + 原因 + 版本，便于以后核对 */
export function markWizardFinished(reason: WizardFinishReason): WizardFinishRecord {
  const rec: WizardFinishRecord = {
    at: new Date().toISOString(),
    reason,
    version: FIRST_RUN_WIZARD_VERSION
  }
  secureStorage.setJSON(STORAGE_KEY, rec)
  return rec
}

/** 仅测试/设置页「重新打开」用：清掉记录，下次启动重新引导 */
export function resetWizard(): void {
  secureStorage.remove(STORAGE_KEY)
}

// ────────────────────────────── 模块级显隐信号 ──────────────────────────────

/**
 * 设置页主动重开向导与 App 首次挂载共用同一信号（自增即请求打开一次）。
 * 用模块级 ref 而不是事件总线：无订阅时序问题，设置页触发时组件一定已挂载。
 */
const openTick = ref(0)
export function requestWizardOpen(): void {
  openTick.value += 1
}
export function useWizardOpenTick(): Ref<number> {
  return openTick
}

// ────────────────────────────── 步骤定义与判定纯函数 ──────────────────────────────

export const WIZARD_STEPS = [
  { key: 'env', title: '环境自检', hint: '检测本机 Python / 依赖 / 引擎' },
  { key: 'repair', title: '一键修复', hint: '异常时自动重建运行环境' },
  { key: 'channel', title: '渠道就绪', hint: '确认 kkdate / kktrade 在线' },
  { key: 'backtest', title: '首次回测', hint: '从这里开始第一个回测' }
] as const

export type WizardStepKey = (typeof WIZARD_STEPS)[number]['key']
/** ok=就绪；warn=读到但待处理；fail=没读到/执行失败（必须给原因+修法） */
export type StepTone = 'ok' | 'warn' | 'fail'
export interface StepDetail {
  label: string
  value: string
  tone: 'ok' | 'warn' | 'error'
}
export interface StepEvaluation {
  status: StepTone
  /** 人话结论；fail 时必须是具体原因，不是"暂无/未知错误" */
  reason: string
  /** 可执行修法；ok 时可省略 */
  fix: string
  details: StepDetail[]
}
/** 步骤运行态：在判定结果基础上多一个"还没跑过"的 pending */
export type StepStatus = StepTone | 'pending'
export interface WizardStepState extends Omit<StepEvaluation, 'status'> {
  key: WizardStepKey
  title: string
  hint: string
  status: StepStatus
  running: boolean
}

function initialSteps(): WizardStepState[] {
  return WIZARD_STEPS.map((s) => ({
    ...s,
    status: 'pending' as StepStatus,
    reason: '',
    fix: '',
    details: [],
    running: false
  }))
}

/**
 * 第①步：环境自检判定。
 * 「检测动作失败」（choice 与 health 都没读到）才 fail；读到数据但某项待处理是 ok +
 * details 里如实标注，交给第②步修复——自检步骤的失败是"看不清"，不是"环境不好"。
 */
export function evaluateEnv(
  choice: PythonChoiceInfo | null,
  health: LocalHealth | null,
  diag: string,
  error: string
): StepEvaluation {
  const details: StepDetail[] = []
  if (choice) {
    details.push({
      label: 'Python 运行时',
      value: choice.current_version || '版本未知',
      tone: choice.current_version ? 'ok' : 'error'
    })
    details.push({
      label: '依赖环境',
      value: choice.venv_ready ? '已就绪' : '待安装',
      tone: choice.venv_ready ? 'ok' : 'warn'
    })
  } else {
    details.push({ label: 'Python 运行时', value: '未读到', tone: 'error' })
  }
  if (health) {
    details.push({
      label: '本机引擎',
      value: health.ok ? '已响应' : '响应异常',
      tone: health.ok ? 'ok' : 'warn'
    })
  } else {
    details.push({ label: '本机引擎', value: '未连接', tone: 'error' })
  }
  if (!choice && !health) {
    return {
      status: 'fail',
      reason: error || '读不到本机运行环境状态：本机引擎未连接，无法完成自检。',
      fix: '请确认桌面客户端已就绪（本机引擎默认 127.0.0.1:18788）。浏览器预览读不到本机 Python / venv，请到桌面端重试；仍失败请点「运行环境自检」看具体日志。',
      details
    }
  }
  const pending = details.filter((d) => d.tone !== 'ok').map((d) => d.label)
  const withDiag = diag
    ? [...details, { label: '自检日志', value: diag.slice(0, 160), tone: 'ok' as const }]
    : details
  return {
    status: 'ok',
    reason: pending.length
      ? `自检完成，发现 ${pending.length} 项待处理：${pending.join('、')}。`
      : '自检完成，本机 Python 与引擎均已就绪。',
    fix: pending.length
      ? '下一项「一键修复」会自动重建运行环境；也可到「环境设置」手动处理。'
      : '无需操作，直接继续。',
    details: withDiag
  }
}

/** 第②步：一键修复判定。修复失败必须带出 detail（含运行环境自检）与下一步修法。 */
export function evaluateRepair(
  result: RepairResult | null,
  error: string,
  progress: string
): StepEvaluation {
  if (!result) {
    return {
      status: 'fail',
      reason: error || '一键修复没有返回结果，无法确认运行环境是否已就绪。',
      fix: '点「重试修复」。若反复失败，到「环境设置 → 运行环境自检」看具体缺什么，或手动选择 Python / 安装依赖。',
      details: progress ? [{ label: '最后进度', value: progress, tone: 'error' as const }] : []
    }
  }
  if (result.ok) {
    return {
      status: 'ok',
      reason: '运行环境已重建并重新拉起本机引擎。',
      fix: '无需操作，继续检查渠道就绪。',
      details: [{ label: '修复结果', value: result.detail, tone: 'ok' }]
    }
  }
  return {
    status: 'fail',
    reason: `一键修复未完成：${result.detail || '引擎未给出原因'}`,
    fix: '点「运行环境自检」查看具体缺失项；修复未完成前不要实盘下单。仍失败时到「环境设置」手动安装 Python 与依赖。',
    details: [{ label: '修复详情', value: result.detail, tone: 'error' }]
  }
}

/** 第③步：渠道就绪判定。读不到 health 才 fail；读到但 kkdate/kktrade 未就绪为 warn + 逐项修法。 */
export function evaluateChannels(health: LocalHealth | null, error: string): StepEvaluation {
  if (!health) {
    return {
      status: 'fail',
      reason: error || '本机引擎未连接，无法读取 kkdate / kktrade 就绪状态。',
      fix: '先完成上面的环境自检与一键修复，确认本机引擎已就绪后点「重新检测」。',
      details: [{ label: '检测状态', value: '未读取到引擎健康数据', tone: 'error' }]
    }
  }
  const market = marketStatusText(health, undefined, false, false)
  const channel = channelStatusText(health, false)
  const details: StepDetail[] = [
    {
      label: 'kkdate 行情',
      value: `${market.label}${market.tone === 'ok' ? '' : ` · ${market.tip}`}`,
      tone: market.tone === 'ok' ? 'ok' : market.tone === 'error' ? 'error' : 'warn'
    },
    {
      label: 'kktrade 网关',
      value: `${channel.label}${channel.tone === 'ok' ? '' : ` · ${channel.tip}`}`,
      tone: channel.tone === 'ok' ? 'ok' : channel.tone === 'error' ? 'error' : 'warn'
    }
  ]
  const kkdateOn = Boolean(health.kkdate?.online ?? health.market?.online)
  const kktradeOn = Boolean(health.kktrade?.online ?? health.trader?.online)
  if (kkdateOn && kktradeOn) {
    return {
      status: 'ok',
      reason: 'kkdate 行情与 kktrade 交易网关均已就绪。',
      fix: '无需操作，可以开始首次回测。',
      details
    }
  }
  const fixes: string[] = []
  if (!kkdateOn) {
    fixes.push(`kkdate 行情未就绪（${market.tip}）：点「一键启动 kkdate」，或确认服务已监听 127.0.0.1:8787 后点「重新检测」。`)
  }
  if (!kktradeOn) {
    fixes.push(`kktrade 网关未就绪（${channel.tip}）：确认服务已监听 127.0.0.1:17800 并登录交易账号；实盘前到「渠道管理」检查通道状态。`)
  }
  return {
    status: 'warn',
    reason: `已读到渠道状态，${fixes.length} 项未就绪（不影响先跑回测，但实盘下单会被拒绝）。`,
    fix: fixes.join(' '),
    details
  }
}

// ────────────────────────────── 状态机 ──────────────────────────────

export function useFirstRunWizard() {
  const stepIndex = ref(0)
  const steps = ref<WizardStepState[]>(initialSteps())
  const loading = ref(false)
  /** 一键修复的阶段进度（Rust 事件逐阶段推送），失败时保留最后一条供排查 */
  const progress = ref('')
  /** 运行环境自检原始输出 */
  const diag = ref('')
  /** 一键启动 kkdate 的结果说明 */
  const launchText = ref('')

  const current = computed(() => steps.value[stepIndex.value])
  const isLast = computed(() => stepIndex.value >= WIZARD_STEPS.length - 1)
  /**
   * 推进条件：当前步已执行过（非 pending / running）且没有 fail。
   * warn 允许继续（不把用户卡在向导里），但 warn 的原因+修法已在界面显性展示。
   */
  const canAdvance = computed(() => {
    const s = current.value
    return Boolean(s) && !s.running && !loading.value && s.status !== 'pending' && s.status !== 'fail'
  })

  function patch(index: number, ev: StepEvaluation) {
    const s = steps.value[index]
    s.status = ev.status
    s.reason = ev.reason
    s.fix = ev.fix
    s.details = ev.details
    s.running = false
  }
  function markRunning(index: number) {
    const s = steps.value[index]
    s.running = true
    s.status = 'pending'
    s.reason = ''
    s.fix = ''
  }
  const errText = (e: unknown) => (e instanceof Error ? e.message : String(e))

  async function runEnvCheck() {
    markRunning(0)
    loading.value = true
    diag.value = ''
    let choice: PythonChoiceInfo | null = null
    let health: LocalHealth | null = null
    let error = ''
    try {
      const [c, h] = await Promise.all([getPythonChoice(), getLocalHealth()])
      choice = c
      health = h
    } catch (e) {
      error = errText(e)
    }
    // 自检日志单独取：拿不到不影响主判定，只是不展示日志明细
    try {
      diag.value = await diagnoseLocalRuntime()
    } catch {
      diag.value = ''
    }
    patch(0, evaluateEnv(choice, health, diag.value, error))
    loading.value = false
  }

  async function runRepair() {
    markRunning(1)
    loading.value = true
    progress.value = '正在准备修复…'
    let result: RepairResult | null = null
    let error = ''
    try {
      result = await repairLocalRuntime((p: RepairProgress) => {
        if (p?.message) progress.value = p.message
      })
    } catch (e) {
      error = errText(e)
    }
    patch(1, evaluateRepair(result, error, progress.value))
    loading.value = false
  }

  async function runChannelCheck() {
    markRunning(2)
    loading.value = true
    let health: LocalHealth | null = null
    let error = ''
    try {
      health = await getLocalHealth()
    } catch (e) {
      error = errText(e)
    }
    patch(2, evaluateChannels(health, error))
    loading.value = false
  }

  /** 复用一键启动 kkdate 能力；启动后自动重测渠道 */
  async function launchKkdate() {
    loading.value = true
    launchText.value = '正在拉起 kkdate…'
    try {
      const r = await startMarketApp()
      launchText.value = r.detail || (r.started || r.alreadyRunning ? 'kkdate 已就绪' : 'kkdate 未能启动')
    } catch (e) {
      launchText.value = `启动 kkdate 失败：${errText(e)}`
    }
    loading.value = false
    await runChannelCheck()
  }

  /** 用户明确表示「本步无需处理」（如环境本来就好、跳过修复），把该步标记 ok 以便推进 */
  function acknowledge(index: number, reason = '已确认，无需处理') {
    patch(index, {
      status: 'ok',
      reason,
      fix: '',
      details: steps.value[index]?.details ?? []
    })
  }

  /**
   * 进入某步时的动作：env / channel 自动跑一次检测（step0 由组件打开时显式触发，
   * 这里避免重复检测）；repair / backtest 是用户主动动作步，不自动执行。
   */
  async function enterStep(index: number) {
    const key = WIZARD_STEPS[index]?.key
    if (key === 'channel') await runChannelCheck()
  }

  function next() {
    if (!canAdvance.value || isLast.value) return
    stepIndex.value += 1
  }
  function prev() {
    if (stepIndex.value > 0 && !loading.value) stepIndex.value -= 1
  }
  function reset() {
    stepIndex.value = 0
    steps.value = initialSteps()
    loading.value = false
    progress.value = ''
    diag.value = ''
    launchText.value = ''
  }
  function skip() {
    markWizardFinished('skipped')
  }
  function finish() {
    markWizardFinished('done')
  }

  return {
    stepIndex,
    steps,
    current,
    isLast,
    canAdvance,
    loading,
    progress,
    diag,
    launchText,
    runEnvCheck,
    runRepair,
    runChannelCheck,
    launchKkdate,
    acknowledge,
    enterStep,
    next,
    prev,
    reset,
    skip,
    finish
  }
}
