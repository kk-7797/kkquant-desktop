/**
 * 策略库空表的两种含义。
 *
 * 以前不管什么原因列表空了，都显示「还没有策略 · 一句话生成策略」——
 * 本机明明有 9 份策略，只是筛选条件卡住了，却让人以为数据没了、还劝人重新生成。
 * 这里把"真的一份都没有"和"筛没了"分开，后者给一键清除筛选。
 */
export interface StrategyEmptyView {
  title: string
  description: string
  /** create = 去新建；clear = 清掉筛选 */
  action: 'create' | 'clear'
  actionText: string
}

export function strategyEmptyView(total: number, filters: string[]): StrategyEmptyView {
  if (total <= 0) {
    return {
      title: '还没有策略',
      description: '用一句话描述你的想法（例如「5 日 20 日均线金叉买入」），本机生成草稿，补齐假设后即可保存',
      action: 'create',
      actionText: '一句话生成策略'
    }
  }
  const list = filters.join(' · ')
  return {
    title: '没有符合条件的策略',
    description: filters.length
      ? `当前筛选：${list}。清掉筛选后能看到全部 ${total} 份。`
      : `本机库里有 ${total} 份策略，换个条件再找。`,
    action: 'clear',
    actionText: '清除筛选'
  }
}
