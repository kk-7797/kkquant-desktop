<template>
  <div class="page-container">
    <TitleArea title="SM2 配对记录" description="设备 SM2 公钥信任锚管理（relay 验签用）" :loading="loading" show-refresh @refresh="loadData" />

    <el-alert type="info" :closable="false" show-icon class="mb-16">
      信任锚用于中继侧验签。服务端公钥（relay 侧）如下，新增/编辑时可据此生成匹配密钥对填入：
      <code class="mono server-pub">{{ serverPubkey || '（获取失败）' }}</code>
      <span v-if="serverPubkeyError" class="server-err">（{{ serverPubkeyError }}）</span>
    </el-alert>

    <el-card shadow="never" class="section-card">
      <div class="toolbar">
        <el-input v-model="keyword" placeholder="设备ID / 租户 / 用户 模糊搜索" clearable class="kw" @keyup.enter="onSearch" @clear="onSearch" />
        <el-select v-model="enabledFilter" placeholder="状态" class="status-sel" @change="onSearch">
          <el-option label="全部" value="" />
          <el-option label="启用" value="true" />
          <el-option label="停用" value="false" />
        </el-select>
        <el-button type="primary" :icon="Search" @click="onSearch">查询</el-button>
        <el-button v-permission="'relay:sm2:add'" type="success" :icon="Plus" @click="openCreate">新增配对</el-button>
      </div>

      <StateBlock v-if="loadError" type="error" :title="`SM2 配对记录加载失败：${loadError}`">
        <el-button type="primary" @click="loadData">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="devices" :loading="loading" stripe @refresh="loadData">
        <template #empty>
          <el-empty description="暂无 SM2 配对记录" />
        </template>
        <el-table-column label="设备ID" prop="deviceId" min-width="220" show-overflow-tooltip />
        <el-table-column label="租户" prop="tenantId" width="140" show-overflow-tooltip />
        <el-table-column label="用户" prop="userId" width="120" show-overflow-tooltip />
        <el-table-column label="权限" min-width="200">
          <template #default="{ row }">
            <el-tag v-for="p in (row.permissions || [])" :key="p" size="small" class="perm-tag">{{ p }}</el-tag>
            <span v-if="!row.permissions || !row.permissions.length" class="muted">-</span>
          </template>
        </el-table-column>
        <el-table-column label="启用" width="100" align="center">
          <template #default="{ row }">
            <el-switch
              v-if="canEditSm2"
              :model-value="!!row.enabled"
              @change="(v: string | number | boolean) => handleToggle(row, Boolean(v))"
            />
            <span v-else>{{ row.enabled ? '是' : '否' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="180">
          <template #default="{ row }">{{ formatTime(row.createdAt) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="160" align="center" fixed="right">
          <template #default="{ row }">
            <el-button v-permission="'relay:sm2:update'" type="primary" link @click="openEdit(row)">编辑</el-button>
            <el-popconfirm
              :teleported="true"
              :popper-options="{ strategy: 'fixed' }"
              placement="top"
              title="确定删除该信任锚？"
              @confirm="handleDelete(row.deviceId)"
            >
              <template #reference>
                <el-button v-permission="'relay:sm2:remove'" type="danger" link>删除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>

      <div class="pager">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next"
          background
          @current-change="loadData"
          @size-change="loadData"
        />
      </div>
      </template>
    </el-card>

    <!-- 新增 / 编辑 -->
    <el-dialog v-model="dialogVisible" :title="dialogMode === 'create' ? '新增 SM2 配对' : '编辑 SM2 配对'" width="560px" @closed="resetForm">
      <el-form :model="form" label-width="96px">
        <el-form-item label="设备ID" required>
          <el-input v-model="form.deviceId" :disabled="dialogMode === 'edit'" placeholder="如 d-xxxxxxxx" />
        </el-form-item>
        <el-form-item label="公钥" required>
          <el-input v-model="form.publicKey" type="textarea" :rows="3" placeholder="04||x||y 130 hex" />
          <el-button link type="primary" size="small" @click="genKeypair">生成密钥对并填入</el-button>
        </el-form-item>
        <el-form-item label="权限">
          <el-select v-model="form.permissions" multiple filterable allow-create default-first-option placeholder="可输入自定义权限，如 order:submit">
            <el-option v-for="p in commonPerms" :key="p" :label="p" :value="p" />
          </el-select>
        </el-form-item>
        <el-form-item label="租户">
          <el-select v-model="form.tenantId" placeholder="选择租户" filterable @change="onTenantChange">
            <el-option v-for="t in tenantOptions" :key="t" :label="t" :value="t" />
          </el-select>
        </el-form-item>
        <el-form-item label="用户">
          <el-select v-model="form.userId" placeholder="选择用户" filterable :disabled="!form.tenantId">
            <el-option v-for="u in userOptions" :key="u.userId" :label="`${u.userName} (${u.userId})`" :value="u.userId" />
          </el-select>
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="form.enabled" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { Plus, Search } from '@element-plus/icons-vue'
import { userRelayApi } from '@/api/modules/user-relay'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { formatTime } from '@/utils/relay-ui'

const canEditSm2 = computed(() => useUserStore().permissions.includes('relay:sm2:update'))

const loading = ref(false)
const loadError = ref('')
const submitting = ref(false)
const devices = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const keyword = ref('')
const enabledFilter = ref<string>('')

const serverPubkey = ref('')
const serverPubkeyError = ref('')

const tenantOptions = ref<string[]>([])
const userOptions = ref<{ userId: string; userName: string }[]>([])

const commonPerms = ['order:submit', 'order:cancel', 'order:query', 'account:query', 'market:query']

const dialogVisible = ref(false)
const dialogMode = ref<'create' | 'edit'>('create')
const form = reactive<{
  deviceId: string
  publicKey: string
  permissions: string[]
  enabled: boolean
  tenantId: string
  userId: string
}>({
  deviceId: '',
  publicKey: '',
  permissions: [],
  enabled: true,
  tenantId: '',
  userId: ''
})

async function loadData() {
  loading.value = true
  loadError.value = ''
  try {
    const enabled = enabledFilter.value === '' ? undefined : enabledFilter.value === 'true'
    const res = (await userRelayApi.listSm2Devices({
      keyword: keyword.value || undefined,
      enabled,
      page: page.value,
      pageSize: pageSize.value
    })) as any
    const list = res?.devices ?? res?.records ?? res?.list ?? []
    devices.value = Array.isArray(list) ? list : []
    total.value = res?.total ?? devices.value.length
  } catch (e: any) {
    devices.value = []
    total.value = 0
    loadError.value = e?.response?.data?.msg || e?.message || 'SM2 列表加载失败'
  } finally {
    loading.value = false
  }
}

function onSearch() {
  page.value = 1
  loadData()
}

function resetForm() {
  form.deviceId = ''
  form.publicKey = ''
  form.permissions = []
  form.enabled = true
  form.tenantId = ''
  form.userId = ''
  userOptions.value = []
}

async function openCreate() {
  resetForm()
  dialogMode.value = 'create'
  dialogVisible.value = true
}

function openEdit(row: any) {
  resetForm()
  dialogMode.value = 'edit'
  form.deviceId = row.deviceId
  form.publicKey = row.publicKey || ''
  form.permissions = Array.isArray(row.permissions) ? [...row.permissions] : []
  form.enabled = !!row.enabled
  form.tenantId = row.tenantId || ''
  form.userId = row.userId || ''
  if (form.tenantId) onTenantChange(form.tenantId)
  dialogVisible.value = true
}

async function onTenantChange(tenantId: string) {
  form.userId = ''
  userOptions.value = []
  if (!tenantId) return
  try {
    const res = (await userRelayApi.sm2UserOptions(tenantId)) as any
    userOptions.value = res?.options ?? res?.data?.options ?? []
  } catch (e: any) {
    userOptions.value = []
    ElMessage.error(e?.response?.data?.msg || e?.message || '用户列表加载失败')
  }
}

async function genKeypair() {
  try {
    const res = (await userRelayApi.generateSm2Keypair()) as any
    form.publicKey = res?.publicKey || ''
    if (res?.privateKey) {
      await copy(res.privateKey)
      ElMessage.success('已生成密钥对，公钥已填入，私钥已复制到剪贴板（请妥善保存）')
    } else {
      ElMessage.success('公钥已填入')
    }
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '生成失败')
  }
}

async function submit() {
  if (!form.deviceId.trim()) {
    ElMessage.warning('请输入设备ID')
    return
  }
  if (!form.publicKey.trim()) {
    ElMessage.warning('请填写公钥')
    return
  }
  submitting.value = true
  try {
    const payload: Record<string, unknown> = {
      publicKey: form.publicKey.trim(),
      permissions: form.permissions,
      enabled: form.enabled
    }
    if (form.tenantId) payload.tenantId = form.tenantId
    if (form.userId) payload.userId = form.userId
    if (dialogMode.value === 'create') {
      payload.deviceId = form.deviceId.trim()
      await userRelayApi.createSm2Device(payload as any)
      ElMessage.success('已新增信任锚')
    } else {
      await userRelayApi.updateSm2Device(form.deviceId.trim(), payload as any)
      ElMessage.success('已更新信任锚')
    }
    dialogVisible.value = false
    await loadData()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '保存失败')
  } finally {
    submitting.value = false
  }
}

async function handleToggle(row: any, val: boolean) {
  try {
    await userRelayApi.updateSm2Device(row.deviceId, { enabled: val })
    row.enabled = val
    ElMessage.success('状态已更新')
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '更新失败')
  }
}

async function handleDelete(deviceId: string) {
  try {
    await userRelayApi.deleteSm2Device(deviceId)
    ElMessage.success('已删除')
    await loadData()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '删除失败')
  }
}

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text)
  } catch {
    const ta = document.createElement('textarea')
    ta.value = text
    document.body.appendChild(ta)
    ta.select()
    document.execCommand('copy')
    document.body.removeChild(ta)
  }
}

async function loadServerPubkey() {
  try {
    const res = (await userRelayApi.getSm2ServerPubkey()) as any
    serverPubkey.value = res?.serverPubkey || ''
    serverPubkeyError.value = res?.error || ''
  } catch (e: any) {
    serverPubkeyError.value = e?.message || '获取失败'
  }
}

async function loadTenantOptions() {
  try {
    const res = (await userRelayApi.sm2TenantOptions()) as any
    tenantOptions.value = res?.options ?? res?.data?.options ?? []
  } catch {
    tenantOptions.value = []
  }
}

onMounted(() => {
  loadData()
  loadServerPubkey()
  loadTenantOptions()
})
</script>

<style scoped lang="scss">
.mb-16 {
  margin-bottom: 16px;
}
.section-card {
  border-radius: var(--kk-radius-sm);
}
.toolbar {
  display: flex;
  gap: 12px;
  margin-bottom: 16px;
  flex-wrap: wrap;
}
.kw {
  width: 280px;
}
.status-sel {
  width: 130px;
}
.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
.perm-tag {
  margin: 0 4px 4px 0;
}
.mono {
  font-family: 'Courier New', monospace;
  font-size: var(--kk-font-size-sm);
  word-break: break-all;
}
.server-pub {
  display: inline-block;
  max-width: 100%;
  vertical-align: middle;
}
.server-err {
  color: var(--el-color-danger);
  font-size: var(--kk-font-size-sm);
}
.muted {
  color: var(--el-text-color-secondary);
}
</style>
