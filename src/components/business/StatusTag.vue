<template>
  <el-tag :type="tagType" :effect="effect" size="small" class="status-tag">
    {{ displayText }}
  </el-tag>
</template>

<script lang="ts" setup>
/**
 * StatusTag —— 统一状态标签（规范 §3）。
 * 状态词与色阶统一走 strategyStatusText（本机小写 + 共享库大写），页面不再各自发明
 * 文案与颜色；未知状态回退为原始状态词 + muted，不伪装成成功。
 */
import { computed } from 'vue'
import { strategyStatusText, type Tone } from '@/utils/personal-workbench'

const props = withDefaults(defineProps<{
  /** 原始状态码（draft/verified/simulating/live/stopped/DRAFT/PUBLISHED…） */
  status?: string | null
  /** 覆盖展示文案 */
  text?: string
  /** 覆盖色阶：ok / warn / error / muted */
  tone?: Tone
  /** 额外状态映射：优先于内置策略状态表 */
  map?: Record<string, { text: string; tone: Tone }>
  effect?: 'dark' | 'light' | 'plain'
}>(), {
  status: null,
  text: '',
  tone: undefined,
  map: undefined,
  effect: 'light',
})

const TONE_TAG_TYPE: Record<Tone, 'success' | 'warning' | 'danger' | 'info'> = {
  ok: 'success',
  warn: 'warning',
  error: 'danger',
  muted: 'info',
}

const resolved = computed<{ text: string; tone: Tone }>(() => {
  const hit = props.map?.[props.status ?? '']
  if (hit) return hit
  return strategyStatusText(props.status ?? '')
})

const displayText = computed(() => props.text || resolved.value.text)
const tagType = computed(() => TONE_TAG_TYPE[props.tone ?? resolved.value.tone])
</script>

<style scoped>
.status-tag {
  font-family: var(--kk-font-family-numeric);
}
</style>
