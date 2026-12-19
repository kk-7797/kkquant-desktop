<template>
  <div class="table-prefs" role="group" aria-label="表格偏好设置">
    <label class="table-prefs__density">
      <span class="table-prefs__label">密度</span>
      <select
        class="table-prefs__select"
        :value="density"
        aria-label="表格密度"
        @change="emit('update:density', ($event.target as HTMLSelectElement).value as TableDensity)"
      >
        <option value="comfortable">舒适</option>
        <option value="compact">紧凑</option>
      </select>
    </label>
    <details class="table-prefs__menu">
      <summary class="table-prefs__summary">列设置</summary>
      <div class="table-prefs__panel">
        <label v-for="col in columns" :key="col.key" class="table-prefs__item">
          <input
            type="checkbox"
            :checked="!hidden.includes(col.key)"
            @change="emit('toggle', col.key)"
          />
          <span>{{ col.label }}</span>
        </label>
        <button type="button" class="table-prefs__reset" @click="emit('reset')">恢复默认</button>
      </div>
    </details>
  </div>
</template>

<script setup lang="ts">
import type { TableDensity } from '@/composables/useTablePrefs'

defineProps<{
  columns: Array<{ key: string; label: string }>
  hidden: string[]
  density: TableDensity
}>()

const emit = defineEmits<{
  toggle: [key: string]
  'update:density': [density: TableDensity]
  reset: []
}>()
</script>

<style scoped>
.table-prefs {
  display: inline-flex;
  align-items: center;
  gap: var(--kk-spacing-sm);
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.table-prefs__density {
  display: inline-flex;
  align-items: center;
  gap: var(--kk-spacing-xs);
}

.table-prefs__select {
  height: 28px;
  padding: 0 var(--kk-spacing-xs);
  border: 1px solid var(--kk-border-control);
  border-radius: var(--kk-radius-sm);
  background: var(--kk-bg-card);
  color: var(--kk-text-primary);
  font-size: var(--kk-font-size-sm);
}

.table-prefs__menu {
  position: relative;
}

.table-prefs__summary {
  cursor: pointer;
  user-select: none;
  list-style: none;
  padding: 4px 8px;
  border: 1px solid var(--kk-border-control);
  border-radius: var(--kk-radius-sm);
  background: var(--kk-bg-card);
}

.table-prefs__panel {
  position: absolute;
  right: 0;
  top: calc(100% + 4px);
  z-index: 20;
  min-width: 160px;
  padding: var(--kk-spacing-sm);
  display: flex;
  flex-direction: column;
  gap: var(--kk-spacing-xs);
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-divider);
  border-radius: var(--kk-radius-sm);
  box-shadow: var(--kk-shadow-md);
}

.table-prefs__item {
  display: flex;
  align-items: center;
  gap: var(--kk-spacing-xs);
  cursor: pointer;
  white-space: nowrap;
}

.table-prefs__reset {
  margin-top: var(--kk-spacing-xs);
  padding: 2px 6px;
  border: 1px solid var(--kk-border-control);
  border-radius: var(--kk-radius-sm);
  background: transparent;
  color: var(--kk-text-secondary);
  cursor: pointer;
  font-size: var(--kk-font-size-sm);
}
</style>