/**
 * 高级设置区块行为：从 Settings 抽成独立组件后保持原口径
 * - 单机/未真实登录不发云端请求，展示去登录指引；
 * - 在线真实登录才加载渠道与接入令牌；
 * - MCP 自检失败给结论与重试入口。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const mocks = vi.hoisted(() => ({
  getAiChannels: vi.fn(),
  listAgentTokens: vi.fn(),
  hasRealLogin: vi.fn(() => false),
  routerPush: vi.fn(),
  listTools: vi.fn(),
  callTool: vi.fn(),
}))

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: mocks.routerPush }),
}))
vi.mock('@/agent/auth-bridge', () => ({ hasRealLogin: () => mocks.hasRealLogin() }))
vi.mock('@/agent/runtime', () => ({
  mcpClient: {
    listTools: (...a: unknown[]) => mocks.listTools(...a),
    callTool: (...a: unknown[]) => mocks.callTool(...a),
  },
}))
vi.mock('@/api/modules/ai', () => ({
  getAiChannels: (...a: unknown[]) => mocks.getAiChannels(...a),
  testAiChannel: vi.fn(),
}))
vi.mock('@/api/modules/agent-token', () => ({
  listAgentTokens: (...a: unknown[]) => mocks.listAgentTokens(...a),
  createAgentToken: vi.fn(),
  revokeAgentToken: vi.fn(),
  rotateAgentToken: vi.fn(),
}))

import SettingsAdvancedSection from '../SettingsAdvancedSection.vue'
import ChannelsHealthTable from '../ChannelsHealthTable.vue'
import TokenListTable from '../TokenListTable.vue'

function mountSection() {
  return mount(SettingsAdvancedSection, {
    global: {
      stubs: {
        'el-collapse': { template: '<div><slot /></div>' },
        'el-collapse-item': { template: '<div><slot name="title" /><slot /></div>' },
        'el-button': { template: `<button type="button" @click="$emit('click')"><slot /></button>` },
        'el-tag': { template: '<span><slot /></span>' },
        'el-input': true,
        'el-checkbox-group': true,
        'el-checkbox': true,
        'el-select': true,
        'el-option': true,
        ChannelsHealthTable: true,
        TokenListTable: true,
        TokenIssuedDialog: true,
      },
    },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  mocks.hasRealLogin.mockReturnValue(false)
  mocks.getAiChannels.mockResolvedValue({ data: { data: [] } })
  mocks.listAgentTokens.mockResolvedValue({ data: { data: { items: [] } } })
  mocks.listTools.mockResolvedValue([{ name: 'deploy.get_positions' }])
  mocks.callTool.mockResolvedValue({ result: {} })
})

describe('SettingsAdvancedSection', () => {
  it('单机模式不发云端请求，展示去登录入口', async () => {
    const wrapper = mountSection()
    await flushPromises()
    expect(mocks.getAiChannels).not.toHaveBeenCalled()
    expect(mocks.listAgentTokens).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('去登录')
    const loginBtn = wrapper.findAll('button').find((b) => b.text().includes('去登录'))
    expect(loginBtn).toBeTruthy()
    await loginBtn!.trigger('click')
    expect(mocks.routerPush).toHaveBeenCalledWith('/login-entry')
    wrapper.unmount()
  })

  it('在线真实登录后加载渠道与接入令牌并渲染两张表', async () => {
    mocks.hasRealLogin.mockReturnValue(true)
    const wrapper = mountSection()
    await flushPromises()
    expect(mocks.getAiChannels).toHaveBeenCalledTimes(1)
    expect(mocks.listAgentTokens).toHaveBeenCalledTimes(1)
    expect(wrapper.findComponent(ChannelsHealthTable).exists()).toBe(true)
    expect(wrapper.findComponent(TokenListTable).exists()).toBe(true)
    wrapper.unmount()
  })

  it('MCP 自检失败给出连不上结论与重试按钮', async () => {
    mocks.callTool.mockRejectedValue(new Error('network down'))
    const wrapper = mountSection()
    await flushPromises()
    const testBtn = wrapper.findAll('button').find((b) => b.text().includes('测试连接'))
    expect(testBtn).toBeTruthy()
    await testBtn!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('连不上')
    expect(wrapper.text()).toContain('重试')
    wrapper.unmount()
  })
})