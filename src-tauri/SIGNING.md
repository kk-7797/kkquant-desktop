# 桌面客户端签名与公证密钥准备指南

> 本文档说明构建 KK 量化桌面客户端所需的签名/公证密钥如何准备并注入 CI。
> **密钥本身绝不入库**，全部存 GitHub Actions Secrets 或等效的 CI 密钥管理。

## 1. Tauri Updater 签名密钥（跨平台，updater 校验用）

Tauri 2 updater 用 Ed25519 密钥对签名安装包，客户端用公钥校验。

```bash
# 生成密钥对（一次性，妥善保管私钥）
pnpm tauri signer generate -w ~/.tauri/kk-desktop.key
# 产出：
#   私钥：~/.tauri/kk-desktop.key
#   公钥：~/.tauri/kk-desktop.key.pub
```

- **公钥**：已写入 `tauri.conf.json` 的 `plugins.updater.pubkey`（2026-09-23 生成）
- **私钥**：存 CI Secret `TAURI_SIGNING_PRIVATE_KEY`（base64，**不入库**）
- **私钥密码**：存 CI Secret `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`（本次生成未设密码，生产环境建议设置）

## 2. Windows 代码签名证书

| 项 | 推荐 | 说明 |
|---|---|---|
| 证书类型 | EV 代码签名证书 | SmartScreen 信誉积累快；OV 也可，但初期会弹 SmartScreen 警告 |
| 证书格式 | PFX / P12 | CI 用 base64 注入 |
| TSA | `http://timestamp.digicert.com` | 已配在 `tauri.conf.json` `bundle.windows.timestampUrl` |

### CI Secrets

| Secret | 内容 |
|---|---|
| `WINDOWS_CERTIFICATE` | PFX 证书 base64 |
| `WINDOWS_CERTIFICATE_PASSWORD` | 证书导出密码 |

> CI workflow 会将证书导入 CurrentUser/My 证书库，再用 `signtool` 对 `.msi`/`.exe` 签名。

## 3. macOS Developer ID 证书 + 公证

| 项 | 值 |
|---|---|
| 证书类型 | **Developer ID Application**（非 App Store / Mac Development） |
| Team ID | Apple Developer 账户的 10 位 Team ID |
| 公证方式 | `xcrun notarytool submit ... --wait`（Xcode 13+） |
| 装订 | `xcrun stapler staple` |

### CI Secrets

| Secret | 内容 |
|---|---|
| `APPLE_CERTIFICATE` | Developer ID Application 证书 base64（.p12） |
| `APPLE_CERTIFICATE_PASSWORD` | 证书导出密码 |
| `APPLE_ID` | Apple ID 账号（公证用） |
| `APPLE_ID_PASSWORD` | App 专用密码（appleid.apple.com 生成） |
| `APPLE_TEAM_ID` | 10 位 Team ID |

> macOS 公正是硬要求，否则 Gatekeeper 拦截首次打开。

## 4. 更新服务器与下载分发

| Secret | 内容 |
|---|---|
| `DESKTOP_DOWNLOAD_BASE_URL` | 下载基址，如 `https://update.kk.com/desktop` |
| `UPDATE_SERVER_ENDPOINT` | update server API 基址 |
| `UPDATE_SERVER_TOKEN` | update server 鉴权 token |

## 5. 首次配置清单

1. [x] 生成 Tauri updater 密钥对，公钥写入 `tauri.conf.json`，私钥存 CI（2026-09-23 完成，私钥需配置到 CI Secret `TAURI_SIGNING_PRIVATE_KEY`）
2. [ ] 购买/准备 Windows EV 代码签名证书，存 CI
3. [ ] 申请 Apple Developer ID Application 证书 + App 专用密码，存 CI
4. [ ] 部署 update server（读取 Nacos `desktop-updater.yml` 返回 manifest）
5. [ ] 准备下载分发 CDN/对象存储（`https://update.kk.com/desktop/`）
6. [ ] 推 tag `desktop-v1.0.0` 触发首次构建

## 6. CI secrets 未配置时的行为

在购买/申请上述证书前，CI workflow（`.github/workflows/desktop-release.yml`）已做**优雅降级**：

| 步骤 | secrets 缺失时 | 说明 |
|---|---|---|
| Build Tauri | ✅ 正常构建，跳过 updater 签名 | Tauri 2 在 `TAURI_SIGNING_PRIVATE_KEY` 为空时自动跳过签名，安装包仍产出 |
| Codesign + Notarize (macOS) | ⏭️ 跳过 | `if: secrets.APPLE_CERTIFICATE != ''`，产出未公证 `.dmg`（本地可运行，Gatekeeper 需右键打开） |
| Codesign installer (Windows) | ⏭️ 跳过 | `if: secrets.WINDOWS_CERTIFICATE != ''`，产出未签名 `.msi`/`.exe`（SmartScreen 会弹警告） |
| Publish manifest | ⏭️ 跳过（continue-on-error） | update server 未部署时不阻塞 Release 发布 |

> **结论**：在证书未就绪阶段，推 tag `desktop-v*` 仍能跑通完整 CI 并产出 **未签名安装包**，供内部测试分发。证书配置到 CI Secrets 后，同一 workflow 自动切换为签名+公证模式，无需改代码。

## 7. 相关

- 实施文档：`../../../../docs/10-多租户/90-规划与提案/桌面客户端/桌面客户端-实施文档.md` §8 MR#D6
- CI workflow：`.github/workflows/desktop-release.yml`
- Nacos 更新元数据：`../../../../database/nacos`
- manifest 生成脚本：`scripts/desktop/gen-updater-manifest.py`
