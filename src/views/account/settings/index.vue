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
              <el-radio-group :model-value="app.theme" @update:model-value="onThemeChange">
                <el-radio-button value="light">亮色</el-radio-button>
                <el-radio-button value="dark">暗色</el-radio-button>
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

function onThemeChange(theme: string | number | boolean | undefined) {
  if (theme === 'light' || theme === 'dark') app.setTheme(theme)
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
onMounted(() => {
  serverUrl.value = isTauriEnv() ? getApiBaseUrl() : ''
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
  font-size: 28px;
  font-weight: 600;
  color: #fff;
  background: linear-gradient(135deg, var(--el-color-primary), var(--el-color-primary-light-3));
}
.profile-name { font-size: 18px; font-weight: 600; color: var(--el-text-color-primary); }
.profile-sub { font-size: 13px; color: var(--el-text-color-secondary); margin-top: 4px; }
.profile-meta { list-style: none; padding: 0; margin: 0; text-align: left; }
.profile-meta li {
  display: flex;
  justify-content: space-between;
  padding: 8px 4px;
  font-size: 13px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.profile-meta li span { color: var(--el-text-color-secondary); }
.profile-meta li b { color: var(--el-text-color-primary); font-weight: 500; }
.settings-card { margin-bottom: 16px; }
.form-tip { font-size: 12px; color: var(--el-text-color-secondary); margin-left: 12px; }
.about-card .about-line { display: flex; align-items: center; gap: 8px; margin: 6px 0; font-size: 13px; color: var(--el-text-color-primary); }
.about-muted { color: var(--el-text-color-secondary); }
</style>
