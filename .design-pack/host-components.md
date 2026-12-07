# k-desktop-unified — 宿主仓库已有组件与样式清单

> 扫描日期：2026-12-07 | 接入模式：存量老项目复用（Brownfield）
> 技术栈：Vue | UI 库：Element Plus / UI | 样式：Sass/SCSS

## 铁律：优先复用宿主，严禁强塞陌生组件库
- 本仓库已采用 **Element Plus / UI** 与 **Sass/SCSS**，新增业务页面必须优先调用下表既有组件与宿主 UI 库，严禁引入冲突的第二套组件体系。
- 本仓库共扫描到 **301** 个 CSS 自定义变量，新增样式优先复用既有变量。

## 既有组件清单（采样前 60 项）
| 组件名 | 仓库相对路径 |
|---|---|
| `BacktestMarketChart` | `src/components/agent/BacktestMarketChart.vue` |
| `BacktestReport` | `src/components/agent/BacktestReport.vue` |
| `BacktestReturnChart` | `src/components/agent/BacktestReturnChart.vue` |
| `CodeEditor` | `src/components/agent/CodeEditor.vue` |
| `EnvironmentCards` | `src/components/agent/EnvironmentCards.vue` |
| `LinkStepper` | `src/components/agent/LinkStepper.vue` |
| `AiChatWindow` | `src/components/ai-gen/AiChatWindow.vue` |
| `AiFloatingButton` | `src/components/ai-gen/AiFloatingButton.vue` |
| `AiModelDialog` | `src/components/ai-gen/AiModelDialog.vue` |
| `BreadcrumbNav` | `src/components/business/BreadcrumbNav.vue` |
| `BrokerSelect` | `src/components/business/BrokerSelect.vue` |
| `ClearLocalDataDialog` | `src/components/business/ClearLocalDataDialog.vue` |
| `CloudServiceNoticeDialog` | `src/components/business/CloudServiceNoticeDialog.vue` |
| `CommandPalette` | `src/components/business/CommandPalette.vue` |
| `DataImportDialog` | `src/components/business/DataImportDialog.vue` |
| `DataTable` | `src/components/business/DataTable.vue` |
| `EnvironmentSetupDialog` | `src/components/business/EnvironmentSetupDialog.vue` |
| `GuestDataAdoptDialog` | `src/components/business/GuestDataAdoptDialog.vue` |
| `ModuleWorkspace` | `src/components/business/ModuleWorkspace.vue` |
| `NewUserTour` | `src/components/business/NewUserTour.vue` |
| `PaginationBar` | `src/components/business/PaginationBar.vue` |
| `RelayChecklistCard` | `src/components/business/relay/RelayChecklistCard.vue` |
| `ResultTable` | `src/components/business/ResultTable.vue` |
| `RiskConfirmDialog` | `src/components/business/RiskConfirmDialog.vue` |
| `RunTargetSwitch` | `src/components/business/RunTargetSwitch.vue` |
| `SearchArea` | `src/components/business/SearchArea.vue` |
| `TitleArea` | `src/components/business/TitleArea.vue` |
| `BootOverlay` | `src/components/common/BootOverlay.vue` |
| `ErrorBoundary` | `src/components/common/ErrorBoundary.vue` |
| `NextStepBar` | `src/components/common/NextStepBar.vue` |
| `PlaceholderText` | `src/components/common/PlaceholderText.vue` |
| `StateBlock` | `src/components/common/StateBlock.vue` |
| `TermBubble` | `src/components/common/TermBubble.vue` |
| `ActivityBar` | `src/components/layout/ActivityBar.vue` |
| `GlobalSearchDialog` | `src/components/layout/GlobalSearchDialog.vue` |
| `LiveTradingBanner` | `src/components/layout/LiveTradingBanner.vue` |
| `ModeBadge` | `src/components/layout/ModeBadge.vue` |
| `NavGlyph` | `src/components/layout/NavGlyph.vue` |
| `PersonalNav` | `src/components/layout/PersonalNav.vue` |
| `PreferencesDialog` | `src/components/layout/PreferencesDialog.vue` |
| `Sidebar` | `src/components/layout/Sidebar.vue` |
| `StatusBar` | `src/components/layout/StatusBar.vue` |
| `TabsView` | `src/components/layout/TabsView.vue` |
| `TitleBar` | `src/components/layout/TitleBar.vue` |
| `TopToolbar` | `src/components/layout/TopToolbar.vue` |
| `TradeTapeMarquee` | `src/components/layout/TradeTapeMarquee.vue` |
| `TradingModeSwitch` | `src/components/layout/TradingModeSwitch.vue` |
| `UpdateDialog` | `src/components/layout/UpdateDialog.vue` |
| `UpdatePrompt` | `src/components/layout/UpdatePrompt.vue` |
| `DisclaimerGate` | `src/components/legal/DisclaimerGate.vue` |
| `BacktestAnalytics` | `src/components/quant/BacktestAnalytics.vue` |
| `CostBreakdownPanel` | `src/components/quant/CostBreakdownPanel.vue` |
| `CostProfitChart` | `src/components/quant/CostProfitChart.vue` |
| `LiveGateCard` | `src/components/quant/LiveGateCard.vue` |
| `MonthlyHeatmap` | `src/components/quant/MonthlyHeatmap.vue` |
| `SidebarItem` | `src/components/SidebarItem.vue` |
| `DataTableSkeleton` | `src/components/skeleton/DataTableSkeleton.vue` |
