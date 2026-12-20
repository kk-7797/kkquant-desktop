<template>
  <div class="notice-page">
    <TitleArea
      title="通知中心"
      :description="subtitleText"
    />

    <!-- 单机模式不连服务端：企业通知是云端数据，这里明确说清楚，别让人对着空表等加载 -->
    <el-alert
      v-if="cloudLocked"
      class="toolbar-card"
      type="info"
      :closable="false"
      show-icon
      title="单机模式不连接服务端"
      description="本页只显示本机运行告警。企业通知（公告/提醒/系统消息）存在云端，需切到在线模式并登录后查看。"
    />
    <el-alert
      v-if="!cloudLocked && unreadError"
      class="toolbar-card"
      type="warning"
      :closable="false"
      show-icon
      :title="`未读数量读取失败（全部已读按钮状态与副标题可能不准）：${unreadError}`"
    >
      <el-button size="small" plain @click="loadUnread">重试</el-button>
    </el-alert>

    <!-- 本机运行告警：侧栏徽标 = 未读企业通知 + 未确认告警，两段都在本页出现，
         才不会出现「徽标 15、点进来却是空表」 -->
    <el-card v-if="localAlerts.length" shadow="never" class="toolbar-card alert-block">
      <div class="alert-head">
        <span class="alert-title">
          本机运行告警（{{ localAlerts.length }} 个事件<template v-if="localAlertRaw > localAlerts.length"> / 共 {{ localAlertRaw }} 条记录</template>）
        </span>
        <div>
          <el-button link type="primary" @click="goAlerts">进入告警中心</el-button>
          <el-button link type="primary" :loading="alertsLoading" @click="loadAlerts">刷新</el-button>
        </div>
      </div>
      <div
        v-for="a in localAlerts.slice(0, 3)"
        :key="a.id"
        class="alert-row"
      >
        <el-tag size="small" :type="a.level === 'P0' ? 'danger' : 'warning'">{{ a.level }}</el-tag>
        <el-tag v-if="(a.repeat_count || 1) > 1" size="small" type="info">重复 {{ a.repeat_count }} 次</el-tag>
        <span class="alert-text">{{ a.message || a.rule_id }}</span>
        <span class="alert-time">{{ a.latest_triggered_at || a.triggered_at }}</span>
        <el-button link type="primary" @click="ackOne(a.id)">确认</el-button>
      </div>
      <p v-if="localAlerts.length > 3" class="alert-more">
        还有 {{ localAlerts.length - 3 }} 个事件，去告警中心处理
      </p>
    </el-card>

    <el-card v-if="!cloudLocked" shadow="never" class="toolbar-card">
      <div class="toolbar">
        <el-select
          v-model="query.noticeType"
          placeholder="全部类型"
          clearable
          style="width: 140px"
          @change="reload"
          :aria-label="'通知类型'"
        >
          <el-option label="公告" value="1" />
          <el-option label="提醒" value="2" />
          <el-option label="系统" value="3" />
        </el-select>
        <el-select
          v-model="query.readStatus"
          placeholder="全部状态"
          clearable
          style="width: 140px"
          @change="reload"
          :aria-label="'已读状态'"
        >
          <el-option label="未读" value="0" />
          <el-option label="已读" value="1" />
        </el-select>
        <el-input
          v-model="query.noticeTitle"
          placeholder="搜索标题"
          clearable
          style="width: 220px"
          :aria-label="'搜索标题'"
          @keyup.enter="reload"
        />
        <el-button :icon="Refresh" @click="reload">刷新</el-button>
        <el-button type="primary" :icon="Check" :disabled="unreadCount === 0" @click="markAll">
          全部已读
        </el-button>
      </div>
    </el-card>

    <el-card v-if="!cloudLocked" shadow="never" class="list-card">
      <StateBlock v-if="loadError" type="error" :title="`通知列表加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable
        :data="list"
        :loading="loading"
        stripe
        row-class-name="clickable-row"
        @refresh="load"
        @row-click="openDetail"
      >
        <el-table-column label="状态" width="90" align="center">
          <template #default="{ row }">
            <el-badge :is-dot="!row.isRead" type="danger" :offset="[-2, 2]" />
            <span v-if="row.isRead" class="read-text">已读</span>
          </template>
        </el-table-column>
        <el-table-column prop="noticeTitle" label="标题" min-width="220" show-overflow-tooltip />
        <el-table-column label="类型" width="100" align="center">
          <template #default="{ row }">
            <el-tag size="small">{{ typeLabel(row.noticeType) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="createBy" label="发布人" width="120" show-overflow-tooltip />
        <el-table-column prop="publishTime" label="发布时间" width="170" />
        <el-table-column label="操作" width="90" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click.stop="openDetail(row)">查看</el-button>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar
        v-model:current-page="query.pageNum"
        v-model:page-size="query.pageSize"
        :total="total"
        @change="load"
      />
      </template>
    </el-card>

    <el-drawer v-model="detailVisible" :title="current?.noticeTitle || '通知详情'" size="480px">
      <div v-loading="detailLoading">
        <el-alert v-if="detailError" type="error" :closable="false" show-icon class="detail-error">
          {{ detailError }}
          <el-button link type="primary" @click="openDetail(current || {})">重试</el-button>
        </el-alert>
        <div v-if="current" class="detail-meta">
          <el-tag size="small">{{ typeLabel(current.noticeType) }}</el-tag>
          <span class="meta-time">{{ current.publishTime }}</span>
          <span v-if="current.isTop === '1'" class="top-tag">置顶</span>
        </div>
        <div class="detail-content" v-html="sanitizedContent" />
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { Refresh, Check } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import DOMPurify from 'dompurify'
import {
  getNoticeViewList,
  getNoticeViewDetail,
  getUnreadCount,
  markNoticeRead,
  markAllNoticeRead,
  type NoticeViewDTO
} from '@/api/modules/notice'
import { useRouter } from 'vue-router'
import StateBlock from '@/components/common/StateBlock.vue'
import { useUserStore } from '@/stores/user'
import {
  ackLocalAlert,
  listLocalAlerts,
  type LocalAlert,
} from '@/api/modules/local'

defineOptions({ name: 'NoticeCenter' })

const router = useRouter()
const userStore = useUserStore()
/** 单机模式不连服务端：企业通知（云端）不请求，页面只显示本机告警 */
const cloudLocked = computed(() => userStore.isStandalone)

/** 本机运行告警（侧栏徽标里除企业通知外的另一半） */
const localAlerts = ref<LocalAlert[]>([])
/** 折叠前的原始记录条数（同一条规则可能反复触发上百次） */
const localAlertRaw = ref(0)
const alertsLoading = ref(false)

const subtitleText = computed(() => {
  const parts: string[] = []
  if (unreadError.value) parts.push('企业通知未读数读取失败')
  else parts.push(unreadCount.value > 0 ? `企业通知 ${unreadCount.value} 条未读` : '企业通知全部已读')
  if (localAlerts.value.length) parts.push(`本机告警 ${localAlerts.value.length} 个事件未确认`)
  return parts.join(' · ')
})

async function loadAlerts() {
  alertsLoading.value = true
  try {
    const res = await listLocalAlerts({ acked: false, dedup: true })
    localAlerts.value = res.items ?? []
    localAlertRaw.value = res.raw_count ?? localAlerts.value.length
  } catch {
    // 引擎离线时静默：本机告警只是本页补充信息，不该挡住企业通知
    localAlerts.value = []
    localAlertRaw.value = 0
  } finally {
    alertsLoading.value = false
  }
}

async function ackOne(id: string) {
  try {
    await ackLocalAlert(id)
    localAlerts.value = localAlerts.value.filter((a) => a.id !== id)
    ElMessage.success('已确认该告警')
  } catch (e) {
    ElMessage.error((e as Error)?.message || '确认失败')
  }
}

function goAlerts() {
  router.push('/agent/alerts').catch(() => {})
}

const loading = ref(false)
const loadError = ref('')
const list = ref<NoticeViewDTO[]>([])
const total = ref(0)
const unreadCount = ref(0)
const unreadError = ref('')
const query = reactive({
  pageNum: 1,
  pageSize: 15,
  noticeType: '',
  readStatus: '',
  noticeTitle: ''
})

type NoticeDetail = NoticeViewDTO & { noticeContent?: string }

const detailVisible = ref(false)
const detailLoading = ref(false)
const detailError = ref('')
const current = ref<NoticeDetail | null>(null)
const sanitizedContent = computed(() =>
  current.value?.noticeContent ? DOMPurify.sanitize(current.value.noticeContent) : ''
)

function typeLabel(t?: string): string {
  return ({ '1': '公告', '2': '提醒', '3': '系统' } as Record<string, string>)[t || ''] || '其他'
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getNoticeViewList({
      pageNum: query.pageNum,
      pageSize: query.pageSize,
      noticeType: query.noticeType || undefined,
      readStatus: query.readStatus || undefined,
      noticeTitle: query.noticeTitle || undefined
    })
    // base.ts 拦截器返回 AxiosResponse：res.data = R<T> body，业务数据在 body.data
    const payload = (res as any)?.data?.data ?? (res as any)?.data
    list.value = payload?.records || payload?.list || (Array.isArray(payload) ? payload : [])
    total.value = payload?.total ?? list.value.length
  } catch (e: any) {
    list.value = []
    total.value = 0
    loadError.value = e?.response?.data?.msg || e?.message || '通知列表加载失败'
  } finally {
    loading.value = false
  }
}

async function loadUnread() {
  unreadError.value = ''
  try {
    const res = await getUnreadCount()
    // base.ts 拦截器返回 AxiosResponse：res.data = R<T> body，业务数据在 body.data
    const payload = (res as any)?.data?.data ?? (res as any)?.data
    unreadCount.value = Number(payload ?? 0)
  } catch (e: any) {
    unreadCount.value = 0
    unreadError.value = e?.response?.data?.msg || e?.message || '未知错误'
  }
}

function reload() {
  query.pageNum = 1
  load()
}

async function openDetail(row: any) {
  if (row?.noticeId === undefined && !current.value) return
  if (row?.noticeId !== undefined) current.value = row as NoticeDetail
  if (!row?.noticeId && current.value) row = current.value
  detailVisible.value = true
  detailLoading.value = true
  detailError.value = ''
  try {
    const res = await getNoticeViewDetail(row.noticeId)
    const detail = (res as any)?.data
    if (detail) current.value = detail
    if (!row.isRead) {
      row.isRead = true
      unreadCount.value = Math.max(0, unreadCount.value - 1)
      markNoticeRead(row.noticeId).catch((e: unknown) => {
        row.isRead = false
        unreadCount.value += 1
        ElMessage.warning('标记已读失败：' + (e instanceof Error ? e.message : '请稍后重试'))
      })
    }
  } catch (e: any) {
    detailError.value = e?.response?.data?.msg || e?.message || '通知详情加载失败'
  } finally {
    detailLoading.value = false
  }
}

async function markAll() {
  try {
    await markAllNoticeRead()
    ElMessage.success('已全部标记为已读')
    list.value.forEach((i) => (i.isRead = true))
    unreadCount.value = 0
  } catch (e) {
    ElMessage.error((e as Error).message || '操作失败')
  }
}

onMounted(() => {
  // 单机模式零出网：只拉本机告警，企业通知列表/未读数是云端接口，不发请求
  if (cloudLocked.value) {
    loadAlerts()
    return
  }
  load()
  loadUnread()
  loadAlerts()
})
</script>

<style scoped>
.notice-page { padding: 20px; }
.toolbar-card { margin-bottom: 16px; }
.toolbar { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }
.alert-block { border-left: 3px solid var(--el-color-danger); }
.alert-head {
  display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px;
}
.alert-title { font-weight: 600; font-size: var(--kk-font-size-base); }
.alert-row {
  display: flex; align-items: center; gap: 10px; padding: 6px 0;
  border-top: 1px dashed var(--el-border-color-lighter); font-size: var(--kk-font-size-body);
}
.alert-text { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.alert-time { font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); }
.alert-more { margin: 6px 0 0; font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); }
.read-text { margin-left: 6px; font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); }
.list-card :deep(.clickable-row) { cursor: pointer; }
.detail-meta { display: flex; align-items: center; gap: 12px; margin-bottom: 16px; }
.meta-time { font-size: var(--kk-font-size-body); color: var(--el-text-color-secondary); }
.top-tag {
  font-size: var(--kk-font-size-sm);
  color: var(--el-color-danger);
  border: 1px solid var(--el-color-danger);
  border-radius: var(--kk-radius-xs);
  padding: 0 6px;
}
.detail-content {
  font-size: var(--kk-font-size-base);
  line-height: 1.7;
  color: var(--el-text-color-primary);
  word-break: break-word;
}
</style>
