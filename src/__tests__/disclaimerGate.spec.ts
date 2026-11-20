/**
 * 首启风险提示与免责声明（2026-11-17 口径）：
 *  - 只在第一次打开时提示，确认后不再出现；
 *  - 必须"复制确认语 → 粘贴校验一致"才允许同意，随便打几个字不行；
 *  - 不同意不是关掉弹窗继续用，而是退出。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

vi.mock('@/composables/useTauri', () => ({
  isTauri: vi.fn(() => false),
  invoke: vi.fn(),
  listen: vi.fn().mockResolvedValue(vi.fn())
}))

import DisclaimerGate from '@/components/legal/DisclaimerGate.vue'
import {
  DISCLAIMER_PARAGRAPHS,
  DISCLAIMER_PHRASE,
  acceptDisclaimer,
  isDisclaimerAccepted,
  normalizePledge,
  pledgeMatches,
  resetDisclaimerAcceptance
} from '@/config/legal'

beforeEach(() => {
  resetDisclaimerAcceptance()
  localStorage.clear()
})

describe('免责声明：首次提示', () => {
  it('未确认时弹出，且正文包含关键风险句', async () => {
    expect(isDisclaimerAccepted()).toBe(false)
    const wrapper = mount(DisclaimerGate)
    await flushPromises()

    expect(wrapper.find('[data-testid="disclaimer-copy"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="disclaimer-input"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('风险提示与免责声明')
    // 七段正文必须全部渲染出来，不能只放个标题
    expect(DISCLAIMER_PARAGRAPHS.length).toBeGreaterThanOrEqual(7)
    for (const p of DISCLAIMER_PARAGRAPHS) {
      expect(wrapper.text()).toContain(p.slice(0, 10))
    }
    expect(wrapper.text()).toContain('历史收益不代表未来表现')
    expect(wrapper.text()).toContain('付费订阅')
  })

  it('没到校验一致之前「同意并继续」是禁用的，点了也不放行', async () => {
    const wrapper = mount(DisclaimerGate)
    await flushPromises()

    const agree = wrapper.find('[data-testid="disclaimer-agree"]')
    expect((agree.element as HTMLButtonElement).disabled).toBe(true)

    // 随便打几个字：不匹配
    await wrapper.find('[data-testid="disclaimer-input"]').setValue('我已阅读并同意')
    expect(wrapper.find('[data-testid="disclaimer-state"]').text()).toContain('尚未一致')
    expect((wrapper.find('[data-testid="disclaimer-agree"]').element as HTMLButtonElement).disabled).toBe(true)

    await wrapper.find('[data-testid="disclaimer-agree"]').trigger('click')
    await flushPromises()
    expect(wrapper.emitted('accepted')).toBeFalsy()
    expect(isDisclaimerAccepted()).toBe(false)
  })

  it('复制 → 粘贴一致后才解锁，同意后写入确认记录', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true
    })

    const wrapper = mount(DisclaimerGate)
    await flushPromises()

    await wrapper.find('[data-testid="disclaimer-copy"]').trigger('click')
    await flushPromises()
    expect(writeText).toHaveBeenCalledTimes(1)
    // 复制出去的必须是那句确认语本身，不是摘要
    expect(writeText.mock.calls[0][0]).toBe(DISCLAIMER_PHRASE)

    await wrapper.find('[data-testid="disclaimer-input"]').setValue(DISCLAIMER_PHRASE)
    expect(wrapper.find('[data-testid="disclaimer-state"]').text()).toContain('已核对一致')
    expect((wrapper.find('[data-testid="disclaimer-agree"]').element as HTMLButtonElement).disabled).toBe(false)

    await wrapper.find('[data-testid="disclaimer-agree"]').trigger('click')
    await flushPromises()
    expect(wrapper.emitted('accepted')).toBeTruthy()
    expect(isDisclaimerAccepted()).toBe(true)
  })

  it('二次启动不再提示：确认记录只写一次，读出来就是已同意', () => {
    // 模拟第一次打开：用户完成确认
    const rec = acceptDisclaimer('desktop')
    expect(rec.version).toBeTruthy()
    expect(isDisclaimerAccepted()).toBe(true)

    // 模拟第二次启动：App 里的门控直接短路（isDisclaimerAccepted 为真 → 不渲染弹窗）
    expect(isDisclaimerAccepted()).toBe(true)

    // 清掉记录（换机/清数据）会重新提示一次，这是预期
    resetDisclaimerAcceptance()
    expect(isDisclaimerAccepted()).toBe(false)
  })
})

describe('免责声明确认语校验', () => {
  it('忽略空白与全角标点差异，但改字就判不一致', () => {
    const spaced = `  ${DISCLAIMER_PHRASE.replace(/，/g, ' ， ')}  `
    expect(pledgeMatches(spaced)).toBe(true)
    expect(normalizePledge(spaced)).toBe(normalizePledge(DISCLAIMER_PHRASE))
    expect(pledgeMatches(DISCLAIMER_PHRASE.replace('自行承担', '不承担'))).toBe(false)
  })
})
