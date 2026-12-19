import { describe, expect, it } from 'vitest'
import { spaceLabelText } from '../user-space'

describe('spaceLabelText 空间展示名', () => {
  it('三种空间类型分别映射中文名', () => {
    expect(spaceLabelText('PERSONAL', false)).toBe('个人空间')
    expect(spaceLabelText('COMMUNITY', false)).toBe('社区空间')
    expect(spaceLabelText('ENTERPRISE', false)).toBe('企业空间')
  })

  it('类型为空且单机：说明未接服务端空间', () => {
    expect(spaceLabelText('', true)).toBe('单机模式（未接空间）')
    expect(spaceLabelText(null, true)).toBe('单机模式（未接空间）')
  })

  it('类型为空且在线：说明服务端未下发，按个人空间处理', () => {
    expect(spaceLabelText('', false)).toBe('服务端未下发空间类型（按个人空间处理）')
    expect(spaceLabelText(undefined, false)).toBe('服务端未下发空间类型（按个人空间处理）')
  })
})
