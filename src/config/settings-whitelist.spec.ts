import { describe, expect, it } from 'vitest'
import {
  isWhitelistedSettingsKey,
  normalizeSettingsValue,
  filterCloudSettings,
  filterWhitelistedSettings,
  DEFAULT_SETTINGS,
  LOCAL_ONLY_KEYS
} from './settings-whitelist'

describe('isWhitelistedSettingsKey 白名单判定', () => {
  it('布尔/枚举/区间/前缀键允许上云', () => {
    expect(isWhitelistedSettingsKey('notify.advice')).toBe(true)
    expect(isWhitelistedSettingsKey('ui.mode')).toBe(true)
    expect(isWhitelistedSettingsKey('sync.interval')).toBe(true)
    expect(isWhitelistedSettingsKey('ui.table.columnWidth')).toBe(true)
  })

  it('密钥/账号/token 类键一律拒绝', () => {
    expect(isWhitelistedSettingsKey('api_key')).toBe(false)
    expect(isWhitelistedSettingsKey('secret')).toBe(false)
    expect(isWhitelistedSettingsKey('local_ai_token')).toBe(false)
    expect(isWhitelistedSettingsKey('broker_account')).toBe(false)
    expect(isWhitelistedSettingsKey('user_password')).toBe(false)
  })

  it('未知键拒绝', () => {
    expect(isWhitelistedSettingsKey('some.unknown.key')).toBe(false)
  })
})

describe('normalizeSettingsValue 值归一化', () => {
  it('布尔键识别多种真假写法并归一为 1/0', () => {
    expect(normalizeSettingsValue('sync.memory', true)).toBe('1')
    expect(normalizeSettingsValue('sync.memory', 'false')).toBe('0')
    expect(normalizeSettingsValue('notify.alert', 'on')).toBe('1')
    expect(normalizeSettingsValue('notify.alert', 'no')).toBe('0')
  })

  it('布尔键非法取值抛错', () => {
    expect(() => normalizeSettingsValue('sync.auto', 'maybe')).toThrow()
  })

  it('区间键校验整数边界，越界抛错', () => {
    expect(normalizeSettingsValue('sync.interval', 30)).toBe('30')
    expect(normalizeSettingsValue('sync.interval', '180')).toBe('180')
    expect(() => normalizeSettingsValue('sync.interval', 29)).toThrow()
    expect(() => normalizeSettingsValue('sync.interval', '90000')).toThrow()
    expect(() => normalizeSettingsValue('sync.interval', 'abc')).toThrow()
  })

  it('枚举键只接受限定取值', () => {
    expect(normalizeSettingsValue('ui.mode', 'PRO')).toBe('PRO')
    expect(() => normalizeSettingsValue('ui.mode', 'ULTRA')).toThrow()
    expect(normalizeSettingsValue('ui.theme', 'dark')).toBe('dark')
    expect(() => normalizeSettingsValue('ui.theme', 'neon')).toThrow()
  })

  it('前缀键非空校验，超长抛错', () => {
    expect(normalizeSettingsValue('ui.table.col', 'width:100')).toBe('width:100')
    expect(() => normalizeSettingsValue('ui.table.col', '')).toThrow()
  })

  it('非白名单键抛错', () => {
    expect(() => normalizeSettingsValue('api_key', 'x')).toThrow()
  })
})

describe('filterWhitelistedSettings 整体过滤', () => {
  it('剔除密钥键与非法值，保留合法白名单值', () => {
    const source = {
      ...DEFAULT_SETTINGS,
      api_key: 'sk-123',
      broker_account: 'test',
      'ui.mode': 'PRO',
      'sync.interval': '29', // 越界，丢弃
      'unknown.key': 'x'
    }
    const out = filterWhitelistedSettings(source)
    expect(out['api_key']).toBeUndefined()
    expect(out['broker_account']).toBeUndefined()
    expect(out['unknown.key']).toBeUndefined()
    expect(out['sync.interval']).toBeUndefined()
    expect(out['ui.mode']).toBe('PRO')
    expect(out['notify.advice']).toBe('1')
  })
})

describe('数据层本机开关', () => {
  it('data.gate / data.probe.auto 进本机白名单且有默认值', () => {
    expect(isWhitelistedSettingsKey('data.gate')).toBe(true)
    expect(isWhitelistedSettingsKey('data.probe.auto')).toBe(true)
    expect(DEFAULT_SETTINGS['data.gate']).toBe('0')
    expect(DEFAULT_SETTINGS['data.probe.auto']).toBe('1')
    expect(normalizeSettingsValue('data.gate', true)).toBe('1')
  })

  it('公共研究源开关默认关、只在本机生效', () => {
    expect(isWhitelistedSettingsKey('data.public_sources')).toBe(true)
    expect(DEFAULT_SETTINGS['data.public_sources']).toBe('0')
    expect(normalizeSettingsValue('data.public_sources', true)).toBe('1')
    expect(LOCAL_ONLY_KEYS.has('data.public_sources')).toBe(true)
    const cloud = filterCloudSettings({ 'data.public_sources': '1' })
    expect(cloud['data.public_sources']).toBeUndefined()
  })

  it('出网时剔除只属于本机的键（云端不认识，整包会被 422）', () => {
    const cloud = filterCloudSettings({
      ...DEFAULT_SETTINGS,
      'data.gate': '1',
      'data.probe.auto': '0'
    })
    expect(cloud['data.gate']).toBeUndefined()
    expect(cloud['data.probe.auto']).toBeUndefined()
    expect(cloud['ui.mode']).toBe('STANDARD')
  })
})
