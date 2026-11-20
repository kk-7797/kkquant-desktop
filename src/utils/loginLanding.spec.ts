import { describe, expect, it } from 'vitest'
import { resolveLoginLanding } from '@/utils/loginLanding'

describe('登录后默认落点', () => {
  it('企业空间无深链进企业首页', () => {
    expect(resolveLoginLanding('ENTERPRISE', null)).toBe('/home')
    expect(resolveLoginLanding('enterprise', undefined)).toBe('/home')
  })

  it('个人、社区与空空间无深链进个人工作台', () => {
    expect(resolveLoginLanding('PERSONAL', null)).toBe('/workbench')
    expect(resolveLoginLanding('COMMUNITY', null)).toBe('/workbench')
    expect(resolveLoginLanding('', null)).toBe('/workbench')
    expect(resolveLoginLanding(null, null)).toBe('/workbench')
  })

  it('深链优先，登录页自身不作为回跳目标', () => {
    expect(resolveLoginLanding('ENTERPRISE', '/quant/strategy')).toBe('/quant/strategy')
    expect(resolveLoginLanding('PERSONAL', '/agent/ledger')).toBe('/agent/ledger')
    expect(resolveLoginLanding('PERSONAL', '/login')).toBe('/workbench')
    expect(resolveLoginLanding('ENTERPRISE', '/login-entry')).toBe('/home')
  })

  it('非法回跳目标按默认落点处理', () => {
    expect(resolveLoginLanding('PERSONAL', 'https://evil.example.com')).toBe('/workbench')
    expect(resolveLoginLanding('ENTERPRISE', 'quant/strategy')).toBe('/home')
  })
})
