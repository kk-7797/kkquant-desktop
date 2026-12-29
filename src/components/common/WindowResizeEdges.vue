<template>
  <!--
    无边框窗口（decorations:false）在 Windows 上拿不到系统的可缩放边框：
    WebView 子窗口盖住了客户区，鼠标落在窗口最外圈时命中的是网页而不是窗口框架，
    所以拖动窗口边缘不会出现缩放光标、也拖不动尺寸。这里在窗口四周铺一圈很窄的
    热区，按住就调用 Tauri 的 startResizeDragging，交给系统走原生缩放
    （拖动过程中的光标、贴边、吸附都由系统负责，和普通窗口一致）。
  -->
  <div v-if="enabled" class="window-resize-edges" aria-hidden="true">
    <span
      v-for="zone in ZONES"
      :key="zone.name"
      class="window-resize-edge"
      :class="`edge-${zone.name}`"
      @pointerdown.prevent="startResize($event, zone.direction)"
    />
  </div>
</template>

<script setup lang="ts">
/** 窗口边缘热区：只保留直线边与四角，避免挡住内容点击 */
type ResizeDirection =
  | 'North'
  | 'South'
  | 'East'
  | 'West'
  | 'NorthEast'
  | 'NorthWest'
  | 'SouthEast'
  | 'SouthWest'

const ZONES = [
  { name: 'n', direction: 'North' },
  { name: 's', direction: 'South' },
  { name: 'w', direction: 'West' },
  { name: 'e', direction: 'East' },
  { name: 'nw', direction: 'NorthWest' },
  { name: 'ne', direction: 'NorthEast' },
  { name: 'sw', direction: 'SouthWest' },
  { name: 'se', direction: 'SouthEast' },
] as const satisfies ReadonlyArray<{ name: string; direction: ResizeDirection }>

/** 浏览器里预览时没有窗口可缩放，热区只会抢走边缘点击，直接不渲染 */
const enabled = typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window

async function startResize(event: PointerEvent, direction: ResizeDirection) {
  if (event.button !== 0) return
  try {
    const { getCurrentWindow } = await import('@tauri-apps/api/window')
    await getCurrentWindow().startResizeDragging(direction)
  } catch (err) {
    console.error('[window] 边缘拖拽调整窗口大小失败', err)
  }
}
</script>

<style scoped lang="scss">
.window-resize-edges {
  /* 热区尺寸只服务命中，不进设计 token：直线边 5px（接近系统原生边框），四角 10px */
  --kk-resize-edge: 5px;
  --kk-resize-corner: 10px;

  position: fixed;
  inset: 0;
  z-index: 2147483000;
  pointer-events: none;
}

.window-resize-edge {
  position: absolute;
  pointer-events: auto;
  /* 透明占位：看不到，只负责命中 */
  background: transparent;
}

/* 直线边让出四角，避免和角上的热区重叠导致光标方向错乱 */
.edge-n,
.edge-s {
  left: var(--kk-resize-corner);
  right: var(--kk-resize-corner);
  height: var(--kk-resize-edge);
  cursor: ns-resize;
}

.edge-n {
  top: 0;
}

.edge-s {
  bottom: 0;
}

.edge-w,
.edge-e {
  top: var(--kk-resize-corner);
  bottom: var(--kk-resize-corner);
  width: var(--kk-resize-edge);
  cursor: ew-resize;
}

.edge-w {
  left: 0;
}

.edge-e {
  right: 0;
}

.edge-nw,
.edge-ne,
.edge-sw,
.edge-se {
  width: var(--kk-resize-corner);
  height: var(--kk-resize-corner);
}

.edge-nw {
  top: 0;
  left: 0;
  cursor: nwse-resize;
}

.edge-se {
  bottom: 0;
  right: 0;
  cursor: nwse-resize;
}

.edge-ne {
  top: 0;
  right: 0;
  cursor: nesw-resize;
}

.edge-sw {
  bottom: 0;
  left: 0;
  cursor: nesw-resize;
}

/* 最大化 / 全屏时窗口尺寸由系统接管，热区必须收起，否则边缘点击会被吞掉。
   注意 :global(...) 必须包住整条选择器：写成 `:global(html.is-maximized) .window-resize-edges`
   时 Vue 的 scoped CSS 会把它编译成 `html.is-maximized { display: none; }`，导致最大化后整个页面消失。 */
:global(html.is-maximized .window-resize-edges) {
  display: none;
}
</style>
