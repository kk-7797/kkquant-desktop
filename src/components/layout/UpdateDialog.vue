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
      <el-icon :color="needsManual ? 'var(--color-warning)' : 'var(--color-success)'">
        <Warning v-if="needsManual" />
        <CircleCheck v-else />
      </el-icon>
      <span>{{ statusText }}</span>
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

    <!-- 常驻的手动下载入口：自动更新链路没部署时，这里是唯一真能拿到新包的地方 -->
    <div class="update-manual">
      <span>{{ MANUAL_DOWNLOAD_HINT }}</span>
      <el-button
        link
        type="primary"
        @click="doOpenRelease"
      >
        {{ MANUAL_DOWNLOAD_BTN }}
      </el-button>
      <span class="update-version">当前 v{{ currentVersion }}</span>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { Loading, CircleCheck, Upload, Warning } from '@element-plus/icons-vue'
import { useUpdate } from '@/composables/useUpdate'
import { useDesktopStore } from '@/stores/desktop'
import { invoke, isTauri } from '@/composables/useTauri'
import { updateStatusText, MANUAL_DOWNLOAD_HINT, MANUAL_DOWNLOAD_BTN } from '@/utils/update-status'
import { ElMessage } from 'element-plus'

const visible = ref(false)
const { checking, downloading, downloadProgress, checkUpdate, downloadAndInstall } = useUpdate()
const desktopStore = useDesktopStore()

const updateInfo = computed(() => desktopStore.updateInfo)
const currentVersion = ref('')
/** 检查请求本身失败（服务未部署 / 网络不通），而不是"确实没有新版本" */
const checkFailed = ref(false)

/** 单机/在线都会真正检查；失败时仍要给手动下载去处，不能说"已是最新" */
const needsManual = computed(() => checkFailed.value)

const statusText = computed(() =>
  updateStatusText({
    available: updateInfo.value.available,
    failed: checkFailed.value
  })
)

function open() {
  visible.value = true
  currentVersion.value = __APP_VERSION__
  doCheck()
}

async function doCheck() {
  checkFailed.value = false
  try {
    const info = await checkUpdate()
    if (info.available) {
      ElMessage.info(`发现新版本 v${info.version}`)
    }
  } catch {
    // 不猜原因：可能是清单没发布、网络不通或签名配置缺失。状态行明确说
    // 检查失败，底部保留发布页手动下载入口，不谎报"已是最新"。
    checkFailed.value = true
  }
}

async function doDownload() {
  try {
    await downloadAndInstall()
  } catch (e) {
    const detail = e instanceof Error ? e.message : String(e || '未知错误')
    // 数据目录在安装目录内时，这里必须把 Rust 的具体原因透出来，
    // 不能统一成"稍后重试"——用户重试一百次也不会成功。
    ElMessage.error(`下载失败：${detail}`)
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
  align-items: flex-start;
  gap: 8px;
  font-size: var(--kk-font-size-base);
  line-height: 1.6;
  color: var(--text-primary);
}
.update-manual {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid var(--border-color-lighter);
  font-size: var(--kk-font-size-sm);
  color: var(--text-tertiary);
  flex-wrap: wrap;
  .update-version {
    margin-left: auto;
    font-family: var(--font-family-numeric);
    white-space: nowrap;
  }
}
.update-available {
  &__header {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: var(--kk-font-size-base);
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
      font-size: var(--kk-font-size-sm);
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
