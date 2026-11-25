/**
 * 云端方言代码生成（转存用）。
 *
 * 背景：本机策略引擎跑 backtrader（`class X(bt.Strategy)`），云端 quant-engine
 * 只认 `quant.BaseStrategy` 方言（`on_init / on_warmup / on_data(bar) -> List[Signal]`），
 * 且其沙箱**禁止 import backtrader**（允许列表里只有 quant / quant.indicators / pandas 等）。
 * 于是"本机策略转存上去"会得到一份云端跑不动的副本：云端回测直接报
 * `name 'bt' is not defined` 或 `沙箱禁止导入模块 'backtrader'`，
 * 进而过不了发布门禁 —— 在线模式的"新增→回测→发布→部署"整条链就断在这里。
 *
 * 这里按本机模板名把代码翻成云端方言。翻译只覆盖信号语义明确的内置模板；
 * 认不出的模板返回 null，由调用方明确告知"云端暂不支持自动转写"，
 * 绝不把跑不动的代码静默传上去。
 */

/** 本机模板参数（取值来自 LocalStrategy.params，都是 number/bool 基本类型） */
export interface CloudCodeParams {
  template?: string
  [key: string]: unknown
}

function num(p: CloudCodeParams, key: string, fallback: number): number {
  const v = Number(p[key])
  return Number.isFinite(v) && v > 0 ? v : fallback
}

function clampInt(v: number, min: number, max: number): number {
  const n = Math.round(v)
  return Math.min(max, Math.max(min, n))
}

/**
 * 双均线：金叉买入、死叉卖出。
 *
 * 与云端样板（DualMaStrategy）保持同一套安全约定：
 *  - 每个标的独立维护收盘序列，用 `ind.MA` 现算，不跨标的串数据；
 *  - 同一交易日内最多下一次买单/卖单（`_day_index` 守卫），避免每根 bar 重复发单；
 *  - 卖出量走 `sell_position_qty`（真实可卖量，含 T+1），不写死手数。
 */
export function smaCrossCloudCode(fast: number, slow: number): string {
  // 云端参数是类属性，直接写进类体，和 Java 侧"代码即策略"的口径一致
  return `from quant import BaseStrategy, indicators as ind
from quant.contract import Signal
from typing import Any, Dict, List


class DualMaCloud(BaseStrategy):
    """${fast}/${slow} 双均线：金叉买入、死叉卖出（按标的独立维护收盘序列）。"""

    fast = ${fast}
    slow = ${slow}
    trade_qty = 100.0

    def on_init(self):
        if self.fast >= self.slow:
            raise ValueError("fast period must be less than slow period")
        self._closes: Dict[str, List[float]] = {}
        self._last_fast: Dict[str, float] = {}
        self._last_slow: Dict[str, float] = {}
        self._buy_day: Dict[str, int] = {}
        self._sell_day: Dict[str, int] = {}

    @staticmethod
    def _day_index(ts: int) -> int:
        """bar 时间戳（epoch 毫秒）折成东八区日序号，用于同日去重。"""
        try:
            return (int(ts) + 8 * 3600 * 1000) // 86400000
        except (TypeError, ValueError):
            return -1

    def _ingest(self, bar: Dict[str, Any]):
        symbol = str(bar.get("symbol", "") or "")
        close = float(bar.get("close", 0) or 0)
        seq = self._closes.setdefault(symbol, [])
        seq.append(close)
        self._truncate_seq(seq)
        return symbol, close, int(bar.get("ts", 0) or 0)

    def on_warmup(self, bars: List[Dict[str, Any]]) -> None:
        for bar in bars:
            self._ingest(bar)

    def on_data(self, bar: Dict[str, Any]) -> List[Signal]:
        symbol, close, ts = self._ingest(bar)
        seq = self._closes[symbol]
        sigs: List[Signal] = []
        if len(seq) < self.slow or close <= 0:
            return sigs

        fast = ind.MA(seq, self.fast)[-1]
        slow = ind.MA(seq, self.slow)[-1]
        prev_fast = self._last_fast.get(symbol)
        prev_slow = self._last_slow.get(symbol)
        self._last_fast[symbol] = fast
        self._last_slow[symbol] = slow
        if prev_fast is None or prev_slow is None:
            return sigs

        today = self._day_index(ts)
        if prev_fast <= prev_slow and fast > slow:
            if self._buy_day.get(symbol) != today:
                sigs.append(self.buy(price=close, volume=self.trade_qty, symbol=symbol,
                                     confidence=0.8, reason="金叉买入", ts=ts))
                self._buy_day[symbol] = today
        elif prev_fast >= prev_slow and fast < slow:
            if self._sell_day.get(symbol) != today:
                vol = self.sell_position_qty(symbol, self.trade_qty)
                if vol > 0:
                    sigs.append(self.sell(price=close, volume=vol, symbol=symbol,
                                          confidence=0.8, reason="死叉卖出", ts=ts))
                    self._sell_day[symbol] = today
        return sigs

    def get_holding_symbols(self) -> List[str]:
        try:
            return list(self._buy_day.keys())
        except Exception:
            return []
`
}

/**
 * 按模板名翻成云端方言代码；不支持的模板返回 null（调用方要明说，不许静默上传）。
 *
 * 目前只翻 sma_cross —— 一句话生成默认就走它，也是"在线模式全流程"最短路径；
 * rsi/boll/macd 的云端信号语义还没在真实云端回测里核过，宁可返回 null。
 */
export function toCloudStrategyCode(params: CloudCodeParams | undefined | null): string | null {
  const tpl = String(params?.template || '').trim().toLowerCase()
  if (tpl !== 'sma_cross') return null
  const fast = clampInt(num(params as CloudCodeParams, 'fast', 5), 2, 200)
  const slow = clampInt(num(params as CloudCodeParams, 'slow', 20), fast + 1, 400)
  return smaCrossCloudCode(fast, slow)
}

/** 云端回测失败是不是"代码方言不对"这一类（用于提示用户先重新转存） */
export function isCloudDialectError(reason: string): boolean {
  if (!reason) return false
  return (
    reason.includes("name 'bt' is not defined") ||
    reason.includes('沙箱禁止导入模块') ||
    reason.includes("No module named 'backtrader'")
  )
}
