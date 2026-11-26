<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { themeManager, type Theme, type ThemeMode } from '@/utils/themeManager'

const theme = ref<Theme>(themeManager.theme)
let originalMode: ThemeMode = 'system'

onMounted(() => {
  originalMode = themeManager.mode
})

onUnmounted(() => {
  // 画廊只改当前预览，不污染用户在设置里保存的主题偏好
  themeManager.setMode(originalMode)
})

function applyTheme(value: string | number | boolean | undefined) {
  if (value !== 'dark' && value !== 'ink' && value !== 'light') return
  theme.value = value
  themeManager.setTheme(theme.value)
}
</script>

<template>
  <main class="gallery">
    <header class="gallery__header">
      <div>
        <p class="gallery__eyebrow">DESIGN SYSTEM · 仅开发态</p>
        <h1>按钮画廊</h1>
        <p class="gallery__desc">
          验收按钮的变体、尺寸与状态。悬停 / 按下 / Tab 聚焦可直接交互；切换主题可检查三套配色对比度。
        </p>
      </div>
      <el-radio-group :model-value="theme" size="small" @change="applyTheme">
        <el-radio-button label="dark">深色</el-radio-button>
        <el-radio-button label="ink">黑金</el-radio-button>
        <el-radio-button label="light">浅色</el-radio-button>
      </el-radio-group>
    </header>

    <section class="gallery__section">
      <h2>变体</h2>
      <div class="gallery__row">
        <el-button type="primary">主按钮</el-button>
        <el-button>次按钮</el-button>
        <el-button type="success">成功</el-button>
        <el-button type="warning">警告</el-button>
        <el-button type="danger">危险</el-button>
        <el-button type="info">信息</el-button>
      </div>
      <div class="gallery__row">
        <el-button type="primary" plain>主按钮 · 描边</el-button>
        <el-button plain>次按钮 · 描边</el-button>
        <el-button type="danger" plain>危险 · 描边</el-button>
        <el-button type="primary" text>文字按钮</el-button>
        <el-button type="primary" round>圆角按钮</el-button>
      </div>
    </section>

    <section class="gallery__section">
      <h2>尺寸</h2>
      <div class="gallery__row">
        <el-button type="primary" size="large">大号 40px</el-button>
        <el-button type="primary">默认 32px</el-button>
        <el-button type="primary" size="small">小号 28px</el-button>
        <el-button type="primary" link>行内操作 22px</el-button>
      </div>
    </section>

    <section class="gallery__section">
      <h2>状态</h2>
      <div class="gallery__row">
        <el-button type="primary">默认</el-button>
        <el-button type="primary" disabled>禁用</el-button>
        <el-button type="primary" loading>加载中</el-button>
        <el-button disabled>次按钮 · 禁用</el-button>
        <el-button type="primary" link disabled>行内操作 · 禁用</el-button>
        <el-button type="primary" link loading>行内操作 · 加载中</el-button>
      </div>
      <p class="gallery__hint">焦点环用 Tab 键查看；加载态保留文字，不会只剩图标。</p>
    </section>

    <section class="gallery__section">
      <h2>原生 button 基线</h2>
      <div class="gallery__row">
        <button type="button">默认</button>
        <button type="button" disabled>禁用</button>
        <button type="button" class="is-bare-button">显式退出兜底的透明按钮</button>
      </div>
      <p class="gallery__hint">前两个走 <code>:where()</code> 零特异性基线，业务页 class 可直接覆盖。</p>
    </section>
  </main>
</template>

<style scoped>
.gallery {
  min-height: 100vh;
  padding: 32px;
  background: var(--kk-bg-content);
  color: var(--kk-text-primary);
  font-family: var(--kk-font-family-base);
}

.gallery__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--kk-spacing-lg);
  padding-bottom: var(--kk-spacing-lg);
  border-bottom: 1px solid var(--kk-border-divider);
}

.gallery__eyebrow {
  margin-bottom: var(--kk-spacing-xs);
  color: var(--kk-text-accent);
  font-size: var(--kk-font-size-xs);
  font-weight: var(--kk-button-font-weight);
  letter-spacing: 0.12em;
}

.gallery h1 {
  font-size: var(--kk-font-size-2xl);
  line-height: 1.3;
}

.gallery__desc {
  margin-top: var(--kk-spacing-sm);
  color: var(--kk-text-secondary);
  font-size: var(--kk-font-size-sm);
}

.gallery__section {
  margin-top: var(--kk-spacing-lg);
  padding: var(--kk-spacing-lg);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  background: var(--kk-bg-card);
}

.gallery__section h2 {
  margin-bottom: var(--kk-spacing-md);
  font-size: var(--kk-font-size-lg);
  font-weight: var(--kk-button-font-weight);
}

.gallery__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--kk-spacing-md);
}

.gallery__row + .gallery__row {
  margin-top: var(--kk-spacing-md);
}

.gallery__hint {
  margin-top: var(--kk-spacing-md);
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-xs);
}

code {
  color: var(--kk-text-accent);
  font-family: var(--kk-font-mono);
}
</style>
