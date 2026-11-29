import { describe, it, expect } from 'vitest'
import { accountsEmptyCopy, currentAccountEmptyText } from '@/utils/account-empty'

describe('accountsEmptyCopy', () => {
  it('服务端台账为空：说清「本机账户要先认领」，给新建与认领两个出口', () => {
    const copy = accountsEmptyCopy('server')
    expect(copy.text).toContain('服务端台账')
    expect(copy.text).toContain('认领')
    expect(copy.actions.map((a) => a.key)).toEqual(['create', 'claim'])
  })

  it('在线但服务端连不上：说清看到的是本机那份，不让人以为账户没了', () => {
    const copy = accountsEmptyCopy('fallback')
    expect(copy.text).toContain('服务端连不上')
    expect(copy.text).toContain('本机')
    expect(copy.actions.map((a) => a.key)).toEqual(['retry', 'create'])
  })

  it('单机模式：说清数据在本机，出口是就地新建', () => {
    const copy = accountsEmptyCopy('local')
    expect(copy.text).toContain('本机还没有账户')
    expect(copy.actions).toHaveLength(1)
    expect(copy.actions[0].key).toBe('create')
  })

  it('读取出错时不写成「还没有账户」，只给重试', () => {
    const copy = accountsEmptyCopy('local', { hasError: true })
    expect(copy.text).not.toContain('还没有账户')
    expect(copy.text).toContain('没读出来')
    expect(copy.actions.map((a) => a.key)).toEqual(['retry'])
  })

  it('任何分支都不出现空泛的「暂无账户」', () => {
    const all = [
      accountsEmptyCopy('server'),
      accountsEmptyCopy('fallback'),
      accountsEmptyCopy('local'),
      accountsEmptyCopy('local', { hasError: true })
    ]
    for (const copy of all) {
      expect(copy.text).not.toBe('暂无账户')
      expect(copy.text.length).toBeGreaterThan(8)
    }
  })
})

describe('currentAccountEmptyText', () => {
  it('回退态额外说明「服务端恢复前先用本机」', () => {
    expect(currentAccountEmptyText('fallback')).toContain('服务端恢复前')
  })

  it('单机态比表格空态多一句「右上角」指引（面板里没有按钮）', () => {
    expect(currentAccountEmptyText('local')).toContain('右上角')
    expect(currentAccountEmptyText('local')).not.toBe(accountsEmptyCopy('local').text)
  })
})
