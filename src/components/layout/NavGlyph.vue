<template>
  <!-- demo 同款 1.6px 线性图标：统一 24×24 viewBox，颜色继承 currentColor，
       不再依赖 Element Plus 实心图标，缩到 16px 时笔画也不会糊成一团 -->
  <svg
    class="nav-glyph"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.6"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
  >
    <g v-if="name === 'workbench'">
      <rect x="3" y="3" width="7" height="7" rx="1" />
      <rect x="14" y="3" width="7" height="7" rx="1" />
      <rect x="3" y="14" width="7" height="7" rx="1" />
      <rect x="14" y="14" width="7" height="7" rx="1" />
    </g>
    <g v-else-if="name === 'strategy'">
      <rect x="3" y="7" width="18" height="13" rx="1" />
      <path d="M6 7V4h12v3" />
      <path d="M3 12h18" />
    </g>
    <g v-else-if="name === 'trading'">
      <path d="M3 17l5-6 4 3 5-7 4 4" />
      <path d="M3 21h18" />
    </g>
    <g v-else-if="name === 'ledger'">
      <circle cx="12" cy="12" r="8" />
      <path d="M12 7v5l3 2" />
    </g>
    <g v-else-if="name === 'accounts'">
      <path d="M4 7h16v12H4z" />
      <path d="M4 7l2-3h12l2 3" />
      <circle cx="12" cy="13" r="3" />
    </g>
    <g v-else-if="name === 'setting' || name === 'account'">
      <circle cx="12" cy="12" r="3" />
      <path d="M12 3v3M12 18v3M3 12h3M18 12h3" />
    </g>
    <g v-else-if="name === 'runtime'">
      <circle cx="12" cy="12" r="9" />
      <circle cx="12" cy="12" r="5" />
      <circle cx="12" cy="12" r="1.4" />
      <path d="M12 3v3M12 18v3M3 12h3M18 12h3" />
    </g>
    <g v-else-if="name === 'donate'">
      <path d="M12 20s-7-4.5-7-9a4 4 0 017-2.4A4 4 0 0119 11c0 4.5-7 9-7 9z" />
    </g>
    <g v-else-if="name === 'notice'">
      <path d="M18 8a6 6 0 10-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9" />
      <path d="M10 21h4" />
    </g>
    <g v-else-if="name === 'test'">
      <path d="M12 3l1.8 4.6L18 9l-4.2 1.4L12 15l-1.8-4.6L6 9l4.2-1.4L12 3z" />
      <path d="M5 19l1 2 1-2 2-1-2-1-1-2-1 2-2 1 2 1z" />
    </g>
    <g v-else-if="name === 'research'">
      <circle cx="11" cy="11" r="6" />
      <path d="M20 20l-4.5-4.5" />
    </g>
    <g v-else-if="name === 'report'">
      <path d="M4 20V10M10 20V4M16 20v-7M22 20H2" />
    </g>
    <g v-else>
      <circle cx="12" cy="12" r="8" />
    </g>
  </svg>
</template>

<script setup lang="ts">
defineProps<{ name: string }>()
</script>

<style scoped>
.nav-glyph {
  width: 16px;
  height: 16px;
  flex: 0 0 auto;
}
</style>
