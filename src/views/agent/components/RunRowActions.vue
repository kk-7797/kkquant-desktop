<script setup lang="ts">
import type { LocalRun } from '@/api/modules/local'

defineProps<{
  run: LocalRun
  /** 当前繁忙的运行 id（空串表示无） */
  busyId: string
}>()

const emit = defineEmits<{
  (e: 'detail', run: LocalRun): void
  (e: 'tick', run: LocalRun): void
  (e: 'stop', run: LocalRun): void
  (e: 'delete', run: LocalRun): void
}>()
</script>

<template>
  <div class="row-actions">
    <el-button size="small" @click="emit('detail', run)">详情</el-button>
    <el-button
      v-if="run.status === 'running'"
      size="small"
      type="primary"
      plain
      :loading="busyId === run.id"
      @click="emit('tick', run)"
    >
      手动执行
    </el-button>
    <el-button
      v-if="run.status === 'running'"
      size="small"
      type="warning"
      plain
      :loading="busyId === run.id"
      @click="emit('stop', run)"
    >
      停止
    </el-button>
    <el-button
      v-else
      size="small"
      type="danger"
      plain
      :loading="busyId === run.id"
      @click="emit('delete', run)"
    >
      删除
    </el-button>
  </div>
</template>

<style scoped lang="scss">
.row-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.row-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}
</style>
