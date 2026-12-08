<template>
  <div class="page-container">
    <TitleArea title="我的消息" description="站内信与通知公告统一收件箱" :loading="loading" show-refresh @refresh="loadAll" />

    <el-row :gutter="16" class="summary-row">
      <el-col :span="8">
        <el-card shadow="hover" class="sum-card">
          <div class="sum-label">站内信未读</div>
          <div class="sum-value" style="color: var(--el-color-primary)">{{ summary.messageUnread }}</div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card shadow="hover" class="sum-card">
          <div class="sum-label">通知公告未读</div>
          <div class="sum-value" style="color: var(--el-color-warning)">{{ summary.noticeUnread }}</div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card shadow="hover" class="sum-card">
          <div class="sum-label">未读合计</div>
          <div class="sum-value" style="color: var(--el-color-danger)">{{ summary.total }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" class="list-card">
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

      <el-table :data="list" v-loading="loading" stripe>
        <el-table-column label="标题" min-width="240" show-overflow-tooltip>
          <template #default="{ row }">
            <span :class="{ unread: !isRead(row) }">{{ row.messageTitle || row.noticeTitle }}</span>
          </template>
        </el-table-column>
        <el-table-column label="类型" prop="messageType" width="120" show-overflow-tooltip />
        <el-table-column label="优先级" width="110">
          <template #default="{ row }">
            <el-tag size="small" :type="priorityType(row.priority)">{{ row.priority || '-' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag size="small" :type="isRead(row) ? 'info' : 'danger'">{{ isRead(row) ? '已读' : '未读' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="发送时间" width="180">
          <template #default="{ row }">{{ formatTime(row.sendTime || row.publishTime) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="140" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDetail(row)">查看</el-button>
            <el-button link type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <el-pagination
        class="pager"
        layout="total, sizes, prev, pager, next"
        :total="total"
        :page-size="pageSize"
        :current-page="pageNum"
        :page-sizes="[10, 20, 50]"
        @size-change="(s: number) => { pageSize = s; pageNum = 1; load() }"
        @current-change="(p: number) => { pageNum = p; load() }"
      />
    </el-card>

    <el-drawer v-model="drawer" size="40%" :title="detailTitle">
      <div v-loading="detailLoading" class="detail-body">
        <div class="detail-meta">
          <span>类型：{{ detail?.messageType || detail?.noticeType || '-' }}</span>
          <span>优先级：{{ detail?.priority || '-' }}</span>
          <span>时间：{{ formatTime(detail?.sendTime || detail?.publishTime) }}</span>
        </div>
        <pre class="detail-content">{{ detail?.messageContent || detail?.noticeContent || '（无内容）' }}</pre>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import TitleArea from '@/components/business/TitleArea.vue'
import { formatTime } from '@/utils/relay-ui'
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

const loading = ref(false)
const activeTab = ref<'message' | 'notice'>('message')
const list = ref<any[]>([])
const total = ref(0)
const pageNum = ref(1)
const pageSize = ref(20)
const summary = reactive({ messageUnread: 0, noticeUnread: 0, total: 0 })

const drawer = ref(false)
const detailLoading = ref(false)
const detail = ref<any>(null)
const detailTitle = ref('')

function isRead(row: any) {
  return activeTab.value === 'message' ? row.isRead === 1 : row.isRead === true
}
function priorityType(p?: string) {
  if (p === 'HIGH' || p === 'URGENT') return 'danger'
  if (p === 'MIDDLE' || p === 'NORMAL') return 'warning'
  return 'info'
}

async function loadSummary() {
  try {
    const res: any = await getUnreadSummary()
    const d = res?.data?.data ?? {}
    summary.messageUnread = d.messageUnread ?? 0
    summary.noticeUnread = d.noticeUnread ?? 0
    summary.total = d.total ?? 0
  } catch {
    /* 忽略未读数加载失败 */
  }
}

async function load() {
  loading.value = true
  try {
    const params = { pageNum: pageNum.value, pageSize: pageSize.value }
    const res: any =
      activeTab.value === 'message'
        ? await getMessageViewList(params)
        : await getNoticeViewList(params)
    const body = res?.data?.data ?? {}
    list.value = body?.records ?? []
    total.value = body?.total ?? list.value.length
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '消息加载失败')
  } finally {
    loading.value = false
  }
}

function onTabChange() {
  pageNum.value = 1
  load()
}

async function openDetail(row: any) {
  drawer.value = true
  detailLoading.value = true
  detail.value = null
  detailTitle.value = row.messageTitle || row.noticeTitle || '详情'
  try {
    if (activeTab.value === 'message') {
      const res: any = await getMessageViewDetail(row.messageId)
      detail.value = res?.data?.data ?? row
      await markMessageRead(row.messageId).catch(() => {})
    } else {
      const res: any = await getNoticeViewDetail(row.noticeId)
      detail.value = res?.data?.data ?? row
      await markNoticeRead(row.noticeId).catch(() => {})
    }
    await loadSummary()
    await load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '详情加载失败')
  } finally {
    detailLoading.value = false
  }
}

async function remove(row: any) {
  try {
    await ElMessageBox.confirm('确认删除该消息？', '提示', { type: 'warning' })
  } catch {
    return
  }
  try {
    const ids = row.messageId ?? row.noticeId
    if (activeTab.value === 'message') await deleteMessageView(String(ids))
    ElMessage.success('已删除')
    await loadSummary()
    await load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '删除失败')
  }
}

async function markAll() {
  try {
    if (activeTab.value === 'message') await markAllMessageRead()
    else await markAllNoticeRead()
    ElMessage.success('已全部标记为已读')
    await loadSummary()
    await load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '操作失败')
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
.sum-card {
  text-align: center;
  border-radius: var(--kk-radius-sm);
}
.sum-label {
  font-size: var(--kk-font-size-body);
  color: var(--el-text-color-secondary);
}
.sum-value {
  font-size: var(--kk-font-size-display-sm);
  font-weight: 700;
  margin-top: 6px;
}
.list-card {
  border-radius: var(--kk-radius-sm);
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
.pager {
  margin-top: 16px;
  justify-content: flex-end;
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
