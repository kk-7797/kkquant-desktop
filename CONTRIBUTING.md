# 参与贡献

感谢你对 KKQuant 桌面客户端的关注。本文说明本地开发、提交规范与评审流程。

## 1. 先沟通，再动手

- **Bug**：先搜 Issue，避免重复；新建 Issue 时附上版本、操作系统、复现步骤与日志。
- **新功能**：请先开 Issue 描述场景与预期，确认方向后再提 PR，避免大改动被拒。
- **安全漏洞**：走 [SECURITY.md](SECURITY.md)，不要开公开 Issue。

## 2. 开发环境

| 依赖 | 版本 |
| --- | --- |
| Node.js | ≥ 22.13 |
| pnpm | 12 |
| Rust | stable（Tauri 2 要求） |
| 系统依赖 | 见 [Tauri 2 Prerequisites](https://v2.tauri.app/start/prerequisites/) |

```bash
pnpm install          # 安装依赖
pnpm dev              # 仅前端，http://localhost:5183
pnpm dev:tauri        # 桌面端（含 Rust 编译）
pnpm type-check       # 类型检查
pnpm lint:check       # 代码规范检查
pnpm test:run         # 单元测试
```

环境变量见 [.env.example](.env.example)，复制为 `.env.local` 后按需修改（不要提交）。

## 3. 分支与提交

- 从 `master` 切出分支：`feat/xxx`、`fix/xxx`、`docs/xxx`、`chore/xxx`。
- 提交信息使用 **Conventional Commits**：`feat: 新增策略对比图`、`fix: 修复托盘菜单不刷新`。
- 一个 PR 只做一件事，避免混入无关格式化改动。

## 4. 提交前自检

```bash
pnpm type-check
pnpm lint:check
pnpm test:run
```

Rust 侧改动请额外确认：

```bash
cd src-tauri
cargo fmt --check
cargo clippy -- -D warnings
```

## 5. 打包相关

- 本仓库不包含 Python 运行时与 wheels（`src-tauri/resources/`），打包前需按 [README](README.md#构建安装包) 准备。
- 签名私钥、证书等一律通过环境变量或 CI 密钥注入，**不要提交到仓库**。

## 6. 代码约定

- Vue 3 `<script setup>` + TypeScript，组件文件 PascalCase，工具函数 camelCase。
- 样式优先复用 `src/styles/tokens.scss` 中的设计令牌，不在组件里硬编码颜色。
- 涉及交易/风控链路的改动，需在 PR 描述中说明对实盘行为的影响。
- 新增业务逻辑尽量补一条对应单测（`src/**/__tests__` 或 `*.spec.ts`）。

## 7. 许可证与贡献授权

本项目为闭源免费软件，适用 [《KK 量化免费软件许可协议 1.0》](LICENSE)；
历史版本（≤ v2.0.1）为 MIT，其后至本次变更前的版本为 PolyForm Noncommercial 1.0.0，已授予的权利不受影响。

提交贡献即表示你同意：

1. 你拥有所提交内容的版权，或已获得足以按本项目协议再许可的授权；
2. 每个提交使用 `git commit -s` 签署 Developer Certificate of Origin 1.1
   （https://developercertificate.org）；
3. 授权维护者按《KK 量化免费软件许可协议 1.0》分发你贡献的代码。如你代表公司贡献，请先联系维护者签署 CLA。

不接受的提交：删除或修改版权声明、LICENSE、NOTICE、THIRD_PARTY_LICENSES；
规避授权校验、构建指纹或署名机制。
