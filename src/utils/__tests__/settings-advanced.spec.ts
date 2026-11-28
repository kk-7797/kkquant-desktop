/**
 * 高级设置副标题：单机模式要先把"配不了"说明白。
 * 改文案时两个分支都得改，避免哪条分支又退回成"点开才知道"。
 */
import { describe, expect, it } from 'vitest'

import { advancedSectionHint } from '@/utils/settings-advanced'

describe('高级设置副标题', () => {
  it('已登录在线模式：列出这块能配的东西', () => {
    expect(advancedSectionHint(true)).toBe('服务端渠道、接入令牌、工具执行模式')
  })

  it('单机模式：直接写清需要登录，不用点开才发现', () => {
    const hint = advancedSectionHint(false)
    expect(hint).toContain('登录')
    expect(hint).toContain('在线模式')
    expect(hint).not.toContain('工具执行模式')
  })
})
