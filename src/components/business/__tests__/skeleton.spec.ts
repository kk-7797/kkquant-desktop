import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import PageHeader from '../PageHeader.vue'
import FilterBar from '../FilterBar.vue'
import PageCard from '../PageCard.vue'

const stubs = {
  'el-card': { template: '<section class="card-stub"><slot name="header" /><slot /></section>' },
  'el-form': {
    props: ['model', 'inline', 'labelWidth', 'labelPosition'],
    template: '<form class="form-stub"><slot /></form>',
  },
  'el-form-item': { template: '<div class="form-item-stub"><slot /></div>' },
  'el-button': {
    props: ['type', 'icon', 'link'],
    emits: ['click'],
    template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>',
  },
}

describe('PageHeader 页面标题头', () => {
  it('渲染标题与描述，操作槽透出', () => {
    const wrapper = mount(PageHeader, {
      props: { title: '策略工作台', description: '管理策略与回测' },
      slots: { actions: '<span class="act">新增</span>' },
      global: { stubs },
    })
    expect(wrapper.find('.page-header__title').text()).toBe('策略工作台')
    expect(wrapper.find('.page-header__desc').text()).toBe('管理策略与回测')
    expect(wrapper.find('.act').text()).toBe('新增')
    wrapper.unmount()
  })

  it('无描述时不渲染描述段', () => {
    const wrapper = mount(PageHeader, { props: { title: '持仓' }, global: { stubs } })
    expect(wrapper.find('.page-header__desc').exists()).toBe(false)
    wrapper.unmount()
  })
})

describe('FilterBar 筛选条', () => {
  it('点查询触发 search，点重置触发 reset', async () => {
    const wrapper = mount(FilterBar, {
      props: { model: { kw: '' } },
      global: { stubs },
    })
    const buttons = wrapper.findAll('.btn-stub')
    await buttons[0].trigger('click')
    await buttons[1].trigger('click')
    expect(wrapper.emitted('search')).toHaveLength(1)
    expect(wrapper.emitted('reset')).toHaveLength(1)
    wrapper.unmount()
  })

  it('高级筛选槽存在时可折叠展开', async () => {
    const wrapper = mount(FilterBar, {
      props: { model: {} },
      slots: { advanced: '<div class="adv">高级条件</div>' },
      global: { stubs },
    })
    expect(wrapper.find('.adv').exists()).toBe(false)
    const toggle = wrapper.findAll('.btn-stub').find((b) => b.text().includes('高级筛选'))
    await toggle!.trigger('click')
    expect(wrapper.find('.adv').exists()).toBe(true)
    wrapper.unmount()
  })

  it('额外操作槽透出', () => {
    const wrapper = mount(FilterBar, {
      props: { model: {} },
      slots: { 'extra-actions': '<span class="extra">导出</span>' },
      global: { stubs },
    })
    expect(wrapper.find('.extra').text()).toBe('导出')
    wrapper.unmount()
  })
})

describe('PageCard 统一卡片', () => {
  it('渲染卡片标题/描述/操作槽与正文槽', () => {
    const wrapper = mount(PageCard, {
      props: { title: '回测历史', description: '最近 30 天任务' },
      slots: {
        actions: '<span class="card-act">刷新</span>',
        default: '<div class="card-body">表格内容</div>',
      },
      global: { stubs },
    })
    expect(wrapper.find('.page-card__title').text()).toBe('回测历史')
    expect(wrapper.find('.page-card__desc').text()).toBe('最近 30 天任务')
    expect(wrapper.find('.card-act').text()).toBe('刷新')
    expect(wrapper.find('.card-body').text()).toBe('表格内容')
    wrapper.unmount()
  })
})
