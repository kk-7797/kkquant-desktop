// 全局市场选择：A股 / 美股 / BTC（Agent 形态底部数据面板与状态栏共用）。
// 行情快照、快捷指令随市场切换；选择持久化到 localStorage。

import { defineStore } from 'pinia'

export type MarketId = 'cn' | 'us' | 'btc'

export interface DemoQuote {
  symbol: string
  name: string
  price: number
  chg: number
}

export interface MarketMeta {
  id: MarketId
  label: string
  /** 数据面板行情快照（演示数据） */
  quotes: DemoQuote[]
  /** A股为同花顺代码可真实拉取；其余市场为演示标的 */
  watchSymbols: string
  /** 侧栏模板库 */
  templates: string[]
  /** 是否支持券商实盘交易闭环（同花顺链路仅 A 股） */
  liveTrading: boolean
  /** 分析页默认提问（跟随市场切换） */
  analysisQuery: string
  /** 行情快照输入框占位提示 */
  quotePlaceholder: string
}

const LS_KEY = 'kk:market'

const MARKETS: Record<MarketId, MarketMeta> = {
  cn: {
    id: 'cn',
    label: 'A股',
    quotes: [
      { symbol: '600519.SH', name: '贵州茅台', price: 1520.5, chg: 0.82 },
      { symbol: '000001.SZ', name: '平安银行', price: 11.42, chg: -0.35 },
      { symbol: '300750.SZ', name: '宁德时代', price: 189.6, chg: 1.24 },
    ],
    watchSymbols: '600519.SH,000001.SZ,300750.SZ',
    templates: ['RSI 超买卖', 'MACD 趋势跟踪', '布林带突破', '双均线金叉'],
    liveTrading: true,
    analysisQuery: '分析 600519.SH 贵州茅台，结合技术与资金面给出未来一周的买卖决策',
    quotePlaceholder: '如 600519.SH,000001.SZ',
  },
  us: {
    id: 'us',
    label: '美股',
    quotes: [
      { symbol: 'AAPL', name: '苹果', price: 232.4, chg: 0.65 },
      { symbol: 'TSLA', name: '特斯拉', price: 248.5, chg: -1.23 },
      { symbol: 'NVDA', name: '英伟达', price: 135.8, chg: 2.11 },
    ],
    watchSymbols: 'AAPL,TSLA,NVDA',
    templates: ['动量轮动', '双均线趋势', '布林带突破', 'RSI 超买卖'],
    liveTrading: false,
    analysisQuery: '分析 AAPL 苹果，结合动量与估值给出未来一周的买卖决策',
    quotePlaceholder: 'AAPL,TSLA,NVDA',
  },
  btc: {
    id: 'btc',
    label: 'BTC',
    quotes: [
      { symbol: 'BTC/USDT', name: '比特币', price: 63180, chg: 1.82 },
      { symbol: 'ETH/USDT', name: '以太坊', price: 3420, chg: -0.74 },
      { symbol: 'SOL/USDT', name: 'Solana', price: 148.2, chg: 3.41 },
    ],
    watchSymbols: 'BTCUSDT,ETHUSDT,SOLUSDT',
    templates: ['双均线趋势', '波动率突破', '资金费率套利', '网格交易'],
    liveTrading: false,
    analysisQuery: '分析 BTC/USDT，结合资金费率与波动率给出未来一周的买卖决策',
    quotePlaceholder: 'BTCUSDT,ETHUSDT',
  },
}

function loadMarket(): MarketId {
  try {
    const v = localStorage.getItem(LS_KEY) as MarketId | null
    if (v && v in MARKETS) return v
  } catch {
    // ignore
  }
  return 'cn'
}

export const useMarketStore = defineStore('market', {
  state: () => ({ id: loadMarket() as MarketId }),
  getters: {
    meta: (s) => MARKETS[s.id],
    markets: () => Object.values(MARKETS),
  },
  actions: {
    setMarket(id: MarketId) {
      this.id = id
      try {
        localStorage.setItem(LS_KEY, id)
      } catch {
        // ignore
      }
    },
  },
})
