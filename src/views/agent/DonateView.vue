/**
 * 打赏作者（收款码）。
 *
 * 2026-11-20 用户口径：左侧菜单可以合并，但「打赏作者」入口必须保留；
 * 兑换码解锁已全部取消——本页只展示收款码，不再有输入框、不再影响任何功能。
 * 参考 FQGate 的做法：把「帮助/支持作者」这类非业务入口单独列一项，而不是塞进设置里。
 *
 * 图片在 `public/sponsor/`：`wechat-pay.png` / `alipay.png`；配置统一放
 * `src/constants/sponsor.ts`，与设置页共用一份，避免两处漂移。
 */
<script setup lang="ts">
import { ref } from 'vue'
import { Star } from '@element-plus/icons-vue'
import { SPONSOR_CARDS, type SponsorCard } from '@/constants/sponsor'

const cards = ref<SponsorCard[]>(SPONSOR_CARDS)

/** 图缺失时不要让用户盯着白框：标记出来并提示联系作者换图 */
const brokenKeys = ref<string[]>([])

function onQrError(card: SponsorCard) {
  if (!brokenKeys.value.includes(card.key)) brokenKeys.value.push(card.key)
}

const previewSrc = ref('')
const previewOpen = ref(false)

function openPreview(card: SponsorCard) {
  if (brokenKeys.value.includes(card.key)) return
  previewSrc.value = card.src
  previewOpen.value = true
}
</script>

<template>
  <div class="donate-page">
    <div class="head">
      <div>
        <h2><el-icon class="head-icon"><Star /></el-icon>打赏作者</h2>
        <p class="sub">
          策略开发、回测、模拟盘、实盘运行、风控强平与复盘台账全部免费开放，不需要任何兑换码；
          打赏纯属自愿，不影响任何功能。
        </p>
      </div>
    </div>

    <section class="panel">
      <div class="panel-head">
        <span class="panel-title">扫码打赏</span>
        <span class="panel-note">点击二维码可放大；所得款项用于云端部署、服务器与模型网关维护</span>
      </div>
      <div class="qr-grid">
        <figure v-for="card in cards" :key="card.key" class="qr-item">
          <button
            class="qr-frame"
            type="button"
            :title="brokenKeys.includes(card.key) ? '收款码图片缺失' : card.hint"
            @click="openPreview(card)"
          >
            <img
              v-if="!brokenKeys.includes(card.key)"
              :src="card.src"
              :alt="`${card.label}收款码`"
              class="qr-img"
              @error="onQrError(card)"
            />
            <span v-else class="qr-missing">收款码图片缺失<br />请联系作者重新上传</span>
          </button>
          <figcaption>{{ card.label }}</figcaption>
        </figure>
      </div>
      <p class="footnote">扫码前请核对收款主体；打赏不提供发票与订单凭证，也不解锁或限制任何功能。</p>
    </section>

    <section class="panel">
      <div class="panel-head">
        <span class="panel-title">说明</span>
      </div>
      <ul class="notes">
        <li>本机完整流程免费：写策略 → 回测 → 模拟/实盘运行 → 监控 → 复盘。</li>
        <li>实盘与风控强平属于高风险能力，开启后请先用模拟盘验证策略；系统不设付费墙。</li>
        <li>外部依赖 kkdate（行情网关）与 kktrade（交易网关）为独立本机服务，本项目不内置、不打包。</li>
      </ul>
    </section>

    <el-dialog v-model="previewOpen" title="扫码打赏" width="440px" align-center>
      <img :src="previewSrc" alt="收款码" class="preview-img" />
      <p class="footnote center">长按或扫码支付；打赏完全自愿</p>
    </el-dialog>
  </div>
</template>

<style scoped lang="scss">
.donate-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 14px;
  height: 100%;
  overflow: auto;
}

.head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;

  h2 {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 0 0 6px;
    font-size: var(--kk-font-size-xl);
    font-weight: 600;
    color: var(--kk-text-primary);
  }

  .head-icon {
    color: var(--kk-brand);
  }

  .sub {
    margin: 0;
    max-width: 720px;
    font-size: var(--kk-font-size-dense-md);
    line-height: 1.6;
    color: var(--kk-text-tertiary);
  }
}

.panel {
  padding: 14px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  background: var(--kk-bg-card);
}

.panel-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-bottom: 12px;

  .panel-title {
    font-size: var(--kk-font-size-base);
    font-weight: 600;
    color: var(--kk-text-primary);
  }

  .panel-note {
    font-size: var(--kk-font-size-sm);
    color: var(--kk-text-muted);
  }
}

.qr-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 24px;
}

.qr-item {
  margin: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;

  figcaption {
    font-size: var(--kk-font-size-dense-md);
    color: var(--kk-text-secondary);
  }
}

.qr-frame {
  width: 200px;
  height: 200px;
  padding: 8px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  background: var(--kk-text-invert);
  cursor: zoom-in;
  transition: border-color var(--kk-transition-base), transform var(--kk-transition-base);

  &:hover {
    border-color: var(--kk-brand);
    transform: translateY(-1px);
  }
}

.qr-img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}

/* 图缺失占位：白底框里给出明确原因，别留一片空白 */
.qr-missing {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  font-size: var(--kk-font-size-sm);
  line-height: 1.7;
  color: var(--kk-text-tertiary);
  text-align: center;
  cursor: default;
}

.footnote {
  margin: 12px 0 0;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  color: var(--kk-text-muted);

  &.center {
    text-align: center;
  }
}

.notes {
  margin: 0;
  padding-left: 18px;
  font-size: var(--kk-font-size-dense-md);
  line-height: 1.8;
  color: var(--kk-text-secondary);
}

.preview-img {
  display: block;
  width: 100%;
  max-width: 360px;
  margin: 0 auto;
  border-radius: var(--kk-radius-md);
}
</style>

