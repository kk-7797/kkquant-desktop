<template>
  <el-tour v-model="open" :mask="true" @close="markDone">
    <el-tour-step
      title="欢迎使用 KKQuant"
      description="我们准备了 3 步引导帮你快速上手，可随时跳过。"
    />
    <el-tour-step
      :target="'.activity-bar'"
      placement="right"
      title="活动栏"
      description="左侧活动栏切换功能模块，对应工作台、策略、回测等。"
    />
    <el-tour-step
      :target="'.sidebar'"
      placement="right"
      title="功能菜单"
      description="侧边栏陈列当前模块的具体功能菜单。"
    />
    <el-tour-step
      :target="'.search-btn'"
      placement="bottom"
      title="命令面板"
      description="点击搜索按钮或按 Ctrl+K 打开命令面板，快速搜索和跳转。"
    />
  </el-tour>
</template>

<script lang="ts" setup>
import { ref, onMounted, watch } from 'vue'

const STORAGE_KEY = 'kk-desktop-onboarding-done'
const open = ref(false)

onMounted(() => {
  try {
    if (!localStorage.getItem(STORAGE_KEY)) {
      setTimeout(() => { open.value = true }, 700)
    }
  } catch {
    /* localStorage 不可用时静默跳过引导 */
  }
})

watch(open, (val) => {
  if (val) document.body.classList.add('tour-active')
  else document.body.classList.remove('tour-active')
})

const markDone = () => {
  try { localStorage.setItem(STORAGE_KEY, '1') } catch {
    /* ignore */
  }
}
</script>

<style>
.tour-active .search-btn {
  opacity: 1 !important;
  pointer-events: auto !important;
}
</style>