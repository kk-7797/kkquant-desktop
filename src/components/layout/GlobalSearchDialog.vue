<template>
  <el-dialog
    v-model="visible"
    title="全局搜索"
    width="480px"
    :show-close="true"
    append-to-body
    class="search-dialog"
    @opened="focusInput"
  >
    <el-input
      ref="inputRef"
      v-model="keyword"
      placeholder="搜索页面或功能..."
      prefix-icon="Search"
      clearable
      @keyup.enter="selectFirst"
    />
    <div class="search-results">
      <div
        v-if="filteredMenus.length === 0 && keyword"
        class="search-empty"
      >
        未找到匹配的页面
      </div>
      <div
        v-for="item in filteredMenus"
        :key="item.menuId"
        class="search-item"
        @click="goTo(item)"
      >
        <el-icon
          v-if="item.icon"
          class="search-item__icon"
        >
          <component :is="item.icon" />
        </el-icon>
        <span class="search-item__name">{{ item.menuName }}</span>
        <span class="search-item__path">{{ item.path }}</span>
      </div>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, computed, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import type { SysMenu } from '@/router/dynamic'
import { filterImplementedMenus } from '@/router/dynamic'
import type { InputInstance } from 'element-plus'

const visible = ref(false)
const keyword = ref('')
const inputRef = ref<InputInstance>()
const router = useRouter()
const userStore = useUserStore()

const flatMenus = computed<SysMenu[]>(() => {
  const result: SysMenu[] = []
  function flatten(menus: SysMenu[]) {
    for (const m of menus) {
      if (m.menuType === 'C' && m.path) result.push(m)
      if (m.children?.length) flatten(m.children)
    }
  }
  flatten(filterImplementedMenus(userStore.menuTree))
  return result
})

const filteredMenus = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  if (!kw) return flatMenus.value.slice(0, 8)
  return flatMenus.value
    .filter((m) => m.menuName.toLowerCase().includes(kw) || m.path.toLowerCase().includes(kw))
    .slice(0, 20)
})

function open() {
  keyword.value = ''
  visible.value = true
}

function focusInput() {
  nextTick(() => inputRef.value?.focus())
}

function selectFirst() {
  if (filteredMenus.value.length > 0) goTo(filteredMenus.value[0])
}

function goTo(menu: SysMenu) {
  visible.value = false
  router.push(menu.path).catch(() => {})
}

defineExpose({ open })
</script>

<style scoped lang="scss">
.search-dialog {
  :deep(.el-dialog__body) {
    padding: 12px 20px 20px;
  }
}
.search-results {
  margin-top: 12px;
  max-height: 360px;
  overflow-y: auto;
}
.search-empty {
  text-align: center;
  color: var(--text-tertiary);
  padding: 24px 0;
  font-size: var(--kk-font-size-body);
}
.search-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: var(--radius-md);
  cursor: pointer;
  transition: background var(--transition-base);
  &:hover {
    background: var(--bg-card-hover);
  }
  &__icon {
    color: var(--text-secondary);
    font-size: var(--kk-font-size-lg);
  }
  &__name {
    font-size: var(--kk-font-size-body);
    color: var(--text-primary);
  }
  &__path {
    margin-left: auto;
    font-size: var(--kk-font-size-sm);
    color: var(--text-tertiary);
    font-family: var(--font-family-numeric);
  }
}
</style>