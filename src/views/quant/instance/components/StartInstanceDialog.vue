<template>
  <el-dialog v-model="showModel" title="启动实盘实例" width="720px" @open="onOpen">
    <!-- Gate：按所选执行通道展示 + 执行不同就绪校验（guling 5 项 / fqgate 6 项 / 其它直连 2 项 / demo 无需校验） -->
    <RelayChecklistCard
      :channel="selectedChannelName"
      :status="startDialog.configStatus"
      :device-online-count="relayAccountsLoading ? null : onlineClientCount"
      :loading="startDialog.statusLoading || channelLoading"
      :show-device-id="false"
      :show-start-live-button="false"
      :channel-available="selectedChannelAvailable"
      :channel-registered="selectedChannelRegistered"
      :channel-item="selectedChannelItem"
      :trade-channels-meta="tradeChannelsMeta"
      :credential-bound="form.brokerCredentialId != null"
      style="margin-bottom: 16px"
      @refresh="refreshReadiness"
      @goto:apiKeys="router.push('/relay/api-keys')"
      @goto:devices="router.push('/relay/devices')"
      @goto:channels="router.push('/quant/broker')"
    />
    <el-alert
      v-if="!startDialog.canStart"
      type="warning"
      :closable="false"
      show-icon
      style="margin-bottom: 16px"
    >
      <template #title>
        {{ selectedChannelLabel }}未就绪：需要先修复上方清单中未通过的检查项，再启动实盘。
        清单按所选执行通道切换校验口径（guling 中继 / FQGate 直连 / 其它直连 / 演示），
        若已修复但清单仍显示红色，点击「刷新状态」重新探测。
      </template>
    </el-alert>
    <el-alert
      v-if="startDialog.quotaExceeded"
      type="error"
      :closable="false"
      show-icon
      style="margin-bottom: 16px"
    >
      <template #title>
        已达实盘实例配额上限（{{ INSTANCE_QUOTA_LIMIT }} 个），请先停止不需要的实例再启动新的。
      </template>
    </el-alert>
    <el-alert
      v-if="startDialog.duplicateInstance"
      type="warning"
      :closable="false"
      show-icon
      style="margin-bottom: 16px"
    >
      <template #title>
        该策略+交易账户组合已有运行中的实盘实例，同一策略+账户只能运行一个实例。
      </template>
    </el-alert>
    <el-alert
      type="error"
      :closable="false"
      show-icon
      style="margin-bottom: 16px"
    >
      <template #title>
        实盘启动入口已关闭：闸门 6「逐笔确认」尚未上线，服务端会直接拒绝启动。
        下方本机绑定参数为闸门 5 必需项，已提前补齐，待闸门 6 验收后再开放启动。
      </template>
    </el-alert>
    <el-alert
      v-if="startDialog.bindingIncomplete"
      type="warning"
      :closable="false"
      show-icon
      style="margin-bottom: 16px"
    >
      <template #title>
        本机绑定参数不完整：broker、资金账号、slot、accountBindingId 四项必须同时填写，
        服务端按 fail closed 拒绝，不保留任何跳过路径。
      </template>
    </el-alert>
    <el-alert
      v-if="gateBlockers.length"
      type="warning"
      :closable="false"
      show-icon
      style="margin-bottom: 16px"
    >
      <template #title>
        转实盘门槛未达标（模拟满 20 个交易日 + 回测胜率）：
        <span v-for="b in gateBlockers" :key="b" class="gate-blocker">{{ b }}；</span>
        请先到「模拟盘」推进结算并取胜率，再回来启动。
      </template>
    </el-alert>
    <el-alert
      v-if="configStatusError"
      type="warning"
      :closable="false"
      show-icon
      style="margin-bottom: 16px"
      :title="`中继配置就绪快照读取失败：${configStatusError}（中继通道门禁可能无法判定）`"
    >
      <el-button size="small" plain @click="$emit('refresh-config')">重试</el-button>
    </el-alert>
    <el-alert
      v-if="strategiesError"
      type="error"
      :closable="false"
      show-icon
      style="margin-bottom: 16px"
      :title="`已发布策略读取失败：${strategiesError}`"
    >
      <el-button size="small" plain @click="$emit('refresh-strategies')">重试</el-button>
    </el-alert>
    <el-alert
      v-if="!strategiesError && publishedStrategies.length === 0 && !startDialog.statusLoading"
      type="info"
      :closable="false"
      show-icon
      style="margin-bottom: 16px"
    >
      <template #title>
        暂无已发布策略，请先在「策略管理」中发布策略后再启动实盘。
      </template>
    </el-alert>
    <el-form ref="formRef" :model="form" label-width="100px">
      <el-form-item label="策略" prop="strategyId" :rules="[{ required: true, message: '请选择策略' }]">
        <el-select
          v-model="form.strategyId"
          placeholder="请选择已发布的策略"
          filterable
          style="width:100%"
          @change="onStrategyChange" aria-label="请选择已发布的策略"
        >
          <el-option
            v-for="s in publishedStrategies"
            :key="s.strategyId"
            :label="`${s.strategyName} (v${s.currentVersion})`"
            :value="s.strategyId!"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="策略版本">
        <el-input :model-value="selectedStrategyVersion" disabled placeholder="选择策略后自动填充" aria-label="选择策略后自动填充" />
      </el-form-item>
      <el-form-item label="交易账户" prop="accountId" :rules="[{ required: false }]">
        <el-select
          v-model="form.accountId"
          placeholder="选择 guling 中继账户（为空则使用全局默认 device_id）"
          filterable clearable style="width:100%"
          :loading="relayAccountsLoading"
          @change="recomputeStartDialogCanStart()" aria-label="选择 guling 中继账户（为空则使用全局默认 device_id）">
          <el-option label="默认账户（使用全局 device_id）" value="" />
          <el-option
            v-for="acc in relayAccounts"
            :key="acc.deviceId"
            :value="acc.deviceId"
            :disabled="acc.connected !== true"
          >
            <template #default>
              <div class="account-option">
                <span class="account-option__name">
                  {{ acc.accountName || acc.deviceName || acc.deviceId || '匿名账户' }}
                </span>
                <span v-if="acc.accountName || acc.deviceName" class="account-option__id">
                  {{ acc.deviceId }}
                </span>
                <el-tag
                  v-if="acc.connected !== true"
                  size="small"
                  type="warning"
                  effect="light"
                  round
                >离线（未登录）</el-tag>
              </div>
            </template>
          </el-option>
        </el-select>
        <div style="font-size: var(--kk-font-size-sm);color:var(--el-text-color-secondary);line-height:1.5;margin-top:4px;">
          仅在线（已登录）客户端可选；当前在线 {{ onlineClientCount }} 台 / 共 {{ relayAccounts.length }} 台。
        </div>
        <div v-if="relayAccountsError" class="form-hint form-hint--danger">
          · 中继账户列表加载失败：{{ relayAccountsError }}
          <el-button link type="primary" size="small" @click="$emit('refresh-accounts')">重试</el-button>
        </div>
      </el-form-item>
      <el-form-item label="执行通道">
        <el-select
          v-model="form.brokerName"
          placeholder="选择执行通道（默认 guling 中继）"
          filterable clearable style="width:100%"
          :loading="channelLoading"
          @change="onExecChannelChange"
          aria-label="选择执行通道"
        >
          <el-option
            v-for="ch in execChannelOptions"
            :key="ch.name"
            :label="channelOptionLabel(ch)"
            :value="ch.name"
            :disabled="!ch.available || channelHardBlocked(ch.name)"
          />
        </el-select>
        <div v-if="execChannelLoadError || tradeChannelDetailError" class="form-hint form-hint--danger">
          <div v-if="execChannelLoadError">· 执行通道加载失败：{{ execChannelLoadError }}
            <el-button link type="primary" size="small" @click="loadExecChannels">重试</el-button>
          </div>
          <div v-if="tradeChannelDetailError">· 通道启用前置明细加载失败（就绪原因可能不完整）：{{ tradeChannelDetailError }}
            <el-button link type="primary" size="small" @click="loadExecChannels">重试</el-button>
          </div>
        </div>
        <div v-if="execChannelHints.length" class="form-hint form-hint--danger">
          <div v-for="(h, i) in execChannelHints" :key="i">· {{ h }}</div>
        </div>
        <div v-if="selectedChannelBlocked.length" class="form-hint form-hint--danger">
          · 当前选中通道「{{ selectedChannelLabel }}」未通过：{{ selectedChannelBlocked.join('、') }}
        </div>
        <div class="form-hint form-hint--muted">
          客户端仅支持 KKTrade 本机交易网关。手选通道后请勿再选券商凭证——凭证通道会覆盖此处选择。
        </div>
      </el-form-item>
      <el-form-item label="交易渠道凭证">
        <el-select
          v-model="form.brokerCredentialId"
          placeholder="选择券商凭证（选则以其通道为准）"
          filterable clearable style="width:100%"
          :loading="brokerLoading"
          @change="onBrokerChange"
          aria-label="选择交易渠道券商凭证"
        >
          <el-option
            v-for="c in brokerCredentials"
            :key="c.credentialId"
            :label="`${c.brokerName} · ${c.accountId || c.credentialId}`"
            :value="c.credentialId"
          />
        </el-select>
        <div v-if="brokerCredentialsError" class="form-hint form-hint--danger">
          · 券商凭证加载失败：{{ brokerCredentialsError }}
          <el-button link type="primary" size="small" @click="loadBrokerCredentials">重试</el-button>
        </div>
      </el-form-item>
      <el-form-item label="初始资金">
        <el-input-number v-model="form.initialCapital" :min="1000" style="width:100%" aria-label="initialCapital" />
      </el-form-item>
      <el-form-item label="本机券商">
        <el-input
          v-model="form.broker"
          placeholder="与本地绑定一致，如 ths"
          aria-label="闸门 5 券商标识"
          @input="recomputeStartDialogCanStart()"
        />
      </el-form-item>
      <el-form-item label="资金账号">
        <el-input
          v-model="form.accountNo"
          placeholder="与本地绑定一致的资金账号"
          aria-label="闸门 5 资金账号"
          @input="recomputeStartDialogCanStart()"
        />
      </el-form-item>
      <el-form-item label="本机槽位">
        <el-input
          v-model="form.slot"
          placeholder="如 1"
          aria-label="闸门 5 本机槽位"
          @input="recomputeStartDialogCanStart()"
        />
      </el-form-item>
      <el-form-item label="绑定指纹">
        <el-input
          v-model="form.accountBindingId"
          placeholder="本地设备生成的 HMAC 前 16 位"
          aria-label="闸门 5 绑定指纹"
          @input="recomputeStartDialogCanStart()"
        />
      </el-form-item>
      <el-form-item label="备注">
        <el-input v-model="form.remark" type="textarea" :rows="2" placeholder="可选备注" aria-label="可选备注" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="showModel = false">取消</el-button>
      <el-button type="primary" :loading="startingNew" :disabled="!startDialog.canStart || liveStartClosed" @click="handleStartNew">启动</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, computed, reactive, watch } from 'vue'
import { useRouter } from 'vue-router'
import type { FormInstance } from 'element-plus'
import type { QuantStrategy } from '@/api/modules/quant'
import { brokerApi } from '@/api/modules/broker'
import type { BrokerChannel } from '@/api/modules/broker'
import type { TradeChannelItem, TradeChannelsResult } from '@/api/modules/broker'
import RelayChecklistCard from '@/components/business/relay/RelayChecklistCard.vue'
import { channelLabelText } from '@/utils/channel-label'
import {
  buildChannelItems, channelCodeOf, channelLabel, isChannelReady,
  type ChannelCheckItem,
} from '@/components/business/relay/channelReadiness'
import { INSTANCE_QUOTA_LIMIT, type StartDialogState, type StartForm } from '../composables/useStartDialog'

const router = useRouter()

/** 当前版本硬关闭：后端 quant.live.start-enabled 默认 false，闸门 6 未上线前不开放入口 */
const liveStartClosed = true

const brokerCredentials = ref<any[]>([])
const brokerLoading = ref(false)
const brokerCredentialsError = ref('')
function errTextOf(e: unknown, fallback: string) {
  return e instanceof Error && e.message ? e.message : fallback
}
async function loadBrokerCredentials() {
  brokerLoading.value = true
  brokerCredentialsError.value = ''
  try {
    brokerCredentials.value = await brokerApi.listCredentials()
  } catch (e: unknown) {
    brokerCredentials.value = []
    brokerCredentialsError.value = errTextOf(e, '未知错误')
  } finally {
    brokerLoading.value = false
  }
}
function onBrokerChange(val: number | undefined) {
  const c = brokerCredentials.value.find((x) => x.credentialId === val)
  // 凭证是通道的单一真源（与后端 ChannelReadinessGuard.resolve 一致）
  if (c?.brokerName) form.brokerName = c.brokerName
}

/** 客户端只开放 KKTrade（quantdesk-fqgate 兼容码）一个执行通道；Vue 端开放全部已注册通道 */
const DESKTOP_CHANNEL_WHITELIST = new Set(['quantdesk-fqgate'])
function channelOptionLabel(ch: BrokerChannel): string {
  const base = channelLabelText(ch.name)
  const blockers = channelBlockers(ch.name)
  // 硬阻塞 > 预演态 > 一般前置未完成；Java 只看 PreGate，故不能只信 available
  if (channelHardBlocked(ch.name)) return `${base} · 不可用(${blockers.length})`
  if (isPreviewOnly(ch.name)) return `${base} · 仅预演不发包`
  if (blockers.length) return `${base} · 启用前置未完成(${blockers.length})`
  return ch.available ? base : `${base} · 未就绪`
}
const execChannels = ref<BrokerChannel[]>([])
const execChannelItems = ref<TradeChannelItem[]>([])
/** trade-channels 顶层元信息：unreachable / javaEnabled 决定"引擎是否可达"，直连通道校验要用 */
const tradeChannelsMeta = ref<TradeChannelsResult | null>(null)
const channelLoading = ref(false)
const execChannelLoadError = ref('')
const tradeChannelDetailError = ref('')
async function loadExecChannels() {
  channelLoading.value = true
  execChannelLoadError.value = ''
  tradeChannelDetailError.value = ''
  try {
    execChannels.value = (await brokerApi.getChannels()).filter((c) => DESKTOP_CHANNEL_WHITELIST.has(c.name))
  } catch (e: unknown) {
    execChannels.value = []
    execChannelLoadError.value = errTextOf(e, '未知错误')
  }
  // 就绪明细单独取：失败只影响"原因"展示，不影响通道列表本身
  try {
    const res = await brokerApi.getTradeChannels()
    tradeChannelsMeta.value = res ?? null
    execChannelItems.value = res?.channels ?? []
  } catch (e: unknown) {
    tradeChannelsMeta.value = null
    execChannelItems.value = []
    tradeChannelDetailError.value = errTextOf(e, '未知错误')
  }
  channelLoading.value = false
}
/* 注册名 → quant-desk 通道 code 由 channelReadiness.channelCodeOf 统一提供（单一真源） */
/** 取该通道的启用前置明细（Java 注册名 → quant-desk 通道 code）。 */
function enablementOf(name: string) {
  return execChannelItems.value.find((it) => (it?.spec?.code ?? '') === channelCodeOf(name))?.enablement
}
/** 取通道 blocker（解释"为什么未就绪"）。 */
function channelBlockers(name: string): string[] {
  return (enablementOf(name)?.blockers ?? []).filter((b) => !!b)
}
/** 预演态：能启动、能下单，但不发真实包（当前 501 阻塞下唯一可验证的链路）。 */
function isPreviewOnly(name: string): boolean {
  const codes = enablementOf(name)?.blocker_codes
  return Array.isArray(codes) && codes.length > 0 && codes.every((c) => c === 'allow_live_off')
}
/**
 * 是否硬阻塞（下拉禁用）。只有 token_missing（程序化下单必 503）与
 * pregate_blocked（通道不可达）算硬阻塞；allow_live_off 若一刀切禁用，
 * 会把 dry-run 预演实例锁死，并与后端 assertStartable 的放行语义打架。
 * 旧版 quant-desk 无 blocker_codes 时保守按 blockers 禁用（fail-closed）。
 */
function channelHardBlocked(name: string): boolean {
  // relay 存量行为不动：通道可用性由 Java /quant/broker/channels 的 available 决定，
  // 不额外叠 quant-desk 的 guling PreGate 判定，避免改变既有启动口径（§13.20.1/13.20.3）
  if (name === 'relay') return false
  const en = enablementOf(name)
  if (!en) return false
  const codes = en.blocker_codes
  if (!Array.isArray(codes)) return channelBlockers(name).length > 0
  return codes.some((c) => c === 'token_missing' || c === 'pregate_blocked')
}
/**
 * 通道启用前置提示，直接显示在选通道下方。
 *
 * 判定以 quant-desk enablement.blockers 为准，不能只看 Java 的 available：
 * Java isChannelReady 仅检查 PreGate，令牌未配 / allow_live 未开时仍会返回 available=true，
 * 若这里按 !available 过滤，就会出现「下拉可选、却无任何原因提示」的假绿灯
 * （实例能启动，但程序化下单 fail-closed 或只预演不发包）。此处与 broker 页口径保持一致。
 */
const execChannelHints = computed<string[]>(() =>
  execChannelOptions.value.flatMap((c) => {
    const reasons = channelBlockers(c.name)
    const base = channelLabelText(c.name)
    const tag = isPreviewOnly(c.name)
      ? '启用前置未完成（可启动，仅预演不发包）'
      : (channelHardBlocked(c.name) ? '不可启动' : '启用前置未完成')
    if (reasons.length) return [`${base} · ${tag}：${reasons.join('；')}`]
    // Java 判不可用但上游没给 blocker：也要报出来，避免「不可用却无解释」
    return c.available ? [] : [`${base} · 未就绪：原因未知（quant-desk 未提供 blockers）`]
  }),
)
const execChannelOptions = computed<BrokerChannel[]>(() => {
  const list = [...execChannels.value]
  const cur = form.brokerName
  if (cur && DESKTOP_CHANNEL_WHITELIST.has(cur) && !list.some((c) => c.name === cur)) {
    list.unshift({ name: cur, available: true })
  }
  return list
})
function onExecChannelChange(val: string | undefined) {
  // 手选通道时清空凭证，避免后端以凭证通道为准造成显示不一致
  if (val) form.brokerCredentialId = undefined
  recomputeStartDialogCanStart()
}

const formRef = ref<FormInstance>()

const props = defineProps<{
  modelValue: boolean
  startingNew: boolean
  startForm: StartForm
  startDialog: StartDialogState
  publishedStrategies: QuantStrategy[]
  strategiesError?: string
  configStatusError?: string
  selectedStrategyVersion: string
  relayAccounts: any[]
  relayAccountsLoading: boolean
  relayAccountsError?: string
}>()

/** 转实盘门槛未达标原因（fail-closed 时也走这里，直接展示给用户） */
const gateBlockers = computed<string[]>(() => props.startDialog.gateBlockers ?? [])

/** 当前用户可见的在线客户端数（普通用户仅自己，管理员为租户内全部） */
const onlineClientCount = computed(() => props.relayAccounts.filter((a) => a.connected === true).length)

const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
  (e: 'update:startForm', v: StartForm): void
  (e: 'open'): void
  (e: 'strategy-change'): void
  (e: 'account-change'): void
  (e: 'refresh-config'): void
  (e: 'refresh-strategies'): void
  (e: 'refresh-accounts'): void
  (e: 'start-new'): void
}>()

// 本地副本：表单编辑只作用于本地，避免直接修改 props（单向数据流）。
// 父组件通过 @update:start-form 将改动合回共享的 reactive startForm。
const form = reactive<StartForm>({ ...props.startForm })
watch(
  () => props.startForm,
  (val) => Object.assign(form, val),
  { deep: true },
)
watch(
  form,
  (val) => emit('update:startForm', { ...val }),
  { deep: true },
)

/**
 * 当前选中的执行通道（Java 注册名）。
 * 与后端 ChannelReadinessGuard.resolve 口径一致：未选时回退 relay（guling 中继）。
 */
const selectedChannelName = computed<string>(() => (form.brokerName || '').trim() || 'relay')
const selectedChannelLabel = computed(() => channelLabel(selectedChannelName.value))
/** 选中通道在 quant-desk 明细中的那一条（fqgate 的令牌 / PreGate / allow_live / 合约闸门都取自它） */
const selectedChannelItem = computed<TradeChannelItem | null>(() =>
  execChannelItems.value.find((it) => (it?.spec?.code ?? '') === channelCodeOf(selectedChannelName.value)) ?? null
)
/** 选中通道是否已注册：列表尚未探测到时不判"未注册"，避免刚打开对话框就误报 */
const selectedChannelRegistered = computed<boolean | null>(() =>
  execChannels.value.length ? execChannels.value.some((c) => c.name === selectedChannelName.value) : null,
)
const selectedChannelAvailable = computed<boolean | null>(() =>
  execChannels.value.find((c) => c.name === selectedChannelName.value)?.available ?? null,
)
/** 当前通道应展示 + 应执行的校验项（与卡片同一套口径，定义见 channelReadiness.ts） */
const readinessItems = computed<ChannelCheckItem[]>(() =>
  buildChannelItems({
    channel: selectedChannelName.value,
    relayStatus: props.startDialog.configStatus,
    channelAvailable: selectedChannelAvailable.value,
    channelRegistered: selectedChannelRegistered.value,
    channelItem: selectedChannelItem.value,
    meta: tradeChannelsMeta.value,
    credentialBound: form.brokerCredentialId != null,
  }),
)
const selectedChannelReady = computed(() => isChannelReady(readinessItems.value))
const selectedChannelBlocked = computed(() =>
  readinessItems.value.filter((it) => it.status === 'error').map((it) => it.title),
)
/**
 * 把"按通道的判定结果"写回共享 startDialog，让父组件 recompute 时按当前通道判定，
 * 而不是永远按 guling 中继口径放行。
 */
function syncChannelReadiness() {
  props.startDialog.channel = selectedChannelName.value
  props.startDialog.channelReady = selectedChannelReady.value
  recomputeStartDialogCanStart()
}
/** 刷新：guling 查中继 config-status，直连通道查 quant-desk trade-channels —— 各通道查各自的 */
async function refreshReadiness() {
  if (selectedChannelName.value === 'relay') loadStartDialogConfigStatus()
  await loadExecChannels()
  syncChannelReadiness()
}
watch([selectedChannelName, readinessItems], syncChannelReadiness)

const showModel = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})
function onOpen() {
  emit('open')
  loadBrokerCredentials()
  loadExecChannels()
}

function onStrategyChange() {
  emit('strategy-change')
}

function recomputeStartDialogCanStart() {
  emit('account-change')
}

function loadStartDialogConfigStatus() {
  emit('refresh-config')
}

async function handleStartNew() {
  try {
    await formRef.value?.validate()
  } catch {
    return
  }
  emit('start-new')
}

defineExpose({ formRef })
</script>

<style scoped lang="scss">
.form-hint--danger { color: var(--kk-danger); font-size: var(--kk-font-size-sm); line-height: 1.5; margin-top: 4px; }
.form-hint--muted { color: var(--kk-text-tertiary); font-size: var(--kk-font-size-sm); line-height: 1.5; margin-top: 4px; }
</style>
