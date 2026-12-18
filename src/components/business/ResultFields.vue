<template>
  <div class="result-fields">
    <StateBlock v-if="isEmpty" type="empty" :title="emptyText" />
    <template v-else>
      <el-descriptions :column="2" border size="small" class="rf-desc">
        <el-descriptions-item v-for="[key, val] in entries" :key="key" :label="key">
          <PlaceholderText v-if="isMissing(val)" :value="null" kind="missing" />
          <span v-else class="rf-val">{{ format(val) }}</span>
        </el-descriptions-item>
      </el-descriptions>
      <details class="rf-raw">
        <summary>原始报文</summary>
        <pre>{{ rawJson }}</pre>
      </details>
    </template>
  </div>
</template>

<script setup lang="ts">
/**
 * 结果结构化兜底（T0-4）：把后端返回的松散对象渲染成「字段名 + 值」描述列表，
 * 不再把整段 JSON 当作主展示；未识别/嵌套字段折叠进「原始报文」。
 * 缺值（null / 空串）统一走 PlaceholderText 占位，不补 0、不显示空对象冒充成功。
 */
import { computed } from 'vue'
import StateBlock from '@/components/common/StateBlock.vue'
import PlaceholderText from '@/components/common/PlaceholderText.vue'

const props = withDefaults(
  defineProps<{
    data: Record<string, any> | null
    emptyText?: string
  }>(),
  { emptyText: '暂无数据' }
)

const entries = computed(() =>
  Object.entries(props.data ?? {}).filter(([, v]) => v !== undefined)
)

const isEmpty = computed(() => entries.value.length === 0)

const isMissing = (v: unknown) => v === null || v === ''

function format(v: unknown): string {
  if (Array.isArray(v) || (typeof v === 'object' && v !== null)) {
    return JSON.stringify(v)
  }
  return String(v)
}

const rawJson = computed(() => JSON.stringify(props.data ?? {}, null, 2))
</script>

<style scoped>
.result-fields { display: flex; flex-direction: column; gap: 12px; }
.rf-desc :deep(.el-descriptions__label) { white-space: nowrap; }
.rf-val { word-break: break-all; }
.rf-raw {
  background: var(--el-fill-color-light);
  border-radius: var(--kk-radius-xs);
  padding: 8px 12px;
}
.rf-raw summary { cursor: pointer; font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); }
.rf-raw pre { margin: 8px 0 0; white-space: pre-wrap; word-break: break-all; font-size: var(--kk-font-size-sm); }
</style>
