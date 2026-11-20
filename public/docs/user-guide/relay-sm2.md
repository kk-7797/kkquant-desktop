# SM2 设备信任锚

SM2 设备信任锚用于管理每台设备的 SM2 公钥，relay 侧据此验签设备请求，防止伪造。

## 操作

- **生成密钥对**：为设备生成独立 SM2 公私钥，私钥 AES-GCM 加密存库，公钥同步到 relay 验签注册表；私钥明文仅一次性返回。
- **登记信任锚**：录入设备 SM2 公钥，relay 将其加入信任列表。
- **密钥轮换**：更新公钥即触发 key rotation，需谨慎操作。

## 说明

- 管理面使用 Bearer JWT 鉴权；兼容模式下可临时启用 Basic Auth（需 `RELAY_ADMIN_BASIC_COMPAT=true`）。
