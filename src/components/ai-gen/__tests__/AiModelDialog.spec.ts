import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'

const configs = ref<any[]>([])
const models = {
  get configs() {
    return configs.value
  },
  preference: 'balanced',
  keyStorageLabel: 'Stronghold',
  setPreference: vi.fn(),
  hydrateApiKeys: vi.fn(async () => undefined),
  upsertConfig: vi.fn(async (cfg: any) => {
    const idx = configs.value.findIndex((c) => c.id === cfg.id)
    if (idx >= 0) configs.value[idx] = cfg
    else configs.value.push(cfg)
    return []
  }),
  removeConfig: vi.fn(async (id: string) => {
    configs.value = configs.value.filter((c) => c.id !== id)
  }),
  maskSecret: vi.fn((s: string) => s),
}
const user = { isStandalone: true }
const msg = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn() }))
const server = vi.hoisted(() => ({
  platformFetch: vi.fn(),
  ensureOutboundHost: vi.fn(async () => undefined),
}))

vi.mock('@/stores/agent', () => ({ useAgentModelStore: () => models }))
vi.mock('@/stores/user', () => ({ useUserStore: () => user }))
vi.mock('element-plus', () => ({ ElMessage: msg }))
vi.mock('@/config/server', () => ({
  isTauriEnv: () => true,
  platformFetch: server.platformFetch,
  ensureOutboundHost: server.ensureOutboundHost,
}))

import AiModelDialog from '../AiModelDialog.vue'

const stubs = {
  'el-dialog': {
    props: ['modelValue', 'title'],
    template: '<div class="dialog-stub"><slot /></div>',
  },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}</div>' },
  'el-tag': { template: '<span class="tag-stub"><slot /></span>' },
  'el-divider': { template: '<div class="divider-stub"><slot /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': {
    props: ['label'],
    template: '<div class="form-item"><span>{{ label }}</span><slot /></div>',
  },
  'el-radio-group': { template: '<div><slot /></div>' },
  'el-radio-button': { props: ['value'], template: '<span><slot /></span>' },
  'el-select': { template: '<div><slot /></div>' },
  'el-option': { props: ['label'], template: '<span><slot /></span>' },
  'el-input': {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template:
      '<input class="input-stub" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
  'el-button': {
    emits: ['click'],
    template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>',
  },
}

const byok = {
  id: 'byok-1',
  vendor: 'custom',
  providerType: 'custom',
  label: 'DeepSeek',
  apiKey: 'sk-old',
  baseUrl: 'https://api.deepseek.com/v1',
  models: [
    {
      id: 'deepseek-chat',
      label: 'deepseek-chat',
      capabilities: { toolUse: true, minContextK: 64 },
      price: { inputPerM: 0, outputPerM: 0 },
      tier: 3,
    },
  ],
  priority: 8,
  enabled: true,
}

function mountDialog() {
  return mount(AiModelDialog, { global: { stubs } })
}

describe('AiModelDialog 模型设置', () => {
  beforeEach(() => {
    configs.value = [JSON.parse(JSON.stringify(byok))]
    models.upsertConfig.mockClear()
    models.hydrateApiKeys.mockClear()
    models.removeConfig.mockClear()
    server.platformFetch.mockReset()
    server.ensureOutboundHost.mockReset().mockResolvedValue(undefined)
    msg.success.mockReset()
    msg.error.mockReset()
    msg.warning.mockReset()
  })

  it('新增态渲染 Base URL / API Key / 模型名 三个输入框（不能包在原生 <template> 里）', async () => {
    const wrapper = mountDialog()
    ;(wrapper.vm as unknown as { open: () => void }).open()
    await flushPromises()

    // 裸 <template> 会被编译成原生 template 元素，子节点进 .content 后浏览器里不渲染，
    // 表现为“协议/名称能填，地址和密钥输入框整个消失”。
    expect(wrapper.findAll('template')).toHaveLength(0)

    const inputs = wrapper.findAll('input')
    expect(inputs).toHaveLength(4) // 名称 + Base URL + API Key + 模型名
    expect(wrapper.text()).toContain('Base URL')
    expect(wrapper.text()).toContain('API Key')
    expect(wrapper.text()).toContain('模型名')
    wrapper.unmount()
  })

  it('编辑已有配置：回填表单，留空密钥沿用旧 key，保存沿用 id', async () => {
    const wrapper = mountDialog()
    ;(wrapper.vm as unknown as { open: () => void }).open()
    await flushPromises()

    const edit = wrapper.findAll('.btn-stub').find((b) => b.text() === '编辑')
    expect(edit).toBeTruthy()
    await edit!.trigger('click')
    await flushPromises()

    const inputs = wrapper.findAll('input')
    expect((inputs[0].element as HTMLInputElement).value).toBe('DeepSeek')
    expect((inputs[1].element as HTMLInputElement).value).toBe('https://api.deepseek.com/v1')
    expect((inputs[2].element as HTMLInputElement).value).toBe('')
    expect((inputs[3].element as HTMLInputElement).value).toBe('deepseek-chat')

    await inputs[0].setValue('DeepSeek 官方')
    const save = wrapper.findAll('.btn-stub').find((b) => b.text() === '保存修改')
    expect(save).toBeTruthy()
    await save!.trigger('click')
    await flushPromises()

    expect(models.upsertConfig).toHaveBeenCalledTimes(1)
    const saved = models.upsertConfig.mock.calls[0][0]
    expect(saved.id).toBe('byok-1')
    expect(saved.label).toBe('DeepSeek 官方')
    expect(saved.apiKey).toBe('sk-old')
    expect(server.ensureOutboundHost).toHaveBeenCalledWith('https://api.deepseek.com/v1')
    expect(msg.success).toHaveBeenCalledWith(expect.stringContaining('已更新模型'))
    wrapper.unmount()
  })

  it('保存修改旁的表单测试用未保存的地址和 Key，且不落库', async () => {
    server.platformFetch.mockResolvedValue(
      new Response(JSON.stringify({ model: 'LongCat-2.5' }), { status: 200 })
    )
    const wrapper = mountDialog()
    ;(wrapper.vm as unknown as { open: () => void }).open()
    await flushPromises()

    const edit = wrapper.findAll('.btn-stub').find((b) => b.text() === '编辑')
    await edit!.trigger('click')
    await flushPromises()

    const inputs = wrapper.findAll('input')
    await inputs[1].setValue('https://api.longcat.chat/openai')
    await inputs[2].setValue('sk-new')
    await inputs[3].setValue('LongCat-2.5')

    const testButtons = wrapper.findAll('.btn-stub').filter((b) => b.text() === '测试')
    // 第一个是列表里的测试，最后一个是保存按钮旁的表单测试
    await testButtons.at(-1)!.trigger('click')
    await flushPromises()

    expect(server.platformFetch).toHaveBeenCalledWith(
      'https://api.longcat.chat/openai/v1/chat/completions',
      expect.objectContaining({ method: 'POST' })
    )
    const [, init] = server.platformFetch.mock.calls[0]
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer sk-new')
    // 表单测试只验证，不保存；要等用户点“保存修改”
    expect(models.upsertConfig).not.toHaveBeenCalled()
    expect(wrapper.find('.form-test').text()).toContain('连通正常')

    const save = wrapper.findAll('.btn-stub').find((b) => b.text() === '保存修改')
    await save!.trigger('click')
    await flushPromises()
    expect(models.upsertConfig).toHaveBeenCalledTimes(1)
    expect(models.upsertConfig.mock.calls[0][0]).toEqual(
      expect.objectContaining({
        apiKey: 'sk-new',
        baseUrl: 'https://api.longcat.chat/openai/v1',
      })
    )
    wrapper.unmount()
  })

  it('测试连通性前先登记模型接口 host', async () => {
    server.platformFetch.mockResolvedValue(
      new Response(JSON.stringify({ model: 'deepseek-chat' }), { status: 200 })
    )
    const wrapper = mountDialog()
    ;(wrapper.vm as unknown as { open: () => void }).open()
    await flushPromises()

    const test = wrapper.findAll('.btn-stub').find((b) => b.text() === '测试')
    expect(test).toBeTruthy()
    await test!.trigger('click')
    await flushPromises()

    expect(server.ensureOutboundHost).toHaveBeenCalledWith('https://api.deepseek.com/v1')
    expect(server.platformFetch).toHaveBeenCalledWith(
      'https://api.deepseek.com/v1/chat/completions',
      expect.objectContaining({ method: 'POST' })
    )
    const [, init] = server.platformFetch.mock.calls[0]
    const body = JSON.parse(String(init.body))
    expect(body.max_tokens).toBe(32)
    expect(body).not.toHaveProperty('temperature')
    expect(msg.success).toHaveBeenCalledWith(expect.stringContaining('连通正常'))
    wrapper.unmount()
  })

  it('API Key 误带 Bearer 前缀时只发送一次 Bearer', async () => {
    configs.value[0].apiKey = 'Bearer sk-old'
    server.platformFetch.mockResolvedValue(
      new Response(JSON.stringify({ model: 'deepseek-chat' }), { status: 200 })
    )
    const wrapper = mountDialog()
    ;(wrapper.vm as unknown as { open: () => void }).open()
    await flushPromises()

    const test = wrapper.findAll('.btn-stub').find((b) => b.text() === '测试')
    await test!.trigger('click')
    await flushPromises()

    const [, init] = server.platformFetch.mock.calls[0]
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer sk-old')
    wrapper.unmount()
  })

  it('v1 返回 401 apikey not found 时仍尝试同 host 的 v2，并修正 Base URL', async () => {
    configs.value = [
      {
        ...JSON.parse(JSON.stringify(byok)),
        label: '讯飞',
        baseUrl: 'https://maas-api.cn-huabei-1.xf-yun.com/v1',
        models: [{ ...byok.models[0], id: 'LongCat-2.5', label: 'LongCat-2.5' }],
      },
    ]
    server.platformFetch
      .mockResolvedValueOnce(
        new Response('{"message":"HMAC signature cannot be verified: apikey not found"}', {
          status: 401,
        })
      )
      .mockResolvedValueOnce(new Response(JSON.stringify({ model: 'LongCat-2.5' }), { status: 200 }))
    const wrapper = mountDialog()
    ;(wrapper.vm as unknown as { open: () => void }).open()
    await flushPromises()

    const test = wrapper.findAll('.btn-stub').find((b) => b.text() === '测试')
    expect(test).toBeTruthy()
    await test!.trigger('click')
    await flushPromises()

    expect(server.platformFetch).toHaveBeenNthCalledWith(
      1,
      'https://maas-api.cn-huabei-1.xf-yun.com/v1/chat/completions',
      expect.objectContaining({ method: 'POST' })
    )
    expect(server.platformFetch).toHaveBeenNthCalledWith(
      2,
      'https://maas-api.cn-huabei-1.xf-yun.com/v2/chat/completions',
      expect.objectContaining({ method: 'POST' })
    )
    expect(models.upsertConfig).toHaveBeenCalledWith(
      expect.objectContaining({ baseUrl: 'https://maas-api.cn-huabei-1.xf-yun.com/v2' })
    )
    expect(msg.success).toHaveBeenCalledWith(expect.stringContaining('已自动把 Base URL 修正'))
    wrapper.unmount()
  })

  it('LongCat 的 401 是 Key 无效，不再用 /v2 的 404 盖掉真正原因', async () => {
    configs.value = [
      {
        ...JSON.parse(JSON.stringify(byok)),
        label: 'LongCat',
        baseUrl: 'https://api.longcat.com/openai/v1',
        models: [{ ...byok.models[0], id: 'LongCat-2.5', label: 'LongCat-2.5' }],
      },
    ]
    server.platformFetch.mockResolvedValue(
      new Response('{"error":{"code":"invalid_api_key","message":"无效的AppId: test.appid"}}', {
        status: 401,
      })
    )
    const wrapper = mountDialog()
    ;(wrapper.vm as unknown as { open: () => void }).open()
    await flushPromises()

    const test = wrapper.findAll('.btn-stub').find((b) => b.text() === '测试')
    await test!.trigger('click')
    await flushPromises()

    // 只打 v1；不要再去 /openai/v2 拿 404
    expect(server.platformFetch).toHaveBeenCalledTimes(1)
    expect(server.platformFetch).toHaveBeenCalledWith(
      'https://api.longcat.com/openai/v1/chat/completions',
      expect.objectContaining({ method: 'POST' })
    )
    expect(msg.error).toHaveBeenCalledWith(expect.stringContaining('LongCat不识别这把 Key'))
    wrapper.unmount()
  })
})
