import { afterEach, describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { useNarrowViewport } from './useNarrowViewport'

function mountViewport(breakpoint?: number) {
  let result: ReturnType<typeof useNarrowViewport>
  const wrapper = mount(defineComponent({
    setup() {
      result = useNarrowViewport(breakpoint)
      return () => h('div')
    },
  }))
  return { wrapper, get narrow() { return result!.value } }
}

function setWidth(w: number) {
  Object.defineProperty(window, 'innerWidth', { configurable: true, value: w })
}

afterEach(() => {
  setWidth(1024)
})

describe('useNarrowViewport 窄窗口判定', () => {
  it('宽于默认断点 1180 判定为非窄屏', () => {
    setWidth(1400)
    const { wrapper, narrow } = mountViewport()
    expect(narrow).toBe(false)
    wrapper.unmount()
  })

  it('窄于默认断点判定为窄屏', () => {
    setWidth(900)
    const { wrapper, narrow } = mountViewport()
    expect(narrow).toBe(true)
    wrapper.unmount()
  })

  it('支持自定义断点', () => {
    setWidth(700)
    const { wrapper, narrow } = mountViewport(1000)
    expect(narrow).toBe(true)
    wrapper.unmount()
  })
})
