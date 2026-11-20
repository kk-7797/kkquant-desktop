<template>
  <div class="not-found">
    <el-result
      icon="warning"
      title="页面不存在"
      sub-title="您访问的页面可能已被移除或暂时不可用"
    >
      <template #extra>
        <el-button
          type="primary"
          @click="router.push('/home')"
        >
          返回首页
        </el-button>
      </template>
    </el-result>
  </div>
</template>

<script setup lang="ts">
import { useRouter } from 'vue-router'

const router = useRouter()
</script>

<style scoped lang="scss">
.not-found {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100%;
  padding: 40px;
}
</style>
