<script setup lang="ts">
/**
 * 新手主链路步骤条（P0-1）
 *
 * 对齐实施方案 §4.1 七视图链路：环境自检 → 写策略 → 跑回测 → 账户准备 → 启动运行。
 * 五个步骤全部可达：账户管理（/agent/accounts）已上线，不再灰显占位（走查 B10）。
 * 实盘闸门仍由「信任 + 模拟」统一口径控制，步骤条本身不承诺可开实盘。
 *
 * 仅简洁模式（STANDARD）展示；专业模式（PRO）保留高密度导航，不渲染步骤条。
 */
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useUiModeStore } from '@/stores/ui-mode'

interface LinkStep {
  key: string
  label: string
  /** 可达步骤的落地路由；占位步骤留空 */
  route?: string
  /** 命中当前路由的前缀 */
  match: string[]
  /** 占位步骤：不可点击，仅说明后续开放 */
  locked?: boolean
  lockedTip?: string
}

const STEPS: LinkStep[] = [
  {
    key: 'env',
    label: '环境自检',
    route: '/agent/settings',
    match: ['/agent/settings'],
  },
  {
    key: 'strategy',
    label: '写策略',
    route: '/agent/strategy',
    match: ['/agent/strategy'],
  },
  {
    key: 'backtest',
    label: '跑回测',
    route: '/agent/backtest',
    match: ['/agent/backtest'],
  },
  {
    key: 'account',
    label: '账户准备',
    // B10：账户管理页已可用，主链路第 4 步不应再灰显
    route: '/agent/accounts',
    match: ['/agent/accounts'],
  },
  {
    key: 'launch',
    // 与左侧导航「策略监控」同名：同一页在步骤条里叫「运行监控」会让人以为还有另一个页面
    label: '策略监控',
    route: '/agent/monitor',
    match: ['/agent/runs', '/agent/monitor'],
  },
]

const route = useRoute()
const router = useRouter()
const uiMode = useUiModeStore()

const currentIndex = computed(() => {
  const idx = STEPS.findIndex((s) => s.match.some((m) => route.path === m || route.path.startsWith(`${m}/`)))
  return idx >= 0 ? idx : -1
})

function onSelect(step: LinkStep, index: number) {
  if (step.locked) {
    ElMessage.info(step.lockedTip || '该环节尚未开放')
    return
  }
  if (!step.route || index === currentIndex.value) return
  router.push(step.route).catch(() => {})
}

function stepState(index: number, step: LinkStep): 'done' | 'current' | 'todo' | 'locked' {
  if (step.locked) return 'locked'
  if (index === currentIndex.value) return 'current'
  if (currentIndex.value >= 0 && index < currentIndex.value) return 'done'
  return 'todo'
}
</script>

<template>
  <nav v-if="uiMode.isStandard" class="link-stepper" aria-label="新手主链路">
    <template v-for="(step, i) in STEPS" :key="step.key">
      <button
        class="step"
        :class="`step--${stepState(i, step)}`"
        :disabled="step.locked"
        :title="step.locked ? step.lockedTip : step.label"
        @click="onSelect(step, i)"
      >
        <span class="step-dot">{{ i + 1 }}</span>
        <span class="step-label">{{ step.label }}</span>
      </button>
      <span v-if="i < STEPS.length - 1" class="step-line" :class="{ 'line-done': i < currentIndex }" />
    </template>
  </nav>
</template>

<style scoped lang="scss">
.link-stepper {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
  margin-bottom: 14px;
  padding: 10px 12px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.step {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 4px 6px;
  border: none;
  background: transparent;
  color: var(--kk-text-tertiary);
  font-size: var(--kk-font-size-dense-md);
  cursor: pointer;
  border-radius: var(--kk-radius-sm);

  &:hover:not(:disabled) {
    color: var(--kk-text-primary);
  }

  &:disabled {
    cursor: not-allowed;
    opacity: 0.55;
  }
}

.step-dot {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  border: 1px solid var(--kk-border-card);
  font-size: var(--kk-font-size-xs);
  font-family: var(--kk-font-family-numeric, inherit);
  background: var(--kk-bg-card-hover, transparent);
}

.step--current .step-dot {
  border-color: var(--kk-brand);
  background: var(--kk-brand);
  color: var(--kk-text-on-primary);
  font-weight: 600;
}

.step--current .step-label {
  color: var(--kk-text-primary);
  font-weight: 600;
}

.step--done .step-dot {
  border-color: var(--kk-brand);
  color: var(--kk-brand);
}

.step--locked .step-dot {
  border-style: dashed;
}

.step-line {
  flex: 1;
  min-width: 16px;
  height: 1px;
  background: var(--kk-border-card);

  &.line-done {
    background: var(--kk-brand);
    opacity: 0.5;
  }
}
</style>
