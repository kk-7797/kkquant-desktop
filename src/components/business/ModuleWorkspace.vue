<template>
  <div class="module-workspace">
    <TitleArea :title="title" :subtitle="subtitle" />
    <el-card shadow="never" class="ws-card">
      <div class="ws-badge">
        <el-icon :size="28"><Box /></el-icon>
      </div>
      <h2 class="ws-title">{{ title }}</h2>
      <p class="ws-desc">{{ description }}</p>
      <el-alert type="info" :closable="false" show-icon class="ws-alert">
        该模块尚未在桌面端提供页面，当前仅保留地址兜底；后续开放后会自动启用。
      </el-alert>
      <ul v-if="features.length" class="ws-features">
        <li v-for="f in features" :key="f">
          <el-icon><Right /></el-icon><span>{{ f }}</span>
        </li>
      </ul>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { Box, Right } from '@element-plus/icons-vue'
import TitleArea from '@/components/business/TitleArea.vue'

const props = withDefaults(
  defineProps<{
    title?: string
    subtitle?: string
    description?: string
    features?: string[]
  }>(),
  { subtitle: '模块建设中', description: '该模块尚未在桌面端开放，后续版本会逐步补齐。', features: () => [] }
)

const route = useRoute()
const title = computed(() => props.title || (route.meta?.title as string) || '功能模块')
</script>

<style scoped lang="scss">
.module-workspace { padding: 20px; }
.ws-card {
  max-width: 720px;
  margin: 0 auto;
  text-align: center;
  padding: 32px 24px;
  border-radius: var(--kk-radius-md);
}
.ws-badge {
  width: 64px;
  height: 64px;
  margin: 0 auto 16px;
  border-radius: var(--kk-radius-lg);
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--kk-text-primary);
  background: linear-gradient(135deg, var(--el-color-primary), var(--el-color-primary-light-3));
}
.ws-title { margin: 0 0 8px; font-size: var(--kk-font-size-title); font-weight: 600; color: var(--el-text-color-primary); }
.ws-desc { margin: 0 0 16px; font-size: var(--kk-font-size-base); color: var(--el-text-color-secondary); line-height: 1.7; }
.ws-alert { text-align: left; margin-bottom: 16px; }
.ws-features {
  list-style: none;
  padding: 0;
  margin: 0;
  text-align: left;
  display: inline-block;
  li {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 4px 0;
    font-size: var(--kk-font-size-base);
    color: var(--el-text-color-regular);
    .el-icon { color: var(--el-color-primary); }
  }
}
</style>
