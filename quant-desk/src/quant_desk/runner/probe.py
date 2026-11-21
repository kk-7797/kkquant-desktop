"""持久策略实例：逐 bar 驱动 backtrader，捕获同一根 bar 上的买卖意图。

与旧实现的区别
--------------
旧实现每个 tick 都用 200 根 K 线重建一次策略，只取「最后一根 bar 上
Completed 的订单」。因为 backtrader 默认在下一根 bar 开盘撮合，这会让
信号天然滞后一根 bar，而且策略看不到持仓与成交。

这里改成**一个 run×标的一个常驻实例**：
- 首轮把历史 bar 作为预热灌入（预热期不真正下单），随后只把新 bar
  推给同一个策略实例；
- 在 ``buy/sell/close`` 被调用的当下记录意图，不再等下一根 bar 成交；
- broker 用 ``cheat-on-close`` 模拟成交，让 ``self.position`` /
  ``self.broker.getcash()`` 在策略内部保持连续。

它仍然是「信号侧」：真实下单由 RunManager 经过风控后再发往通道。
"""
from __future__ import annotations

import datetime as _dt
import logging
import queue
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from ..backtest.engine import _load_bt

__all__ = [
    "StrategyRuntime",
    "StrategyRuntimeError",
    "SignalProbeError",
    "TradeIntent",
]

logger = logging.getLogger(__name__)

# 单次 push 等待策略处理完成的超时（秒）。策略在 next() 里做重活时应自行控制。
_PUSH_TIMEOUT_SEC = 15.0
# 停止时等待策略线程退出的超时（秒）
_STOP_TIMEOUT_SEC = 5.0


class SignalProbeError(RuntimeError):
    """信号探测失败（依赖缺失 / K 线异常 / 策略代码执行报错）。"""


# 兼容旧命名：新代码统一用 StrategyRuntimeError
StrategyRuntimeError = SignalProbeError


@dataclass
class TradeIntent:
    """策略在某一根 bar 上表达的买卖意图。"""

    side: str                 # buy | sell
    date: str                 # 对应 K 线日期（YYY-MM-DD）
    price: float              # 该 bar 收盘价
    size: int | None = None   # 策略请求数量；None = 由执行层按资金计算
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "side": self.side,
            "date": self.date,
            "price": self.price,
            "size": self.size,
            "reason": self.reason,
        }


@dataclass
class _Batch:
    """一次 push 的 bar 批次；done 在最后一根 bar 处理完后置位。"""

    bars: list[dict[str, Any]]
    live: bool
    done: threading.Event | None = None
    intents: list[TradeIntent] = field(default_factory=list)


class StrategyRuntime:
    """一个策略实例的常驻运行时。"""

    def __init__(
        self,
        factory: Callable[..., Any],
        *,
        symbol: str = "",
        initial_cash: float = 1_000_000.0,
        position_qty: int = 0,
        position_price: float = 0.0,
        commission: float = 0.0003,
    ) -> None:
        self._factory = factory
        self.symbol = symbol
        self.initial_cash = float(initial_cash)
        self.position_qty = int(position_qty or 0)
        self.position_price = float(position_price or 0.0)
        self.commission = float(commission)

        self._bt: Any = None
        self._cerebro: Any = None
        self._feed: Any = None
        self._data: Any = None

        self._thread: threading.Thread | None = None
        self._started = False
        self._stopped = False
        self._error: BaseException | None = None

        self._last_date = ""
        self._current_batch: _Batch | None = None
        # 用于策略线程异常时唤醒等待方
        self._pending_batch: _Batch | None = None
        self._accept_orders = False

    # --- 对外 ---------------------------------------------------------------

    @property
    def error(self) -> BaseException | None:
        return self._error

    @property
    def last_date(self) -> str:
        return self._last_date

    def push(self, klines: list[dict[str, Any]],
             *, timeout: float = _PUSH_TIMEOUT_SEC) -> list[TradeIntent]:
        """推入最新 K 线，返回本次新增 bar 上产生的买卖意图。

        首轮调用会建立实例并预热；后续调用只处理日期严格更新的 bar，
        同一根未收盘 bar 的多次更新不会重复触发信号。
        """
        if self._error is not None:
            raise SignalProbeError(f"策略实例已失效：{self._error}")
        if self._stopped:
            raise SignalProbeError("策略实例已停止")

        bars = _normalize_bars(klines)
        if not bars:
            raise SignalProbeError("K 线数据为空，无法生成信号")

        if not self._started:
            if len(bars) < 2:
                raise SignalProbeError("K 线数据不足（<2 根），无法生成信号")
            return self._start(bars, timeout=timeout)

        fresh = [b for b in bars if b["date"] > self._last_date]
        if not fresh:
            return []
        # 跨了多根 bar（暂停/离线多日）：只有最新一根算实时信号，
        # 其余先补进实例当历史，避免把几天的信号一次性全部补单。
        if len(fresh) > 1:
            self._enqueue(_Batch(bars=fresh[:-1], live=False))
        batch = _Batch(bars=[fresh[-1]], live=True, done=threading.Event())
        self._last_date = fresh[-1]["date"]
        self._enqueue(batch)
        return self._wait(batch, timeout)

    def stop(self) -> None:
        """停止策略线程；重复调用安全。"""
        if self._stopped:
            return
        self._stopped = True
        if self._thread is not None and self._thread.is_alive():
            if self._feed is not None:
                self._feed.put(None)
            self._thread.join(timeout=_STOP_TIMEOUT_SEC)
            if self._thread.is_alive():
                logger.warning("策略线程未在 %.0fs 内退出 symbol=%s",
                               _STOP_TIMEOUT_SEC, self.symbol)

    # --- 首轮与线程 ---------------------------------------------------------

    def _start(self, bars: list[dict[str, Any]], *,
               timeout: float) -> list[TradeIntent]:
        bt, _ = _load_bt()
        self._bt = bt

        feed = _LiveFeed(bt, on_batch=self._set_batch, symbol=self.symbol)
        cerebro = bt.Cerebro(stdstats=False, maxcpus=1)
        data = cerebro.adddata(feed, name=self.symbol or "DATA")
        cerebro.addstrategy(self._build_strategy(bt))
        broker = cerebro.getbroker()
        broker.setcash(self.initial_cash)
        broker.setcommission(commission=self.commission)
        # 让 self.position / getcash 在同一根 bar 内保持连续；真实成交仍走通道。
        broker.set_coc(True)

        self._feed = feed
        self._data = data
        self._cerebro = cerebro

        warmup = _Batch(bars=bars[:-1], live=False)
        first_live = _Batch(bars=[bars[-1]], live=True,
                            done=threading.Event())
        if warmup.bars:
            feed.put(warmup)
        feed.put(first_live)
        self._last_date = bars[-1]["date"]
        self._pending_batch = first_live

        self._thread = threading.Thread(
            target=self._run, name=f"strategy-runtime-{self.symbol or 'x'}",
            daemon=True)
        self._started = True
        self._thread.start()
        return self._wait(first_live, timeout)

    def _run(self) -> None:
        try:
            self._cerebro.run(runonce=False, preload=False, stdstats=False)
        except BaseException as exc:  # noqa: BLE001 - 必须把异常带回主线程
            self._error = exc
            logger.warning("策略运行时异常 symbol=%s：%s", self.symbol, exc)
        finally:
            self._stopped = True
            pending = self._pending_batch or self._current_batch
            if pending is not None and pending.done is not None:
                pending.done.set()

    def _enqueue(self, batch: _Batch) -> None:
        if self._error is not None:
            raise SignalProbeError(f"策略实例已失效：{self._error}")
        self._pending_batch = batch
        if self._feed is not None:
            self._feed.put(batch)

    def _wait(self, batch: _Batch, timeout: float) -> list[TradeIntent]:
        if batch.done is None:
            return []
        if not batch.done.wait(timeout):
            raise SignalProbeError(
                f"策略处理超时（{timeout:.0f}s）：symbol={self.symbol}")
        if self._error is not None:
            raise SignalProbeError(f"策略执行失败：{self._error}")
        return list(batch.intents)

    def _set_batch(self, batch: _Batch | None) -> None:
        self._current_batch = batch

    # --- 策略包装 -----------------------------------------------------------

    def _build_strategy(self, bt: Any) -> type:
        base = self._factory(bt)
        runtime = self

        class _Wrapped(base):  # type: ignore[misc,valid-type]
            """在用户策略外面记录同 bar 的买卖意图。"""

            def start(self) -> None:
                super().start()
                # broker.start() 会重置持仓，注入真实持仓必须放在这里
                runtime._seed_broker(self)

            def next(self) -> None:
                batch = runtime._current_batch
                runtime._accept_orders = bool(batch and batch.live)
                try:
                    super().next()
                except BaseException as exc:  # noqa: BLE001
                    runtime._error = exc
                    if batch is not None and batch.done is not None:
                        batch.done.set()
                    raise
                finally:
                    runtime._accept_orders = False
                    if batch is not None and batch.done is not None \
                            and bool(self.data.batchlast[0]):
                        batch.done.set()

            def buy(self, *args: Any, **kwargs: Any) -> Any:
                if not runtime._accept_orders:
                    return None
                runtime._record_intent("buy", self, _order_size(args, kwargs))
                return super().buy(*args, **kwargs)

            def sell(self, *args: Any, **kwargs: Any) -> Any:
                if not runtime._accept_orders:
                    return None
                runtime._record_intent("sell", self, _order_size(args, kwargs))
                return super().sell(*args, **kwargs)

        _Wrapped.__name__ = f"Persistent{getattr(base, '__name__', 'Strategy')}"
        return _Wrapped

    def _seed_broker(self, strategy: Any) -> None:
        """把 run 的真实持仓注入 broker，让 self.position 与账户一致。"""
        if self.position_qty <= 0:
            return
        try:
            pos = strategy.broker.getposition(strategy.data)
            pos.size = float(self.position_qty)
            pos.price = float(self.position_price or 0.0)
        except Exception as exc:  # noqa: BLE001 - 注入失败不应阻断策略
            logger.debug("注入持仓失败 symbol=%s：%s", self.symbol, exc)

    def _record_intent(self, side: str, strategy: Any,
                       size: Any) -> None:
        batch = self._current_batch
        if batch is None:
            return
        try:
            date = strategy.data.datetime.date(0).isoformat()
            price = float(strategy.data.close[0] or 0.0)
        except Exception:  # noqa: BLE001 - 记录失败不改变策略语义
            return
        try:
            qty = int(size) if size is not None else None
        except (TypeError, ValueError):
            qty = None
        if qty is not None and qty <= 0:
            return
        batch.intents.append(TradeIntent(
            side=side, date=date, price=price, size=qty))


class _LiveFeed:
    """惰性构造的 backtrader 实时数据源（在 _new_feed 中绑定 bt 类型）。"""

    def __new__(cls, bt: Any, *, on_batch: Callable[[_Batch | None], None],
                symbol: str = "") -> Any:
        class LiveFeed(bt.DataBase):
            lines = ("islive", "batchlast")
            params = (
                ("timeframe", bt.TimeFrame.Days),
                ("compression", 1),
            )

            def __init__(self) -> None:
                super().__init__()
                self._q: queue.Queue = queue.Queue()
                self._batch: _Batch | None = None
                self._idx = 0
                self._on_batch = on_batch
                self._symbol = symbol

            def put(self, batch: _Batch | None) -> None:
                self._q.put(batch)

            def _load(self) -> bool:
                if self._batch is None or self._idx >= len(self._batch.bars):
                    # 上一批的最后一根已经过完 next()（否则不会来取下一根）；
                    # 即使策略因 minperiod 没调用 next()，也要释放等待方。
                    if self._batch is not None and self._batch.done is not None:
                        self._batch.done.set()
                    batch = self._q.get()
                    if batch is None:
                        return False
                    self._batch = batch
                    self._idx = 0
                    self._on_batch(batch)
                bar = self._batch.bars[self._idx]
                self._idx += 1
                day = _parse_date(bar.get("date"))
                if day is None:
                    return False
                self.lines.datetime[0] = bt.date2num(day)
                self.lines.open[0] = float(bar.get("open") or bar.get("close") or 0)
                self.lines.high[0] = float(bar.get("high") or bar.get("close") or 0)
                self.lines.low[0] = float(bar.get("low") or bar.get("close") or 0)
                self.lines.close[0] = float(bar.get("close") or 0)
                self.lines.volume[0] = float(bar.get("volume") or 0)
                self.lines.openinterest[0] = 0.0
                self.lines.islive[0] = 1.0 if self._batch.live else 0.0
                self.lines.batchlast[0] = (
                    1.0 if self._idx >= len(self._batch.bars) else 0.0)
                return True

        return LiveFeed()


def _order_size(args: tuple, kwargs: dict) -> Any:
    """兼容 ``buy(size=...)`` 与 ``buy(data, size)`` 两种调用写法。"""
    if "size" in kwargs:
        return kwargs.get("size")
    if len(args) >= 2:
        return args[1]
    return None


def _parse_date(value: Any) -> _dt.date | None:
    text = str(value or "").strip()[:10]
    if not text:
        return None
    try:
        return _dt.date.fromisoformat(text)
    except ValueError:
        return None


def _normalize_bars(klines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """清洗 K 线并按日期升序去重（同日保留最后一条）。"""
    by_date: dict[str, dict[str, Any]] = {}
    for row in klines or []:
        if not isinstance(row, dict):
            continue
        day = _parse_date(row.get("date") or row.get("day")
                          or row.get("time") or row.get("datetime"))
        if day is None:
            continue
        try:
            close = float(row.get("close") or 0)
        except (TypeError, ValueError):
            continue
        if close <= 0:
            continue
        cleaned = dict(row)
        cleaned["date"] = day.isoformat()
        cleaned["close"] = close
        by_date[cleaned["date"]] = cleaned
    return [by_date[key] for key in sorted(by_date)]
