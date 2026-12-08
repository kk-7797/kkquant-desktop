<template>
  <div class="tabs-view">
    <div class="tabs-scroll">
      <div
        v-for="tab in tabs"
        :key="tab.path"
        ref="tabRefs"
        class="tab-item"
        :class="{ active: tab.path === activePath }"
        @click="$emit('activate', tab.path)"
      >
        <el-icon
          v-if="tab.icon"
          class="tab-icon"
        >
          <component :is="tab.icon" />
        </el-icon>
        <span class="tab-title">{{ tab.title }}</span>
        <button
          v-if="tab.closable"
          class="tab-close"
          @click.stop="$emit('close', tab.path)"
        >
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
          >
            <path d="M18 6L6 18M6 6l12 12" />
          </svg>
        </button>
      </div>
    </div>

    <div
      v-if="isTauri"
      class="tabs-actions"
    >
      <TopToolbar />
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, watch, nextTick } from 'vue'
import type { TabItem } from '@/stores/app'
import TopToolbar from './TopToolbar.vue'
import { isTauriEnv } from '@/config/server'

const isTauri = isTauriEnv()

const props = defineProps<{
  tabs: TabItem[]
  activePath: string
}>()

defineEmits<{
  activate: [path: string]
  close: [path: string]
}>()

const tabRefs = ref<HTMLElement[]>([])

watch(() => props.activePath, async () => {
  await nextTick()
  const activeIdx = props.tabs.findIndex((t) => t.path === props.activePath)
  if (activeIdx >= 0 && tabRefs.value[activeIdx]) {
    tabRefs.value[activeIdx].scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'nearest' })
  }
}, { flush: 'post' })
</script>

<style scoped lang="scss">
.tabs-view {
  height: var(--kk-tabs-h);
  display: flex;
  align-items: stretch;
  // 大面板不用毛玻璃（同 Sidebar.vue 说明）
  background: var(--kk-bg-card);
  border-bottom: 1px solid var(--kk-border-highlight);
  flex-shrink: 0;
}

.tabs-scroll {
  flex: 1;
  display: flex;
  align-items: stretch;
  gap: 2px;
  padding: 0 8px;
  overflow-x: auto;
  overflow-y: hidden;

  &::-webkit-scrollbar {
    height: 0;
  }
  scrollbar-width: none;
}

.tabs-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 0 8px 0 4px;
  flex-shrink: 0;
  border-left: 1px solid var(--kk-border-highlight);
}

.tab-item {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 0 14px;
  min-width: 80px;
  max-width: 200px;
  border-radius: var(--kk-radius-sm) var(--kk-radius-sm) 0 0;
  background: var(--kk-bg-tab);
  border: 1px solid transparent;
  border-bottom: none;
  color: var(--kk-text-secondary);
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
  transition: all var(--kk-transition-fast);
  white-space: nowrap;
  flex-shrink: 0;
  position: relative;

  &:hover {
    background: var(--kk-bg-hover);
    color: var(--kk-text-primary);
  }

  &.active {
    background: var(--kk-bg-tab-active);
    color: var(--kk-text-primary);
    font-weight: 500;
    border-color: var(--kk-border);
    border-bottom-color: var(--kk-bg-tab-active);
    top: 1px;
    z-index: 1;
  }
}

.tab-icon {
  font-size: var(--kk-font-size-base);
  flex-shrink: 0;
}

.tab-title {
  overflow: hidden;
  text-overflow: ellipsis;
  flex: 1;
}

.tab-close {
  width: 16px;
  height: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--kk-radius-sm);
  color: var(--kk-text-tertiary);
  transition: all var(--kk-transition-fast);
  flex-shrink: 0;

  svg {
    width: 12px;
    height: 12px;
  }

  &:hover {
    background: var(--kk-bg-hover);
    color: var(--kk-text-primary);
  }
}
</style>
