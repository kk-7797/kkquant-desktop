/**
 * 复盘台账的空表口径与出口。
 *
 * 之前空表只给一句「没有符合条件的记录。换个日期、清掉筛选…」，可「清空筛选」按钮
 * 只在展开「更多筛选」时才出现——只筛了日期的人被告知去清筛选，却找不到那个按钮。
 * 这里把「有没有筛选」「空态该说什么」「该给哪个按钮」拆成纯函数。
 */
export interface LedgerFilterState {
  date: string
  status: string
  symbol: string
  rejectReason: string
}

export function hasLedgerFilters(f: LedgerFilterState): boolean {
  return Boolean(f.date || f.status || f.symbol.trim() || f.rejectReason)
}

export function ledgerEmptyText(filtered: boolean): string {
  return filtered
    ? '没有符合条件的记录。清掉筛选就能看到全部，或换个日期；标的代码要填 6 位数字。'
    : '还没有任何建议记录。今天工作台里确认或拒绝过的建议，都会出现在这里。'
}

/** 空态的出口：筛空 → 就地清筛选；真没有 → 去工作台产生一条建议 */
export function ledgerEmptyAction(filtered: boolean): 'clear' | 'workbench' {
  return filtered ? 'clear' : 'workbench'
}

/**
 * 清空筛选后的筛选栏状态：四类条件归零，同时收起「更多筛选」。
 *
 * 之前只把值清空了，展开的面板还留在页面上——面板里三个控件都是空的，
 * 看着像「还有筛选没清掉」，还得再点一次「收起筛选」才回到默认那一栏。
 * 清空本身就是回到初始态，初始态只有日期一行。
 */
export function clearedLedgerFilters(): LedgerFilterState {
  return { date: '', status: '', symbol: '', rejectReason: '' }
}

/** 面板收起后仍在生效的额外条件数（状态 / 标的 / 拒绝原因），掉了就查不到，得让按钮说出来 */
export function extraFilterCount(f: LedgerFilterState): number {
  let count = 0
  if (f.status) count += 1
  if (f.symbol.trim()) count += 1
  if (f.rejectReason) count += 1
  return count
}

/**
 * 「更多筛选 / 收起筛选」按钮文案。
 * 收起状态下还有条件生效时带上数量，否则用户会以为筛选已经全部清掉了。
 */
export function moreFiltersToggleLabel(open: boolean, extraCount: number): string {
  if (open) return '收起筛选'
  return extraCount > 0 ? `更多筛选（${extraCount}）` : '更多筛选'
}
