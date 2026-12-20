<!-- 令牌签发成功后的明文回显对话框（B3-4-3h）：只读展示 + 复制，open 由父层 v-model 控制。 -->
<script setup lang="ts">
import { ElMessage } from 'element-plus'
import type { CreatedAgentToken } from '@/api/modules/agent-token'

const props = defineProps<{ open: boolean; token: CreatedAgentToken | null }>()

const emit = defineEmits<{ (e: 'update:open', v: boolean): void }>()

async function copyToken() {
  const text = props.token?.token
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制到剪贴板')
  } catch {
    ElMessage.warning('复制失败，请手动选中复制')
  }
}
</script>

<template>
  <el-dialog
    :model-value="open"
    title="令牌已签发（只显示这一次）"
    width="520px"
    @update:model-value="(v) => emit('update:open', v)"
  >
    <p class="muted">请立即复制保存；关闭本窗口后无法再查看明文，丢失只能吊销重签。</p>
    <el-input :model-value="token?.token" readonly>
      <template #append>
        <el-button @click="copyToken">复制</el-button>
      </template>
    </el-input>
    <p class="muted" v-if="token?.expiresAt">到期时间：{{ token.expiresAt }}</p>
  </el-dialog>
</template>

<style scoped lang="scss">
.muted {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}
</style>
