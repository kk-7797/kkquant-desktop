"""数据能力词表（Capability Catalog v1）。

策略依赖的是**能力 ID**，不是某个网关的接口名：FQGate 换成别的源、或者本地仓
顶上，策略侧都不用改。词表一经发布不重命名，废弃走 ``deprecated`` 标记（未使用则
直接删，见 KKQ-IMP-DATA-001 第 6 节）。

命名规则：``域.对象[.粒度]``，全小写、点分。``phase`` 表示落地阶段，
``后续`` 表示当前没有实现计划、只用于把缺口显式展示出来（避免用户以为
"没有这个能力"等于"这个能力不存在"）。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = ["Capability", "CAPABILITIES", "CAPABILITY_BY_ID", "get_capability",
           "capability_ids"]


@dataclass(frozen=True)
class Capability:
    id: str
    label: str
    description: str
    grain: tuple[str, ...]
    fields: tuple[str, ...]
    frequency: str
    history_depth_days: int
    adjust_supported: tuple[str, ...]
    pit_required: bool
    latency_class: str          # realtime | delayed | eod | event
    license: str
    phase: str                  # P0 / P1 / P2 / P3 / 后续
    derived: bool = False       # 由本地规则算出，而非外部接口直供

    @property
    def planned(self) -> bool:
        return self.phase == "后续"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "description": self.description,
            "grain": list(self.grain),
            "fields": list(self.fields),
            "frequency": self.frequency,
            "historyDepthDays": self.history_depth_days,
            "adjustSupported": list(self.adjust_supported),
            "pitRequired": self.pit_required,
            "latencyClass": self.latency_class,
            "license": self.license,
            "phase": self.phase,
            "planned": self.planned,
            "derived": self.derived,
        }


_ALL_ADJUST = ("none", "forward", "backward")

# 顺序即界面展示顺序：先行情，再日历/目录，再财务与横截面，最后 L2/资讯。
CAPABILITIES: tuple[Capability, ...] = (
    Capability(
        id="bar.daily", label="日线 OHLCV",
        description="单标的按日的开高低收、成交量与成交额，回测与实盘 tick 的基础输入",
        grain=("symbol", "date"),
        fields=("date", "open", "high", "low", "close", "volume", "amount"),
        frequency="1d", history_depth_days=3650, adjust_supported=_ALL_ADJUST,
        pit_required=False, latency_class="eod", license="local_gateway",
        phase="P0",
    ),
    Capability(
        id="quote.snapshot", label="实时快照",
        description="最新价、昨收、成交量与成交额，用于风控估值与盘中判断",
        grain=("symbol",),
        fields=("price", "prev_close", "volume", "amount"),
        frequency="realtime", history_depth_days=0, adjust_supported=("none",),
        pit_required=False, latency_class="realtime", license="local_gateway",
        phase="P0",
    ),
    Capability(
        id="bar.minute", label="分钟线",
        description="1/5/15/30/60 分钟 K 线，盘中策略与分钟级回测使用",
        grain=("symbol", "time"),
        fields=("time", "open", "high", "low", "close", "volume", "amount"),
        frequency="1m-60m", history_depth_days=120, adjust_supported=_ALL_ADJUST,
        pit_required=False, latency_class="delayed", license="local_gateway",
        phase="P2",
    ),
    Capability(
        id="depth.l5", label="五档盘口",
        description="买卖各五档价量，用于冲击成本估算与盘口型策略",
        grain=("symbol", "time"),
        fields=("bid1_price", "bid1_volume", "ask1_price", "ask1_volume"),
        frequency="realtime", history_depth_days=0, adjust_supported=("none",),
        pit_required=False, latency_class="realtime", license="local_gateway",
        phase="P1",
    ),
    Capability(
        id="tick.trade", label="逐笔成交",
        description="当日逐笔成交明细，用于分钟线聚合与盘口行为研究",
        grain=("symbol", "time"),
        fields=("time", "price", "volume", "direction"),
        frequency="tick", history_depth_days=30, adjust_supported=("none",),
        pit_required=False, latency_class="eod", license="local_gateway",
        phase="P2",
    ),
    Capability(
        id="intraday.1m", label="当日分时",
        description="当日 1 分钟价格与均价曲线，用于分时形态与均价偏离判断",
        grain=("symbol", "time"),
        fields=("time", "price", "avg_price", "volume"),
        frequency="1m", history_depth_days=1, adjust_supported=("none",),
        pit_required=False, latency_class="delayed", license="local_gateway",
        phase="P2",
    ),
    Capability(
        id="adj.factor", label="复权因子",
        description="由除权除息数据派生的累计复权因子，保证跨除权日回测连续",
        grain=("symbol", "date"),
        fields=("factor", "dividend", "split"),
        frequency="1d", history_depth_days=3650,
        adjust_supported=("none", "forward", "backward"),
        pit_required=True, latency_class="eod", license="derived",
        phase="P2", derived=True,
    ),
    Capability(
        id="corporate.action", label="除权除息",
        description="分红送转与除权日，复权因子与停牌判断的上游",
        grain=("symbol", "date"),
        fields=("ex_date", "cash_div", "split_ratio"),
        frequency="event", history_depth_days=3650, adjust_supported=("none",),
        pit_required=False, latency_class="event", license="local_gateway",
        phase="P1",
    ),
    Capability(
        id="calendar.trading", label="交易日历",
        description="市场开闭市日期，缺口判定与 T+N 结算的基础",
        grain=("market", "date"),
        fields=("date", "is_open"),
        frequency="1d", history_depth_days=3650, adjust_supported=("none",),
        pit_required=False, latency_class="eod", license="local_gateway",
        phase="P1",
    ),
    Capability(
        id="universe.cn", label="A 股证券目录",
        description="沪深京证券代码与名称，选股入口与标的合法性校验",
        grain=("market", "symbol"),
        fields=("symbol", "market", "code", "name"),
        frequency="1d", history_depth_days=0, adjust_supported=("none",),
        pit_required=False, latency_class="eod", license="local_gateway",
        phase="P1",
    ),
    Capability(
        id="profile.security", label="证券画像",
        description="板块归属、ST 标记、每手股数与涨跌幅限制，由目录与代码规则派生",
        grain=("symbol",),
        fields=("board", "is_st", "lot_size", "limit_pct"),
        frequency="1d", history_depth_days=0, adjust_supported=("none",),
        pit_required=True, latency_class="eod", license="derived",
        phase="P2", derived=True,
    ),
    Capability(
        id="limit.pool", label="涨停/跌停池",
        description="涨停、跌停、炸板与连板天数，由日线 + 昨收 + 涨跌幅限制派生",
        grain=("market", "date", "symbol"),
        fields=("limit_type", "streak", "broken"),
        frequency="1d", history_depth_days=3650, adjust_supported=("none",),
        pit_required=False, latency_class="eod", license="derived",
        phase="P3", derived=True,
    ),
    Capability(
        id="fundamental.report", label="财务报表",
        description=("营收、净利润、ROE、负债率与发布时点（PIT）；可由本地文件导入，"
                     "或经 kkdate 读取扶摇报表/指标，或开启公共研究源后按需抓取"),
        grain=("symbol", "report_period"),
        fields=("revenue", "net_profit", "roe", "debt_ratio",
                "revenue_yoy", "profit_yoy", "eps", "published_at"),
        frequency="quarterly", history_depth_days=3650, adjust_supported=("none",),
        pit_required=True, latency_class="eod", license="third_party",
        phase="P2",
    ),
    Capability(
        id="estimate.consensus", label="一致预期",
        description="机构评级分布、未来三年 EPS 预期与目标价区间；公共源按需抓取",
        grain=("symbol", "fiscal_year"),
        fields=("orgs", "buy", "add", "neutral", "reduce",
                "eps", "target_min", "target_max"),
        frequency="monthly", history_depth_days=365, adjust_supported=("none",),
        pit_required=True, latency_class="eod", license="third_party",
        phase="P2",
    ),
    Capability(
        id="valuation.history", label="估值历史",
        description=("估值数据，用于估值分位与历史对照；可由公共研究源按需抓取历史，"
                     "或经 kkdate 读取扶摇最新估值快照（PE/PB/PS/PCF，非历史序列）"),
        grain=("symbol", "date"),
        fields=("pe_ttm", "pe_lyr", "pb", "ps", "close", "market_cap"),
        frequency="1d", history_depth_days=1825, adjust_supported=("none",),
        pit_required=False, latency_class="eod", license="third_party",
        phase="P2",
    ),
    Capability(
        id="sector.member", label="板块/概念成分",
        description=("板块与成分股及权重，横截面与板块强弱策略的前提；"
                     "行业目录与成分可由公共源按板块抓取，或经 kkdate 读取同花顺指数目录/成分"
                     "（仅当日快照、无权重，运行时尚未投递）"),
        grain=("sector", "date", "symbol"),
        fields=("sector_id", "symbol", "weight"),
        frequency="1d", history_depth_days=1825, adjust_supported=("none",),
        pit_required=True, latency_class="eod", license="third_party",
        phase="P2",
    ),
    Capability(
        id="market.breadth", label="涨跌分布",
        description=("全市场按涨跌幅分档的家数（含涨停/跌停），用于看当日市场宽度；"
                     "只给家数、没有成分，公共源按需抓取，仅展示、不投递策略"),
        grain=("market", "date"),
        fields=("up", "down", "flat", "limit_up", "limit_down"),
        frequency="realtime", history_depth_days=0, adjust_supported=("none",),
        pit_required=False, latency_class="intraday", license="third_party",
        phase="P2",
    ),
    Capability(
        id="market.turnover", label="成交额榜",
        description=("按成交额降序的个股榜单（新浪 hs_a 节点），用于看资金集中在哪里；"
                     "来源不给交易日期，不能与自选股快照拼接使用；仅展示、不投递策略"),
        grain=("market", "date", "symbol"),
        fields=("symbol", "name", "price", "change_pct", "amount", "turnover_rate"),
        frequency="realtime", history_depth_days=0, adjust_supported=("none",),
        pit_required=False, latency_class="intraday", license="third_party",
        phase="P2",
    ),
    Capability(
        id="lhb.detail", label="龙虎榜",
        description=("营业部买卖席位与上榜原因，事件型策略使用；"
                     "同花顺股票维度龙虎榜榜单不冒充本能力（字段无席位），仍保持后续占位"),
        grain=("symbol", "date"),
        fields=("seat", "buy", "sell", "reason"),
        frequency="1d", history_depth_days=1825, adjust_supported=("none",),
        pit_required=False, latency_class="eod", license="third_party",
        phase="后续",
    ),
    Capability(
        id="flow.northbound", label="北向资金",
        description="陆股通净买入与持股比例，资金面因子使用",
        grain=("market", "date"),
        fields=("net_buy", "hold_ratio"),
        frequency="1d", history_depth_days=1825, adjust_supported=("none",),
        pit_required=False, latency_class="eod", license="third_party",
        phase="后续",
    ),
    Capability(
        id="l2.order", label="L2 逐笔委托",
        description="逐笔委托队列，盘口微观结构策略使用；需要商业行情授权",
        grain=("symbol", "time"),
        fields=("order_type", "price", "volume"),
        frequency="tick", history_depth_days=30, adjust_supported=("none",),
        pit_required=False, latency_class="realtime", license="commercial",
        phase="后续",
    ),
    Capability(
        id="news.announcement", label="公告/新闻",
        description="交易所公告与新闻，事件驱动与风控排雷使用；公共源按需抓取",
        grain=("symbol", "time"),
        fields=("title", "time", "type"),
        frequency="event", history_depth_days=1825, adjust_supported=("none",),
        pit_required=True, latency_class="event", license="third_party",
        phase="P2",
    ),
)

CAPABILITY_BY_ID: dict[str, Capability] = {cap.id: cap for cap in CAPABILITIES}


def get_capability(capability_id: str) -> Capability | None:
    return CAPABILITY_BY_ID.get(capability_id)


def capability_ids() -> tuple[str, ...]:
    return tuple(cap.id for cap in CAPABILITIES)
