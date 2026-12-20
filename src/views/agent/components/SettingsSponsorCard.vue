<script setup lang="ts">
import { ref } from 'vue'
import { Star } from '@element-plus/icons-vue'
import { SPONSOR_CARDS } from '@/constants/sponsor'

// 卡片配置与「打赏作者」页共用 src/constants/sponsor.ts，避免两处各写一份后漂移。
const sponsorCards = SPONSOR_CARDS
const sponsorOpen = ref(false)

function openSponsor() {
  sponsorOpen.value = true
}
</script>

<template>
  <section class="st-card sponsor-card span-2">
    <div class="st-row">
      <div class="row-main">
        <div class="row-title">支持作者</div>
        <div class="row-desc">
          本工具免费开放；若对你有帮助，可扫码打赏。所得款项将用于云端线上部署与服务维护。
        </div>
      </div>
      <div class="row-action">
        <el-button size="small" type="primary" plain :icon="Star" @click="openSponsor">查看收款码</el-button>
      </div>
    </div>

    <el-dialog v-model="sponsorOpen" title="支持作者" width="420px" align-center>
      <p class="sponsor-note">
        打赏纯属自愿，不影响任何功能使用。所得款项将用于云端线上部署、服务器与模型网关等服务维护。
      </p>
      <div class="sponsor-grid">
        <figure v-for="card in sponsorCards" :key="card.key" class="sponsor-item">
          <div class="sponsor-qr">
            <img v-if="card.src" :src="card.src" :alt="`${card.label}收款码`" class="sponsor-img" />
            <div v-else class="sponsor-placeholder">
              <span class="sp-placeholder-tip">收款码待添加</span>
              <span class="sp-placeholder-sub">{{ card.label }} · {{ card.hint }}</span>
            </div>
          </div>
          <figcaption>{{ card.label }}</figcaption>
        </figure>
      </div>
      <p class="sponsor-footnote">扫码前请核对收款主体；打赏后不提供发票与订单凭证。</p>
    </el-dialog>
  </section>
</template>

<style scoped lang="scss">
.st-card {
  container-type: inline-size;
  margin-bottom: 14px;
  overflow: hidden;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.st-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 16px;
  padding: 12px 16px;
}

.row-main {
  flex: 1;
  min-width: 0;
}

.row-title {
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-primary);
}

.row-desc {
  margin-top: 3px;
  font-size: var(--kk-font-size-sm);
  line-height: 1.55;
  color: var(--kk-text-muted);
}

.row-action {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-start;
  gap: 8px;

  .el-button + .el-button {
    margin-left: 0;
  }
}

/* 支持作者 */
.sponsor-card {
  border-color: var(--kk-border-card);
}

.sponsor-note {
  margin: 0 0 16px;
  font-size: var(--kk-font-size-dense-md);
  line-height: 1.65;
  color: var(--kk-text-muted);
}

.sponsor-grid {
  display: flex;
  justify-content: center;
  gap: 24px;
  flex-wrap: wrap;
}

.sponsor-item {
  margin: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;

  figcaption {
    font-size: var(--kk-font-size-sm);
    color: var(--kk-text-secondary);
  }
}

.sponsor-qr {
  width: 188px;
  height: 188px;
  border-radius: var(--kk-radius-md);
  border: 1px solid var(--kk-border-card);
  background: var(--kk-bg-card);
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}

.sponsor-img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.sponsor-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  color: var(--kk-text-muted);
}

.sp-placeholder-tip {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
}

.sp-placeholder-sub {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-faint, var(--kk-text-muted));
}

.sponsor-footnote {
  margin: 16px 0 0;
  font-size: var(--kk-font-size-dense-sm);
  line-height: 1.6;
  color: var(--kk-text-faint, var(--kk-text-muted));
  text-align: center;
}
</style>