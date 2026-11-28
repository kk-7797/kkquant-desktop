import { describe, expect, it } from 'vitest'
import { duplicateNameGroups, duplicateNameLabels, onlyDuplicated } from '@/utils/strategy-duplicates'

const rows = [
  { name: '游客体验策略' },
  { name: '双均线交叉（导入）' },
  { name: '游客体验策略' },
  { name: '单机策略' },
  { name: '游客体验策略' },
  { name: '双均线交叉（导入）' },
]

describe('strategy-duplicates', () => {
  it('按出现次数分组，只留重名，且保持首次出现顺序', () => {
    expect(duplicateNameGroups(rows)).toEqual([
      { name: '游客体验策略', count: 3 },
      { name: '双均线交叉（导入）', count: 2 },
    ])
  })

  it('提示条文案带份数', () => {
    expect(duplicateNameLabels(rows)).toEqual(['游客体验策略 ×3', '双均线交叉（导入） ×2'])
  })

  it('只看重名：留下所有同名行，普通策略被过滤', () => {
    expect(onlyDuplicated(rows).map((r) => r.name)).toEqual([
      '游客体验策略',
      '双均线交叉（导入）',
      '游客体验策略',
      '游客体验策略',
      '双均线交叉（导入）',
    ])
  })

  it('没有重名时不给出任何分组（页面据此隐藏筛选入口）', () => {
    expect(duplicateNameGroups([{ name: 'a' }, { name: 'b' }])).toEqual([])
    expect(onlyDuplicated([{ name: 'a' }, { name: 'b' }])).toEqual([])
  })

  it('空名/缺名不参与重名统计，避免空名字被当成一组', () => {
    expect(duplicateNameGroups([{ name: '' }, { name: '   ' }, {}, { name: 'a' }])).toEqual([])
  })
})
