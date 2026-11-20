<template>
  <div class="im-conv-page">
    <TitleArea title="会话管理" subtitle="监管全部 IM 会话，查看成员构成，必要时强制解散" />

    <el-card shadow="never">
      <template #header><span>会话列表</span></template>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="conversationId" label="ID" width="90" />
        <el-table-column label="类型" width="90">
          <template #default="{ row }">
            <el-tag :type="row.type === 2 ? 'warning' : 'info'" size="small">{{ row.type === 2 ? '群聊' : '单聊' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="name" label="会话名称" min-width="160" show-overflow-tooltip />
        <el-table-column prop="ownerId" label="群主ID" width="100" />
        <el-table-column prop="maxMembers" label="成员上限" width="100" />
        <el-table-column prop="lastMsgSummary" label="最后消息" min-width="180" show-overflow-tooltip />
        <el-table-column prop="status" label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.status === 0 ? 'success' : 'danger'" size="small">{{ row.status === 0 ? '正常' : '已解散' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="createTime" label="创建时间" width="170" />
        <el-table-column label="操作" width="160" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="viewMembers(row)">成员</el-button>
            <el-popconfirm title="确认强制解散该会话？" @confirm="dismiss(row)">
              <template #reference><el-button link type="danger" size="small">解散</el-button></template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </el-card>

    <el-dialog v-model="memberVisible" title="会话成员" width="560px">
      <el-table :data="members" stripe max-height="360">
        <el-table-column prop="userId" label="用户ID" width="100" />
        <el-table-column prop="role" label="角色" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="row.role === 1 ? 'danger' : 'info'">{{ row.role === 1 ? '群主' : '成员' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="nickname" label="昵称" min-width="120" />
        <el-table-column prop="joinTime" label="加入时间" width="170" />
      </el-table>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import ElMessage from 'element-plus/es/components/message/index'
import { listAdminConversations, getConversationMembers, dismissConversation } from '@/api/modules/im'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'

defineOptions({ name: 'ImConversation' })

const loading = ref(false)
const list = ref<any[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15 })

const memberVisible = ref(false)
const members = ref<any[]>([])
const memberLoading = ref(false)

async function load() {
  loading.value = true
  try {
    const res = await listAdminConversations({ pageNum: query.pageNum, pageSize: query.pageSize })
    const data = (res as any)?.data?.data
    list.value = data?.records || []
    total.value = data?.total ?? list.value.length
  } finally { loading.value = false }
}
async function viewMembers(row: any) {
  memberVisible.value = true
  memberLoading.value = true
  try {
    const res = await getConversationMembers(row.conversationId)
    members.value = (res as any)?.data?.data || []
  } finally { memberLoading.value = false }
}
async function dismiss(row: any) {
  try {
    await dismissConversation(row.conversationId)
    ElMessage.success('已强制解散')
    await load()
  } catch { /* ignore */ }
}
onMounted(load)
</script>

<style scoped>
.im-conv-page { padding: 20px; }
</style>
