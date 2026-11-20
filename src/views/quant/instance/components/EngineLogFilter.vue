<template>
  <div class="engine-log-filter">
    <div class="filter-chips">
      <el-tag v-if="instanceId" size="small" type="info" closable @close="$emit('clear-instance')">
        实例: {{ instanceId }}
      </el-tag>
      <el-tag v-if="level && level !== 'ALL'" size="small" type="warning" closable @close="$emit('clear-level')">
        级别: {{ level }}
      </el-tag>
      <el-tag size="small" :type="includePublicLogs ? 'success' : 'info'">
        公共日志: {{ includePublicLogs ? '含' : '仅当前实例' }}
      </el-tag>
    </div>
    <div class="filter-actions">
      <el-switch
        v-model="localIncludePublic"
        size="small"
        active-text="包含公共日志"
        @change="onTogglePublic"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'

const props = defineProps<{
  instanceId?: string
  level?: string
  includePublicLogs: boolean
}>()

const emit = defineEmits<{
  (e: 'update:includePublicLogs', value: boolean): void
  (e: 'clear-instance'): void
  (e: 'clear-level'): void
}>()

const localIncludePublic = ref(props.includePublicLogs)

watch(() => props.includePublicLogs, (val) => {
  localIncludePublic.value = val
})

function onTogglePublic(val: string | number | boolean) {
  emit('update:includePublicLogs', Boolean(val))
}
</script>

<style scoped>
.engine-log-filter {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 6px 0;
}
.filter-chips {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.filter-actions {
  display: flex;
  align-items: center;
}
</style>