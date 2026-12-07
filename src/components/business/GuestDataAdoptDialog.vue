<script setup lang="ts">
/**
 * T22 单机模式数据导入提示（原「游客数据导入」）
 *
 * 首次登录**不自动导入**：这里只展示数量，用户点「导入」才发 POST（confirm=true）。
 * 导入是复制：单机模式的数据保留，退出登录后还在；当前账号已有数据不会被覆盖。
 */
import { ref } from 'vue'
import { adoptGuestData, type GuestDataPreview } from '@/api/modules/local'

const props = defineProps<{ open: boolean; preview: GuestDataPreview | null }>()
const emit = defineEmits<{
  (e: 'update:open', value: boolean): void
  (e: 'done', copied: number): void
  (e: 'failed', message: string): void
  /** 用户选了「稍后」：本轮会话内不再重复弹这条提示 */
  (e: 'dismiss'): void
}>()

const loading = ref(false)
const error = ref('')

function close() {
  if (loading.value) return
  emit('update:open', false)
  emit('dismiss')
}

async function onAdopt() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    const res = await adoptGuestData()
    const copied = Object.values(res.copied ?? {}).reduce((a, b) => a + b, 0)
    emit('done', copied)
    emit('update:open', false)
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
    emit('failed', error.value)
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div v-if="props.open" class="gad-mask">
    <div class="gad-card" role="dialog" aria-modal="true" aria-labelledby="gad-title">
      <h3 id="gad-title">发现单机模式下保存的数据</h3>
      <p class="gad-desc">
        单机模式下有 <b>{{ props.preview?.total ?? 0 }}</b> 条数据
        （策略 {{ props.preview?.strategies ?? 0 }}、回测 {{ props.preview?.backtests ?? 0 }}、
        记忆 {{ props.preview?.memories ?? 0 }}、建议 {{ props.preview?.advices ?? 0 }}）。
      </p>
      <p class="gad-desc">
        导入后复制到当前账号：单机模式的数据保留（退出登录后仍能看到），账号里已有的数据不会被覆盖。
      </p>
      <p v-if="props.preview?.warnings?.length" class="gad-warn">
        会重复的部分：{{ props.preview.warnings.join('；') }}。
      </p>
      <p v-if="error" class="gad-err">{{ error }}</p>
      <div class="gad-actions">
        <button class="gad-btn" :disabled="loading" @click="close">稍后</button>
        <button class="gad-btn primary" :disabled="loading" @click="onAdopt">
          {{ loading ? '导入中…' : '导入到当前账号' }}
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.gad-mask {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 3000;
}
.gad-card {
  width: 440px;
  max-width: calc(100vw - 32px);
  background: var(--el-bg-color-overlay, #fff);
  color: var(--el-text-color-primary, #303133);
  border-radius: var(--kk-radius-card-sm);
  padding: 20px 22px 16px;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.22);
}
.gad-card h3 {
  margin: 0 0 10px;
  font-size: var(--kk-font-size-lg);
  font-weight: 600;
}
.gad-desc {
  margin: 0 0 8px;
  font-size: var(--kk-font-size-body);
  line-height: 1.6;
  color: var(--el-text-color-regular, #606266);
}
.gad-err {
  margin: 6px 0 0;
  font-size: var(--kk-font-size-sm);
  color: var(--el-color-danger, #f56c6c);
}
.gad-warn {
  margin: 0 0 8px;
  padding: 6px 8px;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  border-radius: var(--kk-radius-xs);
  color: var(--el-color-warning-dark-2, #b88230);
  background: var(--el-color-warning-light-9, #fdf6ec);
}
.gad-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 14px;
}
.gad-btn {
  padding: 6px 14px;
  font-size: var(--kk-font-size-body);
  border-radius: var(--kk-radius-control);
  border: 1px solid var(--el-border-color, #dcdfe6);
  background: transparent;
  color: inherit;
  cursor: pointer;
}
.gad-btn.primary {
  border-color: var(--el-color-primary, #409eff);
  background: var(--el-color-primary, #409eff);
  color: #fff;
}
.gad-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
</style>
