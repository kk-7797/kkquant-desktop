<template>
  <nav v-if="!isHome" class="breadcrumb-nav" aria-label="面包屑导航">
    <ol class="breadcrumb-list">
      <li class="breadcrumb-item">
        <a
          class="breadcrumb-link"
          :class="{ 'is-current': isHome }"
          :aria-current="isHome ? 'page' : undefined"
          href="#/"
          @click.prevent="handleHomeClick"
        >
          <el-icon class="breadcrumb-icon"><HomeFilled /></el-icon>
          <span>首页</span>
        </a>
      </li>
      <li
        v-for="(item, index) in resolvedItems"
        :key="`${item.title}-${index}`"
        class="breadcrumb-item"
      >
        <el-icon class="breadcrumb-sep" aria-hidden="true"><ArrowRight /></el-icon>
        <a
          v-if="item.to && index < resolvedItems.length - 1"
          class="breadcrumb-link"
          :href="`#${item.to}`"
          @click.prevent="handleItemClick(item, index)"
        >
          <el-icon v-if="item.icon" class="breadcrumb-icon">
            <component :is="item.icon" />
          </el-icon>
          <span>{{ item.title }}</span>
        </a>
        <span v-else class="breadcrumb-current" aria-current="page">
          <el-icon v-if="item.icon" class="breadcrumb-icon">
            <component :is="item.icon" />
          </el-icon>
          <span>{{ item.title }}</span>
        </span>
      </li>
    </ol>
  </nav>
</template>

<script lang="ts" setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { HomeFilled, ArrowRight } from '@element-plus/icons-vue'
import type { Component } from 'vue'

interface BreadcrumbItem {
  title: string
  to?: string
  icon?: string | Component
}

const props = withDefaults(defineProps<{
  /** 外部传入的面包屑项（顶替默认 route.matched 解析） */
  items?: BreadcrumbItem[]
  /** 顶部分隔图标 */
  separatorIcon?: Component
  /** 首页路径，默认为 /home/index */
  homePath?: string
}>(), {
  separatorIcon: () => ArrowRight,
  homePath: '/home'
})

const emit = defineEmits<{
  select: [item: BreadcrumbItem, index: number]
}>()

const route = useRoute()
const router = useRouter()

// 是否在首页（不显示多余路径）
const isHome = computed(() => {
  return resolvedItems.value.length === 0
})

/**
 * 解析面包屑项：
 * - 默认从 route.matched 解析出 title
 * - 首页路径（homePath）会自动从面包屑中过滤
 * - 末级不可点击
 */
const resolvedItems = computed<BreadcrumbItem[]>(() => {
  if (props.items?.length) return props.items
  const matched = route.matched.filter(r => {
    const t = r.meta?.title as string | undefined
    return t && r.path !== props.homePath
  })
  return matched.map(r => ({
    title: r.meta.title as string,
    to: r.path,
    icon: r.meta?.icon as string | undefined
  }))
})

function handleHomeClick() {
  if (route.fullPath === props.homePath) return
  router.push(props.homePath)
}

function handleItemClick(item: BreadcrumbItem, index: number) {
  if (item.to) router.push(item.to)
  emit('select', item, index)
}
</script>

<style scoped>
.breadcrumb-nav {
  display: flex;
  align-items: center;
  margin: 0 0 2px;
  font-size: var(--font-size-sm);
  min-height: 22px;
  line-height: 1.5;
}

.breadcrumb-list {
  list-style: none;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  margin: 0;
  padding: 0;
  gap: 0;
}

.breadcrumb-item {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--el-text-color-secondary);
}

.breadcrumb-link,
.breadcrumb-current {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--el-text-color-secondary);
  text-decoration: none;
  padding: 4px 8px;
  border-radius: var(--radius-sm);
  transition: color var(--transition-fast) ease, background var(--transition-fast) ease;
}

.breadcrumb-link:hover {
  color: var(--color-primary);
  background: var(--color-primary-50);
}

.breadcrumb-link.is-current {
  color: var(--el-text-color-regular);
  cursor: default;
  pointer-events: none;
}

.breadcrumb-current {
  color: var(--el-text-color-primary);
  font-weight: 500;
}

.breadcrumb-icon {
  font-size: var(--kk-font-size-base);
}

.breadcrumb-sep {
  margin: 0 2px;
  color: var(--el-text-color-placeholder);
  font-size: var(--kk-font-size-sm);
}
</style>
