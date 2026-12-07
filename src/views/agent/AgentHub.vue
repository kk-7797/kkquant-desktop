/**
 * 左侧导航合并后的「汇总页」容器：一个入口内用页签切换原本并列的多个页面。
 *
 * 为什么这样做（2026-11-20 用户反馈「左侧主菜单有点多」）：导航从 13 项压到 7 项后，
 * 策略 / 交易 / 账户 三类页面各留一个入口，页内用页签横向切换，既少占纵向空间，
 * 又保留原有页面（不重写业务逻辑，直接把原 SFC 当页签内容挂上去）。
 *
 * 页签内容由路由 meta.hubTabs 提供（见 router/index.ts），当前页签落在 ?tab=，
 * 因此深链可以直接打开某个页签；路由切走后组件被 KeepAlive 缓存，切回来不用重新拉数据。
 */
<script setup lang="ts">
import { computed, defineAsyncComponent, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { storeToRefs } from 'pinia'
import type { HubTab } from '@/types/hub'
import { useTradingModeStore } from '@/stores/trading-mode'

const route = useRoute()
const router = useRouter()
const { isLive } = storeToRefs(useTradingModeStore())

const baseTabs = computed<HubTab[]>(() => (route.meta.hubTabs as HubTab[] | undefined) ?? [])

/**
 * 实盘模式下只换页签名称（如交易里的「模拟盘」→「实盘」）：
 * 组件本身不换，页签内容由组件按模式自己切（见 TradingLedgerTab），
 * KeepAlive 不会因为换 async 组件而重建。
 */
const tabs = computed<HubTab[]>(() =>
  baseTabs.value.map((t) =>
    isLive.value && t.liveLabel ? { ...t, label: t.liveLabel } : t
  )
)

const currentKey = computed(() => {
  const q = typeof route.query.tab === 'string' ? route.query.tab : ''
  return tabs.value.some((t) => t.key === q) ? q : tabs.value[0]?.key ?? ''
})

/** 同一页签组件只构造一次，避免每次渲染都新建 async 组件包装 */
const cache = new Map<string, Component>()

const currentComp = computed<Component | null>(() => {
  const tab = tabs.value.find((t) => t.key === currentKey.value)
  if (!tab) return null
  // 缓存键不带模式：实盘只换页签名称，组件本身固定；带模式会在切换时新建 async 组件，
  // KeepAlive 遇到"组件换人"要做 deactivate/activate，反而可能白屏。
  const cacheKey = `${route.path}|${tab.key}`
  if (!cache.has(cacheKey)) {
    cache.set(cacheKey, defineAsyncComponent(tab.load as () => Promise<Component>))
  }
  return cache.get(cacheKey) ?? null
})

function select(key: string) {
  if (key === currentKey.value) return
  router.replace({ path: route.path, query: { ...route.query, tab: key } }).catch(() => {})
}
</script>

<template>
  <div class="agent-hub">
    <div class="hub-bar">
      <button
        v-for="t in tabs"
        :key="t.key"
        class="hub-tab"
        :class="{ active: t.key === currentKey }"
        @click="select(t.key)"
      >
        {{ t.label }}
      </button>
    </div>
    <div class="hub-body">
      <KeepAlive>
        <component :is="currentComp" v-if="currentComp" :key="currentKey" />
      </KeepAlive>
    </div>
  </div>
</template>

<style scoped lang="scss">
.agent-hub {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}

/* 页签条：贴在内容区顶部，样式与卡片标题栏同口径，避免看起来像第二个导航 */
.hub-bar {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 8px 14px 0;
  flex: 0 0 auto;
  background: var(--kk-bg-content);
}

.hub-tab {
  padding: 6px 14px;
  border: 1px solid transparent;
  border-radius: var(--kk-radius-sm);
  color: var(--kk-text-tertiary);
  font-size: var(--kk-font-size-body);
  line-height: 1.4;
  transition: background var(--kk-transition-base), color var(--kk-transition-base),
    border-color var(--kk-transition-base);

  &:hover {
    background: var(--kk-bg-hover);
    color: var(--kk-text-primary);
  }

  &.active {
    /* 选中态要一眼能看出来：金色左标 + 淡金底 + 加粗，别只靠一点底色差 */
    background: var(--kk-bg-nav-active);
    border-color: var(--kk-brand);
    color: var(--kk-text-primary);
    font-weight: 600;
    box-shadow: inset 3px 0 0 var(--kk-brand);
  }
}

.hub-body {
  flex: 1;
  min-height: 0;
  overflow: hidden;
  display: flex;

  > * {
    flex: 1;
    min-width: 0;
    min-height: 0;
  }
}
</style>
