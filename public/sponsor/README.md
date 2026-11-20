# 收款码图片放置说明

把收款码图片放到本目录后，在 `src/views/agent/Settings.vue` 的 `sponsorCards` 里把对应项的 `src` 指向该文件即可。

## 约定文件名

- `wechat-pay.png`：微信收款码
- `alipay.png`：支付宝收款码

## 要求

- 建议正方形（1:1），边长不低于 480px，PNG/JPG 均可。
- 图片会随前端 `vite build` 打进 `dist`，再随 Rust release 包内嵌；替换图片后需重新构建前端并重编客户端。
- 若暂时只提供一张，在 `sponsorCards` 里删掉另一项即可。
