/**
 * 首次启动向导（Phase1-C）单元测试。
 *
 * 锁定两条核心口径：
 *  1. 步骤推进：自检/修复/渠道各步成功后才能推进，fail 时卡住并可继续补修；
 *  2. 失败必须显性：读不到 health / 修复失败 / 渠道未就绪，都要给出具体原因与修法，
 *     绝不静默跳过、绝不显示"暂无/未知"假装成功。
 *
 * 全程 mock 掉 API 层，不依赖真实后端。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'

const mocks = vi.hoisted(() => ({
  getLocalHealth: vi.fn(),
  getPythonChoice: vi.fn(),
  diagnoseLocalRuntime: vi.fn(),
  repairLocalRuntime: vi.fn(),
  startMarketApp: vi.fn()
}))

vi.mock('@/api/modules/local', () => ({
  getLocalHealth: () => mocks.getLocalHealth(),
  getPythonChoice: () => mocks.getPythonChoice(),
  diagnoseLocalRuntime: () => mocks.diagnoseLocalRuntime(),
  repairLocalRuntime: (p: unknown) => mocks.repairLocalRuntime(p)
}))
vi.mock('@/api/modules/market-app', () => ({
  startMarketApp: () => mocks.startMarketApp()
}))

const healthy = {
  ok: true,
  market: { online: true },
  trader: { online: true, channel_healthy: true, account_ready: true },
  kkdate: { online: true },
  kktrade: { online: true }
}
const choiceReady = {
  mode: 'bundled',
  custom_path: '',
  custom_path_exists: false,
  bundled_exists: true,
  venv_ready: true,
  venv_base: '',
  current_interpreter: '',
  current_version: 'Python 3.11.9',
  runtime_status: '健康'
}

async function load() {
  const mod = await import('../useFirstRunWizard')
  return mod
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  mocks.getPythonChoice.mockResolvedValue(choiceReady)
  mocks.diagnoseLocalRuntime.mockResolvedValue('自检：venv 就绪')
  mocks.getLocalHealth.mockResolvedValue(healthy)
  mocks.repairLocalRuntime.mockResolvedValue({ ok: true, detail: '已重建并启动' })
  mocks.startMarketApp.mockResolvedValue({ started: true, alreadyRunning: false, exe: 'kkdate.exe', detail: '已启动' })
})

describe('第①步 环境自检：失败显性', () => {
  it('拿不到运行环境状态时判 fail，并给出具体原因与修法（不假装成功）', async () => {
    const { evaluateEnv } = await load()
    const ev = evaluateEnv(null, null, '', 'invoke timeout (3000ms)')
    expect(ev.status).toBe('fail')
    expect(ev.reason).toContain('invoke timeout')
    expect(ev.fix).toMatch(/桌面客户端|127\.0\.0\.1/)
    expect(ev.reason).not.toMatch(/暂无|未知$/)
  })

  it('读到数据但依赖未就绪时是 ok，明细里如实标注待安装', async () => {
    const { evaluateEnv } = await load()
    const ev = evaluateEnv({ ...choiceReady, venv_ready: false }, healthy, '', '')
    expect(ev.status).toBe('ok')
    expect(ev.reason).toContain('待处理')
    expect(ev.details.some((d) => d.value === '待安装' && d.tone === 'warn')).toBe(true)
  })
})

describe('步骤状态推进', () => {
  it('自检成功后才能推进；自检 fail 卡在第 1 步', async () => {
    const { useFirstRunWizard } = await load()
    const w = useFirstRunWizard()
    expect(w.canAdvance.value).toBe(false)

    // 自检失败：health 抛错、choice 为 null → fail
    mocks.getPythonChoice.mockResolvedValue(null)
    mocks.getLocalHealth.mockRejectedValue(new Error('引擎未启动'))
    await w.runEnvCheck()
    expect(w.steps.value[0].status).toBe('fail')
    expect(w.steps.value[0].reason).toContain('引擎未启动')
    expect(w.canAdvance.value).toBe(false)
    w.next()
    expect(w.stepIndex.value).toBe(0)

    // 自检成功 → 可推进
    mocks.getPythonChoice.mockResolvedValue(choiceReady)
    mocks.getLocalHealth.mockResolvedValue(healthy)
    await w.runEnvCheck()
    expect(w.steps.value[0].status).toBe('ok')
    expect(w.canAdvance.value).toBe(true)
    w.next()
    expect(w.stepIndex.value).toBe(1)
  })

  it('修复失败时带出 detail 与修法，acknowledge 后可确认继续', async () => {
    const { useFirstRunWizard } = await load()
    const w = useFirstRunWizard()
    // 先完成第 1 步并推进到修复步（真实流程：用户先自检成功后才进来）
    await w.runEnvCheck()
    w.next()
    expect(w.stepIndex.value).toBe(1)
    mocks.repairLocalRuntime.mockResolvedValue({
      ok: false,
      detail: '随包 Python 缺失：venv 重建失败'
    })
    await w.runRepair()
    expect(w.steps.value[1].status).toBe('fail')
    expect(w.steps.value[1].reason).toContain('随包 Python 缺失')
    expect(w.steps.value[1].fix).toMatch(/自检|环境设置/)
    expect(w.canAdvance.value).toBe(false)

    w.acknowledge(1, '已确认：本机运行环境无需修复')
    expect(w.steps.value[1].status).toBe('ok')
    expect(w.canAdvance.value).toBe(true)
  })

  it('渠道未就绪为 warn（带逐项修法），读不到引擎为 fail', async () => {
    const { evaluateChannels } = await load()
    const offline = evaluateChannels(
      {
        ...healthy,
        market: { online: false, error: 'kkdate 未启动' },
        kkdate: { online: false },
        kktrade: { online: false },
        trader: { online: false, channel_healthy: false }
      },
      ''
    )
    expect(offline.status).toBe('warn')
    expect(offline.fix).toMatch(/8787/)
    expect(offline.fix).toMatch(/17800/)
    expect(offline.details.some((d) => d.label === 'kkdate 行情')).toBe(true)

    const noEngine = evaluateChannels(null, 'ECONNREFUSED')
    expect(noEngine.status).toBe('fail')
    expect(noEngine.reason).toContain('ECONNREFUSED')
  })

  it('进入渠道步自动重测，走完 4 步后 finish 写入完成记录', async () => {
    const { useFirstRunWizard, isWizardFinished } = await load()
    const w = useFirstRunWizard()
    await w.runEnvCheck()
    w.next()
    w.acknowledge(1)
    w.next()
    expect(w.stepIndex.value).toBe(2)
    await w.enterStep(2)
    expect(mocks.getLocalHealth).toHaveBeenCalled()
    w.next()
    expect(w.stepIndex.value).toBe(3)
    expect(w.isLast.value).toBe(true)

    expect(isWizardFinished()).toBe(false)
    w.finish()
    expect(isWizardFinished()).toBe(true)
  })
})

describe('可跳过且记住选择', () => {
  it('composable 的 skip 写 skipped 记录，之后启动不再弹；reset 后恢复首次状态', async () => {
    const {
      useFirstRunWizard,
      isWizardFinished,
      markWizardFinished,
      resetWizard
    } = await load()
    const w = useFirstRunWizard()
    expect(isWizardFinished()).toBe(false)
    w.skip()
    expect(isWizardFinished()).toBe(true)
    // secureStorage 在非 Tauri 下用 localStorage，前缀 kk_
    const rec = JSON.parse(localStorage.getItem('kk_first_run_wizard_v1') || '{}')
    expect(rec.reason).toBe('skipped')

    // 完成也写记录；resetWizard 后回到首次状态
    markWizardFinished('done')
    expect(isWizardFinished()).toBe(true)
    resetWizard()
    expect(isWizardFinished()).toBe(false)
  })
})
