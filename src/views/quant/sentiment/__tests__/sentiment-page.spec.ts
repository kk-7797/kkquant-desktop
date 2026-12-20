/**
 * 市场情绪日报页：挂载加载概览/题材/板块/龙虎榜，统计卡取真实概览值；
 * 同时锁定三张表接入表格偏好后仍可正常挂载渲染。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

const api = vi.hoisted(() => ({
  sentimentOverview: vi.fn(),
  sentimentThemes: vi.fn(),
  sentimentIndustries: vi.fn(),
  sentimentLhb: vi.fn(),
  runSentimentReport: vi.fn(),
}))
vi.mock('@/api/modules/quant-sentiment', () => api)

const message = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))

vi.mock('@/api/modules/user', () => ({
  getUserSettings: vi.fn(async () => ({ data: { data: {} } })),
  putUserSettings: vi.fn(async () => ({ data: {} })),
}))

import SentimentPage from '../index.vue'

const stubs = {
  PageHeader: { props: ['title', 'description'], template: '<header class="header-stub"><slot name="actions" /></header>' },
  PageCard: { props: ['title'], template: '<section class="card-stub"><slot /></section>' },
  StatCard: { props: ['label', 'value'], template: '<div class="stat-stub">{{ label }}:{{ value }}</div>' },
  DataTable: {
    name: 'DataTable',
    props: ['data', 'loading'],
    emits: ['refresh'],
    template: '<div class="table-stub" :data-count="(data || []).length"><slot name="toolbar" /><slot /></div>',
  },
  PaginationBar: true,
  NumberCell: { props: ['value'], template: '<span class="num-stub">{{ value }}</span>' },
  PnlText: { props: ['value'], template: '<span class="pnl-stub">{{ value }}</span>' },
  StateBlock: { props: ['type', 'title'], template: '<div class="state-stub">{{ title }}<slot /></div>' },
  'el-row': { template: '<div class="row-stub"><slot /></div>' },
  'el-col': { props: ['span'], template: '<div class="col-stub"><slot /></div>' },
  'el-table-column': { props: ['prop', 'label'], template: '<div class="col-stub" />' },
  'el-date-picker': true,
  'el-button': { props: ['type', 'loading'], template: '<button class="btn-stub"><slot /></button>' },
}

function page() {
  setActivePinia(createPinia())
  return mount(SentimentPage, { global: { stubs, directives: { loading: {} } } })
}

describe('市场情绪日报页', () => {
  beforeEach(() => {
    api.sentimentOverview.mockReset().mockResolvedValue({
      data: { upCount: 3200, downCount: 1500, limitUpCnt: 80, limitDnCnt: 5, lhbCount: 42, themeCount: 18 },
    })
    api.sentimentThemes.mockReset().mockResolvedValue({
      data: [{ rankNo: 1, theme: '机器人', stockCount: 36 }],
    })
    api.sentimentIndustries.mockReset().mockResolvedValue({
      data: [{ rankNo: 1, boardName: '半导体', chgW: 2.5 }],
    })
    api.sentimentLhb.mockReset().mockResolvedValue({
      data: { list: [{ securityCode: '600000', securityName: '浦发银行' }], total: 1 },
    })
    api.runSentimentReport.mockReset().mockResolvedValue({ data: true })
    message.success.mockReset()
    message.error.mockReset()
  })

  it('挂载后拉取四类数据，统计卡与三张表使用真实返回值', async () => {
    const w = page()
    await flushPromises()
    expect(api.sentimentOverview).toHaveBeenCalledTimes(1)
    expect(api.sentimentThemes).toHaveBeenCalledTimes(1)
    expect(api.sentimentIndustries).toHaveBeenCalledTimes(1)
    expect(api.sentimentLhb).toHaveBeenCalledTimes(1)
    const text = w.text()
    expect(text).toContain('上涨:3200')
    expect(text).toContain('龙虎榜:42')
    const counts = w.findAll('.table-stub').map((t) => t.attributes('data-count'))
    expect(counts).toEqual(['1', '1', '1'])
    w.unmount()
  })

  it('龙虎榜接口失败时错误块替换表，概览/题材/板块仍保留', async () => {
    api.sentimentLhb.mockRejectedValue(new Error('offline'))
    const w = page()
    await flushPromises()
    // LHB 失败时按 v-if 错误块 / v-else 表口径替换表：题材、板块两张表仍在
    const counts = w.findAll('.table-stub').map((t) => t.attributes('data-count'))
    expect(counts).toEqual(['1', '1'])
    expect(w.text()).toContain('龙虎榜加载失败：offline')
    expect(w.text()).toContain('下跌:1500')
    w.unmount()
  })
})