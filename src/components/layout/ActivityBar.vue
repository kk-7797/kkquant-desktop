<template>
  <nav class="activity-bar">
    <el-tooltip
      v-for="item in activities"
      :key="item.id"
      placement="right"
      :show-after="200"
      :disabled="!termDef(item.id)"
    >
      <template #content>
        <div class="nav-tip">
          <div class="nav-tip__title">{{ item.label }}（{{ item.shortcut }}）</div>
          <div v-if="termDef(item.id)" class="nav-tip__desc">{{ termDef(item.id) }}</div>
        </div>
      </template>
      <button
        class="activity-item"
        :class="{ active: item.id === activeId }"
        :title="item.label + ' (' + item.shortcut + ')'"
        @click="$emit('select', item.id)"
      >
        <el-icon class="activity-icon">
          <component :is="iconMap[item.icon] || HomeFilled" />
        </el-icon>
        <span
          v-if="badgeMap?.[item.id]"
          class="activity-badge"
        />
      </button>
    </el-tooltip>
  </nav>
</template>

<script setup lang="ts">
import {
  HomeFilled, Search, Document, Monitor, DataAnalysis,
  TrendCharts, Bell, User, Files, MagicStick,
  DataLine, Wallet, VideoPlay, Warning,
} from '@element-plus/icons-vue'
import type { ActivityItem } from '@/config/activities'
import type { Component } from 'vue'
import { getTerm } from '@/data/glossary'

defineProps<{
  activities: ActivityItem[]
  activeId: string
  badgeMap?: Record<string, boolean>
}>()

defineEmits<{
  select: [id: string]
}>()

const iconMap: Record<string, Component> = {
  HomeFilled, Search, Document, Monitor, DataAnalysis,
  TrendCharts, Bell, User, Files, MagicStick,
  DataLine, Wallet, VideoPlay, Warning,
}

/** 取导航项的术语解释（无则空串，tooltip 会被禁用） */
function termDef(id: string): string {
  return getTerm(id)?.definition ?? ''
}
</script>

<style scoped lang="scss">
.activity-bar {
  width: var(--kk-activity-w);
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 8px 0;
  gap: 6px;
  // 大面板不用毛玻璃（同 Sidebar.vue 说明）
  background: var(--kk-bg-card);
  border-right: 1px solid var(--kk-border-highlight);
  flex-shrink: 0;
  overflow: hidden;
}

.activity-item {
  width: 44px;
  height: 44px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--kk-radius-md);
  color: var(--kk-text-secondary);
  transition: all var(--kk-transition-base);
  position: relative;
  flex-shrink: 0;

  &:hover {
    background: var(--kk-bg-hover);
    color: var(--kk-text-primary);
  }

  &.active {
    background: var(--kk-color-primary-50);
    color: var(--kk-text-primary);

    &::before {
      content: '';
      position: absolute;
      left: -6px;
      top: 10px;
      bottom: 10px;
      width: 3px;
      border-radius: 0 var(--kk-radius-pill) var(--kk-radius-pill) 0;
      background: var(--kk-brand);
    }
  }
}

.activity-icon {
  font-size: var(--kk-font-size-title);
}

.activity-badge {
  position: absolute;
  top: 6px;
  right: 8px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--kk-color-danger);
  border: 1.5px solid var(--kk-bg-activity);
}
</style>

<!-- 导航悬浮解释（el-tooltip 内容经 teleport 渲染，需全局样式） -->
<style>
.nav-tip__title {
  font-weight: 600;
  margin-bottom: 4px;
  line-height: 1.4;
}
.nav-tip__desc {
  max-width: 220px;
  font-size: var(--kk-font-size-sm);
  line-height: 1.5;
  opacity: 0.85;
  white-space: normal;
}
</style>
