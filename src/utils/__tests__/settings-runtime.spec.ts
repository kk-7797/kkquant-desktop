import { describe, expect, it } from 'vitest'
import { resolveRuntimeView } from '../settings-runtime'
import type { LocalHealth, PythonChoiceInfo } from '@/api/modules/local'
import type { EngineContractState } from '../engine-contract'

const OK_CONTRACT: EngineContractState = { stale: false, contract: null, label: '', detail: '' }
const STALE_CONTRACT: EngineContractState = { stale: true, contract: null, label: '引擎需更新', detail: '旧包说明' }

function h(overrides: Partial<LocalHealth> = {}): LocalHealth {
  return { ok: true, ...overrides } as unknown as LocalHealth
}

function choice(overrides: Partial<PythonChoiceInfo> = {}): PythonChoiceInfo {
  return { venv_ready: true, current_version: '3.11.9', ...overrides } as unknown as PythonChoiceInfo
}

function view(overrides: Partial<Parameters<typeof resolveRuntimeView>[0]> = {}) {
  return resolveRuntimeView({
    health: null,
    choice: null,
    runtimeLoading: false,
    engineIdle: false,
    healthReachable: false,
    desktopShell: true,
    contract: OK_CONTRACT,
    runtimeError: '',
    ...overrides,
  })
}

describe('设置页运行环境状态机（B3-4-3a）', () => {
  describe('健康快照未回来', () => {
    it('加载中：muted + 检测中，不先给红、不盖章就绪', () => {
      const r = view({ runtimeLoading: true })
      expect(r.tone).toBe('muted')
      expect(r.label).toBe('检测中…')
      expect(r.detail).toBe('正在检测本机运行环境…')
    })

    it('在线按需启动：muted + 按需启动，说明引擎不常驻', () => {
      const r = view({ engineIdle: true })
      expect(r.tone).toBe('muted')
      expect(r.label).toBe('按需启动')
      expect(r.detail).toBe('在线模式下本机引擎不常驻：打开策略运行、回测等本机功能时自动拉起')
    })

    it('轻量接口可达但健康端点没回来：warn + 健康检查超时，不写成未响应', () => {
      const r = view({ healthReachable: true })
      expect(r.tone).toBe('warn')
      expect(r.label).toBe('健康检查超时')
      expect(r.detail).toBe('引擎在响应（本机数据接口可用），健康检查这次没返回，稍后会自动重试')
    })

    it('不可达且有错误信息：error + 未连接，错误文案透传', () => {
      const r = view({ runtimeError: '连接被拒绝' })
      expect(r.tone).toBe('error')
      expect(r.label).toBe('未连接')
      expect(r.detail).toBe('连接被拒绝')
    })

    it('不可达且无错误信息：error + 未连接，兜底本机引擎未响应', () => {
      const r = view({})
      expect(r.tone).toBe('error')
      expect(r.label).toBe('未连接')
      expect(r.detail).toBe('本机引擎未响应')
    })
  })

  describe('健康快照已回来', () => {
    it('契约落后：warn 优先显示更新提示，不写 Python 进度', () => {
      const r = view({ health: h(), contract: STALE_CONTRACT })
      expect(r.tone).toBe('warn')
      expect(r.label).toBe('引擎需更新')
      expect(r.detail).toBe('旧包说明')
    })

    it('桌面端 Python 未探回：muted + 检测中，详情写「引擎已响应 · 正在检测」', () => {
      const r = view({ health: h(), desktopShell: true })
      expect(r.tone).toBe('muted')
      expect(r.label).toBe('检测中…')
      expect(r.detail).toBe('引擎已响应 · 正在检测 Python 与依赖…')
    })

    it('网页端 Python 读不到：健康 ok 落 ok / 就绪，详情说明限制，不卡检测中', () => {
      const r = view({ health: h({ ok: true }), desktopShell: false })
      expect(r.tone).toBe('ok')
      expect(r.label).toBe('就绪')
      expect(r.detail).toBe('网页端读不到 Python / venv 信息，请用桌面客户端查看本机运行环境')
    })

    it('网页端健康不 ok：warn / 待处理，详情同样说明读不到解释器', () => {
      const r = view({ health: h({ ok: false }), desktopShell: false })
      expect(r.tone).toBe('warn')
      expect(r.label).toBe('待处理')
      expect(r.detail).toBe('网页端读不到 Python / venv 信息，请用桌面客户端查看本机运行环境')
    })

    it('Python 已探回且依赖就绪：ok / 就绪，版本 · 依赖已就绪', () => {
      const r = view({ health: h(), choice: choice() })
      expect(r.tone).toBe('ok')
      expect(r.label).toBe('就绪')
      expect(r.detail).toBe('3.11.9 · 依赖已就绪')
    })

    it('依赖未就绪：warn / 待处理，不盖章就绪', () => {
      const r = view({ health: h(), choice: choice({ venv_ready: false }) })
      expect(r.tone).toBe('warn')
      expect(r.label).toBe('待处理')
      expect(r.detail).toBe('3.11.9 · 依赖待安装')
    })

    it('版本号缺失：兜底 Python 未检测', () => {
      const r = view({ health: h(), choice: choice({ current_version: '' }) })
      expect(r.detail).toBe('Python 未检测 · 依赖已就绪')
    })
  })
})
