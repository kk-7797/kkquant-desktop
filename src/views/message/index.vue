<template>
  <div class="page-container">
    <PageHeader title="我的消息" description="站内信与通知公告统一收件箱" />

    <el-alert v-if="summaryError" type="warning" :closable="false" show-icon :title="`未读汇总读取失败（未读统计显示为 0）：${summaryError}`" style="margin-bottom: 12px">
      <el-button size="small" plain @click="loadSummary">重试</el-button>
    </el-alert>
    <el-row :gutter="16" class="summary-row">
      <el-col :span="8">
        <StatCard label="站内信未读" :value="summary.messageUnread" :decimals="0" />
      </el-col>
      <el-col :span="8">
        <StatCard label="通知公告未读" :value="summary.noticeUnread" status="warning" :decimals="0" />
      </el-col>
      <el-col :span="8">
        <StatCard label="未读合计" :value="summary.total" status="danger" :decimals="0" />
      </el-col>
    </el-row>

    <PageCard>
      <el-tabs v-model="activeTab" @tab-change="onTabChange">
        <el-tab-pane label="站内信" name="message" />
        <el-tab-pane label="通知公告" name="notice" />
      </el-tabs>

      <div class="toolbar">
        <el-button type="primary" link :disabled="!list.length" @click="markAll">
          {{ activeTab === 'message' ? '全部已读（站内信）' : '全部已读（公告）' }}
        </el-button>
        <span class="tip">点击「查看」阅读详情并标记已读</span>
      </div>

      <StateBlock v-if="loadError" type="error" :title="`消息加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column label="标题" min-width="240" show-overflow-tooltip>
          <template #default="{ row }">
            <span :class="{ unread: !isRead(row) }">{{ row.messageTitle || row.noticeTitle || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="类型" prop="messageType" width="120" show-overflow-tooltip />
        <el-table-column label="优先级" width="110">
          <template #default="{ row }">
            <StatusTag :status="String(row.priority)" :map="PRIORITY_MAP" />
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <StatusTag :status="isRead(row) ? 'READ' : 'UNREAD'" :map="READ_STATE_MAP" />
          </template>
        </el-table-column>
        <el-table-column label="发送时间" width="180">
          <template #default="{ row }">{{ formatTime(row.sendTime || row.publishTime) || '—' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="140" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDetail(row)">查看</el-button>
            <el-button link type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </DataTable>

      <PaginationBar v-model:current-page="pageNum" v-model:page-size="pageSize" :total="total" @change="load" />
      </template>
    </PageCard>

    <el-drawer v-model="drawer" size="40%" :title="detailTitle">
      <div v-loading="detailLoading" class="detail-body">
        <el-alert v-if="detailError" type="error" :closable="false" show-icon class="detail-error">
          {{ detailError }}
          <el-button v-if="lastDetailRow" link type="primary" @click="openDetail(lastDetailRow)">重试</el-button>
        </el-alert>
        <div class="detail-meta">
          <span>类型：{{ detail?.messageType || detail?.noticeType || '—' }}</span>
          <span>优先级：{{ detail?.priority || '—' }}</span>
          <span>时间：{{ formatTime(detail?.sendTime || detail?.publishTime) || '—' }}</span>
        </div>
        <pre class="detail-content">{{ detail?.messageContent || detail?.noticeContent || '（无内容）' }}</pre>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StatCard from '@/components/business/StatCard.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { formatTime } from '@/utils/relay-ui'
import { unwrapApi } from '@/utils/api-response'
import {
  getMessageViewList,
  getMessageViewDetail,
  markMessageRead,
  markAllMessageRead,
  deleteMessageView,
  getUnreadSummary
} from '@/api/modules/message'
import {
  getNoticeViewList,
  getNoticeViewDetail,
  markNoticeRead,
  markAllNoticeRead
} from '@/api/modules/notice'

interface MessageRow {
  messageId?: number
  noticeId?: number
  messageTitle?: string
  noticeTitle?: string
  messageType?: string
  noticeType?: string
  priority?: string
  isRead?: number | boolean
  sendTime?: string
  publishTime?: string
  messageContent?: string
  noticeContent?: string
}
interface MessagePage {
  records?: MessageRow[]
  list?: MessageRow[]
  total?: number
}

const PRIORITY_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  HIGH: { text: '高', tone: 'error' },
  URGENT: { text: '紧急', tone: 'error' },
  MIDDLE: { text: '中', tone: 'warn' },
  NORMAL: { text: '普通', tone: 'muted' },
}
const READ_STATE_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  READ: { text: '已读', tone: 'muted' },
  UNREAD: { text: '未读', tone: 'warn' },
}

const loading = ref(false)
const loadError = ref('')
const activeTab = ref<'message' | 'notice'>('message')
const list = ref<MessageRow[]>([])
const total = ref(0)
const pageNum = ref(1)
const pageSize = ref(20)
const summary = reactive({ messageUnread: 0, noticeUnread: 0, total: 0 })
const summaryError = ref('')

const drawer = ref(false)
const detailLoading = ref(false)
const detailError = ref('')
const lastDetailRow = ref<MessageRow | null>(null)
const detail = ref<MessageRow | null>(null)
const detailTitle = ref('')

function isRead(row: MessageRow) {
  return activeTab.value === 'message' ? row.isRead === 1 : row.isRead === true
}

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  const resp = (e as { response?: { data?: { msg?: string } } })?.response?.data
  if (resp?.msg) return resp.msg
  if (typeof e === 'string' && e) return e
  return fallback
}

async function loadSummary() {
  summaryError.value = ''
  try {
    const res = await getUnreadSummary()
    const d = unwrapApi<{ messageUnread?: number; noticeUnread?: number; total?: number }>(res) ?? {}
    summary.messageUnread = d.messageUnread ?? 0
    summary.noticeUnread = d.noticeUnread ?? 0
    summary.total = d.total ?? 0
  } catch (e) {
    summary.messageUnread = 0
    summary.noticeUnread = 0
    summary.total = 0
    summaryError.value = errTextOf(e, '未知错误')
  }
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const params = { pageNum: pageNum.value, pageSize: pageSize.value }
    const res =
      activeTab.value === 'message'
        ? await getMessageViewList(params)
        : await getNoticeViewList(params)
    const body = unwrapApi<MessagePage>(res)
    list.value = body?.records || body?.list || []
    total.value = body?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = errTextOf(e, '未知错误')
  } finally {
    loading.value = false
  }
}

function onTabChange() {
  pageNum.value = 1
  load()
}

async function openDetail(row: unknown) {
  const r = row as MessageRow
  lastDetailRow.value = r
  drawer.value = true
  detailLoading.value = true
  detailError.value = ''
  detail.value = null
  detailTitle.value = r.messageTitle || r.noticeTitle || '详情'
  let markReadErr = ''
  try {
    if (activeTab.value === 'message') {
      const res = await getMessageViewDetail(r.messageId!)
      detail.value = unwrapApi<MessageRow>(res) ?? r
      await markMessageRead(r.messageId!)
    } else {
      const res = await getNoticeViewDetail(r.noticeId!)
      detail.value = unwrapApi<MessageRow>(res) ?? r
      await markNoticeRead(r.noticeId!)
    }
  } catch (e) {
    // 详情已取到时，标记已读失败不应把整条详情误报成“加载失败”
    if (detail.value) {
      markReadErr = errTextOf(e, '未知错误')
      ElMessage.warning('标记已读失败：' + markReadErr)
    } else {
      detailError.value = '详情加载失败：' + errTextOf(e, '未知错误')
      detailLoading.value = false
      return
    }
  }
  try {
    await loadSummary()
    await load()
  } catch (e) {
    ElMessage.warning('刷新列表失败：' + errTextOf(e, '未知错误'))
  } finally {
    detailLoading.value = false
  }
}

async function remove(row: unknown) {
  const r = row as MessageRow
  try {
    await ElMessageBox.confirm('确认删除该消息？', '提示', { type: 'warning' })
  } catch {
    return
  }
  try {
    if (activeTab.value === 'message') {
      await deleteMessageView(String(r.messageId ?? r.noticeId))
    }
    ElMessage.success('已删除')
    await loadSummary()
    await load()
  } catch (e) {
    ElMessage.error('删除失败：' + errTextOf(e, '未知错误'))
  }
}

async function markAll() {
  try {
    if (activeTab.value === 'message') await markAllMessageRead()
    else await markAllNoticeRead()
    ElMessage.success('已全部标记为已读')
    await loadSummary()
    await load()
  } catch (e) {
    ElMessage.error('操作失败：' + errTextOf(e, '未知错误'))
  }
}

async function loadAll() {
  await Promise.all([loadSummary(), load()])
}

onMounted(loadAll)
</script>

<style scoped lang="scss">
.summary-row {
  margin-bottom: 16px;
}
.toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
}
.tip {
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);
}
.unread {
  font-weight: 700;
}
.detail-meta {
  display: flex;
  gap: 16px;
  flex-wrap: wrap;
  font-size: var(--kk-font-size-body);
  color: var(--el-text-color-regular);
  margin-bottom: 12px;
}
.detail-content {
  white-space: pre-wrap;
  word-break: break-all;
  font-size: var(--kk-font-size-body);
  line-height: 1.6;
}
</style>
