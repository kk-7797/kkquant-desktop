/**
 * 重名策略的识别与筛选（纯函数，便于单测）。
 *
 * 背景：本机策略库允许同名（"游客体验策略"这类模板会生成多份同名草稿），
 * 页面上只能靠肉眼在列表里比对。这里把"哪些名字重了、重了几份"抽出来，
 * 列表可以据此加「只看重名」筛选，提示条也用同一份数据，避免两处口径不一致。
 */

export interface NameLike {
  name?: string
}

export interface DuplicateGroup {
  name: string
  count: number
}

/** 出现 2 次及以上的名字（保持首次出现的顺序，便于提示条读起来稳定） */
export function duplicateNameGroups<T extends NameLike>(list: T[]): DuplicateGroup[] {
  const counts = new Map<string, number>()
  for (const row of list) {
    const name = (row?.name ?? '').trim()
    if (!name) continue
    counts.set(name, (counts.get(name) ?? 0) + 1)
  }
  return [...counts.entries()]
    .filter(([, count]) => count > 1)
    .map(([name, count]) => ({ name, count }))
}

/** 提示条用的文案："游客体验策略 ×3" */
export function duplicateNameLabels<T extends NameLike>(list: T[]): string[] {
  return duplicateNameGroups(list).map((g) => `${g.name} ×${g.count}`)
}

/** 只留重名的那些行；没有重名时返回空数组（调用方据此隐藏筛选入口） */
export function onlyDuplicated<T extends NameLike>(list: T[]): T[] {
  const names = new Set(duplicateNameGroups(list).map((g) => g.name))
  return list.filter((row) => names.has((row?.name ?? '').trim()))
}
