<template>
  <header
    class="titlebar"
    data-tauri-drag-region
  >
    <div class="titlebar-left">
      <div
        class="app-logo"
        data-tauri-drag-region
      >
        KK
      </div>
      <span class="app-title">Quant</span>
      <ModeBadge />
      <span
        v-if="updateAvailable"
        class="update-badge"
        title="有可用更新"
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
        >
          <path d="M12 19V5M5 12l7-7 7 7" />
        </svg>
        <span>v{{ updateVersion }}</span>
      </span>
    </div>

    <div class="titlebar-center" />

    <div class="titlebar-right">
      <TopToolbar />
      <div class="window-controls">
        <button
          class="win-btn"
          title="最小化"
          @click="onMinimize"
        >
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
          >
            <path d="M5 12h14" />
          </svg>
        </button>
        <button
          class="win-btn"
          title="最大化"
          @click="onMaximize"
        >
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
          >
            <rect
              x="5"
              y="5"
              width="14"
              height="14"
              rx="1"
            />
          </svg>
        </button>
        <button
          class="win-btn win-close"
          title="关闭"
          @click="onClose"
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
  </header>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useAppStore } from '@/stores/app'
import { useDesktopStore } from '@/stores/desktop'
import { useWindow } from '@/composables/useWindow'
import { useTray } from '@/composables/useTray'
import TopToolbar from './TopToolbar.vue'
import ModeBadge from './ModeBadge.vue'

const app = useAppStore()
const desktopStore = useDesktopStore()

const updateAvailable = computed(() => desktopStore.updateInfo.available)
const updateVersion = computed(() => desktopStore.updateInfo.version)

const { minimize, maximize, close, hideToTray } = useWindow()
const { sendTrayNotification } = useTray()

function onMinimize() {
  minimize().catch(() => console.warn('[TitleBar] minimize unavailable in browser mode'))
}
function onMaximize() {
  maximize().catch(() => console.warn('[TitleBar] maximize unavailable in browser mode'))
}
async function onClose() {
  try {
    await hideToTray()
    if (!desktopStore.hasShownTrayHint) {
      await sendTrayNotification('KKQuant', '已最小化到系统托盘，点击托盘图标可恢复窗口')
      desktopStore.markTrayHintShown()
    }
  } catch {
    close().catch(() => console.warn('[TitleBar] close unavailable in browser mode'))
  }
}
</script>

<style scoped lang="scss">
.titlebar {
  height: var(--kk-titlebar-h);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 14px;
  // 大面板不用毛玻璃（同 Sidebar.vue 说明）
  background: var(--kk-bg-titlebar);
  border-bottom: 1px solid var(--kk-border);
  transition: background-color var(--kk-transition-base), border-color var(--kk-transition-base);
  user-select: none;
  flex-shrink: 0;
}

.titlebar-left {
  display: flex;
  align-items: baseline;
  gap: 6px;
}

// demo 的 logo 是纯字标：金色 KK + 灰字「量化」，不加渐变色块
.app-logo {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 24px;
  padding: 0 1px;
  color: var(--kk-brand);
  font-family: var(--kk-font-family-numeric);
  font-size: var(--kk-font-size-md);
  font-weight: 800;
  letter-spacing: 0.04em;
  flex-shrink: 0;
}

.app-title {
  font-size: var(--kk-font-size-body);
  font-weight: 500;
  color: var(--kk-text-secondary);
}

.update-badge {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 3px 10px;
  border-radius: var(--kk-radius-pill);
  background: var(--kk-warning-bg);
  color: var(--kk-warning);
  font-size: var(--kk-font-size-xs);
  font-weight: 600;
  line-height: 1;
  svg { width: 11px; height: 11px; }
}

.titlebar-center {
  display: flex;
  align-items: center;
  gap: 8px;
}

.titlebar-right {
  display: flex;
  align-items: center;
  gap: 10px;
}

.search-btn {
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--kk-radius-md);
  color: var(--kk-text-secondary);
  transition: all var(--kk-transition-base);
  svg { width: 16px; height: 16px; }
  &:hover {
    background: var(--kk-bg-hover);
    color: var(--kk-text-primary);
  }
}

.theme-toggle-btn {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--kk-radius-md);
  color: var(--kk-text-secondary);
  transition: background-color var(--kk-transition-base), color var(--kk-transition-base), transform var(--kk-transition-base);
  svg { width: 15px; height: 15px; }
  &:hover {
    background: var(--kk-bg-hover);
    color: var(--kk-text-primary);
  }
  &:active { transform: scale(0.92); }
}

.user-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 10px;
  border-radius: var(--kk-radius-md);
  transition: background var(--kk-transition-base);
  &:hover { background: var(--kk-bg-hover); }
  .user-avatar {
    background: linear-gradient(135deg, var(--kk-brand), var(--kk-brand-2));
    color: var(--kk-text-primary);
    font-size: var(--kk-font-size-sm);
    font-weight: 600;
  }
  .user-name {
    font-size: var(--kk-font-size-body);
    color: var(--kk-text-primary);
  }
}

.window-controls {
  display: flex;
  gap: 4px;
  margin-left: 4px;
}

.win-btn {
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--kk-radius-sm);
  color: var(--kk-text-secondary);
  transition: all var(--kk-transition-fast);
  svg { width: 14px; height: 14px; }
  &:hover {
    background: var(--kk-bg-hover);
    color: var(--kk-text-primary);
  }
}

.win-close:hover {
  background: var(--kk-color-danger);
  color: var(--kk-text-primary);
}
</style>
