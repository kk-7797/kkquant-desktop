# 数据能力矩阵盘点（Phase 0 交付物 3）

生成方式：`python scripts/export_capability_matrix.py`，数据源为
`quant_desk.data.catalog.CAPABILITIES` 与 `quant_desk.data.registry.PROVIDERS` 的真实定义。
机器可读版见同目录 `capability_matrix.json`。

## 结论先行

**原对比分析里"行情统一走 kkdate、扩展靠源码修改、不可插拔"的判断不成立。**
代码里已经有 `Capability` 能力词表（22 项）+ `Provider` 抽象（5 个 provider）+
`DataRegistry.matrix()` 能力×来源矩阵 + 探测状态机。Phase 1 不是从零造 provider 系统，
而是**把单点依赖的能力补成多源可切**。

## 分层统计

| 分层 | 数量 | 含义 | Phase 1 动作 |
|---|---:|---|---|
| multi_source | 3 | 已有 ≥2 来源，可切 | 保持，作为契约样板 |
| single_source | 16 | 单点依赖 | **契约重点**：每类至少补一个备选 provider |
| gap | 3 | 标记「后续」，无实现计划 | 显式展示为缺口，不假装支持 |

## multi_source（已可切源，作为样板）

- `bar.daily`：fqgate / local_store / trader_fallback(已停用)
- `quote.snapshot`：fqgate / trader_fallback(已停用)
- `universe.cn`：fqgate / local_store

注意：其中两个的多源其实依赖已停用的 `trader_fallback`，**实际有效多源只有
`bar.daily`(fqgate+local_store) 和 `universe.cn`(fqgate+local_store)**。
`quote.snapshot` 名义双源、实质单源——Phase 1 契约要先戳破这类"假多源"。

## single_source（16 项，Phase 1 重点）

按来源分组：

- **仅 fqgate/kkdate**（7）：`bar.minute` `depth.l5` `tick.trade` `intraday.1m`
  `corporate.action` `calendar.trading` `universe.cn`(部分)
- **仅 local_store**（5）：`adj.factor` `profile.security` `limit.pool`
- **仅 public_research**（6）：`fundamental.report` `estimate.consensus`
  `valuation.history` `sector.member` `market.breadth` `market.turnover` `news.announcement`

其中 public_research 一组**默认关闭**，且 README 明确"不保证 SLA、字段随来源改版变化、
仅限本机自用不得对外分发"——这组能力天然需要"多源 + 降级"契约，不能只挂一个公共网页接口。

## gap（3 项，显式缺口）

`lhb.detail`（龙虎榜）、`flow.northbound`（北向资金）、`l2.order`（L2 逐单）。
词表用 `phase="后续"` 把它们显式列出来，避免用户误以为"没这能力=这能力不存在"。

## 对 Phase 1 provider 契约的输入

1. **契约粒度按"四类行情"分**（TSP 的做法）：日K / 分钟K / 实时快照 / 复权因子
   分别可切源。对应到本仓库：`bar.daily` 已样板化，`bar.minute` / `quote.snapshot` /
   `adj.factor` 是首批要补的。
2. **戳破假多源**：`trader_fallback` 已停用却仍在 capabilities 里，`matrix()` 会把
   它显示为来源之一。契约要区分"声明的来源"和"实际可用的来源"。
3. **public_research 组加降级链**：默认关闭 + 无 SLA，契约层要支持"未配置/关闭/失败"
   三态，且不能静默回退到别的源（违反"失败显性"）。
4. **保留领域分层**：词表注释里"策略依赖能力 ID 而非网关接口名"的设计是对的，
   provider 契约必须维持这层解耦，不能让策略直接绑死 kkdate。
