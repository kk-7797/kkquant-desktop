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

## 验收记录

| 轮次 | 验收人 | 日期 | 结果 | 备注 |
|---|---|---|---|---|
| 1 | | | | |

## 相关

- 实施文档：`../../../../docs/10-多租户/90-规划与提案/桌面客户端/桌面客户端-实施文档.md` §9 MR#D7
- 权限测试脚本：`scripts/desktop/multi-client-permission-test.py`
- 回滚预案：`scripts/desktop/rollback.sh`
