<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errText, type Envelope, type TradeChannelStatus } from '../api'

const balance = ref<Envelope | null>(null)
const position = ref<Envelope | null>(null)
const active = ref<Envelope | null>(null)
const filled = ref<Envelope | null>(null)
const watchlistData = ref<Envelope | null>(null)
const accountsData = ref<Envelope | null>(null)

const side = ref<'buy' | 'sell'>('buy')
const stockNo = ref('600000')
const amount = ref(100)
const price = ref<number | null>(null)
const orderType = ref('LIMIT')
const clientOrderId = ref<string | null>(null)
const adviceId = ref<string | null>(null)
/** 目标通道：默认 guling(relay)。fqgate 只支持限价单且必须带价 */
const channel = ref<'guling' | 'fqgate'>('guling')
const channelName = computed(() => (channel.value === 'fqgate' ? 'FQGate 直连' : 'guling 通道'))
const isFqgate = computed(() => channel.value === 'fqgate')

/**
 * 通道启用前置：来自 GET /api/trade-channels 的 enablement。
 * 与 Java 侧 isAvailable（只看 PreGate）口径不同——这里还覆盖「令牌未配 / allow_live 未开」，
 * 避免出现「下拉可选、却下不了单」的假绿灯（程序化入口 fail-closed 或只预演不发包）。
 */
const channelStatus = ref<TradeChannelStatus[]>([])
const channelsError = ref('')
function statusOf(code: string): TradeChannelStatus | undefined {
  return channelStatus.value.find((c) => (c?.spec?.code ?? '') === code)
}
function blockersOf(code: string): string[] {
  return (statusOf(code)?.enablement?.blockers ?? []).filter((b) => !!b)
}
function blockerCodesOf(code: string): string[] {
  return statusOf(code)?.enablement?.blocker_codes ?? []
}
/** 预演态：能下单但不发真实包（当前 501 阻塞下唯一可验证的链路）。 */
function isPreviewOnly(code: string): boolean {
  const codes = blockerCodesOf(code)
  return codes.length > 0 && codes.every((c) => c === 'allow_live_off')
}
/**
 * 硬阻塞判定（下拉禁用）：只有 token_missing（程序化下单必 503）与
 * pregate_blocked（通道不可达）算。allow_live_off 只提示不禁用——
 * 一刀切禁掉会把 dry-run 预演链路锁死，也与后端放行语义打架。
 * 旧版后端无 blocker_codes 时保守按 blockers 禁用（fail-closed）。
 */
function channelBlocked(code: string): boolean {
  const en = statusOf(code)?.enablement
  if (!en) return false
  if (!Array.isArray(en.blocker_codes)) return blockersOf(code).length > 0
  return en.blocker_codes.some((c) => c === 'token_missing' || c === 'pregate_blocked')
}
async function loadChannelStatus() {
  try {
    const r = await api.tradeChannels()
    channelStatus.value = r?.channels ?? []
    channelsError.value = ''
  } catch (e) {
    // 探测失败不阻断下拉：只提示「原因未知」，避免把应急通道一并锁死
    channelStatus.value = []
    channelsError.value = `通道前置状态不可用：${errText(e)}`
  }
}
loadChannelStatus()

const lastResult = ref<Envelope | null>(null)
const loading = ref(false)

watch(channel, () => {
  // 切到 fqgate 时把非限价单复位：这类指令在该通道必被拒，留着只会让人误以为能下
  if (isFqgate.value) orderType.value = 'LIMIT'
  lastResult.value = null
  loadAll()
})

/** 6 位代码 → 通道市场码（与后端 infer_market 一致），推断不出就不传 */
function marketOf(code?: string | null): string | undefined {
  const c = (code || '').trim()
  if (!/^\d{6}$/.test(c)) return undefined
  const head = c[0]
  if (head === '6') return 'XSHG'
  if (head === '0' || head === '3') return 'XSHE'
  if (head === '4' || head === '8') return 'XBSE'
  return undefined
}

async function loadAll() {
  try {
    const [b, p, a, f] = await Promise.all([
      api.balance(channel.value), api.position(channel.value),
      api.ordersActive(channel.value), api.ordersFilled(channel.value),
    ])
    balance.value = b; position.value = p; active.value = a; filled.value = f
  } catch (e) {
    ElMessage.error(errText(e))
  }
}
loadAll()

async function loadExtras() {
  try {
    const [w, ac] = await Promise.all([api.watchlist(), api.accounts()])
    watchlistData.value = w; accountsData.value = ac
  } catch { /* 交易通道可能离线 */ }
}

function rows(env: Envelope | null): any[] {
  const d = env?.data
  if (!d) return []
  if (Array.isArray(d)) return d
  for (const k of ['positions', 'orders', 'items', 'rows', 'list', 'watchlist', 'accounts']) {
    if (Array.isArray((d as any)[k])) return (d as any)[k]
  }
  return [d]
}

async function submit() {
  // 启用前置未完成时先让用户知情：disabled 只挡住「新选择」，已选中后刷新状态仍会走到这里。
  // 不硬拒——allow_live=false 是有意的 dry-run 预演态，人工下单链路仍可用来验证。
  const blocked = blockersOf(channel.value)
  if (blocked.length) {
    const preview = isPreviewOnly(channel.value)
    try {
      await ElMessageBox.confirm(
        `${channelName.value} 尚有 ${blocked.length} 项启用前置未完成：\n${blocked.map((b) => '· ' + b).join('\n')}\n\n` +
        (preview
          ? '当前为预演态：此次提交只走 dry-run，不会发出真实委托。是否仍要继续？'
          : '继续提交可能被引擎 fail-closed 拒绝，或只预演不发包。是否仍要继续？'),
        preview ? '通道处于预演态' : '通道启用前置未完成',
        { type: 'warning', confirmButtonText: '仍要提交', cancelButtonText: '返回' },
      )
    } catch { return }
  }
  if (isFqgate.value) {
    // 前端先拦一道，和后端约束保持一致：fqgate 只支持限价单，且必须带价
    if (orderType.value !== 'LIMIT') {
      ElMessage.warning('FQGate 通道只支持限价单，请把委托类型切回 LIMIT（市价/IOC 请用 guling 通道）')
      return
    }
    if (price.value == null || price.value <= 0) {
      ElMessage.warning('FQGate 通道必须填写有效限价：不猜价格')
      return
    }
  }
  loading.value = true
  try {
    lastResult.value = await api.placeOrder({
      side: side.value, stock_no: stockNo.value,
      amount: amount.value, price: price.value, order_type: orderType.value,
      client_order_id: clientOrderId.value || null,
      advice_id: adviceId.value || null,
      channel: channel.value,
    })
    const r = lastResult.value
    if (r.ok) {
      ElMessage.success(`已提交：${r.code}`)
      clientOrderId.value = null
      loadAll()
    } else if (r.unconfirmed) {
      ElMessage.warning('结果不可知（可能已提交）：可用同一 client_order_id 重发，或查单核实')
    } else {
      ElMessage.error(r.message || r.code)
    }
  } catch (e) {
    ElMessage.error(errText(e))
  } finally {
    loading.value = false
  }
}

async function resubmit() {
  if (!lastResult.value) return
  const coid = (lastResult.value.data as any)?.client_order_id
  if (!coid) {
    ElMessage.warning('没有可复用的 client_order_id')
    return
  }
  try {
    await ElMessageBox.confirm(
      `将用同一 client_order_id 原样重发（幂等台账兜底）。\n${coid}\n切勿换新 id 重下——会导致重复成交。`,
      '重发未确认委托', { type: 'warning', confirmButtonText: '重发', cancelButtonText: '取消' },
    )
  } catch { return }
  clientOrderId.value = coid
  await submit()
}

async function queryOrder(coid?: string, entrustNo?: string) {
  try {
    const r = await api.queryOrder({
      client_order_id: coid, entrust_no: entrustNo, channel: channel.value,
    })
    lastResult.value = r
    ElMessage.info(`查单（${channelName.value}）：${r.status} / ${r.code}`)
  } catch (e) {
    ElMessage.error(errText(e))
  }
}

async function cancelRow(row: any) {
  const entrustNo = row?.合同编号 ?? row?.entrust_no ?? row?.委托号
  if (!entrustNo) {
    ElMessage.warning('该行没有通道委托号，无法撤单')
    return
  }
  const code = row?.证券代码 ?? row?.code ?? row?.security?.code
  try {
    lastResult.value = await api.cancelOrder(entrustNo, row?.client_order_id, {
      channel: channel.value,
      // fqgate 撤单要 security{market,code}：只有从行里拿得到代码时才带，拿不到让后端明报
      code: isFqgate.value ? code : undefined,
      market: isFqgate.value ? marketOf(code) : undefined,
    })
    ElMessage.info(`撤单请求已发出（${channelName.value}）`)
    loadAll()
  } catch (e) {
    ElMessage.error(errText(e))
  }
}

async function switchAcc(slot: number) {
  try {
    await api.switchAccount(slot)
    ElMessage.success(`已切换到账号 ${slot}`)
    loadAll()
  } catch (e) {
    ElMessage.error(errText(e))
  }
}
</script>

<template>
  <div class="qd-page">
    <div class="qd-card">
      <h3>账户</h3>
      <div class="qd-row">
        <el-button size="small" @click="loadAll">刷新</el-button>
        <el-button size="small" @click="loadExtras">加载自选/账号</el-button>
        <span class="qd-muted">
          {{ balance?.ok ? `数据来自${channelName}` : (balance?.message || '未获取') }}
        </span>
      </div>
      <el-table :data="rows(balance)" size="small" style="margin-top:10px">
        <el-table-column v-for="(v, k) in (rows(balance)[0] || {})" :key="String(k)"
                         :prop="String(k)" :label="String(k)" />
      </el-table>
    </div>

    <div class="qd-card">
      <h3>持仓 <span class="qd-muted">（{{ channelName }}）</span></h3>
      <el-table :data="rows(position)" size="small" empty-text="无持仓或交易通道离线">
        <el-table-column v-for="(v, k) in (rows(position)[0] || {})" :key="String(k)"
                         :prop="String(k)" :label="String(k)" />
      </el-table>
    </div>

    <div class="qd-card">
      <h3>未成交委托</h3>
      <el-table :data="rows(active)" size="small">
        <el-table-column v-for="(v, k) in (rows(active)[0] || {})" :key="String(k)"
                         :prop="String(k)" :label="String(k)" />
        <el-table-column label="操作" width="170">
          <template #default="{ row }">
            <el-button size="small" type="danger" @click="cancelRow(row)">撤单</el-button>
            <el-button size="small" @click="queryOrder(row.client_order_id,
                                       row.合同编号 ?? row.entrust_no)">查单</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <div class="qd-card">
      <h3>已成交委托</h3>
      <el-table :data="rows(filled)" size="small" empty-text="今日无成交">
        <el-table-column v-for="(v, k) in (rows(filled)[0] || {})" :key="String(k)"
                         :prop="String(k)" :label="String(k)" />
      </el-table>
    </div>

    <div class="qd-card">
      <h3>下单（强制过风控闸门 · {{ channelName }}）</h3>
      <div class="qd-row">
        <el-select v-model="channel" style="width:230px">
          <el-option
            label="guling 通道（中继）"
            value="guling"
          />
          <el-option
            :label="channelBlocked('fqgate') ? 'FQGate 直连 · 不可用' : (isPreviewOnly('fqgate') ? 'FQGate 直连 · 仅预演不发包' : 'FQGate 直连')"
            value="fqgate"
            :disabled="channelBlocked('fqgate')"
          />
        </el-select>
        <el-button size="small" @click="loadChannelStatus">刷新通道状态</el-button>
        <el-radio-group v-model="side">
          <el-radio-button value="buy">买入</el-radio-button>
          <el-radio-button value="sell">卖出</el-radio-button>
        </el-radio-group>
        <el-input v-model="stockNo" placeholder="证券代码" style="width:140px" />
        <el-input-number v-model="amount" :min="100" :step="100" style="width:150px" />
        <el-input-number v-model="price" :min="0" :precision="3" :step="0.01"
                         placeholder="限价" style="width:150px" />
        <el-select v-model="orderType" style="width:170px">
          <el-option label="限价 LIMIT" value="LIMIT" />
          <el-option v-if="!isFqgate" label="五档即成即撤" value="FIVE_LEVEL_IOC" />
        </el-select>
        <el-button type="primary" :loading="loading" @click="submit">提交</el-button>
      </div>
      <!-- 通道启用前置：解释「为什么这条通道不可用、还差什么」，避免假绿灯 -->
      <div v-if="channelsError" class="qd-muted" style="margin-top:8px;color:#e6a23c">
        · {{ channelsError }}
      </div>
      <div v-if="blockersOf('fqgate').length" style="margin-top:8px;color:#f56c6c;font-size:12px">
        <div style="font-weight:600">FQGate 直连 · 启用前置未完成（该通道已置灰）：</div>
        <div v-for="(b, i) in blockersOf('fqgate')" :key="i">· {{ b }}</div>
      </div>
      <div v-if="isFqgate" class="qd-muted" style="margin-top:8px">
        FQGate 通道只支持<b>限价单</b>且必须填写价格；市价 / 三档五档即成即撤等指令请切回
        <b>guling 通道</b>。契约校验（能力 / 幂等键 / 市场码 / 价量类型）在服务端执行，不通过会直接返回 violations。
      </div>
      <div class="qd-row" style="margin-top:8px">
        <el-input v-model="clientOrderId" placeholder="client_order_id（重发时填原 id，首次留空）"
                  style="width:420px" clearable />
        <span class="qd-muted">格式 gl-{uuid7}，留空自动生成</span>
      </div>
      <div class="qd-row" style="margin-top:8px">
        <el-input v-model="adviceId" placeholder="advice_id（关联建议台账，留空则不关联）"
                  style="width:420px" clearable />
        <span class="qd-muted">下单成功后自动标记建议为 executed</span>
      </div>
      <div class="qd-muted" style="margin-top:8px">
        A 股数量必须为 100 的整数倍；下单前会经过白名单 / 单笔金额 / 日内额度 /
        dry_run 四道闸门。返回 submitted_unconfirmed 表示结果不可知，<b>只能</b>
        用同一 client_order_id 原样重发。
      </div>
      <pre v-if="lastResult" class="qd-mono"
           style="margin-top:10px;background:#f9fafb;padding:10px;border-radius:6px">{{
        JSON.stringify(lastResult, null, 2)
      }}</pre>
      <div v-if="lastResult?.unconfirmed" style="margin-top:10px">
        <el-alert type="warning" :closable="false" title="结果不可知（可能已提交）"
                  description="唯一安全动作：用同一 client_order_id 原样重发（幂等台账兜底），或查单核实。换新 id 重下 = 重复成交。" />
        <el-button type="warning" style="margin-top:8px" @click="resubmit">
          用同一 client_order_id 重发
        </el-button>
      </div>
    </div>

    <div v-if="watchlistData" class="qd-card">
      <h3>自选股</h3>
      <el-table :data="rows(watchlistData)" size="small">
        <el-table-column v-for="(v, k) in (rows(watchlistData)[0] || {})" :key="String(k)"
                         :prop="String(k)" :label="String(k)" />
      </el-table>
    </div>

    <div v-if="accountsData" class="qd-card">
      <h3>资金账号</h3>
      <el-table :data="rows(accountsData)" size="small">
        <el-table-column v-for="(v, k) in (rows(accountsData)[0] || {})" :key="String(k)"
                         :prop="String(k)" :label="String(k)" />
        <el-table-column label="操作" width="100">
          <template #default="{ row, $index }">
            <el-button size="small" @click="switchAcc($index + 1)">切换</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>
