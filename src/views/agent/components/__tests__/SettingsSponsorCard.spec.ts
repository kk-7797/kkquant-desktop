import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import SettingsSponsorCard from '../SettingsSponsorCard.vue'
import { SPONSOR_CARDS } from '@/constants/sponsor'

const stubs = {
  'el-button': {
    props: ['icon', 'plain', 'type'],
    emits: ['click'],
    template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>',
  },
  'el-dialog': {
    props: ['modelValue', 'title'],
    emits: ['update:modelValue'],
    template: '<div v-if="modelValue" class="dialog-stub"><h3>{{ title }}</h3><slot /></div>',
  },
}

describe('SettingsSponsorCard 支持作者', () => {
  it('独立卡片展示打赏入口，点击打开收款码弹窗', async () => {
    const wrapper = mount(SettingsSponsorCard, { global: { stubs } })
    expect(wrapper.text()).toContain('支持作者')
    expect(wrapper.text()).toContain('查看收款码')
    expect(wrapper.find('.dialog-stub').exists()).toBe(false)

    await wrapper.find('.btn-stub').trigger('click')
    expect(wrapper.find('.dialog-stub').exists()).toBe(true)
    expect(wrapper.text()).toContain('打赏纯属自愿，不影响任何功能使用')
    wrapper.unmount()
  })

  it('收款码卡片来自唯一配置源并渲染图片与说明', async () => {
    const wrapper = mount(SettingsSponsorCard, { global: { stubs } })
    await wrapper.find('.btn-stub').trigger('click')
    const figs = wrapper.findAll('.sponsor-item')
    expect(figs).toHaveLength(SPONSOR_CARDS.length)
    SPONSOR_CARDS.forEach((card, i) => {
      expect(figs[i].text()).toContain(card.label)
      expect(figs[i].find('img').attributes('src')).toBe(card.src)
      expect(figs[i].find('img').attributes('alt')).toBe(`${card.label}收款码`)
    })
    expect(wrapper.text()).toContain('打赏后不提供发票与订单凭证')
    wrapper.unmount()
  })
})