// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { getBrowserLang, setBrowserLang, getStoredLang } from './lang'

function mockLanguage(lang: string) {
  Object.defineProperty(navigator, 'language', { value: lang, configurable: true })
}

describe('语言工具 lang', () => {
  afterEach(() => {
    localStorage.removeItem('lang')
    vi.unstubAllGlobals()
  })

  it('中文语言（zh-CN / zh）归一为 zh-CN', () => {
    mockLanguage('zh-CN')
    expect(getBrowserLang()).toBe('zh-CN')
    mockLanguage('zh')
    expect(getBrowserLang()).toBe('zh-CN')
  })

  it('非中文语言归一为 en-US', () => {
    mockLanguage('en-US')
    expect(getBrowserLang()).toBe('en-US')
    mockLanguage('ja-JP')
    expect(getBrowserLang()).toBe('en-US')
  })

  it('setBrowserLang 写入后 getStoredLang 可读回', () => {
    expect(getStoredLang()).toBeNull()
    setBrowserLang('en-US')
    expect(getStoredLang()).toBe('en-US')
  })
})
