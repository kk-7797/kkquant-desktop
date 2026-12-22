<template>
  <el-dialog
    :model-value="open"
    @update:model-value="$emit('update:open', $event)"
    :title="
      form.target === 'cloud'
        ? '启动云端模拟运行'
        : form.mode === 'live'
          ? '启动实盘运行（真实资金）'
          : '启动模拟运行'
    "
    width="520px"
    :class="['start-dialog', { 'is-live': form.mode === 'live' && form.target === 'local' }]"
  >
    <el-form label-width="90px" label-position="left">
      <el-form-item label="策略" required>
        <el-select
          v-model="form.strategyId"
          placeholder="选择要运行的策略"
          style="width: 100%"
          no-data-text="还没有策略：先到「策略开发」保存并发布一份"
          @change="(v: string | number | boolean | undefined) => $emit('strategy-change', String(v ?? ''))"
        >
          <el-option
            v-for="s in strategies"
            :key="s.id"
            :value="s.id"
            :label="s.status === 'verified' ? `${s.name}（已发布）` : `${s.name}（未发布）`"
            :disabled="s.status !== 'verified'"
          />
        </el-select>
        <div v-if="!strategies.length" class="field-warn">
          本机还没有可运行的策略：到「策略开发」描述策略 → 发布 → 回到这里启动。
        </div>
        <div class="field-note block">
          只有「已发布」的草稿走完发布才能启动运行；未发布的策略请先到「策略开发」发布。
        </div>
        <div v-if="selectedDataNote" class="field-note block">{{ selectedDataNote }}</div>
        <StrategyDataReqEditor
          v-if="selectedStrategy"
          :strategy="selectedStrategy"
          compact
          @saved="$emit('data-req-saved')"
        />
        <div v-if="selectedStrategy && !selectedPublished" class="field-warn">
          该策略当前是{{ selectedStrategy.status === 'draft' ? '草稿' : '未发布/已停用' }}状态，不能启动
        </div>
        <div class="shared-pick">
          <div class="shared-pick-head">
            <span>共享策略库（{{ sharedStrategies.length }}）</span>
            <em>只读，复制到本机后才能启动</em>
          </div>
          <el-select
            :model-value="sharedPick"
            @update:model-value="(v: string | number | boolean | undefined) => { $emit('update:sharedPick', String(v ?? '')); if (v) $emit('shared-pick', String(v)) }"
            placeholder="从共享策略库复制到本机"
            style="width: 100%"
            :loading="copyingKey !== ''"
            clearable
            :no-data-text="sharedError || '共享库没有可复制策略（单机模式不连共享库）'"
          >
            <el-option
              v-for="row in sharedStrategies"
              :key="row.key"
              :value="row.key"
              :label="`${row.name}（共享 · 需复制）`"
              :disabled="!mapSharedToLocalTemplate(row)"
            />
          </el-select>
          <div class="field-note block">
            共享库只存元数据没有可执行代码：复制时用本机同族模板+共享参数生成一份草稿并回测，
            是本机复现、不等于原实现；发布后才能启动。
          </div>
          <div v-if="sharedError" class="field-note block is-warn">{{ sharedError }}</div>
        </div>
      </el-form-item>
      <el-form-item label="运行位置" required>
        <el-radio-group v-model="form.target" class="mode-radio">
          <el-radio-button value="local">本机</el-radio-button>
          <el-radio-button value="cloud" :disabled="!!cloudBlockedReason">云端</el-radio-button>
        </el-radio-group>
        <div v-if="cloudBlockedReason" class="field-note block is-warn">
          {{ cloudBlockedReason }}
          <template v-if="!cloudGate.ok && cloudGate.action === 'transfer'">
            先在本页「策略开发」的「··· → 转存到云端」上传一份，再回来选云端。
          </template>
        </div>
        <div v-else class="field-note block">
          云端 = 云端托管实例：关机也会继续跑，本页列表只列本机实例，云端实例在下方单独列出。
        </div>
      </el-form-item>
      <el-form-item label="运行模式" required>
        <el-radio-group v-model="form.mode" class="mode-radio">
          <el-radio-button value="sim">模拟盘</el-radio-button>
          <el-radio-button value="live" :disabled="form.target === 'cloud'">实盘 · 真实资金</el-radio-button>
        </el-radio-group>
        <div v-if="form.target === 'cloud'" class="field-note block">
          云端只跑模拟（虚拟资金）：实盘的券商绑定、资金与风控都在本机通道，云端实盘托管尚未接通。
        </div>
        <div v-else class="field-note block">
          默认跟随顶部视图；这里改选另一种也可以启动，实盘仍需勾选下方风险确认，启动成功后顶部视图会自动同步过去。
        </div>
      </el-form-item>

      <el-form-item v-if="form.target === 'local'" label="执行账户" required>
        <div class="account-field">
          <el-select
            v-model="form.accountSlot"
            placeholder="选择用哪个账户跑这个策略"
            style="width: 100%"
            no-data-text="还没有账户：先到「账户管理」添加"
            @change="(v: string | number | boolean | undefined) => $emit('account-change', Number(v))"
          >
            <el-option
              v-for="a in accounts"
              :key="a.slot"
              :value="a.slot"
              :label="`${a.name || '账户 ' + a.slot}（slot ${a.slot}${a.broker ? ' · ' + a.broker : ''}）`"
              :disabled="!a.enabled"
            >
              <span>{{ a.name || '账户 ' + a.slot }}</span>
              <span class="opt-side">
                slot {{ a.slot }} · {{ a.enabled ? '分配额度 ' + moneyText(a.capital) : '已停用' }}
              </span>
            </el-option>
          </el-select>
          <span
            v-if="!standalone"
            class="local-badge"
            title="下拉里的账户是本机引擎的账户，与服务端「账户管理」不是同一套"
          >本机账户</span>
        </div>
        <div v-if="accountsError" class="field-warn">
          账户读取失败：{{ accountsError }}
          <el-button size="small" link @click="$emit('retry-accounts')">重试</el-button>
        </div>
        <div class="field-note block">
          账户会记在运行实例上（谁跑的、跑在哪个 slot），账户停用时引擎拒绝启动；
          <template v-if="form.mode === 'live'">
            实盘资金与下单额度以{{ channelLabelText(form.channel) }}回读的可用资金为准，这里的「分配资金」只是本机台账额度。
          </template>
          <template v-else>去「账户管理」可改账户分配额度。</template>
        </div>
      </el-form-item>
      <el-form-item v-if="form.mode !== 'live' && form.target === 'local'" label="账户额度">
        <el-input-number v-model="form.capital" :min="0" :step="1000" controls-position="right" />
        <span class="field-note">选账户时自动带出该账户的分配额度，可按本次运行调整（模拟本金按你填的算，不再自动抬到 1 万）</span>
        <div v-if="selectedAccount && form.capital > Number(selectedAccount.capital ?? 0) && Number(selectedAccount.capital ?? 0) > 0" class="field-warn">
          本次运行额度 {{ form.capital.toLocaleString('zh-CN') }} 超过该账户分配额度
          {{ Number(selectedAccount.capital).toLocaleString('zh-CN') }}，请确认是否要手动放宽
        </div>
      </el-form-item>

      <el-form-item v-if="form.target === 'cloud'" label="云端模拟资金" required>
        <el-input-number v-model="form.capital" :min="1000" :step="1000" controls-position="right" />
        <div class="field-note block">
          云端实例自己的初始模拟资金，独立于本机账户额度；实盘资金不在这里动。
        </div>
      </el-form-item>

      <el-form-item v-if="form.mode === 'live'" label="实盘资金">
        <LiveFundsCard
          :account="liveFunds"
          :available="liveAvailable"
          :loading="liveFundsLoading"
          :error="liveFundsError"
          :at="liveFundsAt"
          :channel="form.channel"
          @refresh="$emit('refresh-funds', form.channel || 'kktrade')"
        />
      </el-form-item>

      <template v-if="form.mode === 'live'">
        <el-form-item label="交易通道" required>
          <el-select
            v-model="form.channel"
            placeholder="选择实盘通道"
            style="width: 100%"
            no-data-text="引擎未连接，无法探测通道"
          >
            <el-option
              v-for="c in channels"
              :key="c.code"
              :value="c.code"
              :label="c.label"
              :disabled="!c.ready"
            >
              <span>{{ c.label }}</span>
              <span class="opt-side">
                {{ c.ready ? '已就绪' : `未就绪：${c.blockReason}` }}
              </span>
            </el-option>
          </el-select>
          <div v-if="channelsError" class="field-warn">
            实盘通道读取失败：{{ channelsError }}
            <el-button size="small" link @click="$emit('retry-channels')">重试</el-button>
          </div>
          <div v-else-if="form.channel && !selectedChannel?.ready" class="field-warn">
            该通道当前不可用：{{ selectedChannel?.blockReason }}
          </div>
        </el-form-item>
      </template>

      <el-form-item label="标的">
        <el-input
          v-model="form.symbols"
          :placeholder="isCrossStrategy ? '留空 = 自动整池（成交额前 50）；也可填 2-50 只，逗号分隔' : (symbolWillAuto ? '留空 = 自动选股（全A成交额前 50）；也可填 6 位代码' : '多个标的用逗号分隔')"
        />
        <div class="field-note block">
          <template v-if="isCrossStrategy">
            横截面策略：整个标的池一起交给策略，留空时自动取全 A 成交额前 50 只作为池子（不再用单标的买入信号预筛）；至少 2 只，单次最多 50 只，资金按标的等分。
          </template>
          <template v-else-if="symbolWillAuto">
            留空即自动选股：每日开盘扫描全 A 成交额前 50，用本策略的买入信号筛出标的（最多 50 只，资金等权）；启动后第一轮 tick 就会扫描一次。
          </template>
          <template v-else>
            已带出策略自带标的，可改；运行额度按标的均分后 ×95% 计算股数（整百）。
          </template>
        </div>
        <div
          v-if="isCrossStrategy && form.symbols.trim() && (form.symbols.split(/[,，;；\s]+/).filter(Boolean).length < 2 || form.symbols.split(/[,，;；\s]+/).filter(Boolean).length > 50)"
          class="field-warn"
        >
          横截面策略至少填 2 只、最多 50 只；留空则自动取成交额前 50 只作为整池。
        </div>
      </el-form-item>

      <el-collapse v-model="advancedOpen" class="advanced">
        <el-collapse-item title="高级设置（执行间隔）" name="advanced">
          <el-form-item label="执行间隔">
            <el-input-number v-model="form.tickInterval" :min="15" :max="3600" :step="15" controls-position="right" />
            <span class="field-note">秒；仅交易时段内执行</span>
          </el-form-item>
          <el-form-item v-if="form.mode === 'live'" label="下单口径">
            <span class="field-note inline">
              运行额度按标的均分后 ×95% 计算股数（整百）；模拟运行按「模拟盘」账本结算，运行额度只做记录
            </span>
          </el-form-item>
        </el-collapse-item>
      </el-collapse>
    </el-form>

    <el-alert
      v-if="form.mode === 'sim'"
      type="info"
      :closable="false"
      show-icon
      class="confirm-card"
      title="模拟运行说明"
      description="成交与持仓记在本地模拟盘账本（T+1 口径），不触碰券商通道；行情不可用时该次 tick 跳过。"
    />
    <template v-else>
      <el-alert
        type="error"
        :closable="false"
        show-icon
        class="confirm-card"
        title="实盘运行说明"
        description="真实资金下单：通道未就绪时拒绝启动与下单；卖出按本运行实例的成交持仓计算；随时可停止。"
      />
      <el-checkbox
        :model-value="liveConfirmed"
        @update:model-value="$emit('update:live-confirmed', Boolean($event))"
      >
        我已确认通道、标的与资金无误，愿意承担实盘风险
      </el-checkbox>
    </template>

    <template #footer>
      <div class="dialog-footer">
        <span v-if="submitDisabledReason" class="submit-reason">{{ submitDisabledReason }}</span>
        <el-button @click="$emit('update:open', false)">取消</el-button>
        <el-button
          :type="form.mode === 'live' && form.target === 'local' ? 'danger' : 'primary'"
          :loading="starting"
          :disabled="!canSubmit"
          @click="$emit('submit')"
        >
          {{
            form.target === 'cloud'
              ? '确认启动云端实例'
              : form.mode === 'live'
                ? '确认启动实盘'
                : '启动模拟'
          }}
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import LiveFundsCard from './LiveFundsCard.vue'
import StrategyDataReqEditor from './StrategyDataReqEditor.vue'
import { mapSharedToLocalTemplate } from '@/api/modules/strategy-library'
import { moneyText } from '@/utils/runs-view'
import { channelLabelText } from '@/utils/channel-label'

defineProps<{
  open: boolean
  form: any
  strategies: any[]
  selectedStrategy: any
  selectedPublished: boolean
  selectedDataNote: string
  sharedStrategies: any[]
  sharedPick: string
  sharedError: string
  copyingKey: string
  cloudBlockedReason: string
  cloudGate: { ok: boolean; action?: string }
  accounts: any[]
  accountsError: string
  channels: any[]
  channelsError: string
  liveFunds: any
  liveAvailable: any
  liveFundsLoading: boolean
  liveFundsError: string
  liveFundsAt: any
  selectedAccount: any
  selectedChannel: any
  isCrossStrategy: boolean
  symbolWillAuto: boolean
  liveConfirmed: boolean
  starting: boolean
  canSubmit: boolean
  submitDisabledReason: string
  standalone: boolean
}>()

defineEmits<{
  (e: 'update:open', v: boolean): void
  (e: 'update:sharedPick', v: string): void
  (e: 'update:live-confirmed', v: boolean): void
  (e: 'strategy-change', id: string): void
  (e: 'data-req-saved'): void
  (e: 'shared-pick', key: string): void
  (e: 'account-change', slot: number): void
  (e: 'retry-accounts'): void
  (e: 'retry-channels'): void
  (e: 'refresh-funds', channel: string): void
  (e: 'submit'): void
}>()

const advancedOpen = ref<string[]>([])
</script>

<style scoped lang="scss">
.opt-side {
  float: right;
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-sm);
}

.local-badge {
  flex-shrink: 0;
  padding: 0 6px;
  border-radius: var(--kk-radius-xs);
  border: 1px solid var(--kk-a-brand-400);
  background: var(--kk-a-brand-100);
  color: var(--kk-brand);
  font-size: var(--kk-font-size-xs);
  font-weight: 400;
  line-height: 18px;
  white-space: nowrap;
  cursor: help;
}

.account-field {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;

  :deep(.el-select) {
    flex: 1;
    min-width: 0;
  }
}

.field-warn {
  width: 100%;
  margin-top: 4px;
  color: var(--el-color-warning);
  font-size: var(--kk-font-size-sm);
}

.field-note {
  margin-left: 8px;
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-sm);

  &.block {
    display: block;
    width: 100%;
    margin: 4px 0 0;
    line-height: 1.5;
  }

  &.is-warn {
    color: var(--el-color-warning);
  }
}

.shared-pick {
  width: 100%;
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--kk-border);

  .shared-pick-head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    margin-bottom: 6px;
    font-size: var(--kk-font-size-sm);
    color: var(--el-text-color-regular);

    em {
      font-style: normal;
      color: var(--el-text-color-secondary);
    }
  }
}

.mode-radio {
  :deep(.el-radio-button__inner) {
    padding: 8px 18px;
  }
}

.advanced {
  margin-bottom: 10px;

  :deep(.el-collapse-item__header) {
    font-size: var(--kk-font-size-sm);
    color: var(--el-text-color-secondary);
  }
}

:global(.start-dialog.is-live) {
  border-top: 3px solid var(--el-color-danger);

  .el-dialog__title {
    color: var(--el-color-danger);
    font-weight: 600;
  }
}

:global(.start-dialog .el-dialog__body) {
  max-height: calc(100vh - 250px);
  overflow-y: auto;
}

.confirm-card {
  margin: 10px 0 4px;
}

.dialog-footer {
  display: flex;
  align-items: center;
  gap: 8px;
}

.submit-reason {
  margin-right: auto;
  text-align: left;
  font-size: var(--kk-font-size-sm);
  line-height: 1.5;
  color: var(--el-color-warning);
}
</style>