# 指纹台账与取证方式

这份文件记录源码里埋了哪些哨兵串、分别落在哪个产物里，以及发现疑似外流后怎么取证。
配套脚本：`scripts/ip_watch.py`（清单：`scripts/ip_watch.json`）。

## 一、为什么用哨兵串

`LICENSE`、`README` 里的署名是第一层，也是最容易被删的一层。删完之后，只有两样东西还能证明"这代码从我们这儿出去的"：

1. **代码里的字符串**——抄的人要删就得改逻辑或改构建配置，一改就留痕；
2. **提交历史与构建时间戳**——这是主张原创时间的证据，无法伪造。

哨兵串的价值不在于"防"，而在于"认得出"。它们都是一眼看上去没有意义的常量，正常开发者不会主动去删。

## 二、四组哨兵与落点

| 哨兵串 | 埋在哪儿 | 会出现在哪个产物里 |
|---|---|---|
| `KKQ-FP-UI-3F7A91C8` | `src/config/build-fingerprint.ts` | `dist/assets/*.js`、运行时 `window.__KK_BUILD_FP__` |
| `KKQ-FP-SHELL-91C82026` | `src-tauri/src/lib.rs` 的 `setup` 首行 | `k-desktop-unified.exe` 的字符串表 |
| `KKQ-FP-ENGINE-3F7A2026` | `quant_desk/fingerprint.py` | `GET /api/health` 的 `build_fp`、引擎日志 |
| `KKQ-FP-3F7A91C8-2026` | `tauri.conf.json` 的 `bundle.copyright` | 安装包/可执行文件的 `LegalCopyright` |

四组是**故意分散**的：只删前端不删壳、只删壳不删引擎的，都会留下一处。

## 三、怎么在别人的产物里查

**可执行文件 / 安装包**

```powershell
# 直接扫字符串表
strings -a k-desktop-unified.exe | Select-String "KKQ-FP"
# 看版本信息里的版权字段
(Get-Item .\k-desktop-unified.exe).VersionInfo.LegalCopyright
```

**前端产物**

```powershell
Select-String -Path .\dist\assets\*.js -Pattern "KKQ-FP"
```

**跑起来的实例**（最省事，一次 GET 就能定性）

```powershell
curl http://127.0.0.1:18788/api/health | ConvertFrom-Json | Select-Object build_fp, engine_fp, api_contract
```

对方若把 `build_fp` 字段删了，`engine_fp` 与 `api_contract` 的组合、以及健康响应的整体形状仍然对得上，仍可作佐证。

## 四、日常巡检

```powershell
quant-desk\.venv\Scripts\python.exe scripts\ip_watch.py --dry-run   # 先看要搜什么
quant-desk\.venv\Scripts\python.exe scripts\ip_watch.py             # 全量跑，写 docs/ip-watch/<日期>.md
```

- GitHub 代码搜索必须带 `GITHUB_TOKEN`，没配就自动跳过该渠道；
- 命中去重记在 `docs/ip-watch/seen.json`，报告只列"本轮新增"，避免同一结果天天刷；
- 想定时跑，把这个命令挂到计划任务/定时任务即可。

## 五、发现的边界（必须承认）

- **只在公开渠道可见**。私有仓库、内网分发、微信群里的破解包，这套办法发现不了。
- 对方**重写文案 + 改标识符**后，`copy` 与 `identifier` 两类会失效，只剩哨兵串和结构相似度（`copydetect` / `JPlag`）。
- 哨兵能被找到，也能被删——它提高的是"无声搬运"的成本，不是绝对防护。真要做到"抄了也跑不起来"，只能把核心能力留在服务端。

## 六、发现之后

1. 截图 + 保存带时间戳的抓取结果（网页、安装包、`build_fp` 响应），存到 `docs/ip-watch/evidence/<日期>/`；
2. 用 `copydetect` 跑相似度报告；
3. 对照软著登记证书与仓库提交历史确认原创时间；
4. 先发律师函/平台投诉，再考虑诉讼。国内实操里，**商标与软著**比许可证条款更好用。
