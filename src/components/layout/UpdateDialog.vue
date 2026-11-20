<template>
  <el-dialog
    v-model="visible"
    title="检查更新"
    width="420px"
    append-to-body
    class="update-dialog"
  >
    <div
      v-if="checking"
      class="update-status"
    >
      <el-icon class="is-loading">
        <Loading />
      </el-icon>
      <span>正在检查更新...</span>
    </div>

    <div
      v-else-if="!updateInfo.available"
      class="update-status"
    >
      <el-icon color="var(--color-success)">
        <CircleCheck />
      </el-icon>
      <span>当前已是最新版本</span>
      <span class="update-version">v{{ currentVersion }}</span>
    </div>

    <div
      v-else
      class="update-available"
    >
      <div class="update-available__header">
        <el-icon color="var(--color-warning)">
          <Upload />
        </el-icon>
        <span>发现新版本 v{{ updateInfo.version }}</span>
      </div>
      <div class="update-available__notes">
        <pre>{{ updateInfo.notes }}</pre>
      </div>
      <el-progress
        v-if="downloading"
        :percentage="downloadProgress"
        :stroke-width="6"
        status="success"
      />
      <el-button
        type="primary"
        :loading="downloading"
        :disabled="downloading"
        class="update-available__btn"
        @click="doDownload"
      >
        {{ downloading ? '下载中...' : '下载并安装' }}
      </el-button>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { Loading, CircleCheck, Upload } from '@element-plus/icons-vue'
import { useUpdate } from '@/composables/useUpdate'
import { useDesktopStore } from '@/stores/desktop'
import { ElMessage } from 'element-plus'

const visible = ref(false)
const { checking, downloading, downloadProgress, checkUpdate, downloadAndInstall } = useUpdate()
const desktopStore = useDesktopStore()

const updateInfo = computed(() => desktopStore.updateInfo)
const currentVersion = ref('')

function open() {
  visible.value = true
  currentVersion.value = __APP_VERSION__
  doCheck()
}

async function doCheck() {
  try {
    const info = await checkUpdate()
    if (info.available) {
      ElMessage.info(`发现新版本 v${info.version}`)
    }
  } catch {
    ElMessage.error('检查更新失败，请检查网络')
  }
}

async function doDownload() {
  try {
    await downloadAndInstall()
  } catch {
    ElMessage.error('下载失败，请稍后重试')
  }
}

defineExpose({ open })
</script>

<style scoped lang="scss">
.update-dialog {
  :deep(.el-dialog__body) {
    padding: 20px 24px 28px;
  }
}
.update-status {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  color: var(--text-primary);
  .update-version {
    margin-left: auto;
    color: var(--text-tertiary);
    font-family: var(--font-family-numeric);
    font-size: 13px;
  }
}
.update-available {
  &__header {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 14px;
    font-weight: 500;
    margin-bottom: 12px;
  }
  &__notes {
    background: var(--bg-card-hover);
    border-radius: var(--radius-md);
    padding: 12px;
    max-height: 180px;
    overflow-y: auto;
    margin-bottom: 16px;
    pre {
      margin: 0;
      font-size: 12px;
      line-height: 1.6;
      color: var(--text-secondary);
      white-space: pre-wrap;
      font-family: inherit;
    }
  }
  &__btn {
    width: 100%;
  }
}
</style>