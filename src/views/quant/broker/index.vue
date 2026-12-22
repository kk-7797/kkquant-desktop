<template>
  <div class="broker-manage">
    <PageHeader
      title="交易渠道管理"
      description="管理您的多券商（交易渠道）接入凭证；当前支持的券商由后端 BrokerAdapterRegistry 注册，新增券商渠道需在后端扩展 BrokerAdapter 实现并注册。"
    >
      <template #actions>
        <el-button type="primary" :icon="Plus" :loading="creating" @click="openCreate">
          绑定券商凭证
        </el-button>
      </template>
    </PageHeader>

    <PageCard title="已支持的券商渠道" class="mt-16">
      <StateBlock v-if="supportedError" type="error" :title="`券商渠道加载失败：${supportedError}`">
        <el-button type="primary" size="small" @click="loadSupported">重试</el-button>
      </StateBlock>
      <template v-else>
        <el-tag v-for="b in supported" :key="b" class="broker-tag" type="info" effect="light">{{ brokerLabel(b) }}</el-tag>
        <span v-if="!supported.length" class="empty-tip">暂无已注册券商</span>
      </template>
    </PageCard>

    <PageCard title="通道健康状态" class="mt-16">
      <StateBlock v-if="channelsError" type="error" :title="`通道健康状态加载失败：${channelsError}`">
        <el-button type="primary" size="small" @click="loadChannels">重试</el-button>
      </StateBlock>
      <div v-else v-loading="channelsLoading" class="channel-list">
        <div v-for="c in channels" :key="c.name" class="channel-item">
          <div class="channel-head">
            <span class="channel-name">{{ brokerLabel(c.name) }}</span>
            <StatusTag :status="c.available ? 'ok' : 'off'" :map="CHANNEL_HEALTH_MAP" />
          </div>
          <!-- 不可用原因：来自 quant-desk enablement 透传，避免界面只报"不可用"不给修法 -->
          <div v-if="channelBlockers(c.name).length" class="channel-blockers">
            <span v-for="(b, i) in channelBlockers(c.name)" :key="i" class="blocker-line">· {{ b }}</span>
          </div>
        </div>
        <div v-if="!channelsLoading && !channels.length" class="empty-tip">暂无通道</div>
        <div v-if="tradeChannelsError" class="channel-blockers">· {{ tradeChannelsError }}</div>
      </div>
    </PageCard>

    <PageCard title="我的交易渠道凭证" class="mt-16">
      <StateBlock v-if="credentialsError" type="error" :title="`交易渠道凭证加载失败：${credentialsError}`">
        <el-button type="primary" size="small" @click="loadCredentials">重试</el-button>
      </StateBlock>
      <DataTable v-else :data="credentials" :loading="loading" empty-text="尚未绑定任何券商凭证">
        <el-table-column label="券商渠道" min-width="140">
          <template #default="{ row }">{{ brokerLabel(row.brokerName) }}</template>
        </el-table-column>
        <el-table-column prop="accountId" label="账户标识" min-width="180" show-overflow-tooltip />
        <el-table-column prop="credentialRef" label="凭证引用" min-width="180" show-overflow-tooltip />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <StatusTag :status="row.isActive ? 'active' : 'inactive'" :map="CREDENTIAL_STATUS_MAP" />
          </template>
        </el-table-column>
        <el-table-column prop="createTime" label="绑定时间" min-width="170" />
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <el-button
              v-if="row.isActive"
              type="primary"
              link
              :loading="row._loadingBalance"
              @click="showBalance(row as CredentialRow)"
            >
              资金
            </el-button>
            <el-button
              v-if="row.isActive"
              type="primary"
              link
              :loading="row._loadingPositions"
              @click="showPositions(row as CredentialRow)"
            >
              持仓
            </el-button>
            <el-button
              v-if="row.isActive"
              type="danger"
              link
              :loading="row._deactivating"
              @click="deactivate(row as CredentialRow)"
            >
              停用
            </el-button>
            <span v-else class="muted">已停用</span>
          </template>
        </el-table-column>
      </DataTable>
    </PageCard>

    <el-dialog v-model="showCreate" title="绑定券商凭证" width="520px" @opened="focusFirst">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="96px">
        <el-form-item label="券商渠道" prop="brokerName">
          <el-select v-model="form.brokerName" placeholder="选择券商渠道" style="width: 100%">
            <el-option v-for="b in supported" :key="b" :label="brokerLabel(b)" :value="b" />
          </el-select>
        </el-form-item>
        <el-form-item label="账户标识" prop="accountId">
          <el-input v-model="form.accountId" placeholder="如资金账号 / 券商账号" />
        </el-form-item>
        <el-form-item label="凭证引用" prop="credentialRef">
          <el-input v-model="form.credentialRef" placeholder="外部 KMS 凭证引用标识（可选）" />
        </el-form-item>
        <el-form-item label="扩展配置" prop="configJson">
          <el-input
            v-model="form.configJson"
            type="textarea"
            :rows="3"
            placeholder='可选 JSON，如 {"host":"...","key":"..."}'
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showCreate = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="submitCreate">确定绑定</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="detailVisible" :title="detailTitle" width="560px">
      <div v-loading="detailLoading" class="detail-box">
        <el-alert v-if="detailError" type="warning" :closable="false" :title="detailError" />
        <ResultFields v-else :data="detailData" empty-text="暂无资金 / 持仓数据" />
      </div>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { Plus } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import {
  brokerApi,
  type BrokerCredential,
  type BrokerChannel,
  type ChannelEnablement,
  type TradeChannelItem,
} from '@/api/modules/broker'
import ResultFields from '@/components/business/ResultFields.vue'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import StateBlock from '@/components/common/StateBlock.vue'

type CredentialRow = BrokerCredential & { _deactivating?: boolean; _loadingBalance?: boolean; _loadingPositions?: boolean }

const CHANNEL_HEALTH_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  ok: { text: '可用', tone: 'ok' },
  off: { text: '不可用', tone: 'error' },
}
const CREDENTIAL_STATUS_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  active: { text: '启用', tone: 'ok' },
  inactive: { text: '已停用', tone: 'muted' },
}

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  if (typeof e === 'string' && e) return e
  return fallback
}

/** 券商通道中文展示名（注册名 -> 中文）；未知通道回退原值。 */
const BROKER_LABELS: Record<string, string> = {
  relay: 'guling 通道(默认)',
  // Phase D 注册的 quant-desk 直连通道（enabled=false 时 isAvailable 为 false，仍应显示出来）
  'quantdesk-kktrade': 'KKTrade 本机网关(quantdesk)',
  demo: '模拟通道(DEMO)',
  futu: '富途证券',
  tiger: '老虎证券',
  longbridge: '长桥证券',
  alpaca: 'Alpaca',
  ibkr: '盈透证券(IBKR)',
  tradier: 'Tradier',
  webull: '微牛证券(Webull)',
  tastytrade: 'Tastytrade',
  schwab: '嘉信理财(Schwab)',
}
function brokerLabel(name: string): string {
  return BROKER_LABELS[name] ?? name
}

const supported = ref<string[]>([])
const supportedError = ref('')
const channels = ref<BrokerChannel[]>([])
const channelsError = ref('')
const credentialsError = ref('')
const tradeChannelItems = ref<TradeChannelItem[]>([])
const tradeChannelsError = ref('')
const credentials = ref<CredentialRow[]>([])
const loading = ref(false)
const channelsLoading = ref(false)
const creating = ref(false)
const showCreate = ref(false)
const formRef = ref<FormInstance>()

const detailVisible = ref(false)
const detailLoading = ref(false)
const detailTitle = ref('')
const detailData = ref<Record<string, unknown> | null>(null)
const detailError = ref('')

async function openDetail(row: CredentialRow, kind: 'balance' | 'positions') {
  detailTitle.value = `${row.brokerName} · ${kind === 'balance' ? '资金' : '持仓'}`
  detailVisible.value = true
  detailLoading.value = true
  detailError.value = ''
  try {
    detailData.value = kind === 'balance'
      ? await brokerApi.getCredentialBalance(row.credentialId!)
      : await brokerApi.getCredentialPositions(row.credentialId!)
  } catch (e: unknown) {
    detailError.value = '查询失败：' + errTextOf(e, '未知错误')
    detailData.value = null
  } finally {
    detailLoading.value = false
  }
}

function showBalance(row: CredentialRow) {
  row._loadingBalance = true
  openDetail(row, 'balance').finally(() => (row._loadingBalance = false))
}

function showPositions(row: CredentialRow) {
  row._loadingPositions = true
  openDetail(row, 'positions').finally(() => (row._loadingPositions = false))
}

const form = reactive<Partial<BrokerCredential>>({
  brokerName: '',
  accountId: '',
  credentialRef: '',
  configJson: '',
})

const rules: FormRules = {
  brokerName: [{ required: true, message: '请选择券商渠道' }],
  accountId: [{ required: true, message: '请输入账户标识' }],
}

async function loadSupported() {
  supportedError.value = ''
  try {
    supported.value = await brokerApi.listSupported()
  } catch (e) {
    supported.value = []
    supportedError.value = errTextOf(e, '未知错误')
  }
}

async function loadChannels() {
  channelsLoading.value = true
  channelsError.value = ''
  try {
    channels.value = await brokerApi.getChannels()
  } catch (e) {
    channels.value = []
    channelsError.value = errTextOf(e, '未知错误')
  } finally {
    channelsLoading.value = false
  }
  // 就绪明细单独加载：它可能因 quant-desk 未启动而失败，不能因此让整列通道不可见
  tradeChannelsError.value = ''
  try {
    const r = await brokerApi.getTradeChannels()
    tradeChannelItems.value = r?.channels ?? []
    if (r?.unreachable) {
      tradeChannelsError.value = (r.blockers ?? []).join('；') || 'quant-desk 不可达'
    } else if (r?.javaEnabled === false) {
      tradeChannelsError.value = 'quant-desk 通道未启用（quant.quantdesk.enabled=false）'
    }
  } catch (e) {
    tradeChannelItems.value = []
    tradeChannelsError.value = e instanceof Error ? e.message : String(e)
  }
}

/** 通道 code 映射：注册名 → quant-desk 通道 code（relay 对应 guling，直连对应 fqgate）。 */
function channelCodeOf(name: string): string {
  if (name === 'relay') return 'guling'
  if (name === 'quantdesk-kktrade') return 'kktrade'
  return name
}

/** 取某通道的 blocker 列表（供界面解释"为什么不可用"）。 */
function channelBlockers(name: string): string[] {
  const code = channelCodeOf(name)
  const hit = tradeChannelItems.value.find((it) => (it?.spec?.code ?? '') === code)
  const en: ChannelEnablement | undefined = hit?.enablement
  if (!en) return []
  return (en.blockers ?? []).filter((b) => !!b)
}

async function loadCredentials() {
  loading.value = true
  credentialsError.value = ''
  try {
    credentials.value = await brokerApi.listCredentials()
  } catch (e) {
    credentials.value = []
    credentialsError.value = errTextOf(e, '未知错误')
  } finally {
    loading.value = false
  }
}

function focusFirst() {
  form.brokerName = supported.value[0] ?? ''
}

function openCreate() {
  form.brokerName = supported.value[0] ?? ''
  form.accountId = ''
  form.credentialRef = ''
  form.configJson = ''
  showCreate.value = true
}

async function submitCreate() {
  if (!formRef.value) return
  // Element Plus 的 validate() 校验失败时是 reject，不是返回 false；
  // 不接住会变成未捕获 rejection，触发全局错误页（"页面渲染异常"）盖住表单本身的提示。
  const valid = await formRef.value.validate().then(() => true).catch(() => false)
  if (!valid) return
  creating.value = true
  try {
    await brokerApi.createCredential({ ...form })
    ElMessage.success('已绑定券商凭证')
    showCreate.value = false
    await loadCredentials()
  } catch (e) {
    ElMessage.error('绑定失败：' + errTextOf(e, '未知错误'))
  } finally {
    creating.value = false
  }
}

async function deactivate(row: CredentialRow) {
  try {
    await ElMessageBox.confirm(
      `确认停用券商渠道「${row.brokerName}」的该凭证？停用后不影响历史成交记录。`,
      '提示',
      { type: 'warning' }
    )
  } catch {
    return
  }
  row._deactivating = true
  try {
    await brokerApi.deactivateCredential(row.credentialId!)
    ElMessage.success('已停用')
    await loadCredentials()
  } catch (e) {
    ElMessage.error('停用失败：' + errTextOf(e, '未知错误'))
  } finally {
    row._deactivating = false
  }
}

onMounted(() => {
  loadSupported()
  loadChannels()
  loadCredentials()
})
</script>

<style scoped>
.mt-16 {
  margin-top: 16px;
}
.broker-tag {
  margin: 0 8px 8px 0;
}
.channel-list {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}
.channel-item {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 4px;
  padding: 8px 14px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--kk-radius-sm);
  background: var(--el-fill-color-blank);
}
.channel-head {
  display: flex;
  align-items: center;
  gap: 8px;
}
.channel-blockers {
  display: flex;
  flex-direction: column;
  gap: 2px;
  color: var(--el-color-danger);
  font-size: var(--kk-font-size-sm);
  line-height: 1.5;
}
.blocker-line {
  word-break: break-all;
}
.channel-name {
  font-weight: 600;
  font-size: var(--kk-font-size-base);
}
.empty-tip {
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-body);
}
.muted {
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-body);
}
.detail-box {
  min-height: 120px;
}
</style>

