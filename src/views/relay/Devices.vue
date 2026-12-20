<template>
  <div class="page-container">
    <TitleArea title="设备管理" description="本地 guling-trader / 同花顺客户端 设备登记、密钥对与解绑" :loading="loading" show-refresh @refresh="loadData" />

    <el-card shadow="never" class="section-card">
      <StateBlock v-if="loadError" type="error" :title="`设备列表加载失败：${loadError}`">
        <el-button type="primary" @click="loadData">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="devices" :loading="loading" stripe @refresh="loadData">
        <template #toolbar>
          <el-button v-permission="'relay:devices:add'" type="primary" :icon="Plus" @click="openAdd">新增设备</el-button>
        </template>
        <template #empty>
          <el-empty description="暂无已登记设备" />
        </template>
        <el-table-column label="设备ID" prop="deviceId" min-width="220" show-overflow-tooltip />
        <el-table-column label="设备名称" prop="deviceName" width="160" show-overflow-tooltip />
        <el-table-column label="状态" width="110" align="center">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small">{{ row.status || '-' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="在线" width="90" align="center">
          <template #default="{ row }">
            <el-tag :type="row.connected ? 'success' : 'info'" size="small">{{ row.connected ? '是' : '否' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="Token前缀" prop="tokenPrefix" width="140" show-overflow-tooltip />
        <el-table-column label="最近IP" prop="lastSeenIp" width="140" show-overflow-tooltip />
        <el-table-column label="最近活跃" width="180">
          <template #default="{ row }">{{ formatTime(row.lastSeenTs || row.lastSeen) }}</template>
        </el-table-column>
        <el-table-column label="版本" prop="version" width="100" />
        <el-table-column label="创建时间" width="180">
          <template #default="{ row }">{{ formatTime(row.createdAt || row.createTime) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="180" align="center" fixed="right">
          <template #default="{ row }">
            <el-button v-permission="'relay:devices:add'" type="primary" link @click="handleGenKeypair(row)">生成密钥对</el-button>
            <el-popconfirm
              :teleported="true"
              :popper-options="{ strategy: 'fixed' }"
              placement="top"
              title="确定解绑该设备？"
              @confirm="handleUnbind(row.deviceId)"
            >
              <template #reference>
                <el-button v-permission="'relay:devices:remove'" type="danger" link>解绑</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>

      <div class="pager">
        <el-pagination
          v-model:current-page="pageNum"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[10, 20, 50, 100]"
          layout="total, sizes, prev, pager, next"
          background
          @current-change="loadData"
          @size-change="loadData"
        />
      </div>
      </template>
    </el-card>

    <!-- 新增设备 -->
    <el-dialog v-model="addVisible" title="新增设备" width="480px" @closed="resetAddForm">
      <el-form :model="addForm" label-width="90px">
        <el-form-item label="设备名称" required>
          <el-input v-model="addForm.deviceName" placeholder="如 办公机-同花顺" maxlength="64" />
        </el-form-item>
        <el-form-item label="设备指纹">
          <el-input v-model="addForm.deviceFp" placeholder="可选，绑定后由客户端上报" />
        </el-form-item>
        <el-form-item label="接入券商">
          <BrokerSelect v-model="addForm.broker" @change="onBrokerChange" />
          <div class="form-hint" v-if="selectedBroker">{{ selectedBroker.setup_hint }}</div>
        </el-form-item>
        <template v-if="selectedBroker && selectedBroker.config_fields && selectedBroker.config_fields.length">
          <el-divider content-position="left">券商专属配置（{{ selectedBroker.display_name }}）</el-divider>
          <el-form-item
            v-for="f in selectedBroker.config_fields"
            :key="f.key"
            :label="f.label"
            :required="f.required"
          >
            <el-input
              v-if="f.type === 'text' || f.type === 'number'"
              v-model="brokerConfig[f.key]"
              :type="f.type === 'number' ? 'number' : 'text'"
              :placeholder="f.placeholder"
            />
            <el-input
              v-else-if="f.type === 'secret'"
              v-model="brokerConfig[f.key]"
              type="password"
              show-password
              :placeholder="f.placeholder"
            />
            <el-select v-else-if="f.type === 'select'" v-model="brokerConfig[f.key]" placeholder="请选择">
              <el-option v-for="o in f.options" :key="o.value" :label="o.label" :value="o.value" />
            </el-select>
          </el-form-item>
        </template>
      </el-form>
      <template #footer>
        <el-button @click="addVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitAdd">确定</el-button>
      </template>
    </el-dialog>

    <!-- 生成密钥对结果（私钥一次性展示） -->
    <el-dialog v-model="kpVisible" title="设备密钥对" width="560px">
      <el-alert type="warning" :closable="false" show-icon>
        私钥仅在此展示一次，请妥善保存；公钥已同步至中继用于验签。
      </el-alert>
      <el-descriptions :column="1" border class="mt-12">
        <el-descriptions-item label="设备ID">{{ kpResult.deviceId }}</el-descriptions-item>
        <el-descriptions-item label="公钥">
          <code class="mono">{{ kpResult.publicKey }}</code>
          <el-button link type="primary" size="small" @click="copy(kpResult.publicKey)">复制</el-button>
        </el-descriptions-item>
        <el-descriptions-item label="私钥">
          <code class="mono">{{ kpResult.privateKey }}</code>
          <el-button link type="primary" size="small" @click="copy(kpResult.privateKey)">复制</el-button>
        </el-descriptions-item>
        <el-descriptions-item label="中继同步">
          <el-tag :type="kpResult.relaySynced ? 'success' : 'danger'">{{ kpResult.relaySynced ? '已同步' : '同步失败' }}</el-tag>
          <span v-if="kpResult.relayMessage" class="relay-msg">{{ kpResult.relayMessage }}</span>
        </el-descriptions-item>
      </el-descriptions>
      <template #footer>
        <el-button type="primary" @click="kpVisible = false">知道了</el-button>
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
import BrokerSelect from '@/components/business/BrokerSelect.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { formatTime, statusTagType, copyText } from '@/utils/relay-ui'

const loading = ref(false)
const loadError = ref('')
const submitting = ref(false)
const devices = ref<any[]>([])
const pageNum = ref(1)
const pageSize = ref(10)
const total = ref(0)

async function loadData() {
  loading.value = true
  loadError.value = ''
  try {
    const res = (await userRelayApi.listDevices({ pageNum: pageNum.value, pageSize: pageSize.value })) as any
    const list = res?.devices ?? res?.records ?? res?.list ?? []
    devices.value = Array.isArray(list) ? list : []
    total.value = res?.total ?? devices.value.length
  } catch (e: any) {
    devices.value = []
    total.value = 0
    loadError.value = e?.response?.data?.msg || e?.message || '设备列表加载失败'
  } finally {
    loading.value = false
  }
}

// —— 新增设备 ——
const addVisible = ref(false)
const addForm = reactive<{
  deviceName: string
  deviceFp: string
  userId?: number
  broker?: string
  brokerConfig?: Record<string, unknown>
}>({
  deviceName: '',
  deviceFp: '',
  userId: undefined,
  broker: undefined,
  brokerConfig: undefined
})
const selectedBroker = ref<any>(null)
const brokerConfig = reactive<Record<string, any>>({})

function onBrokerChange(b: any) {
  selectedBroker.value = b
  // 切换券商时清空专属配置并预填默认值
  for (const k in brokerConfig) delete brokerConfig[k]
  if (b?.config_fields) {
    for (const f of b.config_fields) {
      brokerConfig[f.key] = f.type === 'number' ? undefined : ''
    }
  }
}
function openAdd() {
  addVisible.value = true
}
function resetAddForm() {
  addForm.deviceName = ''
  addForm.deviceFp = ''
  addForm.userId = undefined
  addForm.broker = undefined
  addForm.brokerConfig = undefined
  selectedBroker.value = null
  for (const k in brokerConfig) delete brokerConfig[k]
}
async function submitAdd() {
  if (!addForm.deviceName.trim()) {
    ElMessage.warning('请输入设备名称')
    return
  }
  submitting.value = true
  try {
    await userRelayApi.addDevice({
      deviceName: addForm.deviceName.trim(),
      deviceFp: addForm.deviceFp || undefined,
      userId: addForm.userId,
      broker: addForm.broker || undefined,
      brokerConfig: Object.keys(brokerConfig).length ? { ...brokerConfig } : undefined
    })
    ElMessage.success('设备已新增（状态 UNBOUND）')
    addVisible.value = false
    await loadData()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '新增失败')
  } finally {
    submitting.value = false
  }
}

// —— 生成密钥对 ——
const kpVisible = ref(false)
const kpResult = reactive<any>({})
async function handleGenKeypair(row: any) {
  try {
    const res = (await userRelayApi.generateKeypair(row.deviceId)) as any
    Object.assign(kpResult, res || {})
    kpVisible.value = true
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '密钥对生成失败')
  }
}

// —— 解绑 ——
async function handleUnbind(deviceId: string) {
  try {
    await userRelayApi.unbindDevice(deviceId)
    ElMessage.success('设备已解绑')
    await loadData()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '解绑失败')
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
.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
.mt-12 {
  margin-top: 12px;
}
.form-hint {
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);
  margin-top: 4px;
  line-height: 1.4;
}
.mono {
  font-family: 'Courier New', monospace;
  font-size: var(--kk-font-size-sm);
  word-break: break-all;
}
.relay-msg {
  margin-left: 8px;
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);
}
</style>
