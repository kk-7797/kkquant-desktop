<!-- 策略库卡（B3-4-1 1d）：展示本机/共享策略列表与状态；跳转与 Agent 起草经事件上交父层，列表口径不换算。 -->
<template>
  <section class="wb-card">
    <header class="wb-card-head">
      <span class="wb-card-title">
        策略库
        <em v-if="strategies.length">
          (本机 {{ localCount }}<span v-if="standalone"> · 共享需在线</span><span v-else> · 共享 {{ sharedCount }}</span>)
        </em>
      </span>
      <button class="wb-link" @click="emit('open')">
        去策略开发
      </button>
    </header>

    <div v-if="loading" class="wb-empty">
      读取中…
    </div>
    <div v-else-if="error" class="wb-empty error">
      {{ error }}
    </div>
    <div v-else-if="!strategies.length" class="wb-empty">
      两个库都还没有策略
      <el-button
        link
        type="primary"
        @click="emit('draft')"
      >
        描述一个想法，让 Agent 起草
      </el-button>
    </div>
    <ul v-else class="wb-list wb-list--compact">
      <li
        v-for="s in strategies.slice(0, 4)"
        :key="s.key"
        class="wb-strategy"
      >
        <span class="wb-strategy-name">{{ s.name }}</span>
        <span class="wb-strategy-origin">{{ s.origin === 'local' ? '本机' : '共享' }}</span>
        <span
          class="wb-strategy-tag"
          :class="strategyStatusText(s.status).tone"
        >
          {{ strategyStatusText(s.status).text }}
        </span>
        <span
          v-if="s.version !== null"
          class="wb-strategy-version"
        >v{{ s.version }}</span>
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import type { LibraryStrategy } from '@/api/modules/strategy-library'
import { strategyStatusText } from '@/utils/personal-workbench'

defineProps<{
  strategies: LibraryStrategy[]
  loading: boolean
  error: string
  localCount: number
  sharedCount: number
  standalone: boolean
}>()

const emit = defineEmits<{
  /** 跳转策略开发页 */
  open: []
  /** 空态：唤起智能体按想法起草策略 */
  draft: []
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

  em {
    font-style: normal;
    font-size: var(--kk-font-size-body);
    color: var(--kk-text-muted);
  }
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

.wb-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.wb-list--compact {
  gap: 8px;
}

.wb-strategy {
  display: flex;
  align-items: center;
  gap: 8px;
}

.wb-strategy-name {
  flex: 1;
  min-width: 0;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.wb-strategy-origin {
  flex: 0 0 auto;
  font-size: var(--kk-font-size-xs);
  line-height: 1;
  padding: 2px 5px;
  border-radius: var(--kk-radius-xs);
  color: var(--kk-text-muted);
  border: 1px solid var(--kk-border-highlight);
}

.wb-strategy-tag {
  font-size: var(--kk-font-size-xs);
  padding: 1px 6px;
  border-radius: var(--kk-radius-sm);
  border: 1px solid currentColor;
  flex-shrink: 0;

  &.ok { color: var(--el-color-success); }
  &.warn { color: var(--el-color-warning); }
  &.error { color: var(--el-color-danger); }
  &.muted { color: var(--kk-text-muted); }
}

.wb-strategy-version {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
  flex-shrink: 0;
}
</style>
