<template>
  <!-- 不再用 <transition> 包裹遮罩：离场过渡依赖 rAF / transitionend，
       一旦帧回调被挂起，v-if 已经为 false 的元素会一直留在 DOM 里，
       变成一层吃掉所有点击的透明遮罩（必须刷新才能恢复）。
       打开/关闭改为直接挂载/卸载，样式动画只做入场。 -->
  <div
    v-if="opened"
    class="command-palette-mask"
    @click="close"
    @keydown.esc.stop="close"
  >
    <div
          class="command-palette"
          role="dialog"
          aria-modal="true"
          aria-label="全局命令面板"
          @click.stop
        >
          <div class="cmd-input-wrap">
            <el-icon class="cmd-icon" :size="16" aria-hidden="true"><Search /></el-icon>
            <input
              ref="inputRef"
              v-model="keyword"
              class="cmd-input"
              type="text"
              placeholder="搜索页面、快捷操作…（支持乱序/首字母）"
              aria-label="命令搜索"
              autocomplete="off"
              spellcheck="false"
              @input="onInput"
              @keydown.down.prevent="moveActive(1)"
              @keydown.up.prevent="moveActive(-1)"
              @keydown.home.prevent="moveFirst"
              @keydown.end.prevent="moveLast"
              @keydown.tab.prevent="completeActive"
              @keydown.enter.prevent="executeActive"
              @keydown.esc.prevent="close"
            />
            <kbd class="cmd-kbd">Esc</kbd>
          </div>

          <div class="cmd-list" role="listbox" aria-label="命令结果">
            <template v-for="(group, gi) in groupedResults" :key="group.name">
              <div v-if="group.name" class="cmd-group-label">{{ group.name }}</div>
              <div
                v-for="item in group.items"
                :key="item.cmd.id"
                class="cmd-item"
                :class="{ active: item.flatIndex === activeIndex }"
                role="option"
                :aria-selected="item.flatIndex === activeIndex"
                :style="{ '--stagger': `${Math.min(gi + item.inGroupIndex, 5) * 20}ms` }"
                @mouseenter="activeIndex = item.flatIndex"
                @click="execute(item.cmd)"
              >
                <span class="cmd-item-icon" aria-hidden="true">
                  <el-icon :size="14">
                    <component :is="resolveIcon(item.cmd.icon)" />
                  </el-icon>
                </span>
                <span class="cmd-item-title">
                  <template v-for="(seg, si) in titleSegments(item)" :key="si">
                    <mark v-if="seg.hit" class="cmd-hit">{{ seg.text }}</mark>
                    <template v-else>{{ seg.text }}</template>
                  </template>
                </span>
                <kbd v-if="item.cmd.shortcut" class="cmd-shortcut">{{ item.cmd.shortcut }}</kbd>
                <span class="cmd-item-cat">{{ item.cmd.category }}</span>
                <span class="cmd-item-path">{{ item.cmd.description }}</span>
              </div>
            </template>
            <div v-if="!filteredCommands.length" class="cmd-empty">
              <el-icon :size="20" aria-hidden="true"><Search /></el-icon>
              <span>无匹配结果，试试更短的关键词</span>
            </div>
          </div>

          <div class="cmd-footer">
            <span><kbd>↑</kbd><kbd>↓</kbd> 导航</span>
            <span><kbd>Tab</kbd> 补全</span>
            <span><kbd>Enter</kbd> 执行</span>
            <span><kbd>Esc</kbd> 关闭</span>
            <span v-if="lastExecutedTip" class="cmd-last">上次执行：{{ lastExecutedTip }}</span>
          </div>
        </div>
    </div>
</template>

<script setup lang="ts">
import { computed, watch, nextTick, ref } from 'vue'
import { Search } from '@element-plus/icons-vue'
import * as ElementIcons from '@element-plus/icons-vue'
import type { Component } from 'vue'
import { useCommandPalette } from '@/composables/useCommandPalette'
import type { CommandItem } from '@/composables/useCommandPalette'

const {
  opened,
  keyword,
  activeIndex,
  filteredCommands,
  scoredResults,
  lastExecuted,
  timeAgo,
  highlightIndices,
  recompute,
  close,
  execute,
  executeActive,
  moveActive,
  moveFirst,
  moveLast,
} = useCommandPalette()

const inputRef = ref<HTMLInputElement>()

watch(opened, (val) => {
  if (val) nextTick(() => inputRef.value?.focus())
})

watch(keyword, () => {
  activeIndex.value = 0
  recompute()
})

const ICON_FALLBACK = ElementIcons.Menu
function resolveIcon(name?: string): Component {
  if (!name) return ICON_FALLBACK
  return (ElementIcons as Record<string, Component>)[name] ?? ICON_FALLBACK
}

interface TitleSegment {
  text: string
  hit: boolean
}

function titleSegments(item: { cmd: CommandItem }): TitleSegment[] {
  const indices = highlightIndices(item.cmd)
  if (!indices.length) return [{ text: item.cmd.title, hit: false }]
  const hitSet = new Set(indices)
  const segments: TitleSegment[] = []
  let current = ''
  let currentHit = hitSet.has(0)
  for (let i = 0; i < item.cmd.title.length; i++) {
    const isHit = hitSet.has(i)
    if (isHit === currentHit) {
      current += item.cmd.title[i]
    } else {
      if (current) segments.push({ text: current, hit: currentHit })
      current = item.cmd.title[i]
      currentHit = isHit
    }
  }
  if (current) segments.push({ text: current, hit: currentHit })
  return segments
}

interface GroupedResults {
  name: string
  items: { cmd: CommandItem; flatIndex: number; inGroupIndex: number }[]
}

const groupedResults = computed<GroupedResults[]>(() => {
  const groups: GroupedResults[] = []
  const indexByName = new Map<string, GroupedResults>()
  filteredCommands.value.forEach((cmd, flatIndex) => {
    const name = cmd.category || '其他'
    let group = indexByName.get(name)
    if (!group) {
      group = { name, items: [] }
      indexByName.set(name, group)
      groups.push(group)
    }
    group.items.push({ cmd, flatIndex, inGroupIndex: group.items.length })
  })
  return groups
})

const lastExecutedTip = computed(() => {
  if (!lastExecuted.value) return ''
  return `${lastExecuted.value.title} · ${timeAgo(lastExecuted.value.at)}`
})

function onInput() {
  // keyword 变化的重算由 composable 内 watch 完成；此处保留扩展点
}

function completeActive() {
  const cmd = filteredCommands.value[activeIndex.value]
  if (cmd) keyword.value = cmd.title
}

defineExpose({ scoredResults })
</script>

<style scoped>
.command-palette-mask {
  position: fixed;
  inset: 0;
  z-index: 3000;
  background: var(--kk-a-ink-450);
  display: flex;
  justify-content: center;
  align-items: flex-start;
  padding-top: 12vh;
  backdrop-filter: blur(2px);
}
.command-palette {
  width: 600px;
  max-width: 92vw;
  max-height: 70vh;
  background: var(--kk-bg-card, var(--el-bg-color));
  border-radius: var(--kk-radius-card-sm);
  box-shadow: 0 16px 48px var(--kk-a-b-220);
  overflow: hidden;
  display: flex;
  flex-direction: column;
  border: 1px solid var(--kk-border-highlight, var(--el-border-color-light));
}
.cmd-input-wrap {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--kk-border-light, var(--el-border-color-lighter));
}
.cmd-icon { color: var(--kk-text-secondary, var(--el-text-color-secondary)); }
.cmd-input {
  flex: 1;
  border: none;
  outline: none;
  font-size: var(--kk-font-size-md);
  background: transparent;
  color: var(--kk-text-primary, var(--el-text-color-primary));
}
.cmd-input::placeholder { color: var(--kk-text-secondary, var(--el-text-color-placeholder)); }
.cmd-kbd {
  font-size: var(--kk-font-size-xs);
  padding: 2px 6px;
  border-radius: var(--kk-radius-xs);
  background: var(--kk-bg-hover, var(--el-fill-color-light));
  color: var(--kk-text-secondary, var(--el-text-color-secondary));
  border: 1px solid var(--kk-border-light, var(--el-border-color-lighter));
}
.cmd-list {
  flex: 1;
  overflow-y: auto;
  margin: 0;
  padding: 6px;
}
.cmd-group-label {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-secondary, var(--el-text-color-secondary));
  padding: 8px 12px 4px;
  letter-spacing: 0.04em;
}
.cmd-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: var(--kk-radius-sm);
  cursor: pointer;
  font-size: var(--kk-font-size-base);
  color: var(--kk-text-primary, var(--el-text-color-primary));
  animation: cmd-item-in 200ms cubic-bezier(0.16, 1, 0.3, 1) both;
  animation-delay: var(--stagger, 0ms);
}
@keyframes cmd-item-in {
  from { opacity: 0; transform: translateY(6px); }
  to { opacity: 1; transform: translateY(0); }
}
.cmd-item.active {
  background: var(--kk-brand-bg, var(--el-color-primary-light-9));
  color: var(--kk-brand, var(--el-color-primary));
}
.cmd-item-icon {
  color: var(--kk-text-secondary, var(--el-text-color-secondary));
  display: inline-flex;
  flex-shrink: 0;
}
.cmd-item.active .cmd-item-icon { color: var(--kk-brand, var(--el-color-primary)); }
.cmd-item-title {
  font-weight: 500;
  flex-shrink: 0;
  display: inline-flex;
}
.cmd-hit {
  background: transparent;
  color: inherit;
  box-shadow: inset 0 -2px 0 var(--kk-brand, var(--el-color-primary));
  font-weight: 600;
  border-radius: 0;
}
.cmd-shortcut {
  font-size: var(--kk-font-size-2xs);
  padding: 1px 5px;
  border-radius: var(--kk-radius-tag);
  border: 1px solid var(--kk-border-light, var(--el-border-color-lighter));
  color: var(--kk-text-secondary, var(--el-text-color-secondary));
  flex-shrink: 0;
}
.cmd-item-cat {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-secondary, var(--el-text-color-secondary));
  padding: 1px 6px;
  border-radius: var(--kk-radius-xs);
  background: var(--kk-bg-hover, var(--el-fill-color-light));
  flex-shrink: 0;
}
.cmd-item-path {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary, var(--el-text-color-placeholder));
  margin-left: auto;
  font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 200px;
}
.cmd-empty {
  padding: 28px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  color: var(--kk-text-secondary, var(--el-text-color-secondary));
  font-size: var(--kk-font-size-body);
}
.cmd-footer {
  display: flex;
  gap: 16px;
  padding: 8px 16px;
  border-top: 1px solid var(--kk-border-light, var(--el-border-color-lighter));
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary, var(--el-text-color-secondary));
  align-items: center;
}
.cmd-footer kbd {
  font-size: var(--kk-font-size-2xs);
  padding: 1px 4px;
  border-radius: var(--kk-radius-tag);
  background: var(--kk-bg-hover, var(--el-fill-color-light));
  border: 1px solid var(--kk-border-light, var(--el-border-color-lighter));
  margin-right: 2px;
}
.cmd-last {
  margin-left: auto;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cmd-mask-enter-active { transition: opacity 200ms ease; }
.cmd-mask-leave-active { transition: opacity 120ms ease; }
.cmd-mask-enter-from, .cmd-mask-leave-to { opacity: 0; }

.cmd-panel-enter-active {
  transition:
    opacity 200ms cubic-bezier(0.16, 1, 0.3, 1),
    transform 200ms cubic-bezier(0.16, 1, 0.3, 1);
}
.cmd-panel-leave-active { transition: opacity 120ms ease; }
.cmd-panel-enter-from {
  opacity: 0;
  transform: translateY(12px) scale(0.98);
}
.cmd-panel-leave-to { opacity: 0; }

@media (prefers-reduced-motion: reduce) {
  .cmd-item { animation: none; }
  .cmd-mask-enter-active, .cmd-mask-leave-active,
  .cmd-panel-enter-active, .cmd-panel-leave-active { transition: opacity 0.01ms; }
  .cmd-panel-enter-from { transform: none; }
}
</style>