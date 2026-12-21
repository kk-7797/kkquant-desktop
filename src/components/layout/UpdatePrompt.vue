<template>
  <el-dialog
    :model-value="modelValue"
    title="发现新版本"
    width="460px"
    append-to-body
    class="update-prompt"
    :close-on-click-modal="false"
    :close-on-press-escape="!downloading"
    :show-close="!downloading"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div class="update-prompt__hero">
      <el-icon
        size="28"
        color="var(--color-warning)"
      >
        <Upload />
      </el-icon>
      <div>
        <div class="update-prompt__title">
          新版本 v{{ info?.version || '未知' }} 已发布
        </div>
        <div class="update-prompt__sub">
          当前版本 v{{ currentVersion }}，建议升级后再运行策略
        </div>
      </div>
    </div>

    <div
      v-if="info?.notes"
      class="update-prompt__notes"
    >
      <pre>{{ info.notes }}</pre>
    </div>

    <el-alert
      type="info"
      :closable="false"
      show-icon
      class="update-prompt__safe"
    >
      <template #title>
        升级只替换程序文件，不会删除本地数据
      </template>
      策略、账本、模拟盘与配置保存在用户目录（默认 ~/.quant-desk），安装程序不会清理该目录。更新会重启客户端，正在运行的策略会停止，请先确认无需继续盯盘。
    </el-alert>

    <el-progress
      v-if="downloading"
      :percentage="downloadProgress"
      :stroke-width="6"
      status="success"
      class="update-prompt__progress"
    />

    <el-alert
      v-if="error"
      type="error"
      :closable="false"
      show-icon
      class="update-prompt__error"
      :title="error"
    />

    <div class="update-prompt__actions">
      <el-button
        v-if="!downloading"
        @click="doLater"
      >
        稍后
      </el-button>
      <el-button
        type="primary"
        :loading="downloading"
        :disabled="downloading"
        @click="doUpdate"
      >
        {{ downloading ? `正在下载并安装 ${downloadProgress}%` : '立即更新' }}
      </el-button>
    </div>

    <div class="update-prompt__manual">
      <span>自动更新不可用？</span>
      <el-button
        link
        type="primary"
        @click="doOpenRelease"
      >
        打开发布页
      </el-button>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Upload } from '@element-plus/icons-vue'
import { useUpdate, type UpdateInfo } from '@/composables/useUpdate'
import { invoke, isTauri } from '@/composables/useTauri'

defineProps<{
  modelValue: boolean
  info: UpdateInfo | null
}>()

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
}>()

const { downloading, downloadProgress, downloadAndInstall } = useUpdate()
const currentVersion = __APP_VERSION__
const error = ref('')

function doLater() {
  if (downloading.value) return
  emit('update:modelValue', false)
}

async function doUpdate() {
  error.value = ''
  try {
    await downloadAndInstall()
  } catch (e) {
    const detail = e instanceof Error ? e.message : String(e || '未知错误')
    error.value = `更新失败：${detail}`
  }
}

async function doOpenRelease() {
  if (!isTauri()) {
    ElMessage.info('请手动访问 gitee.com/qink3636/kkquant-releases/releases')
    return
  }
  try {
    await invoke('open_release_page')
  } catch {
    ElMessage.error('打开浏览器失败，请手动访问 gitee.com/qink3636/kkquant-releases/releases')
  }
}
</script>

<style scoped lang="scss">
.update-prompt {
  :deep(.el-dialog__body) {
    padding: 18px 24px 22px;
  }

  &__hero {
    display: flex;
    align-items: flex-start;
    gap: 12px;
    margin-bottom: 14px;
  }

  &__title {
    font-size: var(--kk-font-size-md);
    font-weight: 600;
    color: var(--text-primary);
    line-height: 1.5;
  }

  &__sub {
    margin-top: 2px;
    font-size: var(--kk-font-size-sm);
    color: var(--text-tertiary);
  }

  &__notes {
    max-height: 160px;
    overflow-y: auto;
    margin-bottom: 14px;
    padding: 12px;
    border-radius: var(--radius-md);
    background: var(--bg-card-hover);

    pre {
      margin: 0;
      font-size: var(--kk-font-size-sm);
      line-height: 1.6;
      color: var(--text-secondary);
      white-space: pre-wrap;
      font-family: inherit;
    }
  }

  &__safe {
    margin-bottom: 14px;
  }

  &__progress {
    margin-bottom: 14px;
  }

  &__error {
    margin-bottom: 14px;
  }

  &__actions {
    display: flex;
    justify-content: flex-end;
    gap: 10px;
  }

  &__manual {
    display: flex;
    justify-content: center;
    gap: 4px;
    margin-top: 14px;
    padding-top: 12px;
    border-top: 1px solid var(--border-color-lighter);
    font-size: var(--kk-font-size-sm);
    color: var(--text-tertiary);
  }
}
</style>
