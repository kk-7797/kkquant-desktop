## 变更说明

<!-- 一句话说明这个 PR 做了什么、为什么需要 -->

## 变更类型

- [ ] 修复缺陷（fix）
- [ ] 新增功能（feat）
- [ ] 重构 / 性能优化（refactor / perf）
- [ ] 文档（docs）
- [ ] 构建 / 依赖（chore）

## 关联 Issue

<!-- Closes #123 -->

## 自检

- [ ] `pnpm type-check` 通过
- [ ] `pnpm lint:check` 通过
- [ ] `pnpm test:run` 通过
- [ ] 涉及 Rust 改动时 `cargo fmt --check` / `cargo clippy` 通过
- [ ] 未提交任何私钥、证书、CI Secret、内网地址或真实账户信息
- [ ] 涉及交易/风控链路时，已在下方说明影响

## 契约影响（S1）

- [ ] 未改动 L1 接口（行情 / 下单 / 状态 / 事件）
- [ ] 若改动：已运行 `python quant-desk/scripts/check_openapi.py` 并提交更新后的快照
- [ ] 破坏性变更已附 RFC 并说明弃用期
- [ ] 弃用端点已标注 `deprecated` 且提供 `x-sunset`

## 对实盘行为的影响

<!-- 无影响请写"无"；有影响请说明场景与回滚方式 -->

## 截图 / 录屏

<!-- 涉及界面改动时附上 -->
