# 数据能力层使用说明

编号：KKQ-IMP-DATA-001 配套文档  
适用版本：schema v17（P0 / P1 / P2a / P2b / P3a / P3b）

数据能力层解决的是「策略到底缺什么数据、本机到底有什么数据」这两个问题。
它不改变策略代码，也不把某一个行情网关的接口名写进策略，而是用一张能力
词表把来源、缺口、降级和派生规则统一说清楚。

---

## 1. 能力词表

能力 ID 一经发布不重命名。`phase` 是落地阶段，`后续` 只表示「知道缺，
暂时没有实现计划」，不是「这个能力不存在」。

| 能力 ID | 名称 | 粒度 | 阶段 | 当前状态 |
| --- | --- | --- | --- | --- |
| `bar.daily` | 日线 OHLCV | 标的 + 日期 | P0 | kkdate / 本地仓可用 |
| `quote.snapshot` | 实时快照 | 标的 | P0 | kkdate 可用 |
| `bar.minute` | 分钟线 | 标的 + 时间 | P2 | kkdate 可用 |
| `depth.l5` | 五档盘口 | 标的 + 时间 | P1 | kkdate 快照五档派生 |
| `tick.trade` | 逐笔成交 | 标的 + 时间 | P2 | kkdate 暂不提供 |
| `intraday.1m` | 当日分时 | 标的 + 时间 | P2 | kkdate 1 分钟线派生 |
| `adj.factor` | 复权因子 | 标的 + 日期 | P2 | 规则已备，未接运行时 |
| `corporate.action` | 除权除息 | 标的 + 日期 | P1 | kkdate 暂不提供 |
| `calendar.trading` | 交易日历 | 市场 + 日期 | P1 | kkdate 暂不提供 |
| `universe.cn` | A 股证券目录 | 市场 + 标的 | P1 | kkdate 暂不提供；可文件导入；P4a/P4b 回测与模拟/实盘均可投递 |
| `profile.security` | 证券画像 | 标的 | P2 | P3a 可派生；P3b 可投递 |
| `limit.pool` | 涨停 / 跌停池 | 市场 + 日期 + 标的 | P3 | P3a 可派生；P3b 可投递 |
| `fundamental.report` | 财务报表 | 标的 + 报告期 | P2 | 可 CSV/Parquet 导入；公共源（默认关闭）可抓 |
| `sector.member` | 板块 / 概念成分 | 板块 + 日期 + 标的 | 后续 | 可 CSV/Parquet 导入 |
| `lhb.detail` | 龙虎榜 | 标的 + 日期 | 后续 | 无来源 |
| `flow.northbound` | 北向资金 | 市场 + 日期 | 后续 | 无来源 |
| `l2.order` | L2 逐笔委托 | 标的 + 时间 | 后续 | 需商业授权 |
| `estimate.consensus` | 机构一致预期 | 标的 + 年度 | P2 | 公共源（默认关闭）可抓 |
| `valuation.history` | 估值历史 | 标的 + 交易日 | P2 | 公共源（默认关闭）可抓 |
| `news.announcement` | 公告 / 新闻 | 标的 + 时间 | P2 | 公共源（默认关闭）可抓公告索引 |

「规划」不等于「缺失」：界面会显示为灰色占位；「无数据」才是来源在、但
当前取不到。

---

## 2. 来源与优先级

| Provider | 类型 | 声明能力 | 优先级（live / backtest / research） |
| --- | --- | --- | --- |
| `fqgate` | 本机网关 | 9 项行情/日历/目录 | 10 / 20 / 10 |
| `trader_fallback` | 受控端兜底 | `quote.snapshot`、`bar.daily` | 90 / 999 / 90 |
| `local_store` | 本地仓 | `bar.daily`、`limit.pool`、`profile.security`（按真实覆盖动态亮） | 0 / 5 / 5 |
| `file_import` | 文件导入 | 当前导入后不点亮能力 | 50 / 10 / 20 |
| `public_research` | 公共研究源（默认关闭） | `fundamental.report`、`estimate.consensus`、`valuation.history`、`news.announcement` | — / — / 30 |

`local_store` 的「可用」不是声明的，而是按实际数据动态判断：`bar.daily`
看 `bar_daily` 的标的数；`limit.pool` / `profile.security` 看
`data_derived` 的行数。空仓或尚未派生显示「无数据」，不显示「可用」。

---

## 3. 策略数据契约

策略 manifest 描述「必需 / 可选能力、历史根数、复权口径、对齐时刻、
是否横截面、是否 PIT、标的池」。没有 manifest 的存量策略自动推断为
`required=["bar.daily"]`，跑出来的结果逐位不变。

门禁错误码：

| 错误码 | 含义 |
| --- | --- |
| `DATA_REQUIRED_MISSING` | 必需能力当前没有可用来源 |
| `DATA_OPTIONAL_MISSING` | 可选能力缺失，结果可能降级 |
| `DATA_RUNTIME_UNSUPPORTED` | 来源有，但运行时还投递不到策略 |
| `DATA_PIT_UNAVAILABLE` | 要求历史时点版本，当前来源做不到 |
| `DATA_SAMPLE_FALLBACK` | 回测取不到实时日线，走了样例/缓存 |
| `DATA_RANGE_INSUFFICIENT` | 历史根数超过运行窗口上限 2000 |
| `DATA_ADJUST_UNVERIFIED` | 请求复权口径，但来源口径未验证 |
| `DATA_INCONSISTENT` | 本地缓存与来源在抽样日不一致（已记事件，结果数字不可信） |
| `DATA_GATE_BLOCKED` | 门禁开启且存在必需错误 |

门禁默认关闭（`QD_DATA_GATE=0`），关闭时仍返回完整体检结果，只提示不拦截。
开关有两个入口，**环境变量优先**：`QD_DATA_GATE=1`，或在设置页写
`data.gate=1`（本机持久化，重启后由引擎回读生效，见 §4.4）。

早期文档里的 `DATA_LOOKAHEAD`、`DATA_GAP`、`DATA_ADJUST_MISMATCH` 当前实现
**没有对应拒绝分支**，不要按这三个码做前端判断：
- 缺口用 `data_gap.reason` 区分（`history_shortfall` / `calendar_gap`），事件走
  `/api/data/quality/events`，不进 manifest 门禁；
- 复权口径不一致由 `DATA_ADJUST_UNVERIFIED` 提示，真正对不上样本会记
  `inconsistent` 质量事件并在门禁里升级为 `DATA_INCONSISTENT`；
- 未来函数检测尚未实现（回测仍按标的自身 K 线切片，不暴露未来行）。

---

## 4. 本地仓与文件导入

### 4.1 本地日线仓

- 表：`bar_daily`，主键 `(symbol, date, adjust)`，复权口径不混存；
- 符号统一成 `USHA600519` / `USZA300750` / `XBEI...`；
- 回测优先读本地，够数就零网络；网关成功回测写穿本地；
- 实盘/模拟不回退缓存，避免拿旧价出信号；
- 断网回测：网关失败且本地有货才降级，并写 `history_shortfall` 缺口与
  `degraded` 质量事件；
- 区间缺口与历史长度不足分开判：用本机日历（已缓存标的日期并集）逐日比对，
  「日历上有、这只票没有」记 `calendar_gap:missing=N` 并写 `gap` 质量事件，
  避免把停牌/漏导当成"缓存还没回溯那么远"。

### 4.2 文件导入

支持 CSV / TXT / Parquet，四类能力：

| 能力 | 必填字段 | 常用可选字段 |
| --- | --- | --- |
| `fundamental.report` | `symbol`、`report_period` | `announce_date`、`revenue`、`net_profit`、`roe`、`debt_ratio` |
| `sector.member` | `symbol`、`sector` | `as_of`、`weight` |
| `limit.pool` | `symbol`、`as_of` | `limit_type`、`streak`、`broken` |
| `universe.cn` | `symbol` | `name`、`market`、`code` |
| `adj.factor` | `symbol`、`as_of` | `pre_close`、`cash_div`、`split_ratio` |

中文列名会自动映射（证券代码 / 报告期 / 营业收入 / 净利润 / ROE /
资产负债率 / 板块 / 行业 / 日期 / 权重 / 连板天数 / 炸板 / 名称 / 市场 /
代码 / 除权前收盘价 / 每股现金分红 / 送转比例等）。导入预览只读，确认导入后
原文件复制到 `<data_dir>/imports/<dataset-id>.csv`，解析行进 `data_record`。

Parquet 需要 `pyarrow`；运行时包已按 `quant-desk[backtest,parquet,ai,risk]` 安装（全部功能组随客户端离线安装，不需要联网）。

### 4.4 数据层开关与历史保留

| 键 | 默认 | 作用 |
| --- | --- | --- |
| `data.gate` | `0` | 契约门禁开关；等价于 `QD_DATA_GATE`，env 显式设置时 env 优先 |
| `data.probe.auto` | `1` | 启动预热探测；等价于 `QD_DATA_PROBE_AUTO` |

两个键都走 `/api/local/settings` 的白名单，保存后**当次请求生效**，重启时由
lifespan 回读本机缓存恢复；`data.probe.auto` 只在启动时读一次。

历史保留（每次启动清一次，也可手动触发）：

| 表 | 保留 | 入口 |
| --- | --- | --- |
| `data_probe_run` | 30 天 | `POST /api/local/ops/purge-data-history` |
| `data_quality_event` | 90 天 | 同上（`probe_days` / `quality_days` 可覆盖） |

清理只删超期行，不影响能力矩阵（读每能力最新一次探测）与缺口/质量结论；
体检 `GET /api/local/ops/report` 的 `checks` 里 `data_history` 会在超期未清时给 warn。

---

## 5. P3a 派生规则

派生结果落 `data_derived`，主键
`(capability_id, symbol, as_of, rule_version)`。规则版本当前为
`cn-limit-1`，升级规则不会覆盖旧结果。

### 5.1 证券画像 `profile.security`

| 板块 | 代码特征 | 涨跌幅 | 每手股数 |
| --- | --- | --- | --- |
| 沪市主板 | `600/601/603/605` | 10% | 100 |
| 深市主板 | `000/001/002/003` | 10% | 100 |
| 科创板 | `688/689` | 20% | 200 |
| 创业板 | `300/301` | 20% | 100 |
| 北交所 | `4/8` 开头、`920` | 30% | 100 |
| B 股 | `900/200` | 10% | 100 |

- 主板 ST：5%；创业板 / 科创板 ST 仍是 20%；北交所 ST 仍是 30%。
- 新股：科创板 / 创业板 / 北交所上市前 5 个交易日无涨跌幅；主板上市首日
  44%，次日起 10%。
- **PIT 限制**：只有显式传入 `is_st` 且带 `as_of` 才标记 `pitOk=True`。
  从名称里看到 ST 只代表当前快照，不能当历史时点数据。

### 5.2 涨停 / 跌停池 `limit.pool`

涨跌停价：

\[
limitUp = roundHalfUp(preClose \times (1 + limitPct),\ 0.01)
\]

\[
limitDown = roundHalfUp(preClose \times (1 - limitPct),\ 0.01)
\]

- 昨收优先取行内 `pre_close`，其次取上一根日线收盘；都没有就是 `unknown`，
  不拿当日开盘价代替；
- 除权日必须用除权后的昨收，否则涨跌停价会错，当前不会自动修正；
- 价格比较留半个 tick（0.005）浮点误差。

状态：

| `limitType` | 含义 |
| --- | --- |
| `up` | 收盘封涨停 |
| `down` | 收盘封跌停 |
| `broken_up` | 盘中触及涨停、收盘未封住（炸板） |
| `broken_down` | 盘中触及跌停、收盘未封住 |
| `none` | 未触板 |
| `suspended` | 成交量为 0，按停牌处理 |
| `unknown` | 板块/昨收缺失，拒绝硬算 |

封板形态 `sealType`：

- `one_word`：一字板，开高低收全在涨停价；
- `t_shape`：T 字板，开盘涨停、盘中打开、收盘回封；
- `resealed`：回封板，**仅分时数据能确认时输出**；当前日线规则不会输出该值；
- `normal`：收盘封板，但日线无法证明一字/T 字/回封（常见换手板），同时附警告「日线无法确认盘中是否开板，换手涨停/回封需分时数据」。`broken_up/down` 是盘中触板但收盘未封住，与此不同。

连板与首板：

- `streak`：截至当日的连续涨停天数，炸板/跌停/未触板都清零；
- `firstBoard`：`streak == 1` 且前一天有 K 线时为 `true`；
- **第一根 K 线的 `firstBoard` 为 `null`**：不知道前一天是不是涨停，不猜。

### 5.3 复权因子 `adj.factor`

对每个除权事件：

\[
factor = \frac{preClose - cashDiv}{preClose \times (1 + splitRatio)}
\]

因子按事件日期累乘。缺 `pre_close`、现金分红为负、送转比例小于等于 -100%
的行标 `valid=false`，不参与累乘。

落库与查看：

1. 先导入除权除息文件（能力选 `adj.factor`，字段见 §4.2）；
2. `POST /api/data/derive`，`capability=adj.factor`，把累计因子写进
   `adj_factor(symbol, date, factor, source)`（按 `symbol+date` 幂等）；
3. 能力矩阵的 `local_store` 行据表内实际行数显示「可用 / 无数据」，
   汇总里计入 `adj.factor`（未导入时是 `empty`，不再是 `planned`）；
4. 派生结果同时回显 `written` 与 `missing`（事件全不合法、算不出因子的标的）。

### 5.4 运行时投递（P3b）

`limit.pool` 与 `profile.security` 不再只是「存得下」，而是按日展开成
backtrader 数据线，策略可直接读取：

| 数据线 | 含义 | 缺数据 |
| --- | --- | --- |
| `self.data.limit_up` | 当日收盘涨停 = 1，否则 0 | NaN |
| `self.data.limit_down` | 当日收盘跌停 = 1，否则 0 | NaN |
| `self.data.limit_streak` | 连续涨停天数 | NaN |
| `self.data.first_board` | 首板 = 1，非首板 = 0 | 未知为 NaN |
| `self.data.limit_broken` | 盘中触板未封住 = 1 | NaN |
| `self.data.limit_pct` | 证券画像的涨跌幅上限 | NaN |
| `self.data.lot_size` | 每手股数 | NaN |

规则：

- manifest 的 `required` / `optional` 里有对应能力才投递；没声明就不会多查；
- **NaN 不是 0**：0 表示「确认不是涨停」，NaN 表示「没算过/没覆盖」；
  `unknown`、`suspended` 和空 payload 一律整组 NaN，不冒充 0。每手股数为 0
  也按 NaN 处理（派生层用它表示板块未知、算不出来）。
- 必需能力在最新交易日缺派生结果时，回测和运行实例都直接拒绝，避免拿旧
  池子做今天的决策；历史日期缺结果按 NaN 投递，并在 quality 里记覆盖缺口；
- 画像按最新快照铺到窗口内每根 K 线。`pitOk=False` 的画像不能用于
  `pointInTime=true` 的策略（门禁仍会拦）。
- 设置页生成涨停池/画像后会立即重拉能力矩阵：`data_derived` 有行就从
  「无数据」变「可用」，不必手动刷新。

**边界**：单标的投递的仍是「当前标的的逐日标量」，不是全市场横截面池。
横截面 `crossSection=true` 走 5.6 节，回测与模拟/实盘都按标的池展开多条
data feed；模拟/实盘仍是每个标的分开下单，不做组合级资金分配。

### 5.5 增量派生、自动触发与查询缓存

- `/api/data/derive` 支持 `incremental=true`：`limit.pool` 只写每个标的最新
  派生日期之后的新行，响应里的 `written` / `skipped` 分别表示新写与跳过；
  首次派生仍是全量。`profile.security` 不按增量跳过，用户主动刷新画像时
  仍覆盖同一天快照。
- `/api/data/store/sync` 默认 `auto_derive=true`：日线同步成功后自动对成功
  标的做一次增量涨停池派生，响应多一个 `derive` 字段
  （`ok` / `written` / `skipped` / `asOf` / `symbols`）。派生失败只回
  `derive.ok=false`，不会把一次成功的日线同步标成失败。
- `DataStore.derived_rows` 增加 `since` 窗口参数，投递器按回测窗口起始日
  取数；同一天存在多个规则版本时按 `createdAt` 取最新，不再依赖查询顺序。
  派生行有 5 秒内存缓存（最多 256 条，命中返回深拷贝），任何
  `upsert_derived` 后整体失效。
- 策略开发页按每份策略的 `required` 能力汇总缺数据红标（`empty` /
  `timeout` / `error` 也算缺），对涨停池/画像缺口可直接一键增量生成；
  生成后刷新能力矩阵并逐份重跑 `checkStrategyData`，仍缺的只报名字，
  不谎报“已全部修复”。

### 5.6 横截面回测与模拟/实盘（`universe.cn`）

`crossSection=true` 的策略在**回测、模拟、实盘**里都可以把标的池展开成多个
backtrader data feed，策略用 `self.datas` 遍历、用 `self.buy(data=...)`
分别下单：

- 回测标的池：manifest 的 `universe.symbols` 有值就按它取（最多 50 个）；
  留空则自动取本地仓已覆盖、且至少 2 根日线的标的。
- 回测取数：只读本地仓，不逐标的打网关；先按契约的 `adjust` 口径拼帧，若不足
  2 个标的且本地 `forward` 覆盖更多，再回退到 `forward` 重拼一次。
- 模拟/实盘标的池：用启动时填写的标的（2–50 只）；留空则每日开盘取全 A
  成交额前 50 只作为候选整池（保留已有持仓，买不起一手的标的剔除），**不再**
  用单标的买入信号预筛。每个 tick 拉取整池日线，从历史重放到最新交易日，
  只执行最新交易日的信号。
- 停牌/缺数据的标的不会拿旧价成交：策略在 `next()` 里遍历到它也没关系，
  包装层只允许对「当前最新交易日有 bar」的标的下单。
- 回测少于 2 个标的返回 `DATA_UNIVERSE_EMPTY`；模拟/实盘启动时少于 2 个
  标的直接拒绝启动。单次最多 50 个标的。
- 能力矩阵：本地有 2 个以上标的日线时 `universe.cn` 才点亮；1 个标的仍
  记「无数据」，不假装目录可用。
- 运行方式：横截面运行不保留常驻策略实例，每个 tick 用真实持仓重建后重放；
  同一根 K 线每个标的只执行一次，执行失败按单标的口径丢弃/重试。
- **边界**：这是信号与执行循环，不是组合优化器；资金仍按标的等分后
  ×95% 计算股数，没有组合级仓位约束、行业暴露或再平衡规则。

策略代码示例：

```python
class CrossMomentum(bt.Strategy):
    def next(self):
        for data in self.datas:
            if data.close[0] > data.close[-1] and not self.getposition(data):
                self.buy(data=data, size=100)
```

---

## 6. API

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/data/capabilities?refresh=0` | 能力矩阵 |
| POST | `/api/data/probe` | 探测 kkdate |
| GET | `/api/data/providers` | 来源列表与探测历史 |
| GET | `/api/data/store?adjust=all` | 本地仓覆盖 + 派生汇总 + 复权因子汇总（`adjFactors`） |
| POST | `/api/data/store/sync` | 日线预暖；默认同步后自动增量派生涨停池 |
| GET | `/api/data/quality/events` | 缺口与质量事件 |
| POST | `/api/data/derive` | 从本地日线派生画像/涨跌停池（支持 `incremental`）；`adj.factor` 从导入的除权除息事件算累计因子 |
| GET | `/api/data/import/specs` | 可导入能力与字段 |
| POST | `/api/data/import/preview` | 只读预览 |
| POST | `/api/data/import` | 确认导入 |
| GET | `/api/data/import/datasets` | 数据集列表 |
| GET | `/api/data/import/datasets/{id}/records` | 解析行 |
| DELETE | `/api/data/import/datasets/{id}` | 删数据集与副本 |
| GET | `/api/local/ops/report` | 运维体检（含 `data_history` 保留检查） |
| POST | `/api/local/ops/purge-data-history` | 清超期探测记录 / 质量事件 |
| GET | `/api/strategy/{sid}/data-check` | 契约体检 |
| PUT | `/api/strategy/{sid}/data-requirements` | 保存契约 |
| POST | `/api/strategy-plaza` | 上架：沙箱 + manifest 校验，契约随代码存档 |
| GET | `/api/strategy-plaza/{id}` | 详情：附带本机 `dataCheck`（导入前就看缺什么） |
| POST | `/api/strategy-plaza/{id}/import` | 导入：本机能力门禁，缺必需数据返回 409 |

派生的最小请求：

```json
{
  "capability": "limit.pool",
  "symbols": ["USHA600519", "USZA300750"],
  "count": 120,
  "adjust": "all",
  "persist": true
}
```

`symbols` 为空时取本地仓全部标的；`adjust=all` 时按标的选择覆盖最多的一种
复权口径。单次最多 500 个，至少需要 2 根日线。`profile.security` 用 `count`
取最近日线，`asOf` 默认取最后一根日线日期。

---

## 7. 公共研究源（P4，默认关闭）

解决的是「财报、机构预期、估值历史、公告这些慢数据本机一点没有」的问题。
不引入新网关，直接用公开接口按需抓取，落进本机同一条 `research_record` 表。

- **默认关闭**：`data.public_sources`（env `QD_DATA_PUBLIC_SOURCES`）默认为 `0`。
  关着时能力矩阵里这四项显示「未配置」并给出开启路径，`/api/data/research/*`
  返回 409 `PUBLIC_SOURCES_DISABLED`（板块端点 `/api/data/sectors*` 同样 409），
  探测端点同样 409；客户端 `enabled=False`
  时一个请求都不发（`tests/test_zero_egress.py` 守住这条）。- **开关只在本机生效**：与 `data.gate`、`data.probe.auto` 一样不进云端白名单。

| 能力 | 数据 | 主要字段 |
| --- | --- | --- |
| `fundamental.report` | 财报（累计口径，按报告期倒序） | `reportPeriod`、`revenue`、`netProfit`、`roe`、`revenueYoY`、`netProfitYoY`、`eps`、`bps`、`publishedAt` |
| `estimate.consensus` | 机构一致预期 | `epsForecast[]`（年度 + 是否预测 + EPS）、`ratings`（机构数 / 买入 / 增持 / 中性 / 减持）、`targetPrice`（min / max） |
| `valuation.history` | 估值历史 | `asOf`、`peTtm`、`peLar`、`pbMrq`、`psTtm`、`close`、`marketCap` |
| `news.announcement` | 公告索引 | `asOf`、`title`、`type`、`url`（原文链接） |

端点与口径：

- `GET /api/data/research/{capability}?symbol=&refresh=&limit=`：默认先读本地落库，
  `refresh=1` 才出网；抓取失败也返回 200 + 信封（`status=failed` + `errors[0].class`
  = `timeout` / `auth` / `unsupported` / `absent` / `bad_response` / `empty`），
  让界面显示原因而不是抛 502。
- `GET /api/data/research/summary`：只看已落库覆盖，不出网。
- `POST /api/data/probe {"providers":["public_research"]}`：六项探测各测一次
  （PB-13~16 四类按标的，PB-17/18 板块目录与成分；单条 10 秒、总预算 20 秒、并发 2）。

已知缺口（不猜、不补默认值）：

- 公共源不出**资产负债率**，`debt_ratio` 不作为 `missing` 上报（否则每次都降级成
  `partial`，真问题反而看不见）；需要时走文件导入 `fundamental.report`。
- 财报是三季报累计口径，**同比以来源给的为准**，不做季度化推算；要单季数字请用
  `quant_desk.calc.series` 的 `quarterize` / `ttm_from_ytd`，缺季一律
  `not_meaningful`。
- 公告只有索引与原文链接，没有正文；正文要打开链接自行阅读，不进本地库。

> 来源合规：公开接口的条款与商用许可尚未逐条审核，因此默认关闭、只允许本机自用，
> 不得再把抓到的数据对外提供或再分发。商用前必须自行确认来源条款。

### 7.1 板块目录与成分（P1，2026-12-14）

`RPT_INDUSTRY_LIST` 与 `RPT_F10_CORETHEME_BOARDTYPE` 两张报表都在已批准的
`datacenter-web.eastmoney.com` 上，因此板块数据也归本 Provider，不新增域名。

| 能力 | 数据 | 端点 / 参数 | 实测 |
| --- | --- | --- | --- |
| `sector.member`（目录） | 40 个行业板块（`BKxxxx` + 名称） | `reportName=RPT_INDUSTRY_LIST`，`columns=BOARD_CODE,BOARD_NAME,LATEST_DATE` | 40 条 |
| `sector.member`（成分） | 某板块成分股 + 是否精确命中 | `reportName=RPT_F10_CORETHEME_BOARDTYPE&filter=(BOARD_CODE="<数字>")` | 银行Ⅱ 42 / 白酒 41 / 工业金属 58 |

- 代码写法两种都收：对外统一 `BK0896`，报表内部是裸数字 `896`，`board_numeric()`
  与 `_board_code()` 互相转换，不建第二张映射表。
- `IS_PRECISE` 保留原值：`1` 是主营命中，`0` 是泛概念挂靠。做板块强弱必须自己
  决定用不用，混用会把「沾边」算成「同板块」。
- 只有**当日快照**，没有历史与权重；`asOf` 取抓取当天。要做板块历史的请走文件导入。
- 落库走 `upsert_research_payload`（一块 JSON 一行），键原样存 `DIRECTORY` / `BK0896`，
  **不做** `canonical_symbol` 归一——板块码不是证券代码，归一会被清成空串。
- 端点：`GET /api/data/sectors`、`GET /api/data/sectors/{board}/members`，同样
  「先本地、`refresh=1` 才出网」，返回体带 `runtimeDelivered: false`。

**为什么它不在 `RUNTIME_CAPABILITIES` 里**：策略运行时只投递 `bar.daily` /
`limit.pool` / `profile.security`（横截面另加 `universe.cn`）。板块成分能取、能落库，
但**模拟/实盘**才允许把它当标的池用，回测不行——公开源只有当日成分快照，用它跑
历史回测等于用今天的名单穿越回过去（成分漂移 + 幸存者偏差）。所以 `sector.member`
只进 `SIM_LIVE_RUNTIME_CAPABILITIES`：契约里 `required` 声明它、模式却是回测时，
`gate.py::check_manifest` 照常报 `DATA_RUNTIME_UNSUPPORTED`。

面板按**模式**表态，而不是一句「可用/不可用」：能力矩阵每项带 `runtimeModes`
（`backtest` / `sim` / `live` 的子集，由 `registry.runtime_modes()` 按两张白名单算），
`runtimeDelivered` 就是「模式列表非空」。`Settings.vue` 对 `bar.daily` 这类全模式可用的
项不打扰；对 `sector.member` 这类只有后半段的显式标「仅模拟实盘可用」，悬停里写
「仅模拟/实盘：回测声明会被门禁拦下」；对完全没投递的写「运行时未投递」。板块端点
返回体同样带 `runtimeModes: ["sim","live"]` 与对应说明。

### 7.2 用板块当标的池（`universe.kind=sector`，模拟/实盘）

```json
{
  "required": ["bar.daily", "sector.member"],
  "crossSection": true,
  "universe": {"kind": "sector", "sector": "BK0896", "limit": 50}
}
```

- `sector` 必须是 `BKxxxx`；`required` 必须声明 `sector.member`，否则契约校验直接拒绝
  （用了板块池却隐瞒数据依赖）。
- `crossSection=true` 时，`kind=list` 要求声明 `universe.cn`，`kind=sector` 则要求
  `sector.member`——两条路径都是「横截面必须有明确标的池」。
- 启动时（`POST /api/runs` 且 `symbols` 留空）由引擎从**本机仓已落库**的成分展开池子，
  启动过程不出网。没抓过就 `ValueError`：「板块 BK0896 还没有成分数据：先到设置里抓一次」
  ——不拿空池子冒充“跑起来了”。
- 池子是一次性快照：运行中**不会**跟随成分调整，启动事件里会写一条
  `sector_universe`（板块 / 成分数量 / 该说明）。要换池子就重新抓取后重启实例。
- 回测刻意不支持：`sector.member` 不在 `BACKTEST_RUNTIME_CAPABILITIES`，声明了会在
  门禁处被拦下。要做历史板块回测，得先有**历史成分快照**（当前源不提供）。

已知死路（勿重试）：`RPT_BOARD_CONSTITUENT`（11.1 万行）按 `BOARD_CODE_BK` 过滤
恒返回 0，只可按个股过滤；`push2.eastmoney.com` 全系（含 `82.push2` / `push2delay` /
`push2his`）在本机网络被重置，板块目录不要走该域。

---

## 8. 当前边界

- 横截面 `universe.cn` 已贯通回测与模拟/实盘：回测一次跑完整段历史，
  模拟/实盘每个 tick 重放历史后只执行最新交易日信号；但仍是「按标的独立
  下单 + 资金等分」，没有组合级仓位/行业暴露约束。
- 商城已接「上架校验 manifest、导入按本机能力门禁」，但还没有订阅关系与
  订阅后能力丢失红标；这部分要等云端商城/订阅模型落地。
- 总市值、行业、真实流通股本等画像字段仍不在本地派生范围，只给板块规则、
  ST、每手与涨跌幅上限。
- 除权日昨收修正、ST 历史时点、L2/龙虎榜等仍依赖外部数据；没有就明确报缺，
  不用默认值填充。
- 行情快照的 `volume` / `amount` 允许为 `null`：源没给就是 `null`，真零成交才是
  `0`。两者在下游含义不同——`null` 不参与「当日无成交（疑似停牌）」判定，
  因此缺字段的票不会被静默排除出今日盈亏。前端展示需按「未知」处理，不要 `?? 0`。


