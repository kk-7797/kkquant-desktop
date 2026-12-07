<script setup lang="ts">
// 回测解释卡（W5-4）。两条纪律必须显示出来：
// ① 每个数字都要能回到报告里找到同值——卡上直接给"数字核对 N/N"和 refs 路径；
// ② 判不了的要说判不了（verdict=unknown），不拿"没有样本外"当"没问题"。
import { computed } from 'vue'
import type { LocalBacktestExplanation } from '@/api/modules/local'

const props = defineProps<{ explanation: LocalBacktestExplanation }>()

const verify = computed(() => props.explanation.verification)
const verdictText = { ok: '通过', warn: '留意', unknown: '判不了' } as const
</script>

<template>
  <div class="explain-card">
    <div class="head">
      <span class="title">这份回测在说什么</span>
      <span class="verify" :class="verify.passed ? 'ok' : 'bad'">
        数字核对 {{ verify.verified }}/{{ verify.total }}
      </span>
    </div>

    <div v-if="!verify.passed" class="unverified">
      这些数字在报告里找不到同值：{{ verify.unverified.join('、') }}
    </div>

    <div v-if="explanation.market_source === 'offline_sample'" class="sample-note">
      本次回测用的是随包内置样例行情（断网可用），不是这只标的的真实历史。
    </div>

    <div v-if="!explanation.has_report" class="no-report">
      没有可解释的回测结果。
    </div>

    <div v-if="explanation.metrics.length" class="group">
      <div class="label">指标</div>
      <div v-for="m in explanation.metrics" :key="m.key" class="row">
        <span class="text">{{ m.text }}</span>
        <span class="refs">{{ m.refs.join(' · ') }}</span>
      </div>
    </div>

    <div v-if="explanation.sample.length" class="group">
      <div class="label">样本区间</div>
      <div v-for="s in explanation.sample" :key="s.key" class="row">
        <span class="text">{{ s.text }}</span>
      </div>
    </div>

    <div v-if="explanation.overfitting.length" class="group">
      <div class="label">过拟合风险</div>
      <div v-for="c in explanation.overfitting" :key="c.key" class="row check">
        <span class="verdict" :class="c.verdict">{{ verdictText[c.verdict] }}</span>
        <span class="text"><b>{{ c.label }}</b> {{ c.detail }}</span>
      </div>
    </div>

    <div v-if="explanation.failure_conditions.length" class="group">
      <div class="label">什么情况下这套结论会失效</div>
      <ul>
        <li v-for="f in explanation.failure_conditions" :key="f.key">{{ f.text }}</li>
      </ul>
    </div>

    <div v-if="explanation.limits.length" class="group limits">
      <div class="label">这份解释没有做的事情</div>
      <ul>
        <li v-for="l in explanation.limits" :key="l">{{ l }}</li>
      </ul>
    </div>
  </div>
</template>

<style scoped lang="scss">
.explain-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.title {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-text-primary);
}

.verify {
  padding: 2px 8px;
  font-size: var(--kk-font-size-sm);
  border-radius: var(--kk-radius-card-sm);

  &.ok {
    color: var(--kk-color-success, #12b76a);
    background: color-mix(in oklab, var(--kk-color-success, #12b76a) 12%, transparent);
  }

  &.bad {
    color: var(--kk-color-danger, #d92d20);
    background: color-mix(in oklab, var(--kk-color-danger, #d92d20) 12%, transparent);
  }
}

.unverified,
.no-report {
  padding: 8px 10px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-color-danger, #d92d20);
  border: 1px solid color-mix(in oklab, var(--kk-color-danger, #d92d20) 40%, transparent);
  border-radius: var(--kk-radius-sm);
}

.sample-note {
  padding: 6px 10px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-color-warning, #dc6803);
  border: 1px solid color-mix(in oklab, var(--kk-color-warning, #dc6803) 40%, transparent);
  border-radius: var(--kk-radius-sm);
}

.group {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.label {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary);
}

.row {
  display: flex;
  flex-direction: column;
  gap: 1px;
  padding: 3px 0;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-primary);
}

.check {
  flex-direction: row;
  gap: 8px;
  align-items: baseline;
}

.verdict {
  flex: none;
  padding: 1px 6px;
  font-size: var(--kk-font-size-xs);
  border-radius: var(--kk-radius-sm);

  &.ok { color: var(--kk-color-success, #12b76a); background: color-mix(in oklab, var(--kk-color-success, #12b76a) 10%, transparent); }
  &.warn { color: var(--kk-color-warning, #dc6803); background: color-mix(in oklab, var(--kk-color-warning, #dc6803) 10%, transparent); }
  &.unknown { color: var(--kk-text-muted); border: 1px solid var(--kk-border-card); }
}

.refs {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
  word-break: break-all;
}

ul {
  margin: 2px 0 0;
  padding-left: 16px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.limits ul {
  color: var(--kk-text-muted);
}
</style>
