<template>
  <el-drawer
    v-model="drawerVisible"
    :title="drawerTitle"
    direction="rtl"
    size="720px"
    :before-close="handleClose"
    class="tenant-user-drawer"
  >
    <!-- 租户信息头部卡片 -->
    <div class="tenant-header-card">
      <div class="tenant-avatar">
        <span class="tenant-initial">{{ tenantInitial }}</span>
      </div>
      <div class="tenant-meta">
        <div class="tenant-name-row">
          <span class="tenant-name">{{ tenant?.tenantName }}</span>
          <el-tag :type="statusTagType" size="small" effect="light" round>
            {{ statusLabel }}
          </el-tag>
        </div>
        <div class="tenant-sub-row">
          <span class="tenant-code">{{ tenant?.tenantCode }}</span>
          <el-divider direction="vertical" v-if="tenant?.contactName" />
          <span class="tenant-contact" v-if="tenant?.contactName">
            <el-icon aria-hidden="true"><User /></el-icon>{{ tenant.contactName }}
          </span>
          <el-divider direction="vertical" v-if="tenant?.contactPhone" />
          <span class="tenant-phone" v-if="tenant?.contactPhone">
            <el-icon aria-hidden="true"><Phone /></el-icon>{{ tenant.contactPhone }}
          </span>
        </div>
      </div>
      <div class="tenant-stat">
        <div class="stat-number">{{ tenantUsers.length }}</div>
        <div class="stat-label">关联用户</div>
      </div>
    </div>

    <!-- 搜索 + 操作栏 -->
    <div class="drawer-toolbar">
      <el-input
        v-model="searchKeyword"
        placeholder="搜索用户名 / 昵称 / 邮箱"
        clearable
        :prefix-icon="Search"
        style="width: 280px"
        :aria-label="'搜索用户'"
      />
      <div class="toolbar-right">
        <el-button
          v-if="selectedPendingUsers.length > 0"
          type="primary"
          :icon="Check"
          @click="handleBatchAdd"
          :loading="submitting"
        >
          添加选中 {{ selectedPendingUsers.length }} 人
        </el-button>
        <el-button :icon="Refresh" circle aria-label="刷新用户列表" @click="loadTenantUsers" :loading="loading" />
      </div>
    </div>

    <!-- 双面板布局 -->
    <div class="dual-panel">
      <!-- 左面板：已关联用户 -->
      <div class="panel left-panel">
        <div class="panel-header">
          <div class="panel-title">
            <el-icon color="var(--color-primary)" aria-hidden="true"><CircleCheckFilled /></el-icon>
            <span>已关联用户</span>
            <el-badge :value="tenantUsers.length" type="primary" :max="999" class="panel-badge" />
          </div>
          <el-button
            v-if="selectedTenantUserIds.length > 0"
            type="danger"
            :icon="Delete"
            size="small"
            plain
            @click="handleBatchRemove"
            :loading="submitting"
          >
            移除 {{ selectedTenantUserIds.length }} 人
          </el-button>
        </div>
        <div class="panel-body" v-loading="loading">
          <el-alert v-if="tenantUsersError" type="error" :closable="false" show-icon :title="`已关联用户加载失败：${tenantUsersError}`">
            <el-button size="small" plain @click="loadTenantUsers">重试</el-button>
          </el-alert>
          <div v-else-if="filteredTenantUsers.length === 0 && !loading" class="empty-state">
            <el-empty :description="searchKeyword ? '未找到匹配的用户' : '暂无关联用户'" :image-size="80" />
          </div>
          <div v-else class="user-card-list">
            <div
              v-for="user in filteredTenantUsers"
              :key="user.userId"
              class="user-card"
              :class="{ selected: selectedTenantUserIds.includes(user.userId) }"
              @click="toggleSelectTenantUser(user.userId)"
            >
              <el-checkbox
                :model-value="selectedTenantUserIds.includes(user.userId)"
                @click.stop
                @change="toggleSelectTenantUser(user.userId)"
                class="user-checkbox"
              />
              <div class="user-avatar" :style="{ background: avatarColor(user.userId) }">
                {{ userInitial(user.nickName || user.userName) }}
              </div>
              <div class="user-info">
                <div class="user-name">{{ user.nickName || user.userName || '未知' }}</div>
                <div class="user-detail">
                  <span v-if="user.email"><el-icon aria-hidden="true"><Message /></el-icon>{{ user.email }}</span>
                  <span v-if="user.phone"><el-icon aria-hidden="true"><Iphone /></el-icon>{{ user.phone }}</span>
                </div>
              </div>
              <el-tooltip content="移除该用户" placement="left">
                <el-button
                  type="danger"
                  :icon="Close"
                  circle
                  size="small"
                  plain
                  class="user-remove-btn"
                  aria-label="移除该用户"
                  @click.stop="handleRemoveSingle(user)"
                  :loading="removingId === user.userId"
                />
              </el-tooltip>
            </div>
          </div>
        </div>
      </div>

      <!-- 右面板：可添加用户 -->
      <div class="panel right-panel">
        <div class="panel-header">
          <div class="panel-title">
            <el-icon color="var(--color-success)" aria-hidden="true"><UserFilled /></el-icon>
            <span>可添加用户</span>
            <el-badge :value="availableUsers.length" type="success" :max="999" class="panel-badge" />
          </div>
          <el-tooltip content="全选/取消全选" placement="top">
            <el-button
              :icon="selectedPendingUsers.length === availableUsers.length ? Minus : Plus"
              circle
              size="small"
              aria-label="全选或取消全选"
              @click="toggleSelectAllPending"
            />
          </el-tooltip>
        </div>
        <div class="panel-body" v-loading="loadingUsers">
          <el-alert v-if="usersError" type="error" :closable="false" show-icon :title="`可添加用户列表加载失败：${usersError}`">
            <el-button size="small" plain @click="$emit('refresh-users')">重试</el-button>
          </el-alert>
          <div v-else-if="availableUsers.length === 0 && !loadingUsers" class="empty-state">
            <el-empty :description="searchKeyword ? '未找到可添加的用户' : '所有用户已关联'" :image-size="80" />
          </div>
          <div v-else class="user-card-list">
            <div
              v-for="user in availableUsers"
              :key="user.userId"
              class="user-card addable"
              :class="{ selected: selectedPendingUsers.includes(String(user.userId)) }"
              @click="toggleSelectPending(String(user.userId))"
            >
              <el-checkbox
                :model-value="selectedPendingUsers.includes(String(user.userId))"
                @click.stop
                @change="toggleSelectPending(String(user.userId))"
                class="user-checkbox"
              />
              <div class="user-avatar" :style="{ background: avatarColor(String(user.userId)) }">
                {{ userInitial(user.loginName || user.userName) }}
              </div>
              <div class="user-info">
                <div class="user-name">{{ user.userName || user.loginName || '未知' }}</div>
                <div class="user-detail">
                  <span v-if="user.email"><el-icon aria-hidden="true"><Message /></el-icon>{{ user.email }}</span>
                  <span v-if="user.phonenumber"><el-icon aria-hidden="true"><Iphone /></el-icon>{{ user.phonenumber }}</span>
                </div>
              </div>
              <el-tag v-if="user.status === '1'" type="danger" size="small" effect="plain">停用</el-tag>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 底部统计 -->
    <template #footer>
      <div class="drawer-footer">
        <div class="footer-stats">
          <span class="stat-item">
            <el-icon color="var(--color-primary)" aria-hidden="true"><CircleCheckFilled /></el-icon>
            已关联 <b>{{ tenantUsers.length }}</b>
          </span>
          <el-divider direction="vertical" />
          <span class="stat-item">
            <el-icon color="var(--color-success)" aria-hidden="true"><UserFilled /></el-icon>
            待添加 <b>{{ selectedPendingUsers.length }}</b>
          </span>
          <el-divider direction="vertical" v-if="selectedTenantUserIds.length > 0" />
          <span class="stat-item" v-if="selectedTenantUserIds.length > 0">
            <el-icon color="var(--color-danger)" aria-hidden="true"><Delete /></el-icon>
            待移除 <b>{{ selectedTenantUserIds.length }}</b>
          </span>
        </div>
        <el-button @click="handleClose">关闭</el-button>
      </div>
    </template>
  </el-drawer>
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import {
  Search, Refresh, Check, Close, Delete, Plus, Minus,
  User, Phone, Message, Iphone, UserFilled, CircleCheckFilled
} from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import ElMessageBox from 'element-plus/es/components/message-box/index'
import type { TenantInfo } from '@/api/modules/tenant'

interface TenantUser {
  userId: string
  userName?: string
  nickName?: string
  email?: string
  phone?: string
}

interface SysUser {
  userId?: number
  loginName: string
  userName: string
  email?: string
  phonenumber?: string
  sex?: string
  status?: string
}

const props = defineProps<{
  visible: boolean
  tenant: TenantInfo | null
  allUsers: SysUser[]
  loadingUsers: boolean
  usersError?: string
}>()

const emit = defineEmits<{
  (e: 'update:visible', val: boolean): void
  (e: 'fetch-users', tenantId: string, callback: (users: TenantUser[], error?: string) => void): void
  (e: 'add-users', tenantId: string, userIds: string[], callback: (success: boolean) => void): void
  (e: 'remove-user', tenantId: string, userId: string, callback: (success: boolean) => void): void
  (e: 'refresh-users'): void
}>()

const drawerVisible = computed({
  get: () => props.visible,
  set: (val) => emit('update:visible', val)
})

const loading = ref(false)
const submitting = ref(false)
const removingId = ref<string | null>(null)
const searchKeyword = ref('')
const tenantUsers = ref<TenantUser[]>([])
const tenantUsersError = ref('')
const selectedTenantUserIds = ref<string[]>([])
const selectedPendingUsers = ref<string[]>([])

const drawerTitle = computed(() => `租户用户管理 - ${props.tenant?.tenantName || ''}`)
const tenantInitial = computed(() => (props.tenant?.tenantName || '?')[0])
const statusTagType = computed(() => {
  if (props.tenant?.expireTime && new Date(props.tenant.expireTime) < new Date()) return 'warning'
  return props.tenant?.status === '0' ? 'success' : 'danger'
})
const statusLabel = computed(() => {
  if (props.tenant?.expireTime && new Date(props.tenant.expireTime) < new Date()) return '已过期'
  return props.tenant?.status === '0' ? '正常' : '停用'
})

const filteredTenantUsers = computed(() => {
  if (!searchKeyword.value) return tenantUsers.value
  const kw = searchKeyword.value.toLowerCase()
  return tenantUsers.value.filter(u =>
    (u.nickName || '').toLowerCase().includes(kw) ||
    (u.userName || '').toLowerCase().includes(kw) ||
    (u.email || '').toLowerCase().includes(kw)
  )
})

const availableUsers = computed(() => {
  const linkedIds = new Set(tenantUsers.value.map(u => u.userId))
  let list = props.allUsers.filter(u => u.userId && !linkedIds.has(String(u.userId)))
  if (searchKeyword.value) {
    const kw = searchKeyword.value.toLowerCase()
    list = list.filter(u =>
      (u.loginName || '').toLowerCase().includes(kw) ||
      (u.userName || '').toLowerCase().includes(kw) ||
      (u.email || '').toLowerCase().includes(kw)
    )
  }
  return list
})

async function loadTenantUsers() {
  if (!props.tenant?.id) return
  loading.value = true
  tenantUsersError.value = ''
  selectedPendingUsers.value = []
  selectedTenantUserIds.value = []
  emit('fetch-users', String(props.tenant.id), (users: TenantUser[], error?: string) => {
    tenantUsers.value = users
    tenantUsersError.value = error || ''
    loading.value = false
  })
  setTimeout(() => { loading.value = false }, 8000)
}

async function handleBatchAdd() {
  if (selectedPendingUsers.value.length === 0 || !props.tenant?.id) return
  submitting.value = true
  const userIds = [...selectedPendingUsers.value]
  try {
    await new Promise<void>((resolve, reject) => {
      emit('add-users', String(props.tenant!.id), userIds, (success: boolean) => {
        if (success) resolve(); else reject(new Error())
      })
    })
    await loadTenantUsers()
  } catch {
    // parent handles error message
  } finally {
    submitting.value = false
  }
}

async function handleRemoveSingle(user: TenantUser) {
  if (!props.tenant?.id) return
  try {
    await ElMessageBox.confirm(
      `确认从租户「${props.tenant?.tenantName}」中移除用户「${user.nickName || user.userName}」吗？`,
      '移除确认',
      { type: 'warning', confirmButtonText: '确认移除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  removingId.value = user.userId
  try {
    await new Promise<void>((resolve, reject) => {
      emit('remove-user', String(props.tenant!.id), user.userId, (success: boolean) => {
        if (success) resolve(); else reject(new Error())
      })
    })
  } catch {
    // 父组件已用 ElMessage.error 提示具体失败；下面统一刷新，保证部分失败后列表不滞后
  } finally {
    removingId.value = null
    await loadTenantUsers()
  }
}

async function handleBatchRemove() {
  if (selectedTenantUserIds.value.length === 0 || !props.tenant?.id) return
  const ids = [...selectedTenantUserIds.value]
  try {
    await ElMessageBox.confirm(
      `确认从租户「${props.tenant?.tenantName}」中移除选中的 ${ids.length} 个用户吗？`,
      '批量移除确认',
      { type: 'warning', confirmButtonText: '确认移除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  submitting.value = true
  try {
    for (const userId of ids) {
      await new Promise<void>((resolve, reject) => {
        emit('remove-user', String(props.tenant!.id), userId, (success: boolean) => {
          if (success) resolve(); else reject(new Error())
        })
      })
    }
    ElMessage.success(`成功移除 ${ids.length} 个用户`)
  } catch {
    // 父组件已用 ElMessage.error 提示具体失败；下面统一刷新，反映已成功移除的部分
  } finally {
    submitting.value = false
    await loadTenantUsers()
  }
}

function toggleSelectTenantUser(userId: string) {
  const idx = selectedTenantUserIds.value.indexOf(userId)
  if (idx >= 0) selectedTenantUserIds.value.splice(idx, 1)
  else selectedTenantUserIds.value.push(userId)
}

function toggleSelectPending(userId: string) {
  const idx = selectedPendingUsers.value.indexOf(userId)
  if (idx >= 0) selectedPendingUsers.value.splice(idx, 1)
  else selectedPendingUsers.value.push(userId)
}

function toggleSelectAllPending() {
  if (selectedPendingUsers.value.length === availableUsers.value.length) {
    selectedPendingUsers.value = []
  } else {
    selectedPendingUsers.value = availableUsers.value.map(u => String(u.userId))
  }
}

function handleClose() {
  selectedPendingUsers.value = []
  selectedTenantUserIds.value = []
  searchKeyword.value = ''
  drawerVisible.value = false
}

function userInitial(name?: string): string {
  if (!name) return '?'
  return name[0].toUpperCase()
}

function avatarColor(id: string): string {
  const colors = [
    'var(--gradient-primary)',
    'var(--gradient-rose)',
    'var(--gradient-info)',
    'var(--gradient-success)',
    'var(--gradient-warning)',
    'var(--gradient-secondary)',
    'var(--gradient-error)',
    'var(--gradient-gold)'
  ]
  const hash = id.split('').reduce((a, c) => a + c.charCodeAt(0), 0)
  return colors[hash % colors.length]
}

watch(() => props.visible, (val) => {
  if (val && props.tenant?.id) {
    loadTenantUsers()
  }
})
</script>

<style scoped>
.tenant-user-drawer :deep(.el-drawer__body) {
  padding: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.tenant-user-drawer :deep(.el-drawer__header) {
  margin-bottom: 0;
  padding: 20px 24px 16px;
  border-bottom: 1px solid var(--border-color-light);
}

.tenant-user-drawer :deep(.el-drawer__footer) {
  border-top: 1px solid var(--border-color-light);
  padding: 12px 24px;
}

/* 租户信息头部卡片 */
.tenant-header-card {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 20px 24px;
  background: linear-gradient(135deg, var(--color-primary-bg) 0%, transparent 100%);
  border-bottom: 1px solid var(--border-color-lighter);
}

.tenant-avatar {
  width: 56px;
  height: 56px;
  border-radius: var(--kk-radius-panel);
  background: var(--gradient-primary);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  box-shadow: 0 4px 12px var(--primary-shadow);
}

.tenant-initial {
  font-size: var(--kk-font-size-3xl);
  font-weight: 700;
  color: var(--text-color-inverse);
  text-transform: uppercase;
}

.tenant-meta {
  flex: 1;
  min-width: 0;
}

.tenant-name-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 6px;
}

.tenant-name {
  font-size: var(--font-size-xl);
  font-weight: 600;
  color: var(--text-color-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tenant-sub-row {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: var(--font-size-sm);
  color: var(--text-color-secondary);
}

.tenant-sub-row .el-icon {
  font-size: var(--font-size-xs);
  margin-right: 2px;
}

.tenant-code {
  font-family: var(--font-family-mono);
  color: var(--color-primary);
  font-weight: 500;
}

.tenant-stat {
  text-align: center;
  flex-shrink: 0;
  padding-left: 16px;
  border-left: 1px solid var(--border-color-light);
}

.stat-number {
  font-size: var(--font-size-h1);
  font-weight: 700;
  color: var(--color-primary);
  line-height: 1;
}

.stat-label {
  font-size: var(--font-size-xs);
  color: var(--text-color-tertiary);
  margin-top: 4px;
}

/* 工具栏 */
.drawer-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 24px;
  gap: 12px;
  border-bottom: 1px solid var(--border-color-lighter);
}

.toolbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

/* 双面板布局 */
.dual-panel {
  flex: 1;
  display: flex;
  overflow: hidden;
}

.panel {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.left-panel {
  border-right: 1px solid var(--border-color-lighter);
}

.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 16px 10px;
  border-bottom: 1px solid var(--border-color-lighter);
  flex-shrink: 0;
}

.panel-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--font-size-base);
  font-weight: 600;
  color: var(--text-color-primary);
}

.panel-badge {
  margin-left: 2px;
}

.panel-body {
  flex: 1;
  overflow-y: auto;
  padding: 8px 12px;
}

.panel-body::-webkit-scrollbar {
  width: 5px;
}
.panel-body::-webkit-scrollbar-thumb {
  background: var(--border-color);
  border-radius: var(--kk-radius-tag);
}
.panel-body::-webkit-scrollbar-thumb:hover {
  background: var(--color-primary-light);
}

/* 空状态 */
.empty-state {
  display: flex;
  justify-content: center;
  align-items: center;
  height: 100%;
  min-height: 200px;
}

/* 用户卡片 */
.user-card-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.user-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-color-lighter);
  background: var(--bg-color-secondary);
  cursor: pointer;
  transition: all var(--transition-fast);
  position: relative;
}

.user-card:hover {
  border-color: var(--color-primary-light);
  background: var(--color-primary-bg);
  transform: translateX(2px);
}

.user-card.selected {
  border-color: var(--color-primary);
  background: var(--color-primary-bg);
  box-shadow: 0 0 0 1px var(--color-primary);
}

.user-card.addable:hover {
  border-color: var(--color-success-light);
  background: var(--color-success-bg);
}

.user-card.addable.selected {
  border-color: var(--color-success);
  background: var(--color-success-bg);
  box-shadow: 0 0 0 1px var(--color-success);
}

.user-checkbox {
  flex-shrink: 0;
}

.user-avatar {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--text-color-inverse);
  font-size: var(--font-size-base);
  font-weight: 600;
  flex-shrink: 0;
  text-transform: uppercase;
}

.user-info {
  flex: 1;
  min-width: 0;
}

.user-name {
  font-size: var(--font-size-base);
  font-weight: 500;
  color: var(--text-color-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  line-height: 1.4;
}

.user-detail {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: var(--font-size-xs);
  color: var(--text-color-tertiary);
  margin-top: 2px;
}

.user-detail span {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.user-detail .el-icon {
  font-size: var(--font-size-xxs);
  flex-shrink: 0;
}

.user-remove-btn {
  flex-shrink: 0;
  opacity: 0;
  transition: opacity var(--transition-fast);
}

.user-card:hover .user-remove-btn {
  opacity: 1;
}

/* 底部统计 */
.drawer-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.footer-stats {
  display: flex;
  align-items: center;
  font-size: var(--font-size-sm);
  color: var(--text-color-secondary);
}

.stat-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.stat-item b {
  color: var(--text-color-primary);
  font-weight: 600;
  margin: 0 2px;
}

/* 响应式 */
@media (max-width: 600px) {
  .dual-panel {
    flex-direction: column;
  }
  .left-panel {
    border-right: none;
    border-bottom: 1px solid var(--border-color-lighter);
    max-height: 50%;
  }
}
</style>
