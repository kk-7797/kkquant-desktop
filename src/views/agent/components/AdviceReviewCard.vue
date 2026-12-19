<!-- 最近复盘卡（B3-4-1 1d）：建议统计与信任阶梯；台账跳转经事件上交父层，统计口径不换算。 -->
<template>
  <section class="wb-card">
    <header class="wb-card-head">
      <span class="wb-card-title">最近复盘</span>
      <span class="wb-card-hint">本机台账</span>
      <button class="wb-link" @click="emit('openLedger')">
        看全部台账 →
      </button>
    </header>

    <div v-if="loading" class="wb-empty">
      读取中…
    </div>
    <div v-else-if="error" class="wb-empty error">
      {{ error }}
    </div>
    <template v-else>
      <p class="wb-stats-line">
        {{ adviceStatsLine(stats) }}
      </p>
      <p class="wb-note">
        台账页按「全部日期」列出记录，这张卡只统计上面的时间窗；两边数字不一样是口径不同，不是算错。
      </p>
      <div v-if="trust" class="wb-trust">
        <div class="wb-trust-head">
          <span>信任 {{ trust.current_level }} → {{ trust.target_level }}</span>
          <span class="wb-trust-progress">样本 {{ trust.samples }}/{{ trust.samples_needed }}</span>
        </div>
        <ul v-if="trust.blockers.length" class="wb-trust-blockers">
          <li
            v-for="b in trust.blockers.slice(0, 2)"
            :key="b"
          >
            {{ b }}
          </li>
        </ul>
        <p v-else class="wb-note">
          已满足升级条件，可在设置里确认升级。
        </p>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
import type { LocalAdviceStats, LocalTrust } from '@/api/modules/local'
import { adviceStatsLine } from '@/utils/personal-workbench'

defineProps<{
  loading: boolean
  error: string
  stats: LocalAdviceStats | null
  trust: LocalTrust | null
}>()

const emit = defineEmits<{
  /** 跳转本机台账页 */
  openLedger: []
}>()
</script>

<style scoped lang="scss">
.wb-card {
  display: flex;
  flex-direction: column;
  min-height: 210px;
  padding: 14px 16px 16px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  box-shadow: var(--kk-shadow-sm);
}

.wb-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.wb-card-title {
  font-size: var(--kk-font-size-md);
  font-weight: 600;
  color: var(--kk-text-primary);
}

.wb-card-hint {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.wb-link {
  padding: 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-brand);
  background: transparent;
  border: none;
  cursor: pointer;

  &:hover {
    text-decoration: underline;
  }
}

.wb-empty {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  padding: 12px 0;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-muted);

  &.error {
    color: var(--el-color-danger);
  }
}

.wb-note {
  margin: 8px 0 0;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  color: var(--kk-text-muted);
}

.wb-stats-line {
  margin: 2px 0 0;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-secondary);
}

.wb-trust {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px dashed var(--kk-border-card);
}

.wb-trust-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-primary);
}

.wb-trust-progress {
  color: var(--kk-text-muted);
}

.wb-trust-blockers {
  margin: 8px 0 0;
  padding-left: 16px;
  font-size: var(--kk-font-size-sm);
  line-height: 1.7;
  color: var(--kk-text-muted);
}
</style>
