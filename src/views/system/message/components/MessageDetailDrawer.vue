<template>
  <el-drawer v-model="visible" title="消息详情" size="600px" append-to-body>
    <el-descriptions :column="2" border v-loading="loading">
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
  </el-drawer>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { getMessage } from '@/api/modules/message'
import { getDictDataByType } from '@/api/modules/dict'
import { sanitizeRichText } from '@/utils/sanitize'

const props = defineProps<{ modelValue: boolean; messageId?: number }>()
const emit = defineEmits<{ 'update:modelValue': [boolean] }>()

const visible = ref(props.modelValue)
watch(() => props.modelValue, (v) => { visible.value = v })
watch(visible, (v) => { emit('update:modelValue', v) })

const loading = ref(false)
const detail = ref<any>({})
const typeDict = ref<any[]>([])
const priorityDict = ref<any[]>([])
const statusDict = ref<any[]>([])

async function loadDicts() {
  try {
    const [typeRes, priRes, statusRes] = await Promise.all([
      getDictDataByType('sys_message_type'),
      getDictDataByType('sys_message_priority'),
      getDictDataByType('sys_message_status')
    ])
    typeDict.value = typeRes.data?.data || []
    priorityDict.value = priRes.data?.data || []
    statusDict.value = statusRes.data?.data || []
  } catch { /* ignore */ }
}

async function loadDetail(id: number) {
  loading.value = true
  try {
    const res = await getMessage(id)
    if (res.data?.code === 200) {
      detail.value = res.data.data
    }
  } catch { /* ignore */ }
  finally { loading.value = false }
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
    if (props.messageId) loadDetail(props.messageId)
  }
})
</script>

<style scoped>
.message-content {
  max-height: 400px;
  overflow-y: auto;
  line-height: 1.8;
}
</style>