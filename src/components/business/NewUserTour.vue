<template>
  <el-tour v-model="open" :mask="true" @close="markDone">
    <el-tour-step
      title="欢迎使用 KKQuant"
      description="我们准备了 3 步引导帮你快速上手，可随时跳过。"
      :prev-button-props="prevBtn"
      :next-button-props="nextBtn(0)"
    />
    <el-tour-step
      :target="'.activity-bar'"
      placement="right"
      title="活动栏"
      description="左侧活动栏切换功能模块，对应工作台、策略、回测等。"
      :prev-button-props="prevBtn"
      :next-button-props="nextBtn(1)"
    />
    <el-tour-step
      :target="'.sidebar'"
      placement="right"
      title="功能菜单"
      description="侧边栏陈列当前模块的具体功能菜单。"
      :prev-button-props="prevBtn"
      :next-button-props="nextBtn(2)"
    />
    <el-tour-step
      :target="'.search-btn'"
      placement="bottom"
      title="命令面板"
      description="点击搜索按钮或按 Ctrl+K 打开命令面板，快速搜索和跳转。"
      :prev-button-props="prevBtn"
      :next-button-props="nextBtn(3)"
    />
  </el-tour>
</template>

<script lang="ts" setup>
import { ref, onMounted, watch } from 'vue'
import type { TourBtnProps } from 'element-plus'

const STORAGE_KEY = 'kk-desktop-onboarding-done'
const open = ref(false)

// 用户可见的引导按钮一律中文（el-tour 默认取英文 el.tour.next/finish/previous）。
// 项目未全局注入 Element Plus 中文 locale，这里按步骤就地覆盖文案。
const prevBtn: TourBtnProps = { children: '上一步' }
const LAST_STEP = 3
const nextBtn = (index: number): TourBtnProps => ({
  children: index === LAST_STEP ? '完成' : '下一步',
})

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
.tour-active .search-btn.search-btn {
  opacity: 1;
  pointer-events: auto;
}
</style>