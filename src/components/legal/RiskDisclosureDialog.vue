<template>
  <el-dialog
    :model-value="modelValue"
    :title="DISCLAIMER_TITLE"
    width="600px"
    align-center
    class="risk-disclosure-dialog"
    @update:model-value="onVisibleChange"
  >
    <div class="rd-body">
      <p v-for="(paragraph, index) in DISCLAIMER_PARAGRAPHS" :key="index">
        <template v-for="(seg, i) in splitEmphasis(paragraph)" :key="i">
          <strong v-if="seg.strong">{{ seg.text }}</strong>
          <span v-else>{{ seg.text }}</span>
        </template>
      </p>
    </div>

    <template #footer>
      <el-button type="primary" @click="close">我已了解</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
/**
 * 只读查看《风险提示与免责声明》。
 *
 * 和首启的 DisclaimerGate 分开：首启是强门槛（必须抄写确认语），
 * 这里只是让用户随时能重读，不能再出现确认输入或"不同意退出"。
 */
import {
  DISCLAIMER_PARAGRAPHS,
  DISCLAIMER_TITLE,
  splitEmphasis,
} from '@/config/legal'

defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
}>()

function onVisibleChange(value: boolean) {
  emit('update:modelValue', value)
}

function close() {
  emit('update:modelValue', false)
}
</script>

<style scoped lang="scss">
.rd-body {
  max-height: 52vh;
  overflow-y: auto;
  padding-right: 6px;

  p {
    margin: 0 0 12px;
    font-size: var(--kk-font-size-sm);
    line-height: 1.85;
    color: var(--kk-text-secondary);

    strong {
      color: var(--kk-text-primary);
      font-weight: 600;
    }
  }
}
</style>
