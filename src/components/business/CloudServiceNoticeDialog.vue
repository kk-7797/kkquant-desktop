<script setup lang="ts">
/**
 * 「云端服务还没部署」提示框（2026-11-22 用户口径）。
 *
 * 背景：在线模式的云端运行 / 云端回测 / 托管 / 手机远程都依赖云端服务器，
 * 目前没有资金部署，这些能力实际打不开。用户要求在选择在线模式时把实情说清楚，
 * 并给出「愿意支持可以打赏，有钱了就部署云服务」的出口。
 *
 * 收款码复用 `src/constants/sponsor.ts`，与「打赏作者」页、设置页同一份配置，
 * 换图只改一处；打赏依旧不影响任何功能。
 */
import { computed, ref } from 'vue'
import { SPONSOR_CARDS, type SponsorCard } from '@/constants/sponsor'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'continue'): void
  (e: 'standalone'): void
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value)
})

const cards = SPONSOR_CARDS

/** 图缺失时给明确占位，不让用户盯着白框 */
const brokenKeys = ref<string[]>([])

function onQrError(card: SponsorCard) {
  if (!brokenKeys.value.includes(card.key)) brokenKeys.value.push(card.key)
}
</script>

<template>
  <el-dialog
    v-model="visible"
    title="云端服务还没部署"
    width="520px"
    align-center
    class="cloud-notice-dialog"
    data-test="cloud-notice-dialog"
  >
    <div class="cn-body">
      <p>
        在线模式里的<strong>云端运行、云端回测、托管、手机远程</strong>都要跑在云端服务器上，
        目前还没有足够的资金把服务器部署起来，所以这几项暂时用不了。
      </p>
      <p>
        本机功能不受影响：策略开发、回测、模拟盘 / 实盘运行、风控与复盘都在你自己的电脑上跑，
        客户端始终不设锁、不收费。
      </p>
      <p>
        如果愿意支持一下，可以扫码打赏；等攒够部署费用，云服务就上线，届时照旧免费开放。
      </p>

      <div class="cn-qr-grid">
        <figure v-for="card in cards" :key="card.key" class="cn-qr">
          <div class="cn-qr-frame">
            <img
              v-if="!brokenKeys.includes(card.key)"
              :src="card.src"
              :alt="`${card.label}收款码`"
              @error="onQrError(card)"
            />
            <span v-else class="cn-qr-missing">收款码图片缺失</span>
          </div>
          <figcaption>{{ card.hint }}</figcaption>
        </figure>
      </div>

      <p class="cn-foot">打赏完全自愿，不影响任何功能；钱只用于云端部署与服务器维护。</p>
    </div>

    <template #footer>
      <el-button @click="emit('standalone')">先回单机模式</el-button>
      <el-button type="primary" @click="emit('continue')">仍然登录在线模式</el-button>
    </template>
  </el-dialog>
</template>

<style scoped lang="scss">
.cn-body {
  font-size: var(--kk-font-size-body);
  line-height: 1.75;
  color: var(--kk-text-secondary);

  p {
    margin: 0 0 10px;
  }

  strong {
    color: var(--kk-text-primary);
    font-weight: 600;
  }
}

.cn-qr-grid {
  display: flex;
  justify-content: center;
  gap: 20px;
  margin: 14px 0 4px;
}

.cn-qr {
  margin: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;

  figcaption {
    font-size: var(--kk-font-size-sm);
    color: var(--kk-text-muted);
  }
}

.cn-qr-frame {
  width: 132px;
  height: 132px;
  padding: 6px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  background: var(--kk-text-invert);

  img {
    width: 100%;
    height: 100%;
    object-fit: contain;
  }
}

.cn-qr-missing {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary);
}

.cn-foot {
  margin: 6px 0 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
  text-align: center;
}
</style>
