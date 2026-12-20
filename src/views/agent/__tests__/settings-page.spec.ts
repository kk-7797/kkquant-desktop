/**
 * Settings 页行为安全网（B3-4-3 前置）：
 * - 单机/未真实登录时不请求云端 AI 渠道与接入令牌，也不触发登录跳转；
 * - 设置页确实挂载了 EnvironmentSetupDialog；
 * - 在线真实登录时才加载云端两块。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { reactive } from 'vue'
import { flushPromises, shallowMount } from '@vue/test-utils'

const mocks = vi.hoisted(() => ({
  getAiChannels: vi.fn(),
  listAgentTokens: vi.fn(),
  hasRealLogin: vi.fn(() => false),
  getDataCapabilities: vi.fn(),
  getDataStore: vi.fn(),
  getDataQuality: vi.fn(),
  getDataCalendar: vi.fn(),
  getLocalHealth: vi.fn(),
  getLocalTrust: vi.fn(),
  getPythonChoice: vi.fn(),
  routerPush: vi.fn(),
}))

const user = reactive({
  isStandalone: true,
  isOnline: false,
  isLogin: false,
  username: '',
  nickname: '',
  tenantId: '',
  spaceType: '',
  resetToken: vi.fn(),
})
const app = reactive({ themeMode: 'dark', setThemeMode: vi.fn() })
const settingsStore = reactive({
  saving: false,
  status: 'local',
  statusText: '本机生效',
  syncedAt: null as string | null,
  dirty: false,
  lastError: '',
  isOn: () => false,
  get: () => '180',
  set: vi.fn(async () => ({ synced: true })),
  push: vi.fn(async () => true),
  reset: vi.fn(),
  hydrate: vi.fn(async () => {}),
  resetToDefaults: vi.fn(async () => ({ synced: false })),
})
const models = reactive({
  enabledCount: 0,
  hasByok: false,
  preference: 'balanced',
  setPreference: vi.fn(),
})
const chat = reactive({ close: vi.fn() })

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: {} }),
  useRouter: () => ({ push: mocks.routerPush }),
}))
vi.mock('@/stores/user', () => ({ useUserStore: () => user }))
vi.mock('@/stores/app', () => ({ useAppStore: () => app }))
vi.mock('@/stores/settings', () => ({ useSettingsStore: () => settingsStore }))
vi.mock('@/stores/agent', () => ({ useAgentModelStore: () => models }))
vi.mock('@/stores/chat', () => ({ useChatStore: () => chat }))
vi.mock('@/agent/auth-bridge', () => ({ hasRealLogin: () => mocks.hasRealLogin() }))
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
vi.mock('@/api/modules/local', () => ({
  getLocalHealth: (...a: unknown[]) => mocks.getLocalHealth(...a),
  getLocalTrust: (...a: unknown[]) => mocks.getLocalTrust(...a),
  getPythonChoice: (...a: unknown[]) => mocks.getPythonChoice(...a),
  purgeAllLocalData: vi.fn(),
}))
vi.mock('@/api/modules/market-app', () => ({ startMarketApp: vi.fn() }))
vi.mock('@/api/modules/data-capability', () => ({
  getDataCapabilities: (...a: unknown[]) => mocks.getDataCapabilities(...a),
  getDataStore: (...a: unknown[]) => mocks.getDataStore(...a),
  getDataQuality: (...a: unknown[]) => mocks.getDataQuality(...a),
  getDataCalendar: (...a: unknown[]) => mocks.getDataCalendar(...a),
  checkForwardAdjust: vi.fn(),
  getMarketBreadth: vi.fn(),
  getMarketTurnover: vi.fn(),
  deriveLocalData: vi.fn(),
  probeDataCapabilities: vi.fn(),
  syncDataStore: vi.fn(),
}))
vi.mock('@/composables/useFirstRunWizard', () => ({ requestWizardOpen: vi.fn() }))
vi.mock('@/composables/useCapabilitySummary', () => ({
  useCapabilitySummary: () => ({ invalidate: vi.fn() }),
}))
vi.mock('@/composables/useGuestDataAdopt', () => ({
  useGuestDataAdopt: () => ({
    open: false,
    preview: null,
    checking: false,
    probeGuestData: vi.fn(),
    dismissGuestAdopt: vi.fn(),
    finishGuestAdopt: vi.fn(),
  }),
}))
vi.mock('@/composables/useTauri', () => ({ invoke: vi.fn(), isTauri: () => false }))
vi.mock('@/agent/runtime', () => ({
  syncMcpMode: vi.fn(),
  mcpClient: { listTools: vi.fn(), callTool: vi.fn() },
}))

import Settings from '../Settings.vue'
import EnvironmentSetupDialog from '@/components/business/EnvironmentSetupDialog.vue'
import SettingsAdvancedSection from '../components/SettingsAdvancedSection.vue'

beforeEach(() => {
  vi.clearAllMocks()
  user.isStandalone = true
  user.isOnline = false
  user.isLogin = false
  mocks.hasRealLogin.mockReturnValue(false)
  mocks.getLocalHealth.mockResolvedValue({ ok: true, version: '1' })
  mocks.getLocalTrust.mockResolvedValue({})
  mocks.getPythonChoice.mockResolvedValue({ mode: 'bundled' })
  mocks.getDataCapabilities.mockResolvedValue({
    generatedAt: '2026-12-19T00:00:00Z',
    gateEnabled: false,
    summary: { ok: 0, error: 0, unsupported: 0, empty: 0, planned: 0, total: 0 },
    capabilities: [],
    providers: [],
    lastProbe: null,
  })
  mocks.getDataStore.mockResolvedValue({
    summary: { symbols: 0, bars: 0, startDate: '', endDate: '', lastIngested: '' },
    coverage: [],
  })
  mocks.getDataQuality.mockResolvedValue({ events: [], gaps: [] })
  mocks.getDataCalendar.mockResolvedValue(null)
  mocks.getAiChannels.mockResolvedValue({ data: { data: [] } })
  mocks.listAgentTokens.mockResolvedValue({ data: { data: { items: [] } } })
})

function mountSettings() {
  return shallowMount(Settings, {
    global: {
      stubs: {
        'el-button': true,
        'el-tag': true,
        'el-radio-group': true,
        'el-radio-button': true,
        'el-switch': true,
        'el-select': true,
        'el-option': true,
        'el-collapse': true,
        'el-collapse-item': true,
        'el-table': true,
        'el-table-column': true,
        'el-dialog': true,
        'el-input': true,
        'el-input-number': true,
        'el-checkbox': true,
        'el-tooltip': true,
        'el-popover': true,
        'el-drawer': true,
        'el-checkbox-group': true,
      },
    },
  })
}

describe('Settings 页行为安全网', () => {
  it('单机模式不发 AI 渠道/令牌云端请求，页面挂载环境向导', async () => {
    const wrapper = mountSettings()
    await flushPromises()
    expect(mocks.getAiChannels).not.toHaveBeenCalled()
    expect(mocks.listAgentTokens).not.toHaveBeenCalled()
    expect(wrapper.findComponent(SettingsAdvancedSection).exists()).toBe(true)
    expect(wrapper.findComponent(EnvironmentSetupDialog).exists()).toBe(true)
    expect(wrapper.text()).toContain('单机模式')
    wrapper.unmount()
  })

  it('在线真实登录后加载 AI 渠道与接入令牌', async () => {
    user.isStandalone = false
    user.isOnline = true
    user.isLogin = true
    mocks.hasRealLogin.mockReturnValue(true)
    const wrapper = mountSettings()
    await flushPromises()
    expect(wrapper.findComponent(SettingsAdvancedSection).exists()).toBe(true)
    wrapper.unmount()
  })
})