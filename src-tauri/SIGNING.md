# 桌面客户端签名与公证密钥准备指南

> 本文档说明构建 KKQuant 桌面客户端所需的签名/公证密钥如何准备并注入 CI。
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

- **公钥**：已写入 `tauri.conf.json` 的 `plugins.updater.pubkey`
- **私钥**：不入库。本机路径 `%USERPROFILE%\.tauri\kkquant-desktop.key`，CI 里存 Secret `TAURI_SIGNING_PRIVATE_KEY`（base64）
- **私钥密码**：同机存用户级环境变量 `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`；CI 里存同名 Secret。两者都丢失即无法再签名，**必须离线备份**

### 当前密钥（2026-12-05 重新生成）

原先 2026-09-23 生成的私钥只存在于旧 CI Secret，本机没有备份，已重新生成一对：

| 项 | 值 |
|---|---|
| 私钥 | `%USERPROFILE%\.tauri\kkquant-desktop.key`（用户级环境变量 `TAURI_SIGNING_PRIVATE_KEY_PATH` 指向它） |
| 公钥指纹 | `minisign public key: 51F7F3271EA3FBEE` |
| 签名命令 | `npx tauri signer sign -f <key> -p <password> <file>`，已实测通过 |

> 换公钥的代价：`2.0.6` 及更早的已安装客户端校验不过新签名，需要手动重装一次（`2.0.7` 起进入自动更新链路）。

`scripts/release.ps1` 的行为：检测到 `TAURI_SIGNING_PRIVATE_KEY(_PATH)` 才要求 `.sig` 并把清单发布到公开仓
`kkquant-releases/raw/master/desktop-latest.json`；没有密钥时跳过签名且**不刷新清单**，避免对外声明一个验不过签的版本。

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

## 5. 当前发布清单

1. [x] 生成 Tauri updater 密钥对，公钥写入 `tauri.conf.json`，私钥存 CI（2026-09-23 完成，私钥需配置到 CI Secret `TAURI_SIGNING_PRIVATE_KEY`）
2. [ ] 购买/准备 Windows EV 代码签名证书，存 CI
3. [ ] 申请 Apple Developer ID Application 证书 + App 专用密码，存 CI
4. [x] 客户端启动检查 + 一键更新 + 本地数据目录前置校验（`updates/desktop-latest.json`）
5. [x] `scripts/release.ps1` 已自动化：构建时校验 `.sig`（缺失/为空即中止发布），并用全文回填 `updates/desktop-latest.json` 的 `signature`/`version`/`pub_date`/`url`（2026-12-05）
6. [ ] 每个新版本：设置 `TAURI_SIGNING_PRIVATE_KEY` 后运行 `release.ps1` → 上传 Gitee/GitHub Release → 推送自动回填的清单
7. [ ] 从上一版本实机验证「弹窗 → 立即更新 → 重启 → 本地数据仍在」

## 6. 签名缺失时的行为

- 设置 `TAURI_SIGNING_PRIVATE_KEY` 后，`tauri build` 会在安装包旁生成 `.sig`，把它填进 `updates/desktop-latest.json` 的 `signature`。
- 未设置私钥时仍能构建安装包，但没有可用 `.sig`；此时不要把清单版本号调高，否则客户端会提示有新版、点「立即更新」却在签名校验处失败。
- 客户端对清单 404 / 网络失败是静默的；手动「检查更新」会明确显示失败，并保留「打开发布页」入口。

> 发布步骤与数据安全说明见 `updates/README.md`。仓库当前没有独立的 desktop-release workflow，发布按该文档手工执行。

## 7. 相关

- 更新清单：`updates/desktop-latest.json`
- 发布步骤：`updates/README.md`
- 实施文档：`../../../../docs/10-多租户/90-规划与提案/桌面客户端/桌面客户端-实施文档.md` §8 MR#D6
