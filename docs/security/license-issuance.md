# 离线许可签发与校验（2.0.6）

KKQuant 的许可走**纯离线**模式：客户端内置 Ed25519 公钥，发布者用私钥签发
`license.json`，文件里绑定设备指纹和到期日；客户端启动/打开设置页时本地验签，
不联网激活。

## 1. 密钥

- 私钥只存在于发布者机器：`D:\IdeaProjects\.security\kkquant-license-2026.pem`
  （仓库外，不入库、不进安装包、不备份到云端）。
- 公钥写在 `src-tauri/src/license.rs` 的 `PUBLIC_KEY_B64`。
- **换密钥 = 所有旧许可立即失效**。真要轮换，先给老用户补发新许可再发版。

生成：

```powershell
python scripts/license_tool.py keygen --out D:\IdeaProjects\.security\kkquant-license-2026.pem
```

脚本会打印公钥 base64 与 Rust 常量片段，贴进 `license.rs` 后重新构建。

## 2. 签发

用户把设置页「关于」里的设备指纹发给你，然后：

```powershell
python scripts/license_tool.py issue `
  --key D:\IdeaProjects\.security\kkquant-license-2026.pem `
  --fingerprint "2CA1-8C57-57D1-C98D-B398-5339-E6DD-48CD" `
  --licensee "张三 / 13800000000" `
  --edition pro --features sim,live,cloud `
  --expires 2028-12-31 `
  --out license.json
```

- `--expires` 支持 `2028-12-31`（按 +08:00 当日 23:59:59）或 ISO8601。
- 许可文件是 JSON：`payload`（base64 原始字节）+ `sig`（base64 Ed25519 签名）。
  签名对象是 payload 原始字节，客户端不做 JSON 规范化，键顺序/空格不会影响验签。

## 3. 客户端校验

- 许可文件默认放在 `%APPDATA%\com.kk.desktop\license.json`；
  环境变量 `KKQUANT_LICENSE_FILE` 可临时覆盖（运维排查用）。
- 校验顺序：文件格式 → 签名 → 绑定指纹 → 签发时间不在未来 → 未到期。
- 结果通过 Tauri 命令 `get_license_status` 暴露，`reason` 取值：
  `ok / no_license / bad_format / bad_signature / fingerprint_mismatch /
  expired / not_yet_valid / fingerprint_unavailable`。
- 许可只做状态展示，**默认不强制**：普通用户安装即可使用（见下节）。

## 3.1 许可强制策略（默认关闭）

产品口径：**普通用户安装就能用**，不做激活码、不做功能锁。因此：

- `src/license/policy.ts` 的 `LICENSE_ENFORCEMENT_DEFAULT = false`：默认所有入口放行，
  许可只显示在设置页；未授权会标注"当前未开启许可校验，不影响使用"。
- 需要强制的受控发行版（企业定制 / 试用到期停实盘）才把该常量改成 `true` 重新打包；
  临时验证可在控制台 `localStorage.setItem('kkquant.licenseEnforce', '1')` 后刷新。
- 开启后生效的拦截点：顶部「模拟 / 实盘」开关（先验许可再弹确认框）、本地缓存残留的
  `LIVE` 初始化、运行页「启动运行」弹窗（实盘模式禁用提交并在提交前复验）。
- 引擎侧同理：`quant_desk/licensing.py` 的 `live_allowed()` 默认放行；只有引擎进程
  带 `KKQUANT_LICENSE_ENFORCE=1` 时才校验，`POST /api/runs` 的 `mode=live` 不通过即 400，
  引擎重启恢复 running 实盘实例前也会再验一次。
- 导入许可：设置页「关于 → 导入许可」选文件后调 `install_license`，
  Rust 侧先验签/绑定/到期，通过才落盘，失败不写文件。
- 边界（必须清楚）：前端闸门挡不住拆包改代码的人，引擎 HTTP 端口也仍可直连；
  真正的防线是 kktrade 下单令牌 / kkdate 行情鉴权，以及发布签名与完整性校验。


自检：

```powershell
cd src-tauri
cargo run --example license_status
cargo run --example device_fingerprint
```

## 4. 风险与边界

- 这是"提高复制成本"的手段，不是绝对防破解：本地客户端最终可以被绕过。
  真正的价值（行情源、交易通道、云端算力）要在服务端按身份鉴权。
- 指纹采集只在本机做哈希，原始硬件值不上传；对外只暴露 32 位分组值。
- 私钥丢失 = 无法再签发，只能换密钥并给存量用户补发，务必离线备份。
