/**
 * 消息详情抽屉：展示渠道发送记录，失败记录可触发后端重试。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { h, ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  getMessage: vi.fn(),
  getChannelRecords: vi.fn(),
  retryChannelRecord: vi.fn(),
}))
const msg = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }))
vi.mock('@/api/modules/message', () => api)
vi.mock('@/api/modules/dict', () => ({ getDictDataByType: vi.fn().mockResolvedValue({ data: { data: [] } }) }))
vi.mock('@/utils/sanitize', () => ({ sanitizeRichText: (s: string) => s || '' }))
vi.mock('element-plus/es/components/message/index', () => ({ default: msg }))

import DetailDrawer from '../MessageDetailDrawer.vue'

const currentRow = ref<Record<string, unknown> | null>(null)
const stubs = {
  'el-drawer': { props: ['modelValue'], template: '<div class="drawer-stub"><slot /></div>' },
  'el-descriptions': { template: '<div class="desc-stub"><slot /></div>' },
  'el-descriptions-item': { template: '<div><slot /></div>' },
  'el-statistic': { props: ['title', 'value'], template: '<span class="stat-stub">{{ title }}={{ value }}</span>' },
  'el-tag': { template: '<span class="tag-stub"><slot /></span>' },
  'el-button': { template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-table': {
    props: ['data'],
    setup(props: { data?: Array<Record<string, unknown>> }, { slots }: { slots: Record<string, (arg?: unknown) => unknown> }) {
      return () => {
        currentRow.value = props.data?.[0] ?? null
        return h('div', { class: 'table-stub', 'data-count': (props.data || []).length }, slots.default?.() as never)
      }
    },
  },
  'el-table-column': {
    setup(_: unknown, { slots }: { slots: Record<string, (arg?: unknown) => unknown> }) {
      return () => h('div', { class: 'col-stub' }, slots.default && currentRow.value ? (slots.default({ row: currentRow.value }) as never) : [])
    },
  },
}

describe('消息详情抽屉', () => {
  beforeEach(() => {
    currentRow.value = null
    api.getMessage.mockReset().mockResolvedValue({ data: { code: 200, data: { messageTitle: '测试消息', messageContent: '正文' } } })
    api.getChannelRecords.mockReset().mockResolvedValue({
      data: { data: [{ recordId: 5, messageId: 9, channel: 'email', status: 2, errorMsg: 'MAIL_NOT_CONFIGURED', retryCount: 0 }] },
    })
    api.retryChannelRecord.mockReset().mockResolvedValue({ data: { code: 200, msg: '已重新发送' } })
    msg.success.mockReset()
    msg.error.mockReset()
  })

  it('打开时加载渠道发送记录并展示失败原因', async () => {
    const w = mount(DetailDrawer, { props: { modelValue: false, messageId: 9 }, global: { stubs: stubs as never, directives: { loading: {} } } })
    await w.setProps({ modelValue: true })
    await flushPromises()
    expect(api.getChannelRecords).toHaveBeenCalledWith({ messageId: 9 })
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    expect(w.text()).toContain('MAIL_NOT_CONFIGURED')
    expect(w.findAll('.btn-stub').map((b) => b.text())).toContain('重试')
    w.unmount()
  })

  it('点击失败记录重试会调用 retry 接口并刷新记录', async () => {
    const w = mount(DetailDrawer, { props: { modelValue: false, messageId: 9 }, global: { stubs: stubs as never, directives: { loading: {} } } })
    await w.setProps({ modelValue: true })
    await flushPromises()
    const before = api.getChannelRecords.mock.calls.length
    await w.findAll('.btn-stub').find((b) => b.text() === '重试')!.trigger('click')
    await flushPromises()
    expect(api.retryChannelRecord).toHaveBeenCalledWith(5)
    expect(api.getChannelRecords.mock.calls.length).toBeGreaterThan(before)
    expect(msg.success).toHaveBeenCalledWith('已重新发送')
    w.unmount()
  })

  it('成功记录不显示重试按钮', async () => {
    api.getChannelRecords.mockResolvedValue({
      data: { data: [{ recordId: 6, messageId: 9, channel: 'station', status: 1, retryCount: 0 }] },
    })
    const w = mount(DetailDrawer, { props: { modelValue: false, messageId: 9 }, global: { stubs: stubs as never, directives: { loading: {} } } })
    await w.setProps({ modelValue: true })
    await flushPromises()
    expect(w.findAll('.btn-stub').map((b) => b.text())).not.toContain('重试')
    w.unmount()
  })

  it('详情读取失败显式提示并可重试，不展示空详情', async () => {
    api.getMessage.mockRejectedValueOnce(new Error('detail 500'))
    const w = mount(DetailDrawer, { props: { modelValue: false, messageId: 9 }, global: { stubs: stubs as never, directives: { loading: {} } } })
    await w.setProps({ modelValue: true })
    await flushPromises()
    expect(w.text()).toContain('消息详情读取失败：detail 500')
    expect(w.find('.desc-stub').exists()).toBe(false)

    const detailAlert = w.findAll('.alert-stub').find((a) => a.text().includes('消息详情读取失败'))!
    await detailAlert.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('消息详情读取失败')
    expect(w.text()).toContain('测试消息')
    w.unmount()
  })

  it('渠道记录读取失败显式提示，不伪装成暂无记录', async () => {
    api.getChannelRecords.mockRejectedValueOnce(new Error('ch 500'))
    const w = mount(DetailDrawer, { props: { modelValue: false, messageId: 9 }, global: { stubs: stubs as never, directives: { loading: {} } } })
    await w.setProps({ modelValue: true })
    await flushPromises()
    expect(w.text()).toContain('渠道发送记录读取失败：ch 500')
    expect(w.text()).not.toContain('暂无渠道发送记录')

    api.getChannelRecords.mockResolvedValue({ data: { data: [] } })
    const chAlert = w.findAll('.alert-stub').find((a) => a.text().includes('渠道发送记录读取失败'))!
    await chAlert.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('渠道发送记录读取失败')
    w.unmount()
  })
})