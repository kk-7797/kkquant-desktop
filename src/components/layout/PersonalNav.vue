<template>
  <nav class="personal-nav" :class="{ collapsed: app.sidebarCollapsed }">
    <div class="pn-brand">
      <span class="pn-brand-mark">KK</span>
      <span class="pn-brand-text">Quant 终端</span>
      <button
        class="pn-collapse"
        :title="app.sidebarCollapsed ? '展开侧边栏' : '折叠侧边栏'"
        :aria-label="app.sidebarCollapsed ? '展开侧边栏' : '折叠侧边栏'"
        @click="app.toggleSidebar()"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M15 6l-6 6 6 6" />
        </svg>
      </button>
    </div>

    <!-- 可滚动的菜单区：窗口变矮（如 720 高）时这里自己滚，「通知」固定在侧栏底部不参与滚动，
         否则信任等级卡会把通知整个顶出可视区 -->
    <div class="pn-scroll">
      <div class="pn-items">
        <button
          v-for="item in activities"
          :key="item.id"
          class="pn-item"
          :class="{ active: item.id === activeId, locked: !!lockedActivities[item.id] }"
          :title="lockedActivities[item.id] ? lockedActivities[item.id].reason : item.label + '（' + item.shortcut + '）'"
          :aria-disabled="lockedActivities[item.id] ? 'true' : 'false'"
          @click="onSelect(item.id)"
        >
          <NavGlyph
            class="pn-icon"
            :name="item.id"
          />
          <span class="pn-label">{{ item.label }}</span>
          <span
            v-if="lockedActivities[item.id]"
            class="pn-locked"
          >需在线</span>
          <span
            v-if="badges[item.id]"
            class="pn-badge"
          >{{ badges[item.id] }}</span>
        </button>
      </div>

      <div class="pn-spacer" />

      <!-- 信任等级：demo 里是导航底部常驻进度条，L2 → L3 由数据挣来，不该藏进设置页 -->
      <div v-if="trust" class="pn-trust" :title="trustNote">
        <div class="pn-trust-head">
          <span>信任等级</span>
          <b>{{ levelText }}</b>
        </div>
        <div class="pn-trust-bar">
          <i :style="{ width: trustPct + '%' }" />
        </div>
        <div class="pn-trust-note">{{ trustNote }}</div>
      </div>
    </div>

    <button
      class="pn-item pn-notice"
      title="通知中心"
      @click="openNotice"
    >
      <NavGlyph
        class="pn-icon"
        name="notice"
      />
      <span class="pn-label">通知</span>
      <span
        v-if="alertBadge"
        class="pn-badge"
      >{{ alertBadge }}</span>
    </button>
  </nav>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import type { ActivityItem } from '@/config/activities'
import { navLockedActivities } from '@/config/capabilities'
import { getLocalTrust, listLocalAdvice, listLocalAlerts, type LocalTrust } from '@/api/modules/local'
import { getUnreadCount } from '@/api/modules/notice'
import { useUserStore } from '@/stores/user'
import { useAppStore } from '@/stores/app'
import { useTradingModeStore } from '@/stores/trading-mode'
import { ElMessage } from 'element-plus'
import NavGlyph from './NavGlyph.vue'

defineProps<{
  activities: ActivityItem[]
  activeId: string
}>()

const emit = defineEmits<{
  select: [id: string]
}>()
const router = useRouter()
const userStore = useUserStore()
const app = useAppStore()
// 待办建议/信任等级都是模拟盘账本的概念，实盘态不拉、不展示
const tradingMode = useTradingModeStore()

/**
 * 单机模式下需要账号/云端的入口：菜单结构保持与在线一致，但这两项灰显 + 「需在线」角标，
 * 点它只说明原因、不导航（点进去只会撞 401）。
 *
 * 测试版：`config/locks.ts` 的 `DISABLE_ALL_LOCKS` 打开时这张表是空的，
 * 入口全部可点、角标不再出现（代码里保留判断，改回 false 即恢复）。
 */
const lockedActivities = computed(() =>
  navLockedActivities(userStore.isStandalone ? 'STANDALONE' : 'ONLINE')
)

function onSelect(id: string) {
  const locked = lockedActivities.value[id]
  if (locked) {
    ElMessage.info(`「${locked.name}」需要在线模式：${locked.reason}`)
    return
  }
  emit('select', id)
}

const pendingAdvice = ref(0)
const unackedAlerts = ref(0)
/** 企业通知未读数（通知中心页的数据源之一） */
const unreadNotices = ref(0)
const trust = ref<LocalTrust | null>(null)

const levelText = computed(() => {
  const t = trust.value
  if (!t) return '—'
  return `${t.current_level} ${trustLabel(t.current_level)}`
})

/** 进度 = 已过天数 / 需要天数（demo 用 78% 这种口径），无样本时用 0 */
const trustPct = computed(() => {
  const t = trust.value
  if (!t || !t.days_needed) return 0
  return Math.max(0, Math.min(100, Math.round((t.days_elapsed / t.days_needed) * 100)))
})

const trustNote = computed(() => {
  const t = trust.value
  if (!t) return '信任等级读取中'
  const parts: string[] = []
  if (t.blockers?.length) parts.push(t.blockers[0])
  else if (t.days_needed > t.days_elapsed) parts.push(`距 ${t.target_level} 还差 ${t.days_needed - t.days_elapsed} 个交易日`)
  if (t.samples_needed) parts.push(`建议样本 ${t.samples} / ${t.samples_needed}`)
  return parts.join(' · ') || '当前无升级缺口'
})

function trustLabel(level: string): string {
  const map: Record<string, string> = {
    L0: '观察', L1: '记录', L2: '建议', L3: '限额实盘', L4: '自主',
  }
  return map[level] ?? ''
}

async function refreshTrust() {
  if (tradingMode.isLive) {
    // 信任等级是"模拟盘能否转实盘"的进度，实盘态已越过这一步，不展示
    trust.value = null
    return
  }
  try {
    trust.value = await getLocalTrust()
  } catch {
    // 引擎离线时不展示进度条，状态条会说明原因
    trust.value = null
  }
}

/** 徽标：工作台显示待处理建议数；通知显示「未确认本机告警 + 未读企业通知」之和，
 *  与通知中心页展示的两段内容严格同源（点进去不会再出现"徽标 15、页面空表"）。 */
const badges = computed<Record<string, number>>(() => ({
  workbench: pendingAdvice.value,
}))
const noticeBadgeCount = computed(() => unreadNotices.value + unackedAlerts.value)
const alertBadge = computed(() =>
  noticeBadgeCount.value > 99 ? '99+' : noticeBadgeCount.value || '',
)

async function refreshBadges() {
  // 待确认建议是模拟盘概念：实盘态清 0，不拉 listLocalAdvice（告警/通知徽标与模式无关，照常）
  // 统一成 listLocalAdvice 的返回形状，避免 Promise.allSettled 推断出联合类型
  const simAdviceP: Promise<{ count: number }> = tradingMode.isLive
    ? Promise.resolve({ count: 0 })
    : listLocalAdvice({ status: 'proposed' })

  // 单机模式零出网：企业通知未读数来自云端，单机下不去拉（拉了必 401，还会在每次轮询
  // 触发"登录态已失效"的提示）。徽标只统计本机建议与本机告警。
  if (userStore.isStandalone) {
    const [advices, alerts] = await Promise.allSettled([
      simAdviceP,
      listLocalAlerts({ acked: false, dedup: true }),
    ])
    pendingAdvice.value = advices.status === 'fulfilled' ? advices.value.count : 0
    unackedAlerts.value = alerts.status === 'fulfilled' ? alerts.value.count : 0
    unreadNotices.value = 0
    return
  }
  // 三个源互相独立：任一失败不影响另外两个的计数
  const [advices, alerts, notices] = await Promise.allSettled([
    simAdviceP,
    // 告警按规则去重：badge 数的是「几个事件在响」，不是「写了几条重复记录」
    listLocalAlerts({ acked: false, dedup: true }),
    getUnreadCount(),
  ])

  pendingAdvice.value = advices.status === 'fulfilled' ? advices.value.count : 0
  unackedAlerts.value = alerts.status === 'fulfilled' ? alerts.value.count : 0
  if (notices.status === 'fulfilled') {
    // base.ts 拦截器返回 AxiosResponse：业务数据在 body.data
    const payload = (notices.value as any)?.data?.data ?? (notices.value as any)?.data
    unreadNotices.value = Number(payload ?? 0)
  } else {
    unreadNotices.value = 0
  }
}

function openNotice() {
  router.push('/notice').catch(() => {})
}

/** 告警中心确认/归档后重算徽标（事件由 AlertCenter 派发） */
function onAlertsChanged() {
  void refreshBadges()
}

let timer: number | null = null

// 模式切换即时重算徽标/信任卡，不等下一轮 60s 轮询
watch(() => tradingMode.isLive, () => {
  void refreshBadges()
  void refreshTrust()
})

onMounted(() => {
  void refreshBadges()
  void refreshTrust()
  timer = window.setInterval(() => {
    void refreshBadges()
    void refreshTrust()
  }, 60_000)
  // 告警中心里确认/批量归档后立刻重算徽标，不等下一轮轮询（否则红点会多挂一分钟）
  window.addEventListener('kk:alerts-changed', onAlertsChanged)
})

onUnmounted(() => {
  if (timer !== null) window.clearInterval(timer)
  timer = null
  window.removeEventListener('kk:alerts-changed', onAlertsChanged)
})
</script>

<style scoped lang="scss">
.personal-nav {
  width: var(--kk-sidebar-w);
  flex: 0 0 auto;
  display: flex;
  flex-direction: column;
  padding: 12px 10px 8px;
  gap: 6px;
  background: var(--kk-bg-sidebar);
  border-right: 1px solid var(--kk-border);
  overflow: hidden;
  transition: width var(--kk-transition-base), padding var(--kk-transition-base);

  /* 折叠态：只留图标，宽度对齐 Sidebar 的 64px；label/信任卡/角标全部收起 */
  &.collapsed {
    width: var(--kk-sidebar-w-collapsed);
    padding: 12px 8px 8px;

    .pn-brand { justify-content: center; padding: 4px 0 10px; }
    .pn-brand-text { display: none; }
    .pn-label,
    .pn-locked,
    .pn-badge,
    .pn-trust,
    .pn-fold-hint { display: none; }

    .pn-item {
      justify-content: center;
      padding: 9px 0;
    }

    .pn-collapse svg { transform: rotate(180deg); }
  }
}

.pn-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 4px 6px 14px;

  .pn-brand-mark {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    border-radius: var(--kk-radius-md);
    border: 1px solid var(--kk-a-brand-340);
    background: linear-gradient(180deg, var(--kk-a-brand-100), transparent);
    color: var(--kk-brand);
    font-family: var(--kk-font-family-numeric);
    font-size: var(--kk-font-size-dense-xs);
    font-weight: 600;
    letter-spacing: 0.04em;
  }

  .pn-brand-text {
    display: flex;
    flex-direction: column;
    line-height: 1.3;
    font-size: var(--kk-font-size-dense-lg);
    font-weight: 600;
    color: var(--kk-text-primary);
    white-space: nowrap;
  }
}

/* 侧栏折叠开关：偏好设置里的开关写的是 app.sidebarCollapsed，
   个人导航必须跟着变，否则搬了开关却没有效果 */
.pn-collapse {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  padding: 0;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-sm);
  background: transparent;
  color: var(--kk-text-muted);
  cursor: pointer;

  &:hover {
    color: var(--kk-brand);
    border-color: var(--kk-brand);
  }

  svg {
    width: 14px;
    height: 14px;
    transition: transform var(--kk-transition-base);
  }
}

/* 菜单区吃掉剩余高度并允许内部滚动（min-height:0 是 flex 子项可收缩的前提），
   通知按钮留在容器外，始终贴底可见 */
.pn-scroll {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow-y: auto;
  overflow-x: hidden;
  scrollbar-width: thin;

  &::-webkit-scrollbar {
    width: 4px;
  }

  &::-webkit-scrollbar-thumb {
    border-radius: var(--kk-radius-2xs);
    background: var(--kk-border);
  }
}

.pn-items {
  display: flex;
  flex-direction: column;
  gap: 4px;
  flex-shrink: 0;
}

.pn-spacer {
  flex: 1;
  min-height: 8px;
}

.pn-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-height: 38px;
  padding: 9px 10px;
  border-radius: var(--kk-radius-sm);
  color: var(--kk-text-tertiary);
  text-align: left;
  transition: background var(--kk-transition-base), color var(--kk-transition-base);
  position: relative;

  &:hover {
    background: var(--kk-bg-hover);
    color: var(--kk-text-primary);
  }

  &.active {
    background: var(--kk-bg-nav-active);
    color: var(--kk-text-primary);

    &::before {
      content: '';
      position: absolute;
      left: 0;
      top: 6px;
      bottom: 6px;
      width: 3px;
      border-radius: 0 4px 4px 0;
      background: var(--kk-brand);
    }
  }

  /* 单机模式下需要账号/云端的入口：仍在原位（菜单结构一致），只是灰显 + 角标 */
  &.locked {
    color: var(--kk-text-muted);
    opacity: 0.72;
    cursor: not-allowed;

    &:hover {
      background: transparent;
      color: var(--kk-text-muted);
    }
  }
}

.pn-icon {
  font-size: var(--kk-font-size-xl-plus);
  flex-shrink: 0;
}

.pn-label {
  flex: 1;
  min-width: 0;
  font-size: var(--kk-font-size-body);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.pn-locked {
  flex-shrink: 0;
  padding: 0 4px;
  border-radius: var(--kk-radius-xs);
  border: 1px solid var(--kk-border);
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-2xs);
  line-height: 15px;
  white-space: nowrap;
}

.pn-badge {  flex-shrink: 0;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: var(--kk-radius-badge);
  background: var(--kk-color-danger);
  color: var(--kk-text-primary);
  font-size: var(--kk-font-size-xs);
  line-height: 18px;
  text-align: center;
}

.pn-notice {
  margin-top: 4px;
}

/* 信任等级卡：demo 的 trust 块同口径（标题 + 进度条 + 缺口说明） */
.pn-trust {
  margin-top: 10px;
  padding: 10px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  background: var(--kk-bg-card);
}

.pn-trust-head {
  display: flex;
  justify-content: space-between;
  gap: 6px;
  font-size: var(--kk-font-size-dense-sm);
  color: var(--kk-text-tertiary);
  margin-bottom: 7px;

  b {
    color: var(--kk-brand);
    font-weight: 600;
    white-space: nowrap;
  }
}

.pn-trust-bar {
  height: 4px;
  border-radius: var(--kk-radius-2xs);
  background: var(--kk-a-w-080);
  overflow: hidden;

  i {
    display: block;
    height: 100%;
    border-radius: var(--kk-radius-2xs);
    background: var(--kk-brand);
  }
}

.pn-trust-note {
  margin-top: 7px;
  font-size: var(--kk-font-size-xs);
  line-height: 1.45;
  color: var(--kk-text-muted);
}
</style>
