/**
 * 「云端服务还没部署」提示（2026-11-22 用户口径）。
 *
 * 用户要求：选择在线模式时弹框说明现在没有资金部署云服务；愿意支持可以打赏，
 * 有钱了就部署。这里锁三件事：
 *  1. 进入页点「在线模式」先弹说明，而不是直接跳登录；
 *  2. 说明里必须出现"资金 / 部署 / 打赏"，并带收款码（复用 constants/sponsor）；
 *  3. 「仍然登录」才走登录，「先回单机」回单机，两条路都不静默切换模式。
 */
import { describe, expect, it, vi, beforeEach } from 'vitest'
import { mount } from '@vue/test-utils'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import CloudServiceNoticeDialog from '@/components/business/CloudServiceNoticeDialog.vue'
import { SPONSOR_CARDS } from '@/constants/sponsor'

const ROOT = join(process.cwd(), 'src')
const read = (p: string) => readFileSync(join(ROOT, p), 'utf8')

const elStubs = {
  'el-dialog': {
    props: ['modelValue'],
    template: '<div class="stub-dialog"><slot /><slot name="footer" /></div>'
  },
  'el-button': {
    template: '<button @click="$emit(\'click\')"><slot /></button>'
  }
}

function mountDialog() {
  return mount(CloudServiceNoticeDialog, {
    props: { modelValue: true },
    global: { stubs: elStubs }
  })
}

describe('CloudServiceNoticeDialog', () => {
  it('说明里写清"没资金部署云服务"和"有钱了就部署"', () => {
    const wrapper = mountDialog()
    const text = wrapper.text() + wrapper.html()
    expect(text).toContain('云端服务还没部署')
    expect(text).toContain('资金')
    expect(text).toContain('部署')
    expect(text).toContain('打赏')
    // 本机能力照旧，不能被说成"要付费才能用"
    expect(text).toContain('不设锁、不收费')
  })

  it('直接给出收款码，复用打赏页同一份配置', () => {
    const wrapper = mountDialog()
    const imgs = wrapper.findAll('img')
    expect(imgs).toHaveLength(SPONSOR_CARDS.length)
    expect(imgs.map((i) => i.attributes('src'))).toEqual(SPONSOR_CARDS.map((c) => c.src))
  })

  it('「仍然登录」与「先回单机」分别抛事件，由进入页决定后续动作', async () => {
    const wrapper = mountDialog()
    const buttons = wrapper.findAll('button')
    const continueBtn = buttons.find((b) => b.text().includes('仍然登录'))
    const standaloneBtn = buttons.find((b) => b.text().includes('先回单机'))
    expect(continueBtn).toBeTruthy()
    expect(standaloneBtn).toBeTruthy()
    await continueBtn!.trigger('click')
    await standaloneBtn!.trigger('click')
    expect(wrapper.emitted('continue')).toBeTruthy()
    expect(wrapper.emitted('standalone')).toBeTruthy()
  })
})

describe('进入页：点在线模式先弹提示', () => {
  const entry = read(join('views', 'LoginEntry.vue'))

  it('引入并渲染说明弹框，点在线模式时打开', () => {
    expect(entry).toContain('CloudServiceNoticeDialog')
    expect(entry).toContain('cloudNoticeOpen.value = true')
    expect(entry).toContain('@continue="proceedOnline"')
    expect(entry).toContain('@standalone="fallbackStandalone"')
  })

  it('仍保留"已在线且已登录直接恢复"的短路，不重复拦截', () => {
    expect(entry).toMatch(/isOnline && userStore\.isLogin/)
    expect(entry).toContain('已恢复在线模式')
  })

  it('对比表不再把云端能力写成"开放"', () => {
    expect(entry).toContain('暂未部署')
    expect(entry).not.toContain("online: '开放，不收费'")
  })
})
