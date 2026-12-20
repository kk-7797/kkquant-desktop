/**
 * 发送消息弹窗：消息选项、角色/部门选项、用户搜索、模板列表读取失败显式提示并可重试。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'

const messageApi = vi.hoisted(() => ({ sendMessage: vi.fn(), getMessageTemplateList: vi.fn() }))
const dictApi = vi.hoisted(() => ({ getDictDataByType: vi.fn() }))
const userApi = vi.hoisted(() => ({ getUserList: vi.fn() }))
const roleApi = vi.hoisted(() => ({ getRoleList: vi.fn() }))
const deptApi = vi.hoisted(() => ({ getDeptList: vi.fn() }))
const msg = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))

vi.mock('@/api/modules/message', () => messageApi)
vi.mock('@/api/modules/dict', () => dictApi)
vi.mock('@/api/modules/user', () => userApi)
vi.mock('@/api/modules/role', () => roleApi)
vi.mock('@/api/modules/dept', () => deptApi)
vi.mock('@/utils/sanitize', () => ({ sanitizeRichText: (s: string) => s || '' }))
vi.mock('element-plus/es/components/message/index', () => ({ default: msg }))
vi.mock('@wangeditor/editor-for-vue', () => ({
  Editor: { template: '<div class="editor-stub" />' },
  Toolbar: { template: '<div class="toolbar-stub" />' },
}))

import SendDialog from '../MessageSendDialog.vue'

const ElSelectStub = defineComponent({
  name: 'ElSelectStub',
  props: ['modelValue', 'remoteMethod', 'loading'],
  emits: ['update:modelValue', 'update:model-value'],
  template: '<div class="select-stub"><slot /></div>',
})

const stubs = {
  'el-dialog': {
    props: ['modelValue', 'title'],
    template: '<div v-if="modelValue" class="dialog-stub"><slot /><slot name="footer" /></div>',
  },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-form': { template: '<form class="form-stub"><slot /></form>' },
  'el-form-item': { template: '<div class="form-item-stub"><slot /></div>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-select': ElSelectStub,
  'el-option': { props: ['label', 'value'], template: '<span class="option-stub">{{ label }}</span>' },
  'el-radio-group': {
    props: ['modelValue'],
    emits: ['update:modelValue', 'change'],
    template: '<div class="radio-group-stub"><button class="set-scope-u" @click="$emit(\'update:modelValue\', \'U\'); $emit(\'change\', \'U\')">U</button><slot /></div>',
  },
  'el-radio': { template: '<span class="radio-stub"><slot /></span>' },
  'el-input': { props: ['modelValue'], template: '<input class="input-stub" />' },
  'el-checkbox-group': { template: '<div class="checkbox-group-stub"><slot /></div>' },
  'el-checkbox': { template: '<span class="checkbox-stub"><slot /></span>' },
  'el-tag': { template: '<span class="tag-stub"><slot /></span>' },
  'el-table': { template: '<div class="table-stub"><slot /></div>' },
  'el-table-column': { template: '<div class="col-stub"></div>' },
  'el-date-picker': { template: '<input class="date-stub" />' },
  Editor: { template: '<div class="editor-stub" />' },
  Toolbar: { template: '<div class="toolbar-stub" />' },
}

async function mountDialog() {
  const w = mount(SendDialog, {
    props: { modelValue: false },
    global: { stubs: stubs as never, directives: { permission: {} } },
  })
  await w.setProps({ modelValue: true })
  await flushPromises()
  return w
}

describe('发送消息弹窗错误态', () => {
  beforeEach(() => {
    dictApi.getDictDataByType.mockReset().mockResolvedValue({ data: { data: [] } })
    roleApi.getRoleList.mockReset().mockResolvedValue({ data: { data: { records: [] } } })
    deptApi.getDeptList.mockReset().mockResolvedValue({ data: { data: [] } })
    userApi.getUserList.mockReset().mockResolvedValue({ data: { data: { records: [] } } })
    messageApi.sendMessage.mockReset().mockResolvedValue({ data: { code: 200 } })
    messageApi.getMessageTemplateList.mockReset().mockResolvedValue({ data: { data: { records: [] } } })
    msg.success.mockReset()
    msg.warning.mockReset()
    msg.error.mockReset()
  })

  it('消息选项与角色/部门读取失败显式告警，重试后恢复', async () => {
    dictApi.getDictDataByType.mockRejectedValueOnce(new Error('dict 500'))
    roleApi.getRoleList.mockRejectedValueOnce(new Error('role 500'))
    const w = await mountDialog()
    await flushPromises()

    expect(w.text()).toContain('消息选项读取失败：dict 500')
    expect(w.text()).toContain('角色/部门选项读取失败：role 500')

    const dictAlert = w.findAll('.alert-stub').find((a) => a.text().includes('消息选项读取失败'))!
    await dictAlert.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('消息选项读取失败')
    expect(dictApi.getDictDataByType).toHaveBeenCalledTimes(6)

    const roleAlert = w.findAll('.alert-stub').find((a) => a.text().includes('角色/部门选项读取失败'))!
    await roleAlert.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('角色/部门选项读取失败')
    expect(roleApi.getRoleList).toHaveBeenCalledTimes(2)
    w.unmount()
  })

  it('用户搜索失败显式提示，重试后恢复', async () => {
    userApi.getUserList.mockRejectedValueOnce(new Error('user 500')).mockResolvedValueOnce({
      data: { data: { records: [{ userId: 1, userName: 'alice', nickName: '爱丽丝' }] } },
    })
    const w = await mountDialog()
    await flushPromises()
    await w.find('.set-scope-u').trigger('click')
    await flushPromises()

    const select = w.findAllComponents(ElSelectStub).find((c) => typeof c.props('remoteMethod') === 'function')!
    const remoteMethod = select.props('remoteMethod') as (q: string) => Promise<void>
    await remoteMethod('ali')
    await flushPromises()
    expect(w.text()).toContain('用户搜索失败：user 500')

    await w.find('.user-search-error .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('用户搜索失败')
    expect(userApi.getUserList).toHaveBeenLastCalledWith({ pageNum: 1, pageSize: 20, userName: 'ali' })
    expect(w.text()).toContain('爱丽丝 (alice)')
    w.unmount()
  })

  it('模板列表读取失败在弹窗内显式提示并可重试', async () => {
    messageApi.getMessageTemplateList.mockRejectedValueOnce(new Error('tpl 500'))
    const w = await mountDialog()
    await flushPromises()
    const openBtn = w.findAll('.btn-stub').find((b) => b.text().includes('选择模板'))!
    await openBtn.trigger('click')
    await flushPromises()
    expect(w.text()).toContain('模板列表加载失败：tpl 500')

    const alert = w.findAll('.alert-stub').find((a) => a.text().includes('模板列表加载失败'))!
    await alert.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('模板列表加载失败')
    expect(messageApi.getMessageTemplateList).toHaveBeenCalledTimes(2)
    w.unmount()
  })
})