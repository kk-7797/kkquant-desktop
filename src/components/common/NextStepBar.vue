<template>
  <div v-if="next && !closed" class="next-step-bar">
    <span class="nsb-text">下一步：{{ next.title }}</span>
    <span v-if="next.blocked_reason" class="nsb-why">{{ next.blocked_reason }}</span>
    <button class="nsb-go" @click="go">去处理 →</button>
    <button class="nsb-close" title="本次会话不再提示" @click="$emit('close')">×</button>
  </div>
</template>

<script setup lang="ts">
/**
 * 「下一步」提示条（P2）
 *
 * 只吃 `useLifecycleSummary` 的步骤结果，不发任何请求；
 * 关闭仅在会话内记住（由使用方决定是否持久化），不写后端。
 */
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import type { LifecycleStep } from '@/composables/useLifecycleSummary'

const props = withDefaults(defineProps<{ steps: LifecycleStep[]; closed?: boolean }>(), {
  closed: false
})

defineEmits<{ close: [] }>()

const router = useRouter()
const next = computed(() => props.steps.find((s) => !s.done) ?? null)

function go() {
  if (!next.value) return
  router.push(next.value.next_path).catch(() => {})
}
</script>

<style scoped>
.next-step-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 9px 12px;
  border: 1px dashed var(--bk-accent-line, var(--accent));
  background: var(--bk-accent-soft, var(--kk-accent-soft));
  border-radius: var(--kk-radius-card-sm);
  font-size: 12.5px;
  color: var(--bk-text, var(--tx-1));
}
.nsb-text {
  font-weight: 600;
}
.nsb-why {
  color: var(--bk-muted, var(--tx-2));
  font-size: 11.5px;
}
.nsb-go {
  margin-left: auto;
  border: 1px solid var(--bk-accent-line, var(--accent));
  background: transparent;
  color: var(--bk-accent, var(--accent));
  border-radius: 9px;
  padding: 5px 10px;
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
  font-family: inherit;
}
.nsb-go:hover {
  background: var(--bk-accent-soft, var(--kk-accent-soft));
}
.nsb-close {
  border: 0;
  background: transparent;
  color: var(--bk-faint, var(--tx-3));
  font-size: var(--kk-font-size-base);
  cursor: pointer;
  line-height: 1;
  padding: 2px 4px;
}
</style>