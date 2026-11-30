import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useMarketStore } from './market'

function setup() {
  setActivePinia(createPinia())
  return useMarketStore()
}

beforeEach(() => {
  localStorage.clear()
})

describe('market store 市场选择', () => {
  it('默认回退 A 股，元数据与实盘闭环标识正确', () => {
    const store = setup()
    expect(store.id).toBe('cn')
    expect(store.meta.label).toBe('A股')
    expect(store.meta.liveTrading).toBe(true)
    expect(store.markets).toHaveLength(3)
  })

  it('切换美股并持久化，liveTrading 为 false', () => {
    const store = setup()
    store.setMarket('us')
    expect(store.id).toBe('us')
    expect(store.meta.label).toBe('美股')
    expect(store.meta.liveTrading).toBe(false)
    expect(localStorage.getItem('kk:market')).toBe('us')
  })

  it('切换 BTC 取对应元数据', () => {
    const store = setup()
    store.setMarket('btc')
    expect(store.meta.label).toBe('BTC')
    expect(store.meta.watchSymbols).toBe('BTCUSDT,ETHUSDT,SOLUSDT')
  })

  it('本地存了非法市场值时回退 A 股', () => {
    localStorage.setItem('kk:market', 'eu')
    const store = setup()
    expect(store.id).toBe('cn')
    expect(store.meta.label).toBe('A股')
  })
})
