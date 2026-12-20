/**
 * 数据能力的中文短名与展示口径（KKQ-IMP-DATA-002 §7）。
 *
 * 能力 ID 是给开发看的稳定标识，普通用户只该看到「日线 / 板块 / 财务」这类词。
 * 本表与引擎 `quant_desk/data/catalog.py::CAPABILITIES` 一一对应：
 * 词表增删能力时必须同步这里，否则界面会退回显示原始 ID。
 */

/** 可落地能力（设置页矩阵主体，12 项） */
export const READY_CAPABILITY_IDS = [
  'bar.daily',
  'bar.minute',
  'quote.snapshot',
  'depth.l5',
  'tick.trade',
  'intraday.1m',
  'adj.factor',
  'corporate.action',
  'calendar.trading',
  'universe.cn',
  'profile.security',
  'limit.pool'
] as const

/** 后续规划 / 非运行时投递能力（只展示，策略不能声明为必需）
 *
 * 前五项（财务/预期/估值/公告/板块）已经能从公共研究源取到并落本机仓，
 * 但仍不在 `data/manifest.py::RUNTIME_CAPABILITIES` 里：策略声明为必需会拿到
 * `DATA_RUNTIME_UNSUPPORTED`。所以它们留在本表，含义是「能取数、不能投递」。
 */
export const PLANNED_CAPABILITY_IDS = [
  'fundamental.report',
  'estimate.consensus',
  'valuation.history',
  'news.announcement',
  'sector.member',
  'lhb.detail',
  'flow.northbound',
  'l2.order'
] as const

const LABELS: Record<string, string> = {
  'bar.daily': '日线',
  'bar.minute': '分钟线',
  'quote.snapshot': '实时快照',
  'depth.l5': '五档盘口',
  'tick.trade': '逐笔成交',
  'intraday.1m': '当日分时',
  'adj.factor': '复权因子',
  'corporate.action': '除权除息',
  'calendar.trading': '交易日历',
  'universe.cn': 'A股目录',
  'profile.security': '证券画像',
  'limit.pool': '涨停池',
  'fundamental.report': '财务报表',
  'estimate.consensus': '一致预期',
  'valuation.history': '估值历史',
  'news.announcement': '公告新闻',
  'sector.member': '板块成分',
  'lhb.detail': '龙虎榜',
  'flow.northbound': '北向资金',
  'l2.order': 'L2 委托'
}

export function capabilityLabel(id: string): string {
  return LABELS[id] || id
}

/** 真缺失：这几种状态不会自己好，界面要红标；unknown 只是还没探测，不吓人 */
const MISSING_STATUSES = new Set(['absent', 'auth', 'unsupported', 'unconfigured', 'throttled'])

export function isCapabilityMissing(status?: string | null): boolean {
  return Boolean(status && MISSING_STATUSES.has(status))
}

/** 支持文件导入的能力：与引擎 `data/importer.py::FILE_IMPORT_SPECS` 保持一致 */
export const IMPORTABLE_CAPABILITY_IDS = new Set([
  'fundamental.report',
  'sector.member',
  'limit.pool',
  'universe.cn',
  // 除权除息：导入后到「派生」跑 adj.factor 才能得到复权因子
  'adj.factor'
])
