<template>
  <aside
    class="sidebar"
    :class="{ collapsed: app.sidebarCollapsed }"
  >
    <div class="sidebar-header">
      <span class="sidebar-title">{{ currentActivityLabel }}</span>
      <div class="sidebar-header-right">
        <button
          class="collapse-btn"
          :aria-expanded="!app.sidebarCollapsed"
          :aria-label="app.sidebarCollapsed ? '展开侧边栏' : '收起侧边栏'"
          title="收起/展开"
          @click="app.toggleSidebar"
        >
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
          >
            <polyline points="15 18 9 12 15 6" />
          </svg>
        </button>
      </div>
    </div>

    <div
      v-if="isWorkbench && !app.sidebarCollapsed"
      class="workbench-quick-access"
    >
      <div class="qa-section">
        <div class="qa-title">
          常用功能
        </div>
        <button
          v-for="item in quickEntries"
          :key="item.id"
          class="qa-item"
          @click="setActive(item.id)"
        >
          <el-icon class="qa-icon">
            <component :is="iconMap[item.icon] || HomeFilled" />
          </el-icon>
          <span class="qa-label">{{ item.label }}</span>
        </button>
      </div>
      <div
        v-if="recentTabs.length"
        class="qa-section"
      >
        <div class="qa-title">
          最近访问
        </div>
        <button
          v-for="tab in recentTabs"
          :key="tab.path"
          class="qa-item"
          @click="goTo(tab.path)"
        >
          <el-icon class="qa-icon">
            <Clock />
          </el-icon>
          <span class="qa-label">{{ tab.title }}</span>
        </button>
      </div>
    </div>
    <div
      v-else-if="isWorkbench && app.sidebarCollapsed"
      class="workbench-quick-access-collapsed"
    >
      <button
        v-for="item in quickEntries"
        :key="item.id"
        class="qa-item-collapsed"
        :title="item.label"
        @click="setActive(item.id)"
      >
        <el-icon>
          <component :is="iconMap[item.icon] || HomeFilled" />
        </el-icon>
      </button>
    </div>

    <div
      v-else-if="subMenus.length === 0"
      class="sidebar-empty"
    >
      <span class="empty-text">{{ app.sidebarCollapsed ? '' : '暂无子菜单' }}</span>
    </div>

    <nav
      v-else
      class="sidebar-nav"
    >
      <sidebar-item
        v-for="menu in subMenus"
        :key="menu.menuId"
        :item="menu"
        :level="0"
      />
    </nav>
  </aside>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import {
  HomeFilled, Search, Document, Monitor, DataAnalysis,
  TrendCharts, Bell, User, Clock,
} from '@element-plus/icons-vue'
import type { Component } from 'vue'
import { useAppStore } from '@/stores/app'
import { useActivityNav } from '@/composables/useActivityNav'
import SidebarItem from '@/components/SidebarItem.vue'

const router = useRouter()
const app = useAppStore()
const { currentSubMenus: subMenus, setActive, activities } = useActivityNav()

const iconMap: Record<string, Component> = {
  HomeFilled, Search, Document, Monitor, DataAnalysis,
  TrendCharts, Bell, User,
}

const isWorkbench = computed(() => app.activeActivity === 'workbench')

const currentActivityLabel = computed(() => {
  const a = activities.find((item) => item.id === app.activeActivity)
  return a?.label || '工作台'
})

const quickEntries = computed(() =>
  activities.filter((a) => a.menuGroupId).sort((a, b) => a.order - b.order)
)

const recentTabs = computed(() =>
  app.tabs.filter((t) => t.path !== '/home' && t.closable).slice(-6).reverse()
)

function goTo(path: string) {
  router.push(path).catch(() => {})
}
</script>

<style scoped lang="scss">
.sidebar {
  width: var(--kk-sidebar-w);
  // 大面板不用毛玻璃：在无 GPU 合成（远程桌面/虚拟机/软件渲染）的环境下，
  // 带 backdrop-filter 的整块子树会一条都不绘制，表现为「登录后整页空白」。
  background: var(--kk-bg-card);
  border-right: 1px solid var(--kk-border-highlight);
  display: flex;
  flex-direction: column;
  transition: width var(--kk-transition-spring), background-color var(--kk-transition-base), border-color var(--kk-transition-base);
  overflow: hidden;
  flex-shrink: 0;
  &.collapsed { width: var(--kk-sidebar-w-collapsed); }
}

.sidebar-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 12px 12px;
  flex-shrink: 0;
}

.sidebar-header-right {
  display: flex;
  align-items: center;
  gap: 6px;
}

.sidebar-title {
  font-size: var(--kk-font-size-xs);
  text-transform: uppercase;
  letter-spacing: 0.6px;
  color: var(--kk-text-muted);
  font-weight: 600;
  white-space: nowrap;
  transition: opacity var(--kk-transition-base);
}
.sidebar.collapsed .sidebar-title { opacity: 0; }

.collapse-btn {
  width: 24px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--kk-radius-sm);
  color: var(--kk-text-tertiary);
  transition: all var(--kk-transition-base);
  flex-shrink: 0;
  &:hover { background: var(--kk-bg-hover); color: var(--kk-text-primary); }
  svg {
    width: 14px;
    height: 14px;
    transition: transform var(--kk-transition-spring);
  }
}
.sidebar.collapsed .collapse-btn svg { transform: rotate(180deg); }

.sidebar-empty {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  .empty-text {
    font-size: var(--kk-font-size-sm);
    color: var(--kk-text-muted);
  }
}

.sidebar-nav {
  flex: 1;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 4px 0 16px;
}

/* 收起态：隐藏文字，只留图标 */
.sidebar.collapsed {
  :deep(.nav-group-title) { display: none; }
  :deep(.nav-label) { display: none; }
  :deep(.nav-item) {
    padding-left: 0 !important;
    padding-right: 0;
    justify-content: center;
    border-left: none;
  }
  :deep(.nav-item.active) {
    background: var(--kk-color-primary-50);
    border-radius: var(--kk-radius-md);
    margin: 2px 8px;
  }
}

.workbench-quick-access {
  flex: 1;
  overflow-y: auto;
  padding: 8px 8px 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.qa-section {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.qa-title {
  font-size: var(--kk-font-size-sm);
  font-weight: 600;
  color: var(--kk-text-muted);
  padding: 4px 8px 8px;
  letter-spacing: 0.5px;
}

.qa-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px 10px;
  border-radius: var(--kk-radius-md);
  color: var(--kk-text-secondary);
  font-size: var(--kk-font-size-base);
  transition: all var(--kk-transition-base);
  text-align: left;
  &:hover {
    background: var(--kk-bg-hover);
    color: var(--kk-text-primary);
  }
}

.qa-icon {
  font-size: var(--kk-font-size-lg);
  flex-shrink: 0;
}

.qa-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
}

.workbench-quick-access-collapsed {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 8px 0;
}

.qa-item-collapsed {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--kk-radius-md);
  color: var(--kk-text-secondary);
  transition: all var(--kk-transition-base);
  &:hover {
    background: var(--kk-bg-hover);
    color: var(--kk-text-primary);
  }
}
</style>
