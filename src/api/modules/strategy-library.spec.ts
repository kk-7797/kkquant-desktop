/**
 * strategy-library.ts 纯函数测试：来源/模板标签文案，共享策略 → 本机模板的族识别顺序、
 * 参数解析（裸值 / {default} / {value} / 字符串数字）与无效参数剔除，认不出族返回 null。
 * 聚合编排（两库并行、失败隔离、单机锁定）另行覆盖；此处 mock 掉外部依赖以隔离模块加载。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  listLocal: vi.fn(),
  callTool: vi.fn(),
  userStore: { isStandalone: false },
}))

vi.mock('@/agent/runtime', () => ({ mcpClient: { callTool: mocks.callTool } }))
vi.mock('@/api/modules/local', () => ({ listLocalStrategies: mocks.listLocal }))
vi.mock('@/stores/user', () => ({ useUserStore: () => mocks.userStore }))

import {
  listLibraryStrategies,
  mapSharedToLocalTemplate,
  originText,
  templateLabel,
  type LibraryStrategy,
} from './strategy-library'

beforeEach(() => {
  mocks.listLocal.mockReset()
  mocks.callTool.mockReset()
  mocks.userStore.isStandalone = false
})

function sharedRow(raw: Record<string, unknown>, name = '', description = ''): LibraryStrategy {
  return { key: 'shared:1', name, status: 'PUBLISHED', version: null, createdAt: '', description, origin: 'shared', raw }
}

describe('标签文案', () => {
  it('originText 区分本机可回测与共享复现', () => {
    expect(originText('local')).toBe('本机 · 可回测')
    expect(originText('shared')).toBe('共享 · 复现回测')
  })

  it('templateLabel 映射四个本机模板中文名', () => {
    expect(templateLabel('sma_cross')).toBe('双均线交叉')
    expect(templateLabel('rsi_reversal')).toBe('RSI 反转')
    expect(templateLabel('boll_breakout')).toBe('布林带突破')
    expect(templateLabel('macd_cross')).toBe('MACD 金叉')
  })
})

describe('mapSharedToLocalTemplate 族识别', () => {
  it('本机策略不参与共享复现，直接返回 null', () => {
    const row: LibraryStrategy = {
      key: 'local:1', name: 'x', status: 'draft', version: 1, createdAt: '', description: '', origin: 'local',
    }
    expect(mapSharedToLocalTemplate(row)).toBeNull()
  })

  it('MACD 优先于均线族识别；参数支持 {default} 描述对象、裸值与字符串数字', () => {
    const row = sharedRow({
      strategyCode: 'MACD_CROSS',
      paramsSchema: JSON.stringify({ fast_period: { default: 12 }, slow_period: 26, signal_period: '9' }),
    })
    const mapping = mapSharedToLocalTemplate(row)
    expect(mapping?.template).toBe('macd_cross')
    expect(mapping?.params).toEqual({ fast: 12, slow: 26, signal: 9 })
    expect(mapping?.note).toContain('快线 12／慢线 26／信号 9')
  })

  it('RSI 族解析周期与超买超卖阈值', () => {
    const row = sharedRow({
      strategyCode: 'RSI_REV',
      paramsSchema: { rsi_period: 14, oversold_threshold: 30, overbought_threshold: 70 },
    })
    const mapping = mapSharedToLocalTemplate(row)
    expect(mapping?.template).toBe('rsi_reversal')
    expect(mapping?.params).toEqual({ period: 14, oversold: 30, overbought: 70 })
  })

  it('布林族按名称或 BOLL 关键字识别', () => {
    const byName = mapSharedToLocalTemplate(sharedRow({ paramsSchema: { period: 20, devfactor: 2 } }, '布林带突破'))
    expect(byName?.template).toBe('boll_breakout')
    const byCode = mapSharedToLocalTemplate(sharedRow({ strategyCode: 'BOLL_BREAK', paramsSchema: { period: 20 } }))
    expect(byCode?.template).toBe('boll_breakout')
  })

  it('双均线族识别 SMA/EMA/均线/CROSS', () => {
    const row = sharedRow({ paramsSchema: { fast_period: 5, slow_period: 20 } }, '', '双均线交叉策略')
    const mapping = mapSharedToLocalTemplate(row)
    expect(mapping?.template).toBe('sma_cross')
    expect(mapping?.params).toEqual({ fast: 5, slow: 20 })
  })

  it('认不出策略族（打板/游资/网格）返回 null，不冒充模板', () => {
    expect(mapSharedToLocalTemplate(sharedRow({ strategyCode: 'LIMIT_UP' }, '首板打板战法'))).toBeNull()
    expect(mapSharedToLocalTemplate(sharedRow({}))).toBeNull()
  })

  it('无效参数（null / 非数字字符串）被 cleanParams 剔除，不进入模板参数', () => {
    const row = sharedRow({
      strategyCode: 'RSI_REV',
      paramsSchema: { rsi_period: 14, oversold_threshold: null, overbought_threshold: 'abc' },
    })
    const mapping = mapSharedToLocalTemplate(row)
    expect(mapping?.params).toEqual({ period: 14 })
  })
})

describe('listLibraryStrategies 两库聚合', () => {
  const localRow = {
    id: 'L1', name: '双均线', description: '本地描述', status: 'verified', version: 3,
    explanation: '解释', tags: [], source: '', created_at: '2026-11-01', updated_at: '',
  }
  const sharedRow = { id: 'S1', name: '云端策略', status: 'PUBLISHED', version: 0, createTime: '2026-11-02', remark: '共享备注' }

  it('在线模式并行聚合两库，字段按各自口径归一并保留原始对象', async () => {
    mocks.listLocal.mockResolvedValue({ items: [localRow] })
    mocks.callTool.mockResolvedValue({ result: [sharedRow] })

    const result = await listLibraryStrategies()

    expect(result.localCount).toBe(1)
    expect(result.sharedCount).toBe(1)
    expect(result.errors).toEqual([])
    expect(result.sharedLocked).toBeUndefined()

    const local = result.items.find((i) => i.origin === 'local')!
    expect(local).toMatchObject({
      key: 'local:L1', name: '双均线', status: 'verified', version: 3,
      createdAt: '2026-11-01', description: '本地描述', origin: 'local',
    })
    expect(local.local).toBe(localRow)

    const shared = result.items.find((i) => i.origin === 'shared')!
    expect(shared).toMatchObject({
      key: 'shared:S1', name: '云端策略', status: 'PUBLISHED', version: null,
      createdAt: '2026-11-02', description: '共享备注', origin: 'shared',
    })
    expect(shared.raw).toBe(sharedRow)
  })

  it('本机字段缺省回退：name 回退 id、description 回退 explanation、version 0 归 null、时间缺省 —、状态默认 draft', async () => {
    mocks.listLocal.mockResolvedValue({
      items: [{ id: 'L2', name: '', description: '', status: '', version: 0, explanation: '一句解释', tags: [], source: '', created_at: '', updated_at: '' }],
    })
    mocks.callTool.mockResolvedValue({ result: [] })

    const [item] = (await listLibraryStrategies()).items
    expect(item).toMatchObject({
      name: 'L2', description: '一句解释', version: null, createdAt: '—', status: 'draft',
    })
  })

  it('单机模式不请求云端 MCP，共享部分标记 sharedLocked', async () => {
    mocks.userStore.isStandalone = true
    mocks.listLocal.mockResolvedValue({ items: [localRow] })

    const result = await listLibraryStrategies()

    expect(mocks.callTool).not.toHaveBeenCalled()
    expect(result.sharedLocked).toBe(true)
    expect(result.sharedCount).toBe(0)
    expect(result.items).toHaveLength(1)
  })

  it('本机库读取失败不拖垮共享库，失败原因进 errors', async () => {
    mocks.listLocal.mockRejectedValue(new Error('本机宕机'))
    mocks.callTool.mockResolvedValue({ result: [] })

    const result = await listLibraryStrategies()

    expect(result.errors).toContain('本机库读取失败：本机宕机')
    expect(result.localCount).toBe(0)
  })

  it('在线模式共享库读取失败不拖垮本机库', async () => {
    mocks.listLocal.mockResolvedValue({ items: [] })
    mocks.callTool.mockRejectedValue(new Error('云端 500'))

    const result = await listLibraryStrategies()

    expect(result.errors).toContain('共享库读取失败：云端 500')
    expect(result.sharedCount).toBe(0)
  })

  it('共享库 result 非数组时归一为空列表', async () => {
    mocks.listLocal.mockResolvedValue({ items: [] })
    mocks.callTool.mockResolvedValue({ result: 'not-array' })

    const result = await listLibraryStrategies()
    expect(result.sharedCount).toBe(0)
    expect(result.items).toEqual([])
  })
})
