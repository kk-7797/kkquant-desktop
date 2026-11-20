<template>
  <template v-if="error">
    <div class="error-boundary">
      <el-result icon="error" title="页面渲染异常" :sub-title="errorMessage">
        <template #extra>
          <el-button type="primary" @click="handleRetry">重试</el-button>
          <el-button @click="handleReload">刷新页面</el-button>
        </template>
      </el-result>
    </div>
  </template>
  <slot v-else />
</template>

<script setup lang="ts">
import { ref, onErrorCaptured, computed } from 'vue'

const error = ref<Error | null>(null)
const retryKey = ref(0)

const errorMessage = computed(() => {
  if (!error.value) return ''
  const msg = error.value.message || '未知错误'
  return import.meta.env.DEV ? `${msg}\n${error.value.stack ?? ''}` : msg
})

onErrorCaptured((err) => {
  console.error('[ErrorBoundary] 捕获渲染异常：', err)
  error.value = err instanceof Error ? err : new Error(String(err))
  return false
})

function handleRetry() {
  error.value = null
  retryKey.value++
}

function handleReload() {
  window.location.reload()
}
</script>

<style scoped>
.error-boundary {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 60vh;
}
</style>
