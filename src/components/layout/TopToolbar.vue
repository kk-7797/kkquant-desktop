<template>
  <div class="top-tools">
    <button
      class="search-btn"
      title="全局搜索 (Ctrl+K)"
      @click="openCmdPalette()"
    >
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
      >
        <circle
          cx="11"
          cy="11"
          r="8"
        />
        <path d="M21 21l-4.35-4.35" />
      </svg>
    </button>

    <button
      class="theme-toggle-btn"
      :title="app.theme === 'light' ? '切换暗色主题' : '切换亮色主题'"
      :aria-label="app.theme === 'light' ? '切换暗色主题' : '切换亮色主题'"
      @click="app.setTheme(app.theme === 'light' ? 'dark' : 'light')"
    >
      <svg
        v-if="app.theme === 'light'"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
      >
        <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
      </svg>
      <svg
        v-else
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
      >
        <circle
          cx="12"
          cy="12"
          r="5"
        />
        <path d="M12 1v2M12 21v2M4.22 4.22l1.42 1.42M18.36 18.36l1.42 1.42M1 12h2M21 12h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42" />
      </svg>
    </button>

    <el-dropdown
      trigger="click"
      @command="onCommand"
    >
      <button class="user-btn">
        <el-avatar
          :size="24"
          class="user-avatar"
        >
          {{ (userStore.nickname || userStore.username || 'U').charAt(0).toUpperCase() }}
        </el-avatar>
        <span class="user-name">{{ userStore.nickname || userStore.username }}</span>
      </button>
      <template #dropdown>
        <el-dropdown-menu>
          <el-dropdown-item command="update">
            检查更新
          </el-dropdown-item>
          <el-dropdown-item command="preferences">
            偏好设置
          </el-dropdown-item>
          <el-dropdown-item
            command="logout"
            divided
          >
            退出登录
          </el-dropdown-item>
        </el-dropdown-menu>
      </template>
    </el-dropdown>

    <GlobalSearchDialog ref="searchRef" />
    <PreferencesDialog ref="prefsRef" />
    <UpdateDialog ref="updateRef" />
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { useRouter } from 'vue-router'
import { useAppStore } from '@/stores/app'
import { useUserStore } from '@/stores/user'
import { useDesktopStore } from '@/stores/desktop'
import { logout } from '@/api/auth'
import { ElMessage } from 'element-plus'
import GlobalSearchDialog from './GlobalSearchDialog.vue'
import PreferencesDialog from './PreferencesDialog.vue'
import UpdateDialog from './UpdateDialog.vue'
import { useCommandPalette } from '@/composables/useCommandPalette'

const app = useAppStore()
const userStore = useUserStore()
const desktopStore = useDesktopStore()
const router = useRouter()
const searchRef = ref<InstanceType<typeof GlobalSearchDialog>>()
const prefsRef = ref<InstanceType<typeof PreferencesDialog>>()
const updateRef = ref<InstanceType<typeof UpdateDialog>>()
const { open: openCmdPalette } = useCommandPalette()

const updateAvailable = computed(() => desktopStore.updateInfo.available)
const updateVersion = computed(() => desktopStore.updateInfo.version)

async function onCommand(cmd: string) {
  if (cmd === 'logout') {
    try {
      await logout()
    } catch {
      // ignore
    }
    userStore.resetToken()
    ElMessage.success('已退出登录')
    // 退出登录回"模式选择"，而不是直接停在 /login（此时模式已回落单机，停在
    // 登录页会出现"单机模式却在登录页"的错位观感）
    router.push('/login-entry')
  } else if (cmd === 'preferences') {
    prefsRef.value?.open()
  } else if (cmd === 'update') {
    updateRef.value?.open()
  }
}


</script>

<style scoped lang="scss">
.top-tools {
  display: flex;
  align-items: center;
  gap: 10px;
}

.search-btn {
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--kk-radius-md);
  color: var(--kk-text-secondary);
  transition: all var(--kk-transition-base);
  svg { width: 16px; height: 16px; }
  &:hover {
    background: var(--kk-bg-hover);
    color: var(--kk-text-primary);
  }
}

.theme-toggle-btn {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--kk-radius-md);
  color: var(--kk-text-secondary);
  transition: background-color var(--kk-transition-base), color var(--kk-transition-base), transform var(--kk-transition-base);
  svg { width: 15px; height: 15px; }
  &:hover {
    background: var(--kk-bg-hover);
    color: var(--kk-text-primary);
  }
  &:active { transform: scale(0.92); }
}

.user-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 10px;
  border-radius: var(--kk-radius-md);
  transition: background var(--kk-transition-base);
  &:hover { background: var(--kk-bg-hover); }
  .user-avatar {
    background: linear-gradient(135deg, var(--kk-brand), var(--kk-brand-2));
    color: var(--kk-text-primary);
    font-size: var(--kk-font-size-sm);
    font-weight: 600;
  }
  .user-name {
    font-size: var(--kk-font-size-body);
    color: var(--kk-text-primary);
  }
}
</style>
