<template>
  <div class="im-conv-page">
    <PageHeader title="会话管理" description="监管全部 IM 会话，查看成员构成，必要时强制解散" />

    <PageCard title="会话列表">
      <StateBlock v-if="loadError" type="error" :title="`会话列表加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="conversationId" label="ID" width="90" />
        <el-table-column label="类型" width="90">
          <template #default="{ row }">
            <StatusTag :status="String(row.type)" :map="TYPE_MAP" />
          </template>
        </el-table-column>
        <el-table-column prop="name" label="会话名称" min-width="160" show-overflow-tooltip />
        <el-table-column prop="ownerId" label="群主ID" width="100" />
        <el-table-column prop="maxMembers" label="成员上限" width="100" />
        <el-table-column prop="lastMsgSummary" label="最后消息" min-width="180" show-overflow-tooltip />
        <el-table-column prop="status" label="状态" width="90">
          <template #default="{ row }">
            <StatusTag :status="String(row.status)" :map="STATUS_MAP" />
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
      <PaginationBar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
      </template>
    </PageCard>

    <el-dialog v-model="memberVisible" title="会话成员" width="560px">
      <StateBlock v-if="memberError" type="error" :title="`成员加载失败：${memberError}`">
        <el-button type="primary" @click="retryMembers">重试</el-button>
      </StateBlock>
      <DataTable v-else :data="members" :loading="memberLoading" stripe max-height="360">
        <el-table-column prop="userId" label="用户ID" width="100" />
        <el-table-column prop="role" label="角色" width="90">
          <template #default="{ row }">
            <StatusTag :status="String(row.role)" :map="ROLE_MAP" />
          </template>
        </el-table-column>
        <el-table-column prop="nickname" label="昵称" min-width="120" />
        <el-table-column prop="joinTime" label="加入时间" width="170" />
      </DataTable>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import ElMessage from 'element-plus/es/components/message/index'
import { listAdminConversations, getConversationMembers, dismissConversation } from '@/api/modules/im'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import { unwrapApi } from '@/utils/api-response'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'ImConversation' })

interface ConversationRow {
  conversationId?: number
  type?: number
  name?: string
  ownerId?: number
  maxMembers?: number
  lastMsgSummary?: string
  status?: number
  createTime?: string
}
interface MemberRow {
  userId?: number
  role?: number
  nickname?: string
  joinTime?: string
}
interface ConversationPage {
  records?: ConversationRow[]
  list?: ConversationRow[]
  total?: number
}

const TYPE_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  '2': { text: '群聊', tone: 'warn' },
  '1': { text: '单聊', tone: 'muted' },
}
const STATUS_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  '0': { text: '正常', tone: 'ok' },
  '1': { text: '已解散', tone: 'error' },
}
const ROLE_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  '1': { text: '群主', tone: 'warn' },
  '0': { text: '成员', tone: 'muted' },
}

const loading = ref(false)
const loadError = ref('')
const list = ref<ConversationRow[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15 })

const memberVisible = ref(false)
const memberError = ref('')
const memberTargetId = ref<number | undefined>(undefined)
const members = ref<MemberRow[]>([])
const memberLoading = ref(false)

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  if (typeof e === 'string' && e) return e
  return fallback
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await listAdminConversations({ pageNum: query.pageNum, pageSize: query.pageSize })
    const data = unwrapApi<ConversationPage>(res)
    list.value = data?.records || data?.list || []
    total.value = data?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = errTextOf(e, '未知错误')
  } finally {
    loading.value = false
  }
}

async function fetchMembers() {
  if (memberTargetId.value == null) return
  memberLoading.value = true
  memberError.value = ''
  try {
    const res = await getConversationMembers(memberTargetId.value)
    members.value = unwrapApi<MemberRow[]>(res) || []
  } catch (e) {
    members.value = []
    memberError.value = errTextOf(e, '未知错误')
  } finally {
    memberLoading.value = false
  }
}
async function viewMembers(row: unknown) {
  const r = row as ConversationRow
  memberVisible.value = true
  memberTargetId.value = r.conversationId
  members.value = []
  await fetchMembers()
}
function retryMembers() {
  void fetchMembers()
}

async function dismiss(row: unknown) {
  const r = row as ConversationRow
  try {
    await dismissConversation(r.conversationId!)
    ElMessage.success('已强制解散')
    await load()
  } catch (e) {
    ElMessage.error('操作失败：' + errTextOf(e, '未知错误'))
  }
}

onMounted(load)
</script>

<style scoped>
.im-conv-page { padding: 20px; }
</style>
