<script setup lang="ts">
/**
 * 执行通道准备度检查清单卡片（横向紧凑布局）。
 *
 * 按所选通道展示、并执行不同校验（定义集中在 ./channelReadiness.ts）：
 * - guling 中继（relay）：API Key / Device / 自动同步 / 管理面连通 / 设备在线（5 项）
 * - FQGate 直连（quantdesk-fqgate）：通道注册可用 / 引擎可达 / QD 令牌 / PreGate / allow_live / 合约闸门（6 项）
 * - 其它直连（如 futu）：通道注册可用 / 券商凭证绑定（2 项）
 * - demo：演示撮合，无需真实通道校验（1 项）
 *
 * 横向 N 列、每列一个检查项；状态通过序号圆形颜色表达，
 * hover 通过 el-popover 查看描述、来源 badge 与修复指引。
 *
 * 依赖：Element Plus。
 */
import { computed } from 'vue'
import {
  RefreshRight, Link, Monitor, VideoPlay,
} from '@element-plus/icons-vue'
import type { RelayConfigStatus } from '@/api/modules/quant'
import type { TradeChannelItem, TradeChannelsResult } from '@/api/modules/broker'
import {
  buildChannelItems, channelChecklistTitle, isChannelReady,
  type ChannelCheckItem, type ItemStatus,
} from './channelReadiness'

interface Props {
  /** 从 GET /quant/relay/config-status 拉到的脱敏快照；未拉到前传 null，卡片显示骨架 */
  status: RelayConfigStatus | null
  /** 当前用户可见的在线客户端数；传入后覆盖 config-status 的全局 devicesConnected（普通用户只看自己） */
  deviceOnlineCount?: number | null
  /** 骨架屏 */
  loading?: boolean
  /** 是否在清单顶部展示当前 Device ID（脱敏后）。默认 true。链路测试页展示；ApiKeys 管理页顶部卡片不展示（那里关心的是 Key 同步）。 */
  showDeviceId?: boolean
  /** 是否展示"启动实盘"按钮（在实例页、策略详情的"启动实盘"对话框内会用到）。默认 false；按钮文案、点击回调由父组件接管，这里仅负责 show/hide 和 disabled。 */
  showStartLiveButton?: boolean
  /** "启动实盘"按钮是否被按下（用于 loading 态） */
  startLiveLoading?: boolean
  /** 是否整体以"非阻断提醒"样式展示（用于 404 后返回的提示而不是强 Gate）。默认 false。 */
  softWarning?: boolean
  /**
   * 当前执行通道（Java 注册名：relay / quantdesk-fqgate / futu / demo）。
   * 默认 relay（guling 中继），保证既有调用点行为不变。
   */
  channel?: string
  /** Java /quant/broker/channels 中该通道的 available；未探测到传 null */
  channelAvailable?: boolean | null
  /** Java 注册表（BrokerAdapterRegistry）里是否存在该通道 */
  channelRegistered?: boolean | null
  /** quant-desk /api/trade-channels 中该通道的明细（直连类通道用） */
  channelItem?: TradeChannelItem | null
  /** trade-channels 顶层元信息（unreachable / javaEnabled） */
  tradeChannelsMeta?: TradeChannelsResult | null
  /** 是否已绑定券商凭证（直连类通道需要凭证解析下单账户） */
  credentialBound?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  deviceOnlineCount: null,
  loading: false,
  showDeviceId: true,
  showStartLiveButton: false,
  startLiveLoading: false,
  softWarning: false,
  channel: 'relay',
  channelAvailable: null,
  channelRegistered: null,
  channelItem: null,
  tradeChannelsMeta: null,
  credentialBound: false,
})

const emit = defineEmits<{
  /** 点击"刷新状态"按钮 */
  (e: 'refresh'): void
  /** 点击"修复：到中继 API Key 管理页创建 Key"链接 */
  (e: 'goto:apiKeys'): void
  /** 点击"修复：到中继设备管理页"链接 */
  (e: 'goto:devices'): void
  /** 点击"修复：查看自动同步配置文档"链接 */
  (e: 'goto:autoSyncGuide'): void
  /** 点击"启用自动同步"按钮（ApiKeys 管理页会监听，打开底部 guide 弹窗或跳 Nacos） */
  (e: 'enableAutoSync'): void
  /** 点击"启动实盘实例"按钮（Realtime/Instance 页才会启用；禁用态时不会触发） */
  (e: 'startLive'): void
  /** 点击"去通道健康状态"（直连通道未就绪时跳券商账户页排查） */
  (e: 'goto:channels'): void
}>()

/** 当前选中通道的 Java 注册名；缺省按 relay（guling 中继）处理，保证链路测试页等存量调用点行为不变 */
const activeChannel = computed(() => (props.channel ?? '').trim() || 'relay')
const isRelayChannel = computed(() => activeChannel.value === 'relay')
/** 卡片标题：按通道切换，选直连通道时不再顶着「中继通道」的名头 */
const checklistTitle = computed(() => channelChecklistTitle(activeChannel.value))

/**
 * 该通道应展示、也应执行的校验项。
 * 定义集中在 channelReadiness.ts，与启动对话框的放行判定共用同一套口径，
 * 避免"卡片说通过、门禁却拒绝"的两套标准。
 */
const items = computed<ChannelCheckItem[]>(() =>
  buildChannelItems({
    channel: activeChannel.value,
    relayStatus: props.status,
    deviceOnlineCount: props.deviceOnlineCount ?? null,
    channelAvailable: props.channelAvailable ?? null,
    channelRegistered: props.channelRegistered ?? null,
    channelItem: props.channelItem ?? null,
    meta: props.tradeChannelsMeta ?? null,
    credentialBound: props.credentialBound ?? false,
  })
)

/** 骨架屏：中继通道等 config-status 快照；直连通道的数据由父组件 loading 表达 */
const skeletonLoading = computed(() => props.loading || (isRelayChannel.value && !props.status))

/** 启动实盘按钮是否禁用：该通道没有任何 error 项才能点（warn 只提示不阻断，与后端放行语义一致） */
const canStartLive = computed(() => !props.softWarning && isChannelReady(items.value))
/** 状态色：与项目语义色保持一致；返回的颜色在 ok/warn/error 三态间映射，组件里直接通过 inline style 应用 */
const statusColor = (s: ItemStatus) =>
  s === 'ok' ? 'var(--color-success, #22c55e)' : s === 'warn' ? 'var(--color-warning, #f59e0b)' : 'var(--color-danger, #ef4444)'

const statusText = (s: ItemStatus) =>
  s === 'ok' ? '通过' : s === 'warn' ? '警告' : '未通过'
</script>

<template>
  <el-card shadow="never" class="relay-checklist-card" :class="{ 'soft-warning': softWarning }">
    <template #header>
      <div class="header">
        <div class="title">
          <el-icon color="#4f46e5" size="18"><Link /></el-icon>
          <span>{{ checklistTitle }}</span>
          <el-tag
            v-if="!softWarning && !canStartLive"
            type="danger"
            effect="dark"
            size="small"
            round
          >暂不可启动实盘</el-tag>
          <el-tag
            v-else-if="!softWarning && canStartLive"
            type="success"
            effect="plain"
            size="small"
            round
          >准备就绪</el-tag>
        </div>
        <div class="actions">
          <el-button size="small" :icon="RefreshRight" :loading="loading" @click="emit('refresh')">刷新状态</el-button>
        </div>
      </div>
      <div v-if="showDeviceId && isRelayChannel && status" class="device-info">
        <span class="label">当前 Java 生效 Device：</span>
        <el-tag v-if="status.deviceIdMasked" type="info" effect="plain" round>
          <el-icon><Monitor /></el-icon>
          {{ status.deviceIdMasked }}
        </el-tag>
        <el-tag v-else type="danger" effect="light" round>未配置</el-tag>
        <span class="sub" v-if="status.apiKeyConfigured">
          · API Key 已就绪：
          <code>{{ status.apiKeySource }}</code>
        </span>
      </div>
    </template>

    <el-skeleton :loading="skeletonLoading" :rows="2" animated>
      <!--
        横向 5 列紧凑布局：每列一项检查。状态仅由序号圆点的颜色 + ok 时的小勾表达；
        warn / error 时在标题右侧附加一行简短文字标签，节省纵向空间并方便一眼判读。
      -->
      <ul class="checklist">
        <li
          v-for="(item, idx) in items"
          :key="item.key"
          class="check-item"
          :class="`is-${item.status}`"
        >
          <el-popover
            placement="top"
            :width="340"
            trigger="hover"
            :show-after="120"
            :hide-after="50"
            popper-class="relay-checklist-popover"
            :disabled="skeletonLoading"
          >
            <template #reference>
              <div class="item-card" :aria-label="`${item.title}（${statusText(item.status)}）`">
                <span class="step-index" :style="{ background: statusColor(item.status) }">{{ idx + 1 }}</span>
                <div class="item-text">
                  <div class="item-title" :title="item.title">{{ item.title }}</div>
                </div>
              </div>
            </template>
            <div class="popover-body">
              <div class="popover-status">
                <span class="dot" :style="{ background: statusColor(item.status) }" />
                <span class="popover-title">{{ item.title }}</span>
                <span class="popover-tag" :style="{ color: statusColor(item.status) }">{{ statusText(item.status) }}</span>
              </div>
              <div class="popover-desc">{{ item.desc }}</div>
              <div v-if="item.badge" class="popover-badge">{{ item.badge }}</div>
              <div v-if="item.status !== 'ok'" class="popover-action">
                <span class="label">修复：</span>
                <span>{{ item.action }}</span>
                <div class="links" v-if="item.emitName">
                  <el-link
                    v-if="item.emitName === 'goto:apiKeys'"
                    type="primary"
                    underline="never"
                    @click="emit('goto:apiKeys')"
                  >去 API Key 管理页</el-link>
                  <el-link
                    v-else-if="item.emitName === 'goto:devices'"
                    type="primary"
                    underline="never"
                    @click="emit('goto:devices')"
                  >去设备管理页</el-link>
                  <el-link
                    v-else-if="item.emitName === 'enableAutoSync'"
                    type="primary"
                    underline="never"
                    @click="emit('enableAutoSync')"
                  >启用自动同步</el-link>
                  <el-link
                    v-else-if="item.emitName === 'goto:channels'"
                    type="primary"
                    underline="never"
                    @click="emit('goto:channels')"
                  >去通道健康状态</el-link>
                </div>
              </div>
            </div>
          </el-popover>
        </li>
      </ul>

      <div v-if="showStartLiveButton" class="footer-cta">
        <el-button
          type="primary"
          :disabled="!canStartLive"
          :loading="startLiveLoading"
          @click="emit('startLive')"
        >
          <el-icon><VideoPlay /></el-icon>&nbsp;启动实盘实例
        </el-button>
        <el-alert
          v-if="!canStartLive"
          title="需要先修复上方未通过的检查项，再启动实盘。"
          type="warning"
          :closable="false"
          show-icon
        />
      </div>
    </el-skeleton>
  </el-card>
</template>

<style scoped>
/* ── 卡片外壳 ────────────────────────────────── */
.relay-checklist-card {
  border-radius: var(--kk-radius-md);
  border: 1px solid var(--border-color, #e5e7eb);
  background: var(--bg-color-secondary, #ffffff);
}
.relay-checklist-card.soft-warning :deep(.el-card__header) {
  background: linear-gradient(90deg, #fff7ed, var(--bg-color-secondary, #ffffff));
}

/* ── 顶部 ──────────────────────────────────────── */
.header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
.title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  font-size: var(--kk-font-size-md);
  color: var(--text-color-primary, #111827);
}
.device-info {
  margin-top: 8px;
  font-size: var(--kk-font-size-body);
  color: var(--text-color-secondary, #4b5563);
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.device-info .label {
  color: var(--text-color-secondary, #6b7280);
}
.device-info .sub {
  color: var(--text-color-secondary, #6b7280);
}
.device-info code {
  background: var(--bg-color-quaternary, #f3f4f6);
  padding: 1px 6px;
  border-radius: var(--kk-radius-xs);
  color: var(--text-color-primary, #111827);
  font-size: var(--kk-font-size-sm);
}

/* ── 5 列横向清单 ────────────────────────────── */
.checklist {
  list-style: none;
  padding: 0;
  margin: 0;
  display: flex;
  flex-direction: row;
  flex-wrap: wrap;
  gap: 6px;
}
.check-item {
  /* 5 列等宽；窄屏 (≤ 640px) 自动 1 列堆叠 */
  flex: 1 1 0;
  min-width: 0;
}
.check-item :deep(.el-popper__reference) {
  display: block;
  width: 100%;
}

.item-card {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: var(--kk-radius-sm);
  border: 1px solid var(--border-color-light, #f1f5f9);
  background: var(--bg-color-tertiary, #f8fafc);
  transition: border-color 0.15s, background 0.15s, transform 0.15s;
  cursor: default;
  min-height: 44px;
}
.item-card:hover {
  border-color: var(--border-color, #e2e8f0);
  background: var(--bg-color-quaternary, #f1f5f9);
  transform: translateY(-1px);
}
/* 状态色：左侧 4px 高亮条 */
.check-item.is-ok .item-card { box-shadow: inset 3px 0 0 var(--color-success, #22c55e); }
.check-item.is-warn .item-card { box-shadow: inset 3px 0 0 var(--color-warning, #f59e0b); }
.check-item.is-error .item-card { box-shadow: inset 3px 0 0 var(--color-danger, #ef4444); }

.step-index {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: var(--kk-font-size-sm);
  font-weight: 700;
  color: #fff;
  flex-shrink: 0;
  box-shadow: 0 0 0 2px var(--bg-color-secondary, #ffffff);
}

.item-text {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 2px;
}
.item-title {
  font-weight: 500;
  color: var(--text-color-primary, #111827);
  font-size: 12.5px;
  line-height: 1.35;
  /* 横向紧凑：标题最多 2 行截断 */
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-all;
}
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  margin: -1px;
  padding: 0;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  border: 0;
}

/* 窄屏：堆叠成 1 列 */
@media (max-width: 640px) {
  .check-item {
    flex: 1 1 100%;
  }
}

/* ── 启动按钮行 ──────────────────────────────────── */
.footer-cta {
  margin-top: 18px;
  display: flex;
  align-items: center;
  gap: 16px;
}
</style>

<!-- 弹出卡片样式不走 scoped，单独一页（保持全局可达） -->
<style>
.relay-checklist-popover .el-popper__arrow::before {
  border-top-color: var(--el-popover-bg-color, #ffffff) !important;
}
.popover-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
  font-size: var(--kk-font-size-body);
  color: var(--text-color-regular, #1f2937);
  line-height: 1.6;
}
.popover-status {
  display: flex;
  align-items: center;
  gap: 8px;
}
.popover-status .dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}
.popover-title {
  font-weight: 600;
  color: var(--text-color-primary, #111827);
  flex: 1;
  min-width: 0;
}
.popover-tag {
  font-size: var(--kk-font-size-sm);
  font-weight: 500;
  flex-shrink: 0;
}
.popover-desc {
  color: var(--text-color-regular, #374151);
}
.popover-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  background: var(--bg-color-quaternary, #f3f4f6);
  border-radius: var(--kk-radius-control);
  color: var(--text-color-secondary, #4b5563);
  font-size: var(--kk-font-size-sm);
}
.popover-action {
  background: #fffbeb;
  border: 1px dashed #fbbf24;
  border-radius: var(--kk-radius-control);
  padding: 6px 10px;
  color: #92400e;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
}
.popover-action .label {
  color: #b45309;
  font-weight: 600;
  margin-right: 4px;
}
.popover-action .links {
  margin-top: 6px;
  display: flex;
  gap: 12px;
}
</style>