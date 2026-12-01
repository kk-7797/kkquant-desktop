# 桌面客户端功能验收清单（MR#D7 §9.2）

> 执行环境：k-desktop 已连接 dev/test 后端（kk-gateway:9999），已登录普通用户（role 1900 desktop_user）。
>
> 标记规则：`[ ]` 待验 / `[x]` 通过 / `[!]` 失败。每项需注明验收人、日期、备注。

## 1. 实盘运行

- [ ] 实盘实例列表正常渲染（`/quant/instance`）
- [ ] 实盘实例启动 / 停止操作生效
- [ ] 快速挂单（pending-order）可提交并出现在待确认列表
- [ ] 交易流水（trade-flow）按时间倒序展示
- [ ] 实时监控（monitor）行情数据持续刷新

## 2. 模拟交易

- [ ] 模拟实例创建 / 启停
- [ ] 模拟交易记录（trade-record）展示
- [ ] 模拟持仓（position）展示
- [ ] 模拟绩效（performance）指标正确

## 3. 报告绩效

- [ ] 报告列表（report）可查看
- [ ] 投资组合（portfolio）展示
- [ ] 绩效归因（attribution）展示
- [ ] ❌ report-approval（审批）菜单不出现

## 4. 研究分析

- [ ] 标的筛选（screener）可执行筛选
- [ ] 股票池（stock-pool）增删查改
- [ ] 深度对比（compare-ticker）可对比标的
- [ ] 市场情绪（sentiment）展示
- [ ] ❌ research / data-source 菜单不出现

## 5. 风控合规（只读）

- [ ] 风控概览（risk）展示
- [ ] 风控规则（risk-rule）列表展示
- [ ] 风控规则无增删改按钮（只读）
- [ ] ❌ 规则增删改接口返回 403

## 6. 策略研发（只读 + 启停）

- [ ] 策略列表（strategy）展示
- [ ] 策略启停操作生效
- [ ] 回测（backtest）可查看（若启用）
- [ ] ❌ dev-studio / compare / eval 菜单不出现

## 7. relay 配对

- [ ] 配对码页面（`/relay/PendingCodes`）可访问
- [ ] 配对码列表展示（10s 自动刷新）
- [ ] 确认配对操作生效
- [ ] 撤销配对操作生效
- [ ] ❌ Devices / ApiKeys / Config / Sm2Devices 菜单不出现

## 8. 实时推送

- [ ] SSE 行情推送在桌面端持续接收（关闭窗口才断）
- [ ] WebSocket 长连接稳定（不受标签页生命周期影响）

## 9. 自动更新

- [ ] 客户端启动时检查 update endpoint
- [ ] 检测到新版本时弹出更新对话框
- [ ] 下载 + 签名校验通过后自动安装
- [ ] 灰度命中策略生效（Nacos `rollout-percentage`）
- [ ] 强制更新标记生效（`min-version`）

## 10. 多端一致性（配合 `multi-client-permission-test.py`）

- [ ] `python3 scripts/desktop/multi-client-permission-test.py` 全通过
- [ ] 普通用户桌面端菜单无 /system /monitor /tenant /gen
- [ ] 普通用户桌面端调运维接口返回 403
- [ ] 超管任意端登录全权限

## 11. 平台差异

- [ ] Windows：`.msi`/`.exe` 安装包可安装、启动、签名无 SmartScreen 拦截（EV 证书）
- [ ] macOS：`.dmg`/`.app` 经签名 + 公证，Gatekeeper 不拦截
- [ ] macOS 走远端 relay（无 guling-trader），配对码绑定到远端 relay
- [ ] Windows 走 guling-trader 客户端，配对码绑定到本地 relay

## 12. 自动化质量门禁

> 本地已跑通的命令不代表云端验收通过；GitHub Runner 结果单独记录。

- [ ] `npm run type-check` 0 错误
- [ ] `npm run build` 成功
- [ ] 浏览器 E2E：`corepack pnpm exec playwright test` 4 spec / 6 例全过
- [ ] PR 的 `ci.yml` → `e2e` job 绿灯，失败产物含 `playwright-failure`
- [ ] 真壳 DOM 冒烟：`npm run test:e2e:tauri` 返回 `ok=true`、`path=/standalone`、`nodes>0`
- [ ] `tauri-webdriver.yml` 在 Windows Runner 绿灯（每日定时 / 手动）
- [ ] `corepack pnpm install --frozen-lockfile --lockfile-only` 通过
- [ ] `@tauri-apps/plugin-dialog` 与 `tauri-plugin-dialog` crate 版本均为 2.8.4

---

## 13. 策略全生命周期 S1–S7 本机联调

> 前置：本机引擎（quant-desk）已启动；客户端处于单机模式（除 S4/S7 特别说明）。
> 每条场景都要在「行情在线」与「行情不可用」两种分支各走一遍：行情不可用时界面必须显示「不可用 / 判不了」，
> 不得拿上一笔缓存价成交，也不得把缺失数字补成 0。

### S1 新手首跑
- 前置：全新环境，未走过向导（清空本机数据）。
- 步骤：`/start` 走完三步 → 落地 `/standalone` 看板 → 点「下一步」进入核心链路 → 一句话生成策略 → 沙箱校验。
- 期望：五步卡显示真实完成度；策略生成后步骤 2 变为已完成；全程无外网请求。
- 失败判定：向导结束后回登录页/空白页；或链路页显示「0 / 5」但策略库已有已发布策略。

### S2 研究闭环
- 步骤：策略开发 → 自检通过 → 保存 → 回测（含参数扫描）→ 归档 → 策略管理发布。
- 期望：草稿状态不算步骤 2 完成；回测失败（行情 503 / 缺内核 501）时步骤 3 保持未完成并给出可执行修法。
- 失败判定：只有草稿却显示「策略已就绪」；或回测失败仍显示「已完成」。

### S3 模拟闭环
- 步骤：初始化虚拟资金 → 启动模拟实例 → 产生信号 → 持仓/成交 → 「立即补结算」推进交易日。
- 期望：门槛卡从「还不行」逐步变为「可申请」；胜率缺失时显示「判不了」，不显示 0%。
- 失败判定：未满 20 天却可点「申请转实盘」；或卖出记录缺盈亏时胜率显示 100%。

### S4 实盘闭环（需在线模式）
- 前置：在线登录；券商通道已绑定；`quant.live.start-enabled` 已开启。
- 步骤：门槛达标 → 打开启动弹窗 → 通道探测 → 二次确认（nonce + PIN）→ 启动 → 观察信号与流水。
- 期望：六类校验（发布/账户/通道/非重复/配额/门槛）任一不通过即拒绝并展示原因；确认前不下单。
- 失败判定：门槛未达仍能启动；或跳过二次确认直接下单。

### S5 安全与风控
- 步骤：制造一次通道未就绪 → 启动；触发一键强平（模拟）→ 二次确认；制造成本缺失的持仓。
- 期望：通道未就绪 fail-closed；强平需二次确认且写审计时间线；成本缺失只告警、不自动平仓。
- 失败判定：fail-closed 被当成「通过」；或强平无审计记录。

### S6 监控与复盘
- 步骤：打开监控页停留 1 分钟；制造三档告警；查看台账未结算记录；进入考核评分。
- 期望：15 秒刷新一次；P0 打断 / P1 进中心 / P2 进简报；未结算显示「待结算」。
- 失败判定：刷新频率明显偏离；或读取失败时显示「暂无告警」（把错误当空数据）。

### S7 零出网
- 步骤：单机模式打开核心链路、策略、回测、模拟盘、台账各页；DevTools 记录全部请求。
- 期望：所有请求指向 `127.0.0.1` / `localhost`；策略市场等在线入口灰显并说明原因。
- 失败判定：出现任何外网域名请求。

---

## 验收记录

| 轮次 | 验收人 | 日期 | 结果 | 备注 |
|---|---|---|---|---|
| 1 | | | | |

## 相关

- 实施文档：`../../../../docs/10-多租户/90-规划与提案/桌面客户端/桌面客户端-实施文档.md` §9 MR#D7
- 权限测试脚本：`scripts/desktop/multi-client-permission-test.py`
- 回滚预案：`scripts/desktop/rollback.sh`
