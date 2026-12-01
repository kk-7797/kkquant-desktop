/**
 * 市场情绪日报 API
 * 后端: kk-quant SentimentController (/quant/sentiment)
 * 权限点: quant:sentiment:view / quant:sentiment:run
 * 数据由 Python 量化引擎生成并落库 5 张 quant_sentiment_* 表，本模块为只读网关。
 */
import request, { getBaseURL } from '../base'
import { useUserStore } from '@/stores/user'
import { platformFetch } from '@/config/server'

// ==================== 数据类型 ====================

export interface SentimentOverview {
  tradeDate?: string
  totalCount?: number
  upCount?: number
  downCount?: number
  flatCount?: number
  avgChg?: number
  chgWAll?: number
  limitUpCnt?: number
  limitDnCnt?: number
  lhbCount?: number
  lhbNetTotal?: number
  hotCount?: number
  themeCount?: number
  boardCount?: number
  hottestTheme?: string
  leadBoard?: string
  leadBoardChg?: number
  lagBoard?: string
  lagBoardChg?: number
  status?: string
  htmlSize?: number
  elapsedMs?: number
  indexJson?: string
  validationJson?: string
}

export interface SentimentTheme {
  theme?: string
  stockCount?: number
  stockCodes?: string
  stockNames?: string
  rankNo?: number
}

export interface SentimentIndustry {
  boardName?: string
  boardCode?: string
  chgW?: number
  chgEq?: number
  upCount?: number
  downCount?: number
  leadName?: string
  leadChg?: number
  lagName?: string
  lagChg?: number
  totalMcap?: number
  peMedian?: number
  limitUpCnt?: number
  rankNo?: number
}

export interface SentimentLhb {
  securityCode?: string
  securityName?: string
  market?: string
  closePrice?: number
  changePct?: number
  netBuy?: number
  buyAmt?: number
  sellAmt?: number
  dealAmt?: number
  turnoverPct?: number
  reason?: string
  tradeDate?: string
}

export interface SentimentLhbPage {
  list: SentimentLhb[]
  total: number
  pageNum: number
  pageSize: number
}

export interface SentimentSource {
  name?: string
  priority?: number
  capabilities?: string[]
  healthy?: boolean
  message?: string
  [k: string]: unknown
}

// ==================== 只读查询 ====================

/** 日报概览（tradeDate 缺省取最近交易日） */
export const sentimentOverview = (params: { tradeDate?: string; tenantId?: string }) =>
  request.get<SentimentOverview>('/quant/sentiment/overview', { params })

/** 题材热度榜 */
export const sentimentThemes = (params: { tradeDate?: string; top?: number; tenantId?: string }) =>
  request.get<SentimentTheme[]>('/quant/sentiment/themes', { params })

/** 行业板块轮动榜 */
export const sentimentIndustries = (params: { tradeDate?: string; order?: string; top?: number; tenantId?: string }) =>
  request.get<SentimentIndustry[]>('/quant/sentiment/industries', { params })

/** 龙虎榜分页 */
export const sentimentLhb = (params: { tradeDate?: string; page?: number; size?: number; tenantId?: string }) =>
  request.get<SentimentLhbPage>('/quant/sentiment/lhb', { params })

/** 单票上榜历史 */
export const sentimentSecurityHistory = (code: string, params?: { days?: number; tenantId?: string }) =>
  request.get<SentimentLhb[]>('/quant/sentiment/securities/' + code + '/history', { params })

/** 有数据的交易日历（month=YYYY-MM） */
export const sentimentCalendar = (params: { month?: string; tenantId?: string }) =>
  request.get<string[]>('/quant/sentiment/calendar', { params })

/** 情绪面源健康状态 */
export const sentimentSources = () =>
  request.get<{ total?: number; healthy?: number; sources?: SentimentSource[] }>('/quant/sentiment/sources')

/** 触发/重跑情绪日报生成（代理 Python 引擎） */
export const runSentimentReport = (params: { tradeDate?: string; tenantId?: string }) =>
  request.post<Record<string, unknown>>('/quant/sentiment/run', null, { params })

/** 单文件 HTML 报告完整 URL（仅供带鉴权的 fetch 使用，勿直接用于 iframe/window.open） */
export const sentimentReportUrl = (tradeDate: string) =>
  `${getBaseURL()}/quant/sentiment/report/${tradeDate}.html`

/**
 * 拉取单文件 HTML 报告正文（自带 Authorization）。
 *
 * 背景：`<iframe src>` 与原生的 `window.open` 属于浏览器文档级导航，
 * 无法携带自定义请求头，直连 /report/{date}.html 会被网关判定为未鉴权而返回 401
 * （Query 参数形式的 Authorization 也不被网关接受）。
 * 因此这里用 platformFetch 带 token 取回 HTML 文本，页面再以 srcdoc / Blob URL 渲染。
 * 走 platformFetch 而非裸 fetch：桌面端非回环网关经 Rust 受控代理，CSP 收窄后仍可用。
 */
export async function sentimentReportHtml(tradeDate: string): Promise<string> {
  const userStore = useUserStore()
  const res = await platformFetch(sentimentReportUrl(tradeDate), {
    method: 'GET',
    headers: userStore.token ? { Authorization: `Bearer ${userStore.token}` } : {},
  })
  if (!res.ok) {
    throw new Error(`报告获取失败（HTTP ${res.status}）`)
  }
  return res.text()
}
