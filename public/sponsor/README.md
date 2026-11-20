# 收款码图片放置说明

把收款码图片放到本目录后，在 `src/views/agent/Settings.vue` 的 `sponsorCards` 里把对应项的 `src` 指向该文件即可。

「支持作者」入口在 `src/views/agent/Settings.vue` 的设置页内（打赏弹窗直接引用本目录的同名图片）。2026-11-20 起取消了独立的「打赏作者」页与兑换码解锁，收款码只保留这一处；改图只需替换这两个文件，不用改代码。

## 约定文件名

- `wechat-pay.png`：微信收款码
- `alipay.png`：支付宝收款码

## 要求

- 建议正方形（1:1），边长不低于 480px，PNG/JPG 均可。
- 图片会随前端 `vite build` 打进 `dist`，再随 Rust release 包内嵌；替换图片后需重新构建前端并重编客户端。
- 若暂时只提供一张，在 `sponsorCards` 里删掉另一项即可。
