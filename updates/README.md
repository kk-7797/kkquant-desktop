# 桌面端自动更新清单

客户端启动后每天最多检查一次本目录的 `desktop-latest.json`，发现更高版本会提示「立即更新」。
单机模式也会检查，但只请求这一份固定清单，不携带账号、策略或账本数据。

## 发布新版本时必须做的事

1. 用 updater 私钥构建并签名安装包：`TAURI_SIGNING_PRIVATE_KEY` 环境变量必须设置，私钥不入库（见 `src-tauri/SIGNING.md`）。
2. 运行 `scripts/release.ps1 -Version <版本>`：脚本会自动完成以下校验与回填：
   - 检测构建产物旁的 `.sig` 文件，**缺失或为空即中止发布**（不会生成注定失败的更新清单）；
   - 将 `.sig` 全文写入 `desktop-latest.json` 的 `signature`，并同步 `version` / `pub_date` / `url`；
   - 同步 `package.json` / `tauri.conf.json` / Cargo / README 徽章 / `SECURITY.md` 的版本号。
3. 脚本上传安装包到 Gitee Release 后，提交并推送 `desktop-latest.json`；Gitee 镜像同步到 GitHub 后，客户端即可看到新版本。

`signature` 为空时只能用于占位，不能真正下载安装。发布脚本已对空签名做 fail-closed；若手工发布，切勿把未签名的清单当正式版本。

> 当前 `desktop-latest.json`（v1.0.50）的 `signature` 为空，是历史占位：它的版本低于当前源码版本，客户端不会提示更新。下一次带签名的正式发布由 `release.ps1` 自动覆盖本文件，届时无需手工编辑。

## 本地数据为什么不会被升级删掉

- 本地数据默认在用户目录 `~/.quant-desk`，不在安装目录内。
- 安装包只替换程序文件，不会清理用户目录。
- Rust 侧 `update_preflight` 会在下载前校验数据目录；如果 `QD_DATA_DIR` 被指到安装目录内，会直接拒绝更新，避免覆盖策略与账本。

## 验收

- 同一天第二次启动不重复请求清单。
- 清单版本等于当前版本：不弹窗。
- 清单版本更高：启动后弹「发现新版本」，展示更新说明与本地数据保留说明。
- 点「立即更新」：先校验数据目录，再下载、安装、重启。
- 清单 404 / 网络失败：启动时静默，不打扰；菜单手动检查会明确显示失败并给发布页入口。
