<template>
  <div class="sidebar-item-group">
    <!-- 有子菜单：显示分组标题 + 展开子项（无收起交互） -->
    <template v-if="hasChildren">
      <div class="nav-group-title">
        <el-icon v-if="item.icon" class="group-icon">
          <component :is="resolveIcon(item.icon)" />
        </el-icon>
        <span>{{ item.menuName }}</span>
      </div>
      <div class="nav-children">
        <sidebar-item
          v-for="child in visibleChildren"
          :key="child.menuId"
          :item="child"
          :level="level + 1"
        />
      </div>
    </template>

    <!-- 叶子节点：可点击导航项 -->
    <button
      v-else
      class="nav-item"
      :class="{ active: isActive }"
      :style="{ paddingLeft: 16 + level * 16 + 'px' }"
      @click="navigate"
    >
      <el-icon v-if="item.icon" class="nav-icon">
        <component :is="resolveIcon(item.icon)" />
      </el-icon>
      <span class="nav-label">{{ item.menuName }}</span>
    </button>
  </div>
</template>

<script setup lang="ts">
import { computed, markRaw } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { SysMenu } from '@/router/dynamic'
import * as Icons from '@element-plus/icons-vue'

const props = defineProps<{
  item: SysMenu
  level?: number
}>()

const route = useRoute()
const router = useRouter()

const level = props.level ?? 0

const visibleChildren = computed(() =>
  (props.item.children || []).filter((c) => c.menuType === 'M' || c.menuType === 'C')
)

const hasChildren = computed(() => visibleChildren.value.length > 0)

const isActive = computed(() => {
  const target = resolvePath(props.item.path)
  return route.path === target || route.path.startsWith(target + '/')
})

function resolvePath(path?: string) {
  if (!path) return '/home'
  return path.startsWith('/') ? path : `/${path}`
}

function resolveIcon(icon?: string) {
  if (!icon) return null
  const Comp = (Icons as any)[icon]
  return Comp ? markRaw(Comp) : null
}

function navigate() {
  const target = resolvePath(props.item.path)
  router.push(target).catch(() => {})
}
</script>

<style scoped lang="scss">
.sidebar-item-group {
  display: flex;
  flex-direction: column;
}

.nav-group-title {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 16px 6px;
  font-size: var(--kk-font-size-xs);
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  color: var(--kk-text-muted);
  .group-icon {
    font-size: var(--kk-font-size-body);
  }
}

.nav-children {
  display: flex;
  flex-direction: column;
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 16px;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-secondary);
  background: transparent;
  border: none;
  border-left: 2px solid transparent;
  cursor: pointer;
  transition: background-color var(--kk-transition-fast), color var(--kk-transition-fast), border-color var(--kk-transition-fast);
  text-align: left;
  width: 100%;

  .nav-icon {
    font-size: var(--kk-font-size-md);
    color: var(--kk-text-muted);
    flex-shrink: 0;
    transition: color var(--kk-transition-fast);
  }

  .nav-label {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &:hover {
    background-color: var(--kk-bg-hover);
    color: var(--kk-text-primary);
    .nav-icon { color: var(--kk-text-secondary); }
  }

  &.active {
    background-color: var(--kk-bg-hover);
    border-left-color: var(--kk-brand);
    color: var(--kk-text-primary);
    font-weight: 500;
    .nav-icon { color: var(--kk-brand); }
  }
}
</style>
