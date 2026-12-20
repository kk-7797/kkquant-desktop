import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import LocalDataStoreCard from '../LocalDataStoreCard.vue'

const stubs = {
  DataImportDialog: {
    props: ['open', 'initialCapability'],
    emits: ['update:open', 'imported'],
    template: '<button class="import-stub" @click="$emit(\'update:open\', false); $emit(\'imported\')">{{ initialCapability }}</button>',
  },
  DataCapHelpDrawer: {
    props: ['open'],
    emits: ['update:open'],
    template: '<button class="help-stub" @click="$emit(\'update:open\', false)">help</button>',
  },
  'el-button': {
    props: ['disabled', 'loading'],
    emits: ['click'],
    template: '<button class="btn-stub" :disabled="disabled" @click="$emit(\'click\')"><slot /></button>',
  },
}

function baseProps(overrides: Record<string, unknown> = {}) {
  return {
    dataStoreTone: 'ok',
    dataStoreInfo: null,
    dataStoreError: '',
    dataStoreSyncing: false,
    dataStoreLoading: false,
    dataDeriving: false,
    adjustChecking: false,
    adjustCheckResult: null,
    calendarInfo: null,
    calendarSourceText: '',
    calendarSyncing: false,
    dataStoreCoverage: [] as never,
    dataStoreEvents: [] as never,
    dataStoreGaps: [] as never,
    dataImportOpen: false,
    dataImportCapability: 'fundamental.report',
    capHelpOpen: false,
    ...overrides,
  }
}

describe('LocalDataStoreCard 本地数据仓卡', () => {
  it('读取失败显式显示，不伪装成空仓；刷新/同步/导入事件上抛', async () => {
    const wrapper = mount(LocalDataStoreCard, {
      props: baseProps({ dataStoreError: '本地仓读取失败：500' }),
      global: { stubs },
    })
    expect(wrapper.text()).toContain('本地仓读取失败：500')
    expect(wrapper.text()).not.toContain('还没有缓存')
    const buttons = wrapper.findAll('.btn-stub')
    const byText = (t: string) => buttons.find((b) => b.text() === t)!
    await byText('同步日线').trigger('click')
    expect(wrapper.emitted('sync-local-bars')).toEqual([[]])
    await byText('导入文件').trigger('click')
    expect(wrapper.emitted('open-data-import')).toEqual([[]])
    await byText('刷新').trigger('click')
    expect(wrapper.emitted('load-data-store')).toEqual([[]])
    wrapper.unmount()
  })

  it('有缓存时展示派生/复权/日历区与对应动作，并保留导入和说明弹层事件', async () => {
    const wrapper = mount(LocalDataStoreCard, {
      props: baseProps({
        dataStoreInfo: {
          summary: {
            symbols: 3,
            bars: 1200,
            startDate: '2025-01-01',
            endDate: '2026-12-19',
            lastIngested: '2026-12-19T10:00:00',
          },
          derived: { rows: 50, capabilities: 2, ruleVersion: 'cn-limit-1', startDate: '2026-01-01', endDate: '2026-12-19' },
          adjFactors: { rows: 10, symbols: 3, startDate: '2025-01-01', endDate: '2026-12-19' },
        },
        calendarInfo: {
          snapshot: { days: 240, firstDay: '2026-01-01', lastDay: '2026-12-31', updatedAt: '2026-12-19T09:00:00' },
          sourceKind: 'index',
          note: '交易日历来自指数',
        },
        calendarSourceText: '指数日历',
      }),
      global: { stubs },
    })
    expect(wrapper.text()).toContain('已缓存 3 个标的')
    expect(wrapper.text()).toContain('已派生 50 行')
    expect(wrapper.text()).toContain('已生成 10 条')
    expect(wrapper.text()).toContain('指数日历')

    const byText = (t: string) => wrapper.findAll('.btn-stub').find((b) => b.text() === t)!
    await byText('生成涨停池').trigger('click')
    await byText('生成画像').trigger('click')
    await byText('生成复权因子').trigger('click')
    await byText('校验前复权').trigger('click')
    await byText('同步日历').trigger('click')
    expect(wrapper.emitted('derive-limit-pool')).toEqual([[]])
    expect(wrapper.emitted('derive-profile')).toEqual([[]])
    expect(wrapper.emitted('derive-adj-factor')).toEqual([[]])
    expect(wrapper.emitted('check-forward')).toEqual([[]])
    expect(wrapper.emitted('sync-calendar')).toEqual([[]])

    await wrapper.find('.import-stub').trigger('click')
    expect(wrapper.emitted('imported')).toEqual([[]])
    expect(wrapper.emitted('update:dataImportOpen')).toEqual([[false]])
    await wrapper.find('.help-stub').trigger('click')
    expect(wrapper.emitted('update:capHelpOpen')).toEqual([[false]])
    wrapper.unmount()
  })
})