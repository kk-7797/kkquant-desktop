<template>
  <div class="splash">
    <div class="splash-logo">
      <div class="splash-logo-icon">
        <svg viewBox="0 0 32 32" width="48" height="48" fill="none" xmlns="http://www.w3.org/2000/svg">
          <path d="M6 13L8 3L14 10Z" fill="currentColor" />
          <path d="M26 13L24 3L18 10Z" fill="currentColor" />
          <ellipse cx="16" cy="19" rx="11" ry="9" fill="currentColor" />
          <ellipse cx="12" cy="17" rx="1.5" ry="2.2" fill="#fff" />
          <ellipse cx="20" cy="17" rx="1.5" ry="2.2" fill="#fff" />
          <path d="M16 20.5L14.5 22L17.5 22Z" fill="#fff" />
        </svg>
      </div>
      <span class="splash-title">KK 量化</span>
    </div>
    <div class="splash-loading">
      <div class="splash-loading-bar" />
    </div>
    <span class="splash-hint">正在加载…</span>
  </div>
</template>

<script setup lang="ts">
</script>

<style scoped lang="scss">
.splash {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100vh;
  width: 100vw;
  background: var(--el-bg-color, #1a1a2e);
  color: var(--el-text-color-primary, #e0e0e0);
  gap: 24px;
  user-select: none;
  -webkit-app-region: drag;
}

.splash-logo {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}

.splash-logo-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 72px;
  height: 72px;
  border-radius: 18px;
  background: linear-gradient(135deg, var(--el-color-primary, #409eff) 0%, var(--el-color-primary-light-3, #79bbff) 100%);
  color: #fff;
  box-shadow: 0 8px 32px rgba(64, 158, 255, 0.3);
  animation: splash-pulse 2s ease-in-out infinite;
}

.splash-title {
  font-size: 22px;
  font-weight: 700;
  letter-spacing: 2px;
}

.splash-loading {
  width: 160px;
  height: 4px;
  border-radius: 2px;
  background: var(--el-fill-color-dark, #333);
  overflow: hidden;
}

.splash-loading-bar {
  width: 40%;
  height: 100%;
  border-radius: 2px;
  background: linear-gradient(90deg, transparent, var(--el-color-primary, #409eff), transparent);
  animation: splash-loading-slide 1.5s ease-in-out infinite;
}

.splash-hint {
  font-size: 12px;
  color: var(--el-text-color-secondary, #909399);
}

@keyframes splash-pulse {
  0%, 100% {
    transform: scale(1);
    box-shadow: 0 8px 32px rgba(64, 158, 255, 0.3);
  }
  50% {
    transform: scale(1.05);
    box-shadow: 0 12px 40px rgba(64, 158, 255, 0.5);
  }
}

@keyframes splash-loading-slide {
  0% {
    transform: translateX(-100%);
  }
  100% {
    transform: translateX(400%);
  }
}
</style>