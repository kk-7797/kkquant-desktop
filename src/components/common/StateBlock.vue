<template>
  <div class="state-block" :class="[`state-block--${size}`]" role="status">
    <div class="state-block__icon" aria-hidden="true">
      <el-icon :size="iconSize">
        <component :is="resolvedIcon" />
      </el-icon>
    </div>
    <div class="state-block__title">{{ title }}</div>
    <div v-if="description" class="state-block__desc">{{ description }}</div>
    <div v-if="$slots.default || actionText" class="state-block__action">
      <slot>
        <el-button
          v-if="actionText"
          size="small"
          :type="actionType"
          @click="$emit('action')"
        >
          {{ actionText }}
        </el-button>
      </slot>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * StateBlock —— 统一空态 / 错误态 / 加载态 / 降级态展示组件
 *
 * 设计依据：《前端交互体验优化-专业投资科研平台设计-v1.0.md》§2.5 / §5.1
 * 治理目标：杜绝静默空图与「0 值冒充数据」（DEF-008 / DEF-009 / DEF-011）
 *
 * 用法：
 *   <StateBlock type="empty" title="暂无持仓" description="数据源未返回持仓数据" />
 *   <StateBlock type="degraded" title="行情暂不可用"
 *               description="数据源降级 · 原因: fuyao 未配置 API Key"
 *               action-text="查看数据源配置" @action="goDataSource" />
 */
import { computed } from 'vue'
import type { Component } from 'vue'
import {
  DocumentRemove as DocRemove,
  WarningFilled as Warn,
  Loading as Spin,
  InfoFilled as Info,
} from '@element-plus/icons-vue'

type StateType = 'empty' | 'error' | 'loading' | 'degraded' | 'info'

const props = withDefaults(
  defineProps<{
    type?: StateType
    title: string
    description?: string
    actionText?: string
    actionType?: 'primary' | 'default'
    size?: 'small' | 'default' | 'large'
    icon?: Component | string
  }>(),
  {
    type: 'empty',
    title: '',
    description: '',
    actionText: '',
    actionType: 'default',
    size: 'default',
    icon: undefined,
  },
)

defineEmits<{ action: [] }>()

const DEFAULT_META: Record<StateType, { icon: Component; tone: string }> = {
  empty: { icon: DocRemove, tone: 'var(--tx-3)' },
  error: { icon: Warn, tone: 'var(--finance-danger)' },
  loading: { icon: Spin, tone: 'var(--accent)' },
  degraded: { icon: Info, tone: 'var(--finance-warn)' },
  info: { icon: Info, tone: 'var(--tx-2)' },
}

const resolvedIcon = computed<Component>(() => {
  if (props.icon) {
    return typeof props.icon === 'string'
      ? (DEFAULT_META[props.type]?.icon ?? DocRemove)
      : props.icon
  }
  return DEFAULT_META[props.type]?.icon ?? DocRemove
})

const iconSize = computed(() => (props.size === 'large' ? 32 : props.size === 'small' ? 18 : 24))
</script>

<style scoped>
.state-block {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 32px 16px;
  color: var(--tx-2);
  text-align: center;
  min-height: 120px;
}
.state-block--small { padding: 16px 12px; min-height: 72px; }
.state-block--large { padding: 48px 24px; min-height: 180px; }

.state-block__icon {
  color: var(--tx-3);
  opacity: 0.85;
}
.state-block__title {
  font-size: var(--kk-font-size-base);
  color: var(--tx-2);
  line-height: 22px;
}
.state-block__desc {
  font-size: var(--kk-font-size-sm);
  color: var(--tx-3);
  line-height: 18px;
  max-width: 360px;
}
.state-block__action {
  margin-top: 4px;
}

/* 降级态：warn 色调，提示数据源问题而非空数据 */
.state-block--degraded .state-block__title { color: var(--finance-warn); }
.state-block--error .state-block__title { color: var(--finance-danger); }

@media (prefers-reduced-motion: reduce) {
  .state-block { transition: none; }
}
</style>
