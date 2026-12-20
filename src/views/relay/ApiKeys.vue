<template>
  <div class="page-container">
    <TitleArea title="API Key 管理" description="中继访问密钥的创建、推送与吊销（明文仅创建时展示一次）" :loading="loading" show-refresh @refresh="loadData" />

    <el-card shadow="never" class="section-card">
      <StateBlock v-if="loadError" type="error" :title="`API Key 列表加载失败：${loadError}`">
        <el-button type="primary" @click="loadData">重试</el-button>
      </StateBlock>
      <DataTable v-else :data="keys" :loading="loading" stripe @refresh="loadData">
        <template #toolbar>
          <el-button v-permission="'relay:apikey:add'" type="primary" :icon="Plus" @click="openCreate">创建 Key</el-button>
        </template>
        <template #empty>
          <el-empty description="暂无 API Key" />
        </template>
        <el-table-column label="名称" prop="name" width="160" show-overflow-tooltip />
        <el-table-column label="Key ID" prop="keyId" width="200" show-overflow-tooltip />
        <el-table-column label="Key Hash" prop="keyHash" min-width="200" show-overflow-tooltip />
        <el-table-column label="作用域" prop="scope" width="110" align="center">
          <template #default="{ row }">
            <el-tag size="small" effect="plain">{{ row.scope || 'DEVICE' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="绑定设备" prop="deviceId" width="180" show-overflow-tooltip />
        <el-table-column label="启用" width="90" align="center">
          <template #default="{ row }">
            <el-tag :type="row.enabled ? 'success' : 'danger'" size="small">{{ row.enabled ? '是' : '否' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="最近使用" width="180">
          <template #default="{ row }">{{ formatTime(row.lastUsedAt) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="160" align="center" fixed="right">
          <template #default="{ row }">
            <el-button v-permission="'relay:apikey:add'" type="primary" link @click="handlePush(row)">推送</el-button>
            <el-popconfirm
              :teleported="true"
              :popper-options="{ strategy: 'fixed' }"
              placement="top"
              title="确定删除该 Key？"
              @confirm="handleDelete(row.keyHash)"
            >
              <template #reference>
                <el-button v-permission="'relay:apikey:remove'" type="danger" link>删除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
    </el-card>

    <!-- 创建 Key -->
    <el-dialog v-model="createVisible" title="创建 API Key" width="480px" @closed="resetForm">
      <el-form :model="form" label-width="96px">
        <el-form-item label="名称" required>
          <el-input v-model="form.name" placeholder="如 生产-同花顺" maxlength="64" />
        </el-form-item>
        <el-form-item label="作用域">
          <el-select v-model="form.scope" placeholder="选择作用域">
            <el-option v-for="s in scopes" :key="s" :label="s" :value="s" />
          </el-select>
        </el-form-item>
        <el-form-item label="绑定设备ID">
          <el-input v-model="form.deviceId" placeholder="可选，限定该 Key 仅作用于某设备" />
        </el-form-item>
        <el-form-item label="限频(次/分)">
          <el-input-number v-model="form.rateLimit" :min="1" :max="1000" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitCreate">创建</el-button>
      </template>
    </el-dialog>

    <!-- 创建结果（明文一次性展示） -->
    <el-dialog v-model="resultVisible" title="API Key 创建成功" width="560px">
      <el-alert type="warning" :closable="false" show-icon>
        明文 <strong>api_key</strong> 仅在此展示一次，请立即复制保存；刷新或关闭后无法再次查看。
      </el-alert>
      <el-descriptions :column="1" border class="mt-12">
        <el-descriptions-item label="Key ID">{{ result.keyId }}</el-descriptions-item>
        <el-descriptions-item label="api_key">
          <code class="mono">{{ result.plainKey || result.api_key }}</code>
          <el-button link type="primary" size="small" @click="copy(result.plainKey || result.api_key)">复制</el-button>
        </el-descriptions-item>
        <el-descriptions-item label="同步状态">
          <el-tag :type="result.sync?.synced ? 'success' : 'danger'">
            {{ result.sync?.synced ? '已同步中继' : '未同步' }}
          </el-tag>
          <span class="sync-msg">{{ result.sync?.message }}</span>
        </el-descriptions-item>
      </el-descriptions>
      <template #footer>
        <el-button type="primary" @click="resultVisible = false">知道了</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Plus } from '@element-plus/icons-vue'
import { userRelayApi } from '@/api/modules/user-relay'
import { ElMessage } from 'element-plus'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { formatTime, copyText } from '@/utils/relay-ui'

const loading = ref(false)
const loadError = ref('')
const submitting = ref(false)
const keys = ref<any[]>([])

const scopes = ['DEVICE', 'READ', 'TRADE', 'ADMIN', 'ALL']

async function loadData() {
  loading.value = true
  loadError.value = ''
  try {
    const res = (await userRelayApi.listApiKeys()) as any
    keys.value = Array.isArray(res) ? res : (res?.list ?? res?.rows ?? [])
  } catch (e: any) {
    keys.value = []
    loadError.value = e?.response?.data?.msg || e?.message || 'API Key 列表加载失败'
  } finally {
    loading.value = false
  }
}

// —— 创建 ——
const createVisible = ref(false)
const form = reactive<{ name: string; scope: string; deviceId: string; rateLimit: number }>({
  name: '',
  scope: 'DEVICE',
  deviceId: '',
  rateLimit: 60
})
function openCreate() {
  createVisible.value = true
}
function resetForm() {
  form.name = ''
  form.scope = 'DEVICE'
  form.deviceId = ''
  form.rateLimit = 60
}
async function submitCreate() {
  if (!form.name.trim()) {
    ElMessage.warning('请输入名称')
    return
  }
  submitting.value = true
  try {
    const res = (await userRelayApi.createApiKey({
      name: form.name.trim(),
      scope: form.scope,
      deviceId: form.deviceId || undefined,
      rateLimit: form.rateLimit
    })) as any
    result.value = res || {}
    resultVisible.value = true
    createVisible.value = false
    await loadData()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '创建失败')
  } finally {
    submitting.value = false
  }
}

// —— 创建结果 ——
const resultVisible = ref(false)
const result = ref<any>({})

// —— 推送 ——
async function handlePush(row: any) {
  try {
    const res = (await userRelayApi.pushApiKeyToJava(row.keyHash)) as any
    if (res?.synced) ElMessage.success(res?.message || '已推送并热生效')
    else ElMessage.warning(res?.message || '推送未完成（自动同步可能未开启）')
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '推送失败')
  }
}

// —— 删除 ——
async function handleDelete(keyHash: string) {
  try {
    await userRelayApi.deleteApiKey(keyHash)
    ElMessage.success('已删除')
    await loadData()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '删除失败')
  }
}

async function copy(text?: string) {
  if (!text) return
  await copyText(text)
  ElMessage.success('已复制')
}

onMounted(loadData)
</script>

<style scoped lang="scss">
.section-card {
  border-radius: var(--kk-radius-sm);
}
.mt-12 {
  margin-top: 12px;
}
.mono {
  font-family: 'Courier New', monospace;
  font-size: var(--kk-font-size-sm);
  word-break: break-all;
}
.sync-msg {
  margin-left: 8px;
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);
}
</style>
