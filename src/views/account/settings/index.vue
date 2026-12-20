<template>
  <div class="account-page">
    <TitleArea title="账户设置" subtitle="管理你的资料与客户端偏好" />

    <el-row :gutter="16">
      <!-- 资料卡 -->
      <el-col :xs="24" :md="8">
        <el-card shadow="never" class="profile-card">
          <div class="avatar">{{ initials }}</div>
          <div class="profile-name">{{ displayName }}</div>
          <div class="profile-sub">@{{ userStore.username || '—' }}</div>
          <el-divider />
          <ul class="profile-meta">
            <li><span>用户 ID</span><b>{{ userStore.userId || '—' }}</b></li>
            <li><span>租户</span><b>{{ userStore.tenantId || '—' }}</b></li>
            <li><span>权限数</span><b>{{ userStore.permissions.length }}</b></li>
          </ul>
        </el-card>
      </el-col>

      <!-- 偏好设置 -->
      <el-col :xs="24" :md="16">
        <el-card shadow="never" class="settings-card">
          <template #header><span>客户端偏好</span></template>
          <el-form label-width="96px" label-position="left">
            <el-form-item label="主题">
              <el-radio-group :model-value="app.themeMode" @update:model-value="onThemeChange">
                <el-radio-button value="ink">黑金</el-radio-button>
                <el-radio-button value="system">跟随系统</el-radio-button>
                <el-radio-button value="dark">暗色</el-radio-button>
                <el-radio-button value="light">亮色</el-radio-button>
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

            <el-form-item label="界面模式">
              <el-radio-group :model-value="uiModeStore.mode" @update:model-value="onUiModeChange">
                <el-radio-button value="STANDARD">简洁</el-radio-button>
                <el-radio-button value="PRO">专业</el-radio-button>
              </el-radio-group>
            </el-form-item>

            <el-form-item label="交易模式">
              <el-radio-group
                :model-value="tradingModeStore.mode"
                :disabled="tradingModeStore.saving"
                @update:model-value="onTradingModeChange"
              >
                <el-radio-button value="SIM">模拟</el-radio-button>
                <el-radio-button value="LIVE">实盘</el-radio-button>
              </el-radio-group>
              <span class="form-tip">
                {{ tradingModeStore.isLive ? '实盘启动需通过 7 项连通性体检与硬风控确认' : '模拟启动仅校验引擎、策略发布与实例配额' }}
              </span>
            </el-form-item>

            <el-form-item label="服务器地址">
              <el-input
                v-model="serverUrl"
                placeholder="http://localhost:9999"
                clearable
                style="max-width: 360px"
                :disabled="!isTauriEnv"
              >
                <template #append>
                  <el-button :loading="savingUrl" @click="saveServerUrl">保存</el-button>
                </template>
              </el-input>
              <span v-if="!isTauriEnv" class="form-tip">仅 Tauri 桌面环境可配置</span>
            </el-form-item>

            <el-form-item label="更多">
              <el-button :icon="Setting" @click="openPrefs">打开偏好设置</el-button>
            </el-form-item>
          </el-form>
        </el-card>

        <el-card shadow="never" class="about-card">
          <template #header><span>关于</span></template>
          <p class="about-line">
            <el-icon><Monitor /></el-icon>
            KKQuant 桌面客户端 · 统一实现版
          </p>
          <p class="about-line about-muted">基于 Tauri 2.0 + Vue 3 + TypeScript 构建</p>
          <div class="fingerprint-block">
            <p class="about-line about-muted">设备指纹（许可绑定 / 技术支持用）</p>
            <div class="fingerprint-row">
              <code class="fingerprint-value">{{ fingerprintText }}</code>
              <el-button v-if="fingerprint" size="small" text @click="copyFingerprint">复制</el-button>
            </div>
            <p v-if="fingerprint?.weak" class="fingerprint-tip">
              只读到 1 个硬件组件，绑定强度较弱（常见于虚拟机或系统信息被清理的环境）。
            </p>
            <p v-else class="fingerprint-tip">整机迁移 / 重装系统后指纹会变化，需要重新签发许可。</p>
          </div>
          <div class="license-block">
            <p class="about-line about-muted">离线许可（可选）</p>
            <p class="about-line">
              <el-tag :type="license?.authorized ? 'success' : 'info'" size="small">
                {{ license?.authorized ? '已授权' : '未授权' }}
              </el-tag>
              <span class="license-text">{{ licenseText }}</span>
              <el-button
                v-if="desktopEnv"
                size="small"
                text
                type="primary"
                :loading="importingLicense"
                @click="importLicense"
              >
                导入许可
              </el-button>
            </p>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <PreferencesDialog ref="prefsRef" />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { Monitor, Setting } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import ElMessageBox from 'element-plus/es/components/message-box/index'
import { useAppStore } from '@/stores/app'
import { useUserStore } from '@/stores/user'
import { useUiModeStore } from '@/stores/ui-mode'
import { useTradingModeStore } from '@/stores/trading-mode'
import type { TradingMode } from '@/types/trading-mode'
import { isTauriEnv, getApiBaseUrl, setApiBaseUrl } from '@/config/server'
import { getDeviceFingerprint, type DeviceFingerprint } from '@/api/modules/device'
import { getLicenseStatus, installLicense, type LicenseStatus } from '@/api/modules/license'
import { isLicenseEnforcementEnabled } from '@/license/policy'
import { useClipboard } from '@/composables/useClipboard'
import { invoke } from '@tauri-apps/api/core'
import PreferencesDialog from '@/components/layout/PreferencesDialog.vue'

defineOptions({ name: 'AccountSettings' })

const app = useAppStore()
const userStore = useUserStore()
const uiModeStore = useUiModeStore()
const tradingModeStore = useTradingModeStore()
const prefsRef = ref<InstanceType<typeof PreferencesDialog>>()

const initials = computed(() => {
  const n = userStore.nickname || userStore.username || '?'
  return n.slice(0, 1).toUpperCase()
})
const displayName = computed(() => userStore.nickname || userStore.username || '交易员')

function onThemeChange(mode: string | number | boolean | undefined) {
  if (mode === 'light' || mode === 'dark' || mode === 'ink' || mode === 'system') {
    app.setThemeMode(mode)
  }
}
function onSidebarToggle(expanded: string | number | boolean) {
  if (Boolean(expanded) === app.sidebarCollapsed) app.toggleSidebar()
}
function onUiModeChange(mode: string | number | boolean | undefined) {
  if (mode === 'STANDARD' || mode === 'PRO') uiModeStore.setMode(mode as 'STANDARD' | 'PRO')
}
async function onTradingModeChange(value: string | number | boolean | undefined) {
  if (value !== 'LIVE' && value !== 'SIM') return
  const next = value as TradingMode
  if (next === tradingModeStore.mode) return

  if (next === 'LIVE') {
    try {
      await ElMessageBox.confirm(
        '切换为实盘模式后，启动实例将下发真实交易委托，且必须通过 7 项连通性体检与硬风控确认。确定切换吗？',
        '切换实盘模式',
        { confirmButtonText: '确定切换', cancelButtonText: '取消', type: 'warning' }
      )
    } catch {
      return
    }
  }

  try {
    const localOnly = userStore.sessionMode !== 'ONLINE'
    const res = await tradingModeStore.setMode(next, { localOnly })
    if (next === 'LIVE') {
      ElMessage.success(res.synced ? '已切换为实盘模式' : '已切换为实盘模式（仅本机生效，未同步到网页端）')
    } else {
      ElMessage.success(res.synced ? '已切换为模拟模式' : '已切换为模拟模式（仅本机生效）')
    }
  } catch (e) {
    ElMessage.error((e as Error).message || '运行模式保存失败，请稍后重试')
  }
}
function openPrefs() {
  prefsRef.value?.open()
}

const serverUrl = ref('')
const savingUrl = ref(false)
const fingerprint = ref<DeviceFingerprint | null>(null)
const fingerprintLoaded = ref(false)
const fingerprintError = ref('')
const license = ref<LicenseStatus | null>(null)
const licenseLoaded = ref(false)
const licenseError = ref('')
const importingLicense = ref(false)
const desktopEnv = isTauriEnv()
const enforced = isLicenseEnforcementEnabled()
const clipboard = useClipboard()

const fingerprintText = computed(() => {
  if (fingerprint.value) return fingerprint.value.fingerprint
  if (fingerprintError.value) return `读取失败：${fingerprintError.value}`
  if (!fingerprintLoaded.value) return '读取中…'
  return '仅桌面客户端可用'
})

const LICENSE_REASON_TEXT: Record<string, string> = {
  no_license: '未导入许可文件',
  bad_signature: '许可签名校验失败（文件被改动或非本产品签发）',
  fingerprint_mismatch: '许可与本机设备指纹不匹配',
  bad_format: '许可文件格式不支持',
}

const licenseText = computed(() => {
  const status = license.value
  if (!status && licenseError.value) return `许可状态读取失败：${licenseError.value}`
  if (!status) return licenseLoaded.value ? '仅桌面客户端可用' : '读取中…'
  if (status.authorized) {
    const expiry = status.expiresAt ? `至 ${status.expiresAt.slice(0, 10)}` : '永久'
    const left = typeof status.daysLeft === 'number' ? `（剩 ${status.daysLeft} 天）` : ''
    return `${status.edition || '标准版'} ${expiry}${left}`
  }
  const reason = LICENSE_REASON_TEXT[status.reason] || status.detail || '未授权'
  // 默认发行版不强制许可：未授权只是信息，别让普通用户以为功能被锁
  return enforced ? reason : `${reason}（当前未开启许可校验，不影响使用）`
})

function readErrText(e: unknown, fallback: string): string {
  const err = e as { response?: { data?: { msg?: string } }; message?: string } | null
  return err?.response?.data?.msg || err?.message || fallback
}

async function loadFingerprint() {
  fingerprintError.value = ''
  try {
    fingerprint.value = await getDeviceFingerprint()
  } catch (e) {
    fingerprint.value = null
    fingerprintError.value = readErrText(e, '读取失败')
  } finally {
    fingerprintLoaded.value = true
  }
}

async function loadLicenseInfo() {
  licenseError.value = ''
  try {
    license.value = await getLicenseStatus()
  } catch (e) {
    license.value = null
    licenseError.value = readErrText(e, '读取失败')
  } finally {
    licenseLoaded.value = true
  }
}

async function importLicense() {
  importingLicense.value = true
  try {
    const path = await invoke<string | null>('open_dialog', {
      mode: 'open',
      filters: [['许可文件', 'json']],
    })
    if (!path) return
    license.value = await installLicense(path)
    licenseLoaded.value = true
    ElMessage.success('许可已导入')
  } catch (e) {
    ElMessage.error((e as Error).message || '许可导入失败')
  } finally {
    importingLicense.value = false
  }
}

async function copyFingerprint() {
  const value = fingerprint.value?.fingerprint
  if (!value) return
  try {
    await clipboard.write(value)
    ElMessage.success('设备指纹已复制')
  } catch {
    ElMessage.error('复制失败，请手动选中复制')
  }
}

onMounted(() => {
  serverUrl.value = isTauriEnv() ? getApiBaseUrl() : ''
  void loadFingerprint()
  void loadLicenseInfo()
})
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
</script>

<style scoped>
.account-page { padding: 20px; }
.profile-card { text-align: center; }
.avatar {
  width: 72px;
  height: 72px;
  border-radius: 50%;
  margin: 8px auto 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: var(--kk-font-size-display-sm);
  font-weight: 600;
  color: var(--kk-text-primary);
  background: linear-gradient(135deg, var(--el-color-primary), var(--el-color-primary-light-3));
}
.profile-name { font-size: var(--kk-font-size-xl); font-weight: 600; color: var(--el-text-color-primary); }
.profile-sub { font-size: var(--kk-font-size-body); color: var(--el-text-color-secondary); margin-top: 4px; }
.profile-meta { list-style: none; padding: 0; margin: 0; text-align: left; }
.profile-meta li {
  display: flex;
  justify-content: space-between;
  padding: 8px 4px;
  font-size: var(--kk-font-size-body);
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.profile-meta li span { color: var(--el-text-color-secondary); }
.profile-meta li b { color: var(--el-text-color-primary); font-weight: 500; }
.settings-card { margin-bottom: 16px; }
.form-tip { font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); margin-left: 12px; }
.about-card .about-line { display: flex; align-items: center; gap: 8px; margin: 6px 0; font-size: var(--kk-font-size-body); color: var(--el-text-color-primary); }
.about-muted { color: var(--el-text-color-secondary); }
.fingerprint-block { margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--el-border-color-lighter); }
.fingerprint-row { display: flex; align-items: center; gap: 10px; margin-top: 6px; }
.fingerprint-value {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: var(--kk-font-size-body);
  letter-spacing: 0.5px;
  color: var(--el-text-color-primary);
  user-select: all;
}
.fingerprint-tip { margin: 6px 0 0; font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); }
.license-block { margin-top: 10px; }
.license-text { font-size: var(--kk-font-size-body); color: var(--el-text-color-primary); }
</style>
