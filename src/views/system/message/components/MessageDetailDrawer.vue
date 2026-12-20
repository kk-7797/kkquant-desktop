<template>
  <el-drawer v-model="visible" title="消息详情" size="600px" append-to-body>
    <el-alert v-if="detailError" type="error" :closable="false" show-icon :title="`消息详情读取失败：${detailError}`">
      <el-button size="small" plain @click="reloadDetail">重试</el-button>
    </el-alert>
    <el-alert v-if="dictError" type="warning" :closable="false" show-icon :title="`字典加载失败（类型/状态显示原始编码）：${dictError}`" style="margin-bottom: 12px">
      <el-button size="small" plain @click="loadDicts">重试</el-button>
    </el-alert>
    <el-descriptions v-if="!detailError" :column="2" border v-loading="loading">
      <el-descriptions-item label="消息标题" :span="2">{{ detail.messageTitle }}</el-descriptions-item>
      <el-descriptions-item label="消息类型">
        <el-tag size="small">{{ getDictLabel(typeDict, detail.messageType) }}</el-tag>
      </el-descriptions-item>
      <el-descriptions-item label="优先级">
        <el-tag size="small" :type="getPriorityType(detail.priority)">{{ getDictLabel(priorityDict, detail.priority) }}</el-tag>
      </el-descriptions-item>
      <el-descriptions-item label="接收范围">{{ getScopeText(detail.receiveScope) }}</el-descriptions-item>
      <el-descriptions-item label="发送方式">{{ detail.publishWay === '0' ? '立即发送' : '定时发送' }}</el-descriptions-item>
      <el-descriptions-item label="发送人">{{ detail.sendBy || detail.createBy }}</el-descriptions-item>
      <el-descriptions-item label="状态">
        <el-tag size="small" :type="detail.status === '1' ? 'success' : 'info'">
          {{ getDictLabel(statusDict, detail.status) }}
        </el-tag>
      </el-descriptions-item>
      <el-descriptions-item label="发送时间">{{ detail.sendTime }}</el-descriptions-item>
      <el-descriptions-item label="过期时间">{{ detail.expireTime || '无' }}</el-descriptions-item>
      <el-descriptions-item label="业务模块">{{ detail.bizModule || '无' }}</el-descriptions-item>
      <el-descriptions-item label="业务ID">{{ detail.bizId || '无' }}</el-descriptions-item>
      <el-descriptions-item label="创建时间">{{ detail.createTime }}</el-descriptions-item>
      <el-descriptions-item label="备注" :span="2">{{ detail.remark || '无' }}</el-descriptions-item>
      <el-descriptions-item label="已读统计" :span="2">
        <el-statistic title="已读/接收" :value="detail.readCount || 0" />
        <span style="margin:0 16px">/</span>
        <el-statistic title="接收人数" :value="detail.receiverCount || 0" />
        <span style="margin-left:16px">已读率: {{ detail.readRate != null ? detail.readRate + '%' : '-' }}</span>
      </el-descriptions-item>
      <el-descriptions-item label="消息内容" :span="2">
        <div v-html="sanitizeRichText(detail.messageContent)" class="message-content"></div>
      </el-descriptions-item>
    </el-descriptions>

    <div class="channel-section">
      <div class="channel-head">
        <span class="channel-title">渠道发送记录</span>
        <el-button link type="primary" size="small" @click="loadChannels">刷新</el-button>
      </div>
      <el-table :data="channelRecords" size="small" border v-loading="channelLoading">
        <el-table-column label="渠道" width="80" align="center">
          <template #default="{ row }">
            {{ row.channel === 'station' ? '站内信' : row.channel === 'email' ? '邮件' : row.channel }}
          </template>
        </el-table-column>
        <el-table-column label="状态" width="84" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="row.status === 1 ? 'success' : row.status === 2 ? 'danger' : 'info'">
              {{ row.status === 1 ? '成功' : row.status === 2 ? '失败' : '待发送' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="失败原因" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">{{ row.errorMsg || '—' }}</template>
        </el-table-column>
        <el-table-column label="重试" width="64" align="center">
          <template #default="{ row }">{{ row.retryCount ?? 0 }}</template>
        </el-table-column>
        <el-table-column label="发送时间" width="150">
          <template #default="{ row }">{{ row.sendTime || '—' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="64" align="center">
          <template #default="{ row }">
            <el-button v-if="row.status === 2" link type="primary" size="small" @click="handleRetry(row)">重试</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-alert v-if="channelError" type="error" :closable="false" show-icon :title="`渠道发送记录读取失败：${channelError}`">
        <el-button size="small" plain @click="loadChannels">重试</el-button>
      </el-alert>
      <div v-else-if="!channelLoading && channelRecords.length === 0" class="channel-empty">暂无渠道发送记录</div>
    </div>
  </el-drawer>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import ElMessage from 'element-plus/es/components/message/index'
import {
  getMessage, getChannelRecords, retryChannelRecord, type ChannelRecord
} from '@/api/modules/message'
import { getDictDataByType } from '@/api/modules/dict'
import { sanitizeRichText } from '@/utils/sanitize'

const props = defineProps<{ modelValue: boolean; messageId?: number }>()
const emit = defineEmits<{ 'update:modelValue': [boolean] }>()

const visible = ref(props.modelValue)
watch(() => props.modelValue, (v) => { visible.value = v })
watch(visible, (v) => { emit('update:modelValue', v) })

const loading = ref(false)
const detail = ref<any>({})
const detailError = ref('')
const dictError = ref('')
const channelError = ref('')
const channelLoading = ref(false)
const channelRecords = ref<ChannelRecord[]>([])
const typeDict = ref<any[]>([])
const priorityDict = ref<any[]>([])
const statusDict = ref<any[]>([])

async function loadChannels() {
  if (!props.messageId) {
    channelRecords.value = []
    channelError.value = ''
    return
  }
  channelLoading.value = true
  channelError.value = ''
  try {
    const res = await getChannelRecords({ messageId: props.messageId })
    channelRecords.value = res.data?.data || []
  } catch (e: unknown) {
    channelRecords.value = []
    channelError.value = e instanceof Error ? e.message : '获取渠道发送记录失败'
    ElMessage.error(channelError.value)
  } finally {
    channelLoading.value = false
  }
}

async function handleRetry(row: Record<string, unknown>) {
  if (row.recordId == null) return
  try {
    const res = await retryChannelRecord(Number(row.recordId))
    if (res.data?.code === 200) {
      ElMessage.success(res.data?.msg || '已重新发送')
    } else {
      ElMessage.error(res.data?.msg || '重试失败')
    }
    await loadChannels()
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '重试失败')
  }
}

async function loadDicts() {
  dictError.value = ''
  try {
    const [typeRes, priRes, statusRes] = await Promise.all([
      getDictDataByType('sys_message_type'),
      getDictDataByType('sys_message_priority'),
      getDictDataByType('sys_message_status')
    ])
    typeDict.value = typeRes.data?.data || []
    priorityDict.value = priRes.data?.data || []
    statusDict.value = statusRes.data?.data || []
  } catch (e: unknown) {
    dictError.value = e instanceof Error ? e.message : '获取字典失败'
  }
}

async function loadDetail(id: number) {
  loading.value = true
  detailError.value = ''
  try {
    const res = await getMessage(id)
    if (res.data?.code === 200) {
      detail.value = res.data.data
      if (!detail.value || typeof detail.value !== 'object' || !Object.keys(detail.value).length) {
        detailError.value = '后端未返回消息内容'
      }
    } else {
      detail.value = {}
      detailError.value = res.data?.msg || `接口返回异常（code=${res.data?.code ?? '未知'}）`
    }
  } catch (e: unknown) {
    detail.value = {}
    detailError.value = e instanceof Error ? e.message : '读取失败'
  } finally { loading.value = false }
}

function reloadDetail() {
  if (props.messageId) loadDetail(props.messageId)
}

function getDictLabel(dict: any[], value: string) {
  return dict.find(d => d.dictValue === value)?.dictLabel || value
}
function getPriorityType(priority: string): 'info' | 'success' | 'warning' | 'primary' | 'danger' {
  return ({ '0': 'info', '1': 'warning', '2': 'danger' }[priority] as 'info' | 'success' | 'warning' | 'primary' | 'danger') || 'info'
}
function getScopeText(scope: string) {
  return { U: '单发', R: '按角色', D: '按部门', A: '全员' }[scope] || scope
}

watch(() => props.modelValue, (v) => {
  if (v) {
    loadDicts()
    if (props.messageId) {
      loadDetail(props.messageId)
      loadChannels()
    }
  }
})
</script>

<style scoped>
.message-content {
  max-height: 400px;
  overflow-y: auto;
  line-height: 1.8;
}
.channel-section { margin-top: 16px; }
.channel-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
.channel-title { font-weight: 600; }
.channel-empty { margin-top: 8px; color: var(--el-text-color-secondary); font-size: var(--kk-font-size-sm); }
</style>