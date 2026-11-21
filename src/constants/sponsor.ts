/**
 * 打赏收款码配置（唯一来源）。
 *
 * 之前 DonateView 与 Settings.vue 各自维护一份卡片列表，换图/换文案只改一处
 * 就会两边不一致；统一放这里，两处都从这里取。
 *
 * 图片在 `public/sponsor/`：`wechat-pay.png` / `alipay.png`。
 * 注意：资源会随前端构建打进安装包，换图后必须重新构建，不是丢文件就生效。
 */
export interface SponsorCard {
  key: 'wechat' | 'alipay'
  label: string
  src: string
  hint: string
}

export const SPONSOR_CARDS: SponsorCard[] = [
  { key: 'wechat', label: '微信', src: '/sponsor/wechat-pay.png', hint: '微信扫码打赏' },
  { key: 'alipay', label: '支付宝', src: '/sponsor/alipay.png', hint: '支付宝扫码打赏' }
]
