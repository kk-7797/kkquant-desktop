<template>
  <div class="page-container">
    <!-- 页面标题 -->
    <TitleArea title="消息管理" />
    <!-- 搜索栏 -->
    <!-- 搜索区 -->
    <SearchArea :model="queryParams" @search="handleQuery" @reset="resetQuery">
        <el-form-item label="消息标题">
          <el-input v-model="queryParams.messageTitle" placeholder="请输入" clearable style="width:160px" :aria-label="'消息标题'" @keyup.enter="handleQuery" />
        </el-form-item>
        <el-form-item label="消息类型">
          <el-select v-model="queryParams.messageType" placeholder="全部" clearable style="width:120px" :aria-label="'消息类型'">
            <el-option v-for="d in typeDict" :key="d.dictValue" :label="d.dictLabel" :value="d.dictValue" />
          </el-select>
        </el-form-item>
        <el-form-item label="优先级">
          <el-select v-model="queryParams.priority" placeholder="全部" clearable style="width:120px" :aria-label="'优先级'">
            <el-option v-for="d in priorityDict" :key="d.dictValue" :label="d.dictLabel" :value="d.dictValue" />
          </el-select>
        </el-form-item>
        <el-form-item label="发送人">
          <el-input v-model="queryParams.sendBy" placeholder="请输入" clearable style="width:120px" :aria-label="'发送人'" />
        </el-form-item>
        <el-form-item label="发送时间">
          <el-date-picker v-model="dateRange" type="daterange" range-separator="-"
            start-placeholder="开始" end-placeholder="结束" value-format="YYYY-MM-DD" style="width:240px" :aria-label="'发送时间'" @change="onDateRangeChange" />
        </el-form-item>
      </SearchArea>
    <!-- 操作栏 -->
    <!-- 表格（含操作栏 + 骨架屏） -->
    <el-alert v-if="dictError" type="warning" :closable="false" show-icon :title="`消息字典读取失败（类型/优先级/状态显示原始编码）：${dictError}`" style="margin-bottom: 12px">
      <el-button size="small" plain @click="loadDicts">重试</el-button>
    </el-alert>
    <StateBlock v-if="loadError" type="error" :title="`消息列表加载失败：${loadError}`">
      <el-button type="primary" @click="loadData">重试</el-button>
    </StateBlock>
    <template v-else>
    <DataTable
      :data="tableData"
      :loading="loading"
      stripe
      @refresh="loadData"
    >
      <template #toolbar>
        <el-button v-permission="['system:message:send']" type="primary" :icon="Promotion" @click="handleSend">发送消息</el-button>
      </template>
        <el-table-column label="消息标题" prop="messageTitle" min-width="200" show-overflow-tooltip />
        <el-table-column label="类型" width="100" align="center">
          <template #default="{ row }">
            <el-tag size="small">{{ getDictLabel(typeDict, row.messageType) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="优先级" width="80" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="getPriorityType(row.priority)">{{ getDictLabel(priorityDict, row.priority) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="接收范围" width="90" align="center">
          <template #default="{ row }">
            {{ getScopeText(row.receiveScope) }}
          </template>
        </el-table-column>
        <el-table-column label="渠道" width="120" align="center">
          <template #default="{ row }">
            <el-tag v-for="c in (row.channels || 'station').split(',').filter(Boolean)" :key="c" size="small"
              :type="c === 'station' ? 'primary' : 'warning'" style="margin-right:4px">
              {{ c === 'station' ? '站内信' : c === 'email' ? '邮件' : c }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="发送人" prop="sendBy" width="100" />
        <el-table-column label="发送时间" prop="sendTime" width="170" />
        <el-table-column label="状态" width="90" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.revoked === 1" type="danger" size="small">已撤回</el-tag>
            <el-tag v-else :type="row.status === '1' ? 'success' : 'info'" size="small">
              {{ getDictLabel(statusDict, row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="已读/接收" width="100" align="center">
          <template #default="{ row }">
            {{ row.readCount || 0 }}/{{ row.receiverCount || 0 }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="200" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="handleDetail(row)">详情</el-button>
            <el-button
              v-if="row.status === '1' && row.revoked !== 1"
              v-permission="['system:message:revoke']"
              link type="warning"
              @click="handleRevoke(row)"
            >撤回</el-button>
            <el-button v-permission="['system:message:delete']" link type="danger" @click="handleDelete(row)">删除</el-button>
          </template>
        </el-table-column>
              </DataTable>
    <pagination-bar
        v-model:current-page="queryParams.pageNum"
        v-model:page-size="queryParams.pageSize"
        :total="total"
        @change="loadData"
      />
    </template>
    <!-- 发送弹窗 -->
    <MessageSendDialog v-model="sendVisible" @success="loadData" />
    <!-- 详情抽屉 -->
    <MessageDetailDrawer v-model="detailVisible" :message-id="detailId" />
  </div>
</template>
<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Search, Refresh, Promotion } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import ElMessageBox from 'element-plus/es/components/message-box/index'
import {
  getMessageList, deleteMessage, revokeMessage,
  type SysMessage, type MessageQuery
} from '@/api/modules/message'
import { getDictDataByType } from '@/api/modules/dict'
import MessageSendDialog from './components/MessageSendDialog.vue'
import MessageDetailDrawer from './components/MessageDetailDrawer.vue'
import StateBlock from '@/components/common/StateBlock.vue'
const loading = ref(false)
const loadError = ref('')
const tableData = ref<SysMessage[]>([])
const total = ref(0)
const queryParams = reactive<MessageQuery>({ pageNum: 1, pageSize: 20 })
const dateRange = ref<[string, string] | null>(null)
const typeDict = ref<any[]>([])
const priorityDict = ref<any[]>([])
const statusDict = ref<any[]>([])
const dictError = ref('')
const sendVisible = ref(false)
const detailVisible = ref(false)
const detailId = ref<number>()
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
    typeDict.value = []
    priorityDict.value = []
    statusDict.value = []
    dictError.value = errText(e, '获取字典失败')
  }
}
function errText(e: any, fallback: string) {
  return e?.response?.data?.msg || e?.message || fallback
}
async function loadData() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getMessageList(queryParams)
    if (res.data?.code !== 200) throw new Error(res.data?.msg || '获取消息列表失败')
    tableData.value = res.data.data?.records || []
    total.value = res.data.data?.total || 0
  } catch (e: unknown) {
    tableData.value = []
    total.value = 0
    loadError.value = errText(e, '获取消息列表失败')
  }
  finally { loading.value = false }
}
function onDateRangeChange(val: [string, string] | null) {
  if (val) {
    queryParams.beginTime = val[0]
    queryParams.endTime = val[1]
  } else {
    queryParams.beginTime = undefined
    queryParams.endTime = undefined
  }
}
function handleQuery() { queryParams.pageNum = 1; loadData() }
function resetQuery() {
  Object.assign(queryParams, { pageNum: 1, pageSize: 20, messageTitle: '', messageType: '', priority: '', sendBy: '', beginTime: undefined, endTime: undefined })
  dateRange.value = null
  loadData()
}
function handleSend() { sendVisible.value = true }
function handleDetail(row: any) {
  detailId.value = row.messageId
  detailVisible.value = true
}
async function handleDelete(row: any) {
  try {
    await ElMessageBox.confirm(`确认删除消息「${row.messageTitle}」吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteMessage(String(row.messageId))
    ElMessage.success('删除成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败'))
  }
}
async function handleRevoke(row: any) {
  try {
    await ElMessageBox.confirm(`确认撤回消息「${row.messageTitle}」吗？撤回后所有接收人将无法查看。`, '撤回确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    await revokeMessage(row.messageId!)
    ElMessage.success('撤回成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '撤回失败'))
  }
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
onMounted(() => {
  loadDicts()
  loadData()
})
</script>