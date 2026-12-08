<template>
  <transition name="ai-fab-pop">
    <div
      v-if="!chatStore.visible"
      class="ai-fab"
      role="button"
      tabindex="0"
      aria-label="打开 AI 助手"
      @click="chatStore.open"
      @keyup.enter="chatStore.open"
    >
      <div class="ai-fab-icon">
        <svg viewBox="0 0 32 32" width="28" height="28" fill="none" xmlns="http://www.w3.org/2000/svg">
          <path d="M6 13L8 3L14 10Z" fill="currentColor" />
          <path d="M26 13L24 3L18 10Z" fill="currentColor" />
          <ellipse cx="16" cy="19" rx="11" ry="9" fill="currentColor" />
          <ellipse cx="12" cy="17" rx="1.5" ry="2.2" fill="#fff" />
          <ellipse cx="20" cy="17" rx="1.5" ry="2.2" fill="#fff" />
          <path d="M16 20.5L14.5 22L17.5 22Z" fill="#fff" />
          <path d="M16 22Q14 23.5 12.5 22.5" stroke="#fff" stroke-width="0.8" fill="none" stroke-linecap="round" />
          <path d="M16 22Q18 23.5 19.5 22.5" stroke="#fff" stroke-width="0.8" fill="none" stroke-linecap="round" />
          <line x1="4" y1="18" x2="9" y2="18.5" stroke="#fff" stroke-width="0.6" stroke-linecap="round" />
          <line x1="4" y1="20" x2="9" y2="20" stroke="#fff" stroke-width="0.6" stroke-linecap="round" />
          <line x1="28" y1="18" x2="23" y2="18.5" stroke="#fff" stroke-width="0.6" stroke-linecap="round" />
          <line x1="28" y1="20" x2="23" y2="20" stroke="#fff" stroke-width="0.6" stroke-linecap="round" />
        </svg>
      </div>
      <span class="ai-fab-label">AI</span>
      <transition name="ai-fab-badge">
        <span v-if="chatStore.unreadCount > 0" class="ai-fab-badge">
          {{ chatStore.unreadCount > 99 ? '99+' : chatStore.unreadCount }}
        </span>
      </transition>
      <span class="ai-fab-pulse" />
    </div>
  </transition>
</template>

<script setup lang="ts">
import { useChatStore } from '@/stores/chat'

const chatStore = useChatStore()
</script>

<style scoped lang="scss">
.ai-fab {
  position: fixed;
  right: 32px;
  bottom: 220px;
  width: 52px;
  height: 52px;
  border-radius: 50%;
  background: linear-gradient(135deg, var(--el-color-primary) 0%, var(--el-color-primary-light-3) 100%);
  color: var(--text-color-inverse);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  z-index: 1001;
  box-shadow:
    0 4px 20px rgba(var(--el-color-primary-rgb, 64, 158, 255), 0.4),
    0 2px 8px var(--el-fill-color-light);
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  border: 2px solid var(--kk-a-w-200);
  user-select: none;

  &:hover {
    transform: scale(1.08) translateY(-2px);
    box-shadow:
      0 8px 32px rgba(var(--el-color-primary-rgb, 64, 158, 255), 0.5),
      0 4px 16px var(--el-border-color);
  }

  &:active {
    transform: scale(0.95);
  }
}

.ai-fab-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
}

.ai-fab-label {
  position: absolute;
  bottom: -2px;
  right: -2px;
  font-size: var(--kk-font-size-2xs);
  font-weight: 700;
  background: var(--el-color-danger);
  color: var(--text-color-inverse);
  border-radius: var(--kk-radius-sm);
  padding: 1px 5px;
  line-height: 1.2;
  border: 1.5px solid var(--bg-color-primary, var(--gray-950));
}

.ai-fab-badge {
  position: absolute;
  top: -4px;
  left: -4px;
  min-width: 18px;
  height: 18px;
  border-radius: var(--kk-radius-badge);
  background: var(--el-color-danger);
  color: var(--text-color-inverse);
  font-size: var(--kk-font-size-xs);
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0 5px;
  border: 2px solid var(--bg-color-primary, var(--gray-950));
}

.ai-fab-pulse {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  border: 2px solid var(--el-color-primary);
  opacity: 0;
  animation: ai-fab-pulse 2s ease-out infinite;
  pointer-events: none;
}

@keyframes ai-fab-pulse {
  0% {
    transform: scale(1);
    opacity: 0.6;
  }
  100% {
    transform: scale(1.5);
    opacity: 0;
  }
}

.ai-fab-pop-enter-active,
.ai-fab-pop-leave-active {
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}

.ai-fab-pop-enter-from,
.ai-fab-pop-leave-to {
  opacity: 0;
  transform: scale(0.5);
}

.ai-fab-badge-enter-active,
.ai-fab-badge-leave-active {
  transition: all 0.25s ease;
}

.ai-fab-badge-enter-from,
.ai-fab-badge-leave-to {
  opacity: 0;
  transform: scale(0);
}

@media (max-width: 768px) {
  .ai-fab {
    right: 16px;
    bottom: 80px;
    width: 48px;
    height: 48px;
  }
}
</style>