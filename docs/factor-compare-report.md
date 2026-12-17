# 多因子横评：结果与原因报告

日期：2026-12-17 · 对应提交：`2bf00e5`（`factor_compare` 全链路）

## 1. 摘要

多因子横评（`factor_compare`）回答：**同一标的、同一区间、同一套统计口径下，内置因子
momentum / reversal / volatility / volume_ratio 的 IC、分层单调性与滚动样本外 IR 表现如何**。

- 在 120 根确定性合成样本（凸价格 + 周期量能）上：`momentum`、`volatility` 显著有效且分层单调；
  `reversal` 与 `momentum` 完全镜像（定义为 `-momentum`）；`volume_ratio` 无效（IC≈0.04，分层不单调）。
- 上述差异**取决于样本构造**：合成数据里价格含二次趋势且日收益递增，动量与波动率天然与未来收益同向；
  量能只是周期项、与价格方向无关。因此这些数字用于**核验统计口径与失败显性行为**，
  不代表任何真实标的的结论。
- 失败显性实测符合设计：样本不足 / 未知因子 / 因子退化均给出显式原因，指标为 `null`，不拿 0 顶替；
  单个因子失败只在自身那一行报错，不影响其他因子。
- 同时记录了两处观测到的边界（见 §6），供后续决定是否收紧。

## 2. 横评口径

| 项 | 说明 |
|---|---|
| 输入 | 同一标的 K 线 + 因子名列表（留空 = 全部内置因子，去重保序） |
| IC | 因子值 `t` 与未来收益 `t → t+h` 的 Spearman 秩相关；有效对 < 8（`_MIN_IC_PAIRS`）或退化即报错 |
| 分层 | 按因子值分 `layers` 层（2~20），每层 ≥ 3 样本；输出各层未来收益均值、单调性、`spread = 顶层 − 底层` |
| 滚动样本外 | 以 `oos_window` 为窗长、`oos_step` 为步长逐段算 IC，输出均值 / 标准差 / IR / 正比例；有效窗口 < 2 报错 |
| 退化检测 | 因子值或未来收益在样本内「相对极差 < 1e-6」判为近乎常数，秩相关退化 → 报错（不拿浮点噪声冒充结论） |
| 纪律 | 纯计算无 I/O；**按输入顺序返回，不排序、不标最优**；不撮合、不下单、不落库；未扣手续费/滑点 |

**为什么这样设计（原因）**

- **不排序、不标最优**：引擎只提供统计量，不给「推荐因子」口径——避免把一段历史统计包装成投资建议；
  同时避免排序本身变成隐含推荐。
- **失败只影响本行**：一处算不出不应让整份横评变空白；但每个失败段落必须带 `errors` 说明原因。
- **失败时指标为 `null` 而非 0**：0 会被读成「因子无效」，事实是「算不出来」，两者必须分开。

## 3. 实测结果

### 3.1 主样本（120 根；`horizon=3, layers=4, oos_window=30, oos_step=15, window=10`）

样本构造：`close = 100 + 1.0·i + 0.3·i² + (i mod 5)·0.4`；`volume = 1,000,000 + (i mod 7)·120,000 + i·1,000`。

| 因子 | status | IC | 有效样本 | 分层单调 | 分位收益差 | 滚动 IC 均值 | IR | IC 正比例 |
|---|---|---|---|---|---|---|---|---|
| momentum | ok | 0.9712 | 107 | 是 | +9.90% | 0.7861 | 1.45 | 85.7% |
| reversal | ok | −0.9712 | 107 | 否 | −9.98% | −0.7861 | −1.45 | 14.3% |
| volatility | ok | 0.9922 | 107 | 是 | +10.54% | 0.7861 | 6.41 | 100.0% |
| volume_ratio | ok | 0.0447 | 107 | 否 | +0.03% | −0.0161 | −0.16 | 42.9% |

### 3.2 换默认窗口（`horizon=5, layers=5, oos_window=40, oos_step=20`）

| 因子 | IC | 分层单调 | 分位收益差 | 滚动 IC 均值 | IR | 正比例 |
|---|---|---|---|---|---|---|
| momentum | 0.9685 | 是 | +18.33% | 0.7554 | 1.381 | 80.0% |
| reversal | −0.9685 | 否 | −18.33% | −0.7554 | −1.381 | 20.0% |
| volatility | 0.9912 | 是 | +19.70% | 0.8891 | 38.770 | 100.0% |
| volume_ratio | 0.0470 | 否 | +0.41% | −0.0315 | −0.515 | 40.0% |

方向与 3.1 完全一致，说明结论不随窗口口径漂移。

### 3.3 API 夹具样本（160 根；`close = 100 + 0.5·i²`，量恒定；`horizon=5, layers=5, oos_window=40, oos_step=20`）

| 因子 | status | IC | 有效样本 | 分层单调 | 分位收益差 | 滚动 IC 均值 | IR |
|---|---|---|---|---|---|---|---|
| momentum | ok | 0.9975 | 135 | 是 | +21.01% | 0.8099 | 1.610 |
| reversal | ok | −0.9847 | 150 | 否 | −27.10% | −0.9169 | −4.172 |
| volatility | ok | 0.9901 | 135 | 是 | +19.32% | 0.9296 | 4.990 |
| volume_ratio | partial | null | null | 否 | −21.01% | null | null |

（本样本成交量恒定：量比因子的 IC 与滚动 OOS 段报退化；分层段行为见 §6 第 1 条。）

## 4. 原因分析

- **momentum（IC 0.97，单调）**：因子 = 过去 10 根累计涨幅。样本价格含凸项 `+0.3·i²`，
  收益随 `i` 递增，过去涨得越多未来 3 根收益越高 → 强正秩相关，分层单调。
  滚动 IR 1.45 表示逐窗 IC 均值 ÷ 标准差，85.7% 的窗口 IC 为正：方向稳定但有窗口波动。
  换到默认窗口 IR 1.38、正比例 80% —— 窗口数变多后波动略增，方向不变。
- **reversal（IC −0.97，与 momentum 精确镜像）**：定义就是同一窗口动量的相反数
  （主样本 `window=10` 下二者数值严格反号），IC、spread、OOS 均值/IR 全部反号是构造必然，
  **不是独立证据**，也不能当作「反转因子本身有效」的验证。
- **volatility（IC 0.99，IR 离群高）**：过去 10 根收益率标准差。凸序列日收益随 `i` 递增，
  波动率随 `i` 递增 → 与未来收益同向单调。滚动 IR 高达 6.41（默认窗口 38.77）的原因是
  **各窗口 IC 几乎相同、标准差趋近 0**，是合成数据的机械结果，不能解读为「波动率因子最稳」。
  真实市场上 IR 需结合逐窗序列本身看，而不是只看一个比值。
- **volume_ratio（IC 0.04，不单调）**：量比 = 当日量 / 过去 10 日均量。样本量能由 `i mod 7` 的
  周期项构成、与价格趋势无关，因此与未来收益无单调关系（spread 仅 +0.03%，滚动 IR −0.16）。
  正确读法是「在这份合成数据上量比没有区分度」；真实市场是否有效必须用真实行情重跑。
- **样本敏感性提示**：动量与波动率在本样本中同时高相关，是因为二者都由同一个趋势驱动；
  横评数字强依赖样本与参数，报告与界面因此固定保留 `bars / horizon / layers / 参数`，
  并明示「未扣手续费/滑点，不等于可实现收益」。

## 5. 「判不了」的情形与原因（失败显性实测）

| 场景 | 因子 | status | 指标 | 原因文案（实测） |
|---|---|---|---|---|
| 样本不足：8 根 K 线 | momentum / volatility / volume_ratio | error | IC / 分层 / OOS 全 `null` | `样本不足：<name> 至少需要 21 根 K 线，当前 8 根` |
| 样本不足：8 根 K 线 | reversal（min_bars=6） | error | 全 `null` | `有效样本不足：需要至少 8 对（因子值+未来收益），当前 0 对`；分层 `4 层每层至少 3 个`；OOS `有效 IC 窗口不足 2 个` |
| 未知因子 | `no_such` | error | 仅该行 `null` | `未知因子：'no_such'，可选：['momentum', 'reversal', 'volatility', 'volume_ratio']`；同批 `momentum` 仍 `ok`、IC 0.9712 |
| 因子退化：量能恒定 | volume_ratio | partial | IC / OOS `null`，分层段仍有值 | `IC 无法计算：因子值或未来收益在样本内为常数或近乎常数，秩相关退化（不拿浮点噪声冒充结论）`；OOS `有效 IC 窗口不足 2 个（当前 0），无法计算 IR` |
| 线性样本（无二次项、无波动、量恒定） | momentum / reversal / volatility | ok | IC ±1.0；**OOS IR 为 `null`** | 滚动窗口 IC 恒为 ±1.0 → std = 0 → `ir` 返回 `null`（不除零冒充）；`errors` 为空 |
| 因子名为非字符串 / 空串 | — | error | 全 `null` | `因子名必须是非空字符串`（防御分支） |

## 6. 边界与已知局限

1. **分层段没有退化判据**：常数因子（如恒定量对应的 `volume_ratio`）的 IC 段已正确报退化，
   但 `layered_backtest` 仍把常量按输入顺序切成层并输出 spread（如 −21.01%）、`monotone=false`，
   行 `status` 为 `partial`。此时分层数字不具统计意义，前端仍会显示。
   建议：给 `layered_backtest` 补「因子值近乎常数 → error」的判据，或在结果展示时若 IC 段因退化失败则标注分层仅供参考。
2. **IR 为 `null` 但 `status` 仍为 `ok`**：滚动 IC 标准差为 0 时 `ir=null` 但 `errors` 为空（如线性样本）。
   语义上属于「IR 判不了但不算整段失败」。建议明确 `status` 是否要把 IR 不可算标成 `partial`。
3. **合成样本不代表真实市场**：本报告所有数字来自测试用确定性 K 线，仅验证口径与失败路径；
   真实结论应在本地终端用实际行情调用 `POST /api/factor/compare`（或页面的「多因子横评」模式）重跑。
4. **不构成投资建议**：横评只给统计量，不排序、不标最优、不做推荐；未扣手续费/滑点；不撮合、不下单、不落库。

## 7. 交付链路与验证

| 环节 | 交付 |
|---|---|
| 纯函数 | `quant-desk/src/quant_desk/factor/compare.py`（`factor_compare`，默认全部内置因子、去重保序、单行失败不拖垮其他行） |
| API | `POST /api/factor/compare`（`FactorCompareRequest`；因子路由 7→8） |
| 内置 Agent | 白名单 16→17，新增 `factor_compare`；`evidence.source = fqgate:klines+factor:compare`；游客态仍不可达 |
| MCP | 新增只读工具 `factor_compare`；工具总数 67→68（只读 44 / 会话 5 / 写 19），文档覆盖 `missing=[]`、无未分组 |
| 前端 | 因子研究页新增「多因子横评」模式：逐行指标表、每行「判不了：原因」、接口异常显式报错、切换模式清空旧结果 |
| 文档 | `docs/mcp-tools.md`、`docs/openapi.md`、`quant-desk/octop/skills/quant-desk/SKILL.md`、`README.md`、`docs/features.md` |

**本轮复跑验证**

| 验证项 | 结果 |
|---|---|
| 后端因子 + Agent + MCP 相关测试 | 108 passed |
| 内核护栏 `pytest -m kernel_guard` | 5 passed |
| 前端全量 `vitest run` | 243 文件 / 1728 用例 passed |
| 前端类型检查 `vue-tsc --noEmit` | 退出码 0 |
| MCP 导出核对 | 68 工具；只读 44 / 会话 5 / 写 19；未分组 0；文档缺失 0 |

## 8. 复现方式

```bash
# 纯函数直跑（无需网络/行情）
cd quant-desk
.venv/Scripts/python.exe - <<'EOF'
import sys; sys.path.insert(0, 'src')
from quant_desk.factor import factor_compare
bars = [{"date": f"2025-{1+i//28:02d}-{i%28+1:02d}", "open": p, "high": p, "low": p,
         "close": p, "volume": 1_000_000 + (i % 7) * 120_000 + i * 1000}
        for i in range(120) for p in [100.0 + i + 0.3 * i * i + (i % 5) * 0.4]]
print(factor_compare(bars, horizon=3, layers=4, oos_window=30, oos_step=15, params={"window": 10}))
EOF

# 有本地行情时走 API（返回结构一致）
curl -X POST http://127.0.0.1:<port>/api/factor/compare \
  -H 'Content-Type: application/json' \
  -d '{"code":"600519","market":"USHA","count":250,"horizon":5,"layers":5}'
```
