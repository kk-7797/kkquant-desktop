import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const localApi = vi.hoisted(() => ({ getLocalHealth: vi.fn(), getPythonChoice: vi.fn() }))
const agentState = vi.hoisted(() => ({ enabledCount: 0, hasByok: false }))
const userState = vi.hoisted(() => ({ isOnline: false }))

vi.mock('@/api/modules/local', () => ({
  getLocalHealth: localApi.getLocalHealth,
  getPythonChoice: localApi.getPythonChoice,
}))
vi.mock('@/stores/agent', () => ({ useAgentModelStore: () => agentState }))
vi.mock('@/stores/user', () => ({ useUserStore: () => userState }))

import EnvironmentCards from '../EnvironmentCards.vue'

const healthOk = {
  ok: true,
  market: { online: true, error: null },
  trader: { online: true, sessions: [] },
}
const choiceOk = { current_version: '3.12.15', venv_ready: true }

const stubs = {
  'el-button': { props: ['size', 'type', 'disabled'], template: '<button class="env-btn-stub"><slot /></button>' },
}

function mountCards() {
  return mount(EnvironmentCards, { global: { stubs } })
}

describe('EnvironmentCards 环境自检三卡', () => {
  beforeEach(() => {
    localApi.getLocalHealth.mockReset()
    localApi.getPythonChoice.mockReset()
    agentState.enabledCount = 2
    agentState.hasByok = false
    userState.isOnline = false
    localApi.getLocalHealth.mockResolvedValue(healthOk)
    localApi.getPythonChoice.mockResolvedValue(choiceOk)
  })

  it('全部就绪：三张卡渲染，模型卡显示启用数量，引擎卡列出检测项，banner 提示环境就绪', async () => {
    const wrapper = mountCards()
    await flushPromises()

    const titles = wrapper.findAll('.card-title').map((el) => el.text())
    expect(titles).toEqual(['AI 模型', '本机引擎', '行情连接'])

    const modelDesc = wrapper.findAll('.card-desc')[0].text()
    expect(modelDesc).toContain('已启用 2 个配置')
    expect(wrapper.findAll('.card-items li')).toHaveLength(3)
    expect(wrapper.find('.env-banner').text()).toContain('环境就绪')
    wrapper.unmount()
  })

  it('无可用模型：模型卡待处理，banner 提示先处理 AI 模型', async () => {
    agentState.enabledCount = 0
    const wrapper = mountCards()
    await flushPromises()
    expect(wrapper.findAll('.card-desc')[0].text()).toContain('还没有可用的模型配置')
    expect(wrapper.find('.env-banner').text()).toContain('先处理：AI 模型')
    wrapper.unmount()
  })

  it('健康接口失败：引擎卡与行情卡进入错误态并带错误原因', async () => {
    localApi.getLocalHealth.mockRejectedValue(new Error('引擎未响应'))
    localApi.getPythonChoice.mockRejectedValue(new Error('no choice'))
    const wrapper = mountCards()
    await flushPromises()

    const descs = wrapper.findAll('.card-desc').map((el) => el.text())
    expect(descs[1]).toContain('引擎未响应')
    expect(wrapper.find('.env-banner').text()).toContain('先处理')
    wrapper.unmount()
  })

  it('在线模式且引擎未拉起：引擎卡为待启动（muted）按需启动提示', async () => {
    userState.isOnline = true
    localApi.getLocalHealth.mockRejectedValue(new Error('idle'))
    localApi.getPythonChoice.mockRejectedValue(new Error('idle'))
    const wrapper = mountCards()
    await flushPromises()

    const engineCard = wrapper.findAll('.env-card')[1]
    expect(engineCard.classes()).toContain('card--muted')
    expect(engineCard.text()).toContain('按需启动')
    wrapper.unmount()
  })

  it('模型卡按钮抛出 open-model，引擎卡按钮抛出 open-env', async () => {
    const wrapper = mountCards()
    await flushPromises()
    const buttons = wrapper.findAll('.env-btn-stub')
    await buttons[0].trigger('click')
    expect(wrapper.emitted('open-model')).toHaveLength(1)
    await buttons[1].trigger('click')
    expect(wrapper.emitted('open-env')).toHaveLength(1)
    wrapper.unmount()
  })
})
