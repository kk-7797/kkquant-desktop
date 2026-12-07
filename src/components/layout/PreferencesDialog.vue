<template>
  <el-dialog
    v-model="visible"
    title="偏好设置"
    width="440px"
    append-to-body
    class="prefs-dialog"
  >
    <el-form
      label-width="100px"
      label-position="left"
    >
      <el-form-item label="主题">
        <el-radio-group
          :model-value="app.theme"
          @update:model-value="onThemeChange"
        >
          <el-radio-button value="light">
            亮色
          </el-radio-button>
          <el-radio-button value="dark">
            暗色
          </el-radio-button>
        </el-radio-group>
      </el-form-item>

      <el-form-item label="侧边栏">
        <el-switch
          :model-value="!app.sidebarCollapsed"
          active-text="展开"
          inactive-text="折叠"
          @update:model-value="onSidebarToggle"
        />
      </el-form-item>

      <el-form-item label="服务器地址">
        <el-input
          v-model="serverUrl"
          placeholder="http://localhost:9999"
          clearable
          :disabled="!tauriEnv"
        >
          <template #append>
            <el-button
              :loading="savingUrl"
              @click="saveServerUrl"
            >
              保存
            </el-button>
          </template>
        </el-input>
        <div
          v-if="!tauriEnv"
          class="form-tip"
        >
          仅 Tauri 桌面环境可配置
        </div>
      </el-form-item>
    </el-form>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useAppStore } from '@/stores/app'
import { isTauri } from '@/composables/useTauri'
import { getApiBaseUrl, setApiBaseUrl, DEFAULT_API_BASE_URL } from '@/config/server'
import { ElMessage } from 'element-plus'

const visible = ref(false)
const app = useAppStore()
const tauriEnv = isTauri()
const serverUrl = ref('')
const savingUrl = ref(false)

function open() {
  serverUrl.value = isTauri() ? getApiBaseUrl() : DEFAULT_API_BASE_URL
  visible.value = true
}

function onThemeChange(theme: string | number | boolean | undefined) {
  if (theme === 'light' || theme === 'dark') app.setTheme(theme)
}

function onSidebarToggle(expanded: string | number | boolean) {
  const isExpanded = Boolean(expanded)
  if (isExpanded === app.sidebarCollapsed) app.toggleSidebar()
}

async function saveServerUrl() {
  savingUrl.value = true
  try {
    await setApiBaseUrl(serverUrl.value)
    ElMessage.success('服务器地址已保存')
  } catch (e) {
    ElMessage.error((e as Error).message || '保存失败')
  } finally {
    savingUrl.value = false
  }
}

defineExpose({ open })
</script>

<style scoped lang="scss">
.prefs-dialog {
  :deep(.el-dialog__body) {
    padding: 16px 20px 24px;
  }
}
.form-tip {
  font-size: var(--kk-font-size-sm);
  color: var(--text-tertiary);
  margin-top: 4px;
}
</style>