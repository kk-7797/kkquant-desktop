# 桌面客户端 UI 设计规范

> 适用范围：KKQuant 桌面端（Tauri2 + Vue3 + Element Plus + ECharts + Pinia）。
> 本规范与 `src/styles/tokens.scss`、`src/config/echarts.ts`、`src/utils/tradingTheme.ts` 互为口径；令牌值以源码为准，本文约束「怎么用、什么时候用」。
> 三主题：`dark`（默认）、`ink`（个人端黑金）、`light`；新增页面不得写死主题色值。
> 开发态样例对照页：路由 `/design`（`src/design/DesignGallery.vue`，仅 DEV 注册，不进菜单/生产包），集中呈现令牌色板、阶梯与业务组件样例；`/design/buttons` 为按钮专项画廊。

## 1. 设计原则

- **缺值不补 0**：后端回 `null`/未返回表示「没算出来 / 未覆盖」，界面显示 `—`，禁止用 0、空对象或空数组冒充成功。
- **能力不伪装**：前端做不到的提交、撤单、查询，显式标注「未覆盖 / 不可用」，不返回 200 空列表。
- **令牌优先**：颜色、字号、间距、圆角、字重一律取 `--kk-*` 令牌；图表 JS 色值走色板，不写死 hex。
- **复用基座**：标题头、筛选条、卡片、表格、指标卡、图表卡、业务单元格走共享组件，不在页面内自绘重复结构。

## 2. 设计令牌

### 2.1 字号阶梯（5 档）

| 档位 | 用途 | 主要令牌 |
| --- | --- | --- |
| 展示 display | 空态大标题、看板主数字 | `--kk-font-size-display-sm/md/lg/xl` |
| 标题 title | 页面标题、卡片标题、区块标题 | `--kk-font-size-2xl`、`--kk-font-size-xl`、`--kk-font-size-title` |
| 正文 body | 表格、表单、描述正文 | `--kk-font-size-base`、`--kk-font-size-body`、`--kk-font-size-md` |
| 辅助 caption | 说明小字、标签、表头 | `--kk-font-size-sm`、`--kk-font-size-xs` |
| 密集 dense | 行情/K 线表格刻意密度档 | `--kk-font-size-dense-*` |

`--kk-font-size-2xs/3xs/xxl/3xl/xl-plus/xl-2` 为历史兼容别名，迁移期保留；新页面优先走主阶梯。

### 2.2 间距阶梯

`4 / 8 / 12 / 16 / 24 / 32`，对应 `--kk-spacing-xs(4) / sm(8) / md(16) / lg(24) / xl(32)`；12 取 sm+md 步长。页面零散 `padding/margin` 对齐到该阶梯，不出现非阶梯值。

### 2.3 圆角与字重

- 圆角：控件 `--kk-radius-sm(10)`、卡片 `--kk-radius-md(14)`、浮层/面板 `--kk-radius-lg/xl`；标签 `--kk-radius-tag`、chip `--kk-radius-chip`。
- 字重：正文常规、标题/按钮 `--kk-font-weight-semibold(600)`；行高 `--kk-line-height-sm(1.4)`。
- 等宽数字：金额、价格、收益率、成交量等数值列用 `--kk-font-family-numeric`（等宽字体），便于纵向对齐。

### 2.4 语义色对照表

| 语义 | 用途 | 取色令牌 | 禁止用法 |
| --- | --- | --- | --- |
| 上涨/盈利 | 红涨（A 股口径） | `--kk-finance-up`（旧别名 `--finance-up`） | 不用于「买入动作」标签；不引用旧族 `--kk-up`/`--up` |
| 下跌/亏损 | 绿跌 | `--kk-finance-down`（旧别名 `--finance-down`） | 不用于「卖出动作」标签；不引用旧族 `--kk-down`/`--down` |
| 成功/正常 | 状态、连通 UP | `--kk-color-success` / `--kk-success` | 不直引 `el-color-success` |
| 警告 | 临界、待处理 | `--kk-color-warning` / `--kk-warning` | — |
| 危险/错误 | 告警、拒绝、DOWN | `--kk-color-danger` / `--kk-danger` | — |
| 信息 | 中性说明 | `--kk-color-primary` / `--kk-info` | — |
| 品牌强调 | 主行动、选中态 | `--kk-brand` / `--kk-color-primary` | — |

> 动作色现状（2026-12-18 定调，方案①）：买卖方向沿用红买/绿卖，仅与涨跌同色；未新增独立动作色令牌。若后续反馈方向与盈亏易混，再评估蓝=买、橙=卖（`--kk-action-buy/sell`）方案，须同步散点 series、状态标签与文案。
> 旧族 `--kk-up/--kk-down`、别名 `--up/--down` 为绿涨红跌的西口径，方向与 finance 族相反，现仅 `monitor/index.vue` 作状态色使用；迁移时单独定去留，**不得**作为涨跌/盈亏色引用。

### 2.5 图表色板

ECharts 不认 CSS 变量，图表 series 色从 JS 色板取：

- `utils/tradingTheme.ts` 的 `FINANCE_COLORS`：up/down 一对涨跌色；`hexToRgba` 派生半透明填充。
- `config/echarts.ts` 的 `FINANCE_COLORS`：图表主题完整色板（up/down/flat/grid/axis/tx）。
- 两份 JS 涨跌色必须与 `--kk-finance-up/down` 同口径；新增图表系列色先进色板，不在页面 option 里抄 hex。

### 2.6 控件与按钮令牌

| 档位 | 高度 | 内边距 | 用途 |
| --- | --- | --- | --- |
| xs | `--kk-button-height-xs`(22px) | — | 紧凑面板内的极小操作（极少用） |
| sm | `--kk-button-height-sm`(28px) | `--kk-button-padding-sm`(0 10px) | 表格行内、紧凑面板操作 |
| md（默认） | `--kk-button-height-md`(32px) | `--kk-button-padding-md`(0 14px) | 页面主操作、筛选条按钮 |
| lg | `--kk-button-height-lg`(40px) | `--kk-button-padding-lg`(0 20px) | 空态引导、首屏主行动 |

- 按钮字重 `--kk-button-font-weight`(600)，圆角 `--kk-button-radius`（=`--kk-radius-sm`），禁用态 `--kk-button-disabled-opacity`(0.5)，阴影 `--kk-shadow-button`；过渡 `--kk-button-transition`。
- 页面不直接写按钮高度/内边距/禁用透明度；尺寸档位只通过 `size="small"`（sm）或默认（md）表达，`xs/lg` 仅在上述场景使用。

### 2.7 卡片、层级与阴影

| 层级 | 背景 / 描边令牌 | 阴影令牌 | 用途 |
| --- | --- | --- | --- |
| 内容基底 | `--kk-bg-content` | — | 页面底层 |
| 卡片 | `--kk-bg-card`、`--kk-border-card` | `--kk-shadow-card` | `PageCard` / `DataTable` / `ChartCard` 常规卡片 |
| 卡片悬停 | `--kk-bg-card-hover`、`--kk-border-hover` | — | 可点卡片/行悬停 |
| 凹陷区 | `--kk-bg-sunken` | — | 内嵌面板、输入框底 |
| 浮层/弹窗 | `--kk-bg-card-translucent` + `--kk-backdrop-blur` | `--kk-shadow-md` / `--kk-shadow-lg` | 抽屉、对话框、下拉 |
| 玻璃/大屏 | `--kk-bg-glass` 系列 | `--kk-shadow-glass` | 监控大屏、深色科技风页面 |
| 窗口级 | `--kk-bg-window` | `--kk-shadow-window` | 独立浮窗 |

- 卡片圆角 `--kk-radius-md`(14)；浮层/面板 `--kk-radius-lg/xl`。描边优先 `--kk-border-card`，分隔线 `--kk-border-divider`，控件描边 `--kk-border-control`。
- 阴影只按层级取用，不在页面内自写 `box-shadow` 数值；三主题在 `tokens.scss` 内各自覆盖同一组令牌，新增卡片不得写死色值。

## 3. 共享组件规格

组件目录：`src/components/business/`（业务）、`src/components/common/`（通用）。

| 组件 | 职责 | 关键 props / 槽 | 替代的重复现状 |
| --- | --- | --- | --- |
| `TitleArea` | 标题 + 描述 + 操作槽（兼容 `subtitle`/`description`） | `title / description / subtitle / showRefresh / loading`，槽 `actions` | 各页自绘标题行 |
| `PageHeader` | 页面级标题头（标题 + 描述 + 操作槽） | `title / description / actions` | 自绘 `h2.page-title` |
| `FilterBar` | 筛选条：标签位、控件宽度档位、查询/重置、高级筛选折叠 | `model / collapsible / searchText / resetText`，槽 `default / extra-actions`，事件 `search / reset` | 手写 `el-form inline` |
| `PageCard` | 统一卡片头（标题 + 描述 + 操作槽）、内边距、圆角间距 | `title / description / actions` | 自绘 `.card-head` |
| `DataTable` | 表格基座：骨架屏、选择、排序、刷新、密度 | `data / loading / stripe / border / numericColumns / virtualScroll`，槽 `toolbar / empty / error / batch-actions / summary`，事件 `refresh / selection-change / sort-change` | 裸 `el-table` |
| `PaginationBar` | 分页条 | `currentPage / pageSize / total / pageSizes / layout`，事件 `change` | 手写分页 |
| `StatCard` / `MetricCard` | 指标卡：标签、数值、单位、状态色、同比/环比、缺值占位、可选迷你趋势槽 | `label / value / unit / trend / status / decimals / nullable`，槽 `trend` | 手写指标卡 |
| `ChartCard` | 图表卡：标题 + 描述 + 操作槽 + 加载/空态/错误态，封装 vue-echarts 生命周期与主题 | `title / description / loading / empty / error`，槽 `actions / default` | 各页手写 `echarts.init` |
| `StatusTag` | 状态字典 + 颜色映射（复用 `strategyStatusText`） | `status / text / tone / map / effect` | 裸 `el-tag` |
| `PnlText` | 盈亏/收益率着色（红涨绿跌），缺值占位 | `value / mode(amount|rate) / decimals / suffix / showSign / nullable` | 裸文本数字与颜色 |
| `NumberCell` | 通用数值单元格：等宽数字、对齐、格式化、缺值占位 | `value / decimals / prefix / suffix / align / nullable / formatter` | 裸文本数字 |
| `TickerCell` | 代码 + 名称 + 可选市场标签（快照/下钻事件留 B2） | `code / name / market` | 纯文本代码列 |
| `TickerSelect` | 标的选择器：可筛选、可清空；选项由调用方传入（远程检索留后续） | `modelValue / options / disabled / loading / placeholder / filterable`，事件 `change` | 手填代码 |
| `StrategySelect` | 策略选择器，数据源 `listLocalStrategies`，下拉带状态标签 | `modelValue / disabled / placeholder`，事件 `change(row)` | 手填策略 ID |
| `InstanceSelect` | 实例选择器，数据源 `listInstances`，下拉带状态标签 | `modelValue / disabled / placeholder`，事件 `change(row)` | 手填实例 ID |
| `OptionChart` + 业务图壳 | 通用图表封装：标题/描述/操作槽 + 加载/空态/错误态 + VChart；`EquityDrawdownChart / MonthlyHeatmap / RiskRadar / TradeScatter / LayeredReturnBar / AttributionBar` 为各业务图壳（option 拼装 B2 迁入） | `option / title / description / loading / empty / error / height / hasData` | 各页手写 `echarts.init` |
| `ResultFields` | 松散对象结构化描述列表，原始报文折叠 | `data / emptyText` | 整段 JSON 裸出 |
| `StateBlock` | 空态/错误态/加载态/降级态 | `type / title / description / actionText`，事件 `action` | 静默空图 |
| `PlaceholderText` | 单值缺值占位 | `value / kind / suffix / reason` | 空值裸显 |

### 3.1 数值列口径

- 数值列右对齐、等宽数字；缺值由 `NumberCell`/`PlaceholderText` 显示 `—`。
- 盈亏/涨跌颜色由 `PnlText` 统一处理，页面不直接写色值。
- `DataTable` 的 `numericColumns` 为「逐页接入」口径：页面在自身声明的列上对齐；基座不再额外追加同名字段列（避免重复列）。

### 3.2 按钮层级与使用

- **主行动（primary）**：每页/每卡片至多一个最高优先级操作（保存、启动、提交）；用默认尺寸 `md`。
- **次行动（plain / 默认）**：查询、重置、编辑、取消等次要操作，`plain` 或默认按钮。
- **行内操作（link）**：表格行内的查看/编辑/销户等用 `link` 按钮，避免行内堆实心按钮。
- **危险操作（danger）**：删除、销户、停止实盘等；须有二次确认（`RiskConfirmDialog` / `ElMessageBox.confirm`），禁用态按业务规则置灰。
- **状态约束**：提交中按钮置 `loading` 且防重复点击；未覆盖/不可用操作显式标注缺口，不用禁用伪装成可点。
- 同组按钮主次分明：实心主按钮一个，其余 plain/link；危险按钮不与主行动并排抢视觉。

### 3.3 卡片结构与密度

- **卡片头**：`PageCard` / `ChartCard` / `DataTable` 头部统一为「标题 + 描述 + 操作槽」，标题 `--kk-font-size-lg` 半粗，描述 `--kk-font-size-sm` 次级色；不另起 `.card-head` 手写结构。
- **卡片间距**：卡片间 `--kk-spacing-lg`(24)，卡片内边距按基座默认；头部与正文间距走 `--kk-spacing-sm/md`。
- **密度档位**：`DataTable` `density="comfortable"`（默认行高 48px）用于常规列表；`density="compact"`（行高 36px）用于行情/持仓/事件等密集表。内嵌面板小表可保留原生 `size="small"`，但须复用 `StateBlock` 空态与业务单元格。
- **空/错/载**：卡片级三态由基座统一兜底（骨架屏 / `StateBlock` 空态 / 错误块）；页面不各自画空图或裸 JSON。

### 3.4 表格列与窄窗口径

- 数值列右对齐、等宽数字（`--kk-font-family-numeric`）；金额/收益率/成交量走 `NumberCell`，盈亏涨跌走 `PnlText`，状态走 `StatusTag`，标的走 `TickerCell`。
- 缺值统一显示 `—`（`NumberCell` / `PlaceholderText`），不补 0、不显示空串。
- 窄窗口收起次要列（通道、账号、明细时间等），主列保留；收起逻辑与 `narrow` 响应式分支写在列 `v-if` 上，详情在抽屉/弹窗内保留。
- 列显隐、表格密度、常用筛选偏好走 `useTablePrefs(<namespace>)`（B3-5）：偏好键 `ui.table.<ns>.hidden/.density/.filter`，经设置白名单落本机缓存并账号同步；解析失败回退默认（全显 / 舒适密度 / 空筛选），不补伪造条件。页面在自身表格上接入该 composable，不自行写死列配置与本地存储。

## 4. 页面模板

### 4.1 列表页
`PageHeader`（标题 + 主行动）→ `FilterBar`（筛选 + 查询/重置）→ `DataTable`（列 + 行操作 + 批量槽）→ `PaginationBar`。空态走 `StateBlock`，错误态走表格 `#error` 槽。

### 4.2 详情页
`PageHeader`（标题 + 导出/返回）→ `el-descriptions` 元信息 → 内容分区（图表卡 / 指标卡 / 明细表格）；未取到数据分区走空态，不渲染裸 JSON。

### 4.3 看板页
指标卡栅格（`StatCard` 行）→ 多列 `ChartCard`；加载骨架屏、空态、错误态由卡片统一兜底。

### 4.4 表单页
`PageCard` 分栏分组；必填校验前置；提交中按钮置 loading；成功/失败有明确提示；未覆盖能力在表单上标注缺口。

## 5. 缺值与格式化口径

- 指标缺值：`formatMetric` → `—`；不显示 0 冒充「算过」。
- 未覆盖能力：`StateBlock` 标注「未覆盖/不支持」，不返回空数组冒充成功。
- 金额/收益率/百分比：统一小数位与单位；负号与颜色走 `PnlText`。
- 研报/富文本正文：B0 过渡形态按纯文本插值渲染（自动转义，禁用 `v-html`）；B2 迁移富文本后统一走 `utils/sanitize.ts` 的 `sanitizeRichText`。

## 6. 存量迁移清单（B2 推进，不在 B0 强行替换）

- 裸 `el-table` 存量：逐页登记并替换到 `DataTable`；新页面禁止新增裸表。
- 视图层直引 `--el-*`：收敛到 `--kk-*` 映射令牌；`--el-*` 只允许出现在全局 `styles/` 层。
- 旧状态色族 `--kk-up/--kk-down`、`--up/--down`：随状态色迁移单独定去留。
- 内嵌 HTML 字符串里的 hex：随对应页面 B2 改造清理。
- 手写 `echarts.init`（attribution / instance-Terminal / monitor K线卡片 / portfolio）：迁入 `ChartCard` 封装。
