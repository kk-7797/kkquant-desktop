<template>
  <!--
    委托播报跑马灯：哪条策略、买了还是卖了、哪个标的。

    放状态栏中间，只播"当前口径"（模拟 / 实盘）的单——混着播会让实盘视图里
    出现模拟单，看起来像真下了单。数据来自 /quant/workbench/tape。
  -->
  <div class="trade-tape">
    <div
      v-if="items.length"
      class="marquee"
      :style="{ '--dur': `${duration}s` }"
      @mouseenter="paused = true"
      @mouseleave="paused = false"
    >
      <div
        class="marquee-track"
        :class="{ paused }"
      >
        <span
          v-for="(it, i) in doubled"
          :key="`${it.id}-${i}`"
          class="tape-item"
          :title="tipOf(it)"
        >
          <b :class="it.action === 'BUY' ? 'tape-buy' : 'tape-sell'">{{ actionText(it.action) }}</b>
          <em class="tape-symbol font-numeric">{{ it.symbol || '—' }}</em>
          <span class="tape-strategy">{{ it.strategyName || '未关联策略' }}</span>
          <span class="tape-qty font-numeric">{{ it.quantity ? `${it.quantity}股` : '' }}</span>
          <span class="tape-time font-numeric">{{ it.time }}</span>
        </span>
      </div>
    </div>
    <span v-else class="tape-idle">{{ idleText }}</span>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useUserStore } from '@/stores/user'
import { useDesktopStore } from '@/stores/desktop'
import { getTape, type TapeItem } from '@/api/modules/workbench'

const props = withDefaults(
  defineProps<{
    /** 视图口径：模拟播模拟单，实盘播实盘单 */
    mode?: 'SIM' | 'LIVE'
    /** 一次拉多少条，也是轮播条数的上限 */
    limit?: number
    /** 轮询间隔（ms） */
    interval?: number
  }>(),
  { mode: 'SIM', limit: 24, interval: 20000 }
)

const userStore = useUserStore()
const desktopStore = useDesktopStore()

const items = ref<TapeItem[]>([])
const paused = ref(false)

/** 内容复制一份，配合 translateX(-50%) 做无缝循环 */
const doubled = computed(() => [...items.value, ...items.value])
/** 单条 4 秒、最快 24 秒；条数多就整体放慢，否则闪得看不清 */
const duration = computed(() => Math.max(24, items.value.length * 4))

const idleText = computed(() => {
  if (userStore.isStandalone) return '单机模式 · 不加载云端委托播报'
  if (desktopStore.offline) return '委托播报等待连接…'
  return '今日暂无委托'
})

function actionText(a?: string) {
  if (a === 'BUY') return '买入'
  if (a === 'SELL') return '卖出'
  return a || '未知'
}

function tipOf(it: TapeItem) {
  const qty = it.quantity ? `${it.quantity}股` : ''
  const price = it.price ? `@${it.price}` : ''
  return `${it.strategyName || '未关联策略'} · ${actionText(it.action)} ${it.symbol || ''} ${qty}${price} · ${it.time || ''}`
}

async function load() {
  // 单机模式零出网：打出去只会被拦，状态栏不该每 20 秒刷一条错误
  if (userStore.isStandalone) {
    items.value = []
    return
  }
  try {
    const resp = await getTape({ limit: props.limit, mode: props.mode })
    items.value = resp?.items ?? []
  } catch {
    // 网关不可达时保留上一帧，不要清空成"今日暂无委托"（那会像是今天没成交）
  }
}

let timer: number | null = null

onMounted(() => {
  void load()
  timer = window.setInterval(() => void load(), props.interval)
})

onUnmounted(() => {
  if (timer !== null) window.clearInterval(timer)
  timer = null
})

// 切模拟/实盘立刻换口径，不把另一边的单继续播
watch(
  () => props.mode,
  () => {
    items.value = []
    void load()
  }
)
</script>

<style scoped lang="scss">
.trade-tape {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  /* 两端渐隐，滚动进出不生硬 */
  mask-image: linear-gradient(90deg, transparent, var(--kk-mask-opaque) 18px, var(--kk-mask-opaque) calc(100% - 18px), transparent);
  -webkit-mask-image: linear-gradient(90deg, transparent, var(--kk-mask-opaque) 18px, var(--kk-mask-opaque) calc(100% - 18px), transparent);
}

.tape-idle {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
  opacity: 0.75;
  white-space: nowrap;
}

.marquee {
  width: 100%;
  overflow: hidden;
}

.marquee-track {
  display: inline-flex;
  align-items: center;
  gap: 26px;
  white-space: nowrap;
  will-change: transform;
  animation: tape-scroll var(--dur, 24s) linear infinite;

  &.paused {
    animation-play-state: paused;
  }
}

@keyframes tape-scroll {
  from {
    transform: translateX(0);
  }
  to {
    transform: translateX(-50%);
  }
}

.tape-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: var(--kk-font-size-xs);
  line-height: 1;
  cursor: default;
}

.tape-buy {
  padding: 1px 5px;
  border-radius: var(--kk-radius-2xs);
  font-weight: 600;
  color: var(--kk-danger);
  background: var(--kk-a-red-140);
}

.tape-sell {
  padding: 1px 5px;
  border-radius: var(--kk-radius-2xs);
  font-weight: 600;
  color: var(--kk-success);
  background: var(--kk-a-emerald2-140);
}

.tape-symbol {
  font-weight: 600;
  color: var(--kk-text-primary);
}

.tape-strategy {
  color: var(--kk-text-secondary);
}

.tape-qty {
  color: var(--kk-text-muted);
}

.tape-time {
  color: var(--kk-text-muted);
  opacity: 0.8;
}
</style>
