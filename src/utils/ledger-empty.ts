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
