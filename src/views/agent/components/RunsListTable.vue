<script setup lang="ts">
import type { LocalAccount, LocalRun } from '@/api/modules/local'
import StateBlock from '@/components/common/StateBlock.vue'
import RunRowActions from './RunRowActions.vue'
import {
  accountLabel,
  modeMeta,
  moneyText,
  runPhaseText,
  statusMeta,
  symbolText
} from '@/utils/runs-view'

defineProps<{
  runs: LocalRun[]
  accounts: LocalAccount[]
  loading: boolean
  lastError: string
  busyId: string
}>()

const emit = defineEmits<{
  (e: 'retry'): void
  (e: 'start'): void
  (e: 'detail', run: LocalRun): void
  (e: 'tick', run: LocalRun): void
  (e: 'stop', run: LocalRun): void
  (e: 'delete', run: LocalRun): void
}>()

/** el-table 插槽的 row 是 DefaultRow，入口处统一收窄 */
function asRun(row: unknown): LocalRun {
  return row as LocalRun
}
</script>

<template>
  <el-table :data="runs" size="small">
    <template #empty>
      <!-- 在线模式首次打开这一页要先按需拉起本机引擎（最长约 40s），
           之前这里直接显示「还没有运行实例」，会被读成"我的实例丢了" -->
      <StateBlock
        v-if="loading"
        type="loading"
        title="正在读取运行实例…"
        description="在线模式下本机引擎按需启动，首次打开可能需要 10–30 秒；引擎就绪后会自动加载。"
      />
      <StateBlock
        v-else-if="lastError"
        type="error"
        title="读取运行实例失败"
        :description="lastError"
        action-text="重试"
        action-type="primary"
        @action="emit('retry')"
      />
      <StateBlock
        v-else
        type="empty"
        title="还没有运行实例"
        description="先在策略开发保存一份策略，再从这里启动模拟或实盘运行"
        action-text="启动运行"
        action-type="primary"
        @action="emit('start')"
      />
    </template>
    <el-table-column label="策略" min-width="150" show-overflow-tooltip>
      <template #default="{ row }">{{ row.strategyName }}</template>
    </el-table-column>
    <el-table-column label="模式" width="70">
      <template #default="{ row }">
        <el-tag size="small" :type="modeMeta(row.mode).tag" effect="plain">
          {{ modeMeta(row.mode).label }}
        </el-tag>
      </template>
    </el-table-column>
    <el-table-column label="标的" min-width="100" show-overflow-tooltip>
      <template #default="{ row }">{{ symbolText(row as LocalRun) }}</template>
    </el-table-column>
    <el-table-column label="执行账户" width="130" show-overflow-tooltip>
      <template #default="{ row }">{{ accountLabel(accounts, row.accountSlot) }}</template>
    </el-table-column>
    <el-table-column label="运行额度" width="100">
      <template #default="{ row }">{{ moneyText(row.capital) }}</template>
    </el-table-column>
    <el-table-column label="状态" width="80">
      <template #default="{ row }">
        <el-tag size="small" :type="statusMeta(row.status).tag" effect="plain">
          {{ statusMeta(row.status).label }}
        </el-tag>
      </template>
    </el-table-column>
    <el-table-column label="运行情况" min-width="180" show-overflow-tooltip>
      <template #default="{ row }">
        <span v-if="row.status === 'error'" class="err">{{ row.lastError || '运行异常' }}</span>
        <span v-else>{{ runPhaseText(row) }}</span>
      </template>
    </el-table-column>
    <el-table-column label="操作" width="214" fixed="right">
      <template #default="{ row }">
        <RunRowActions
          :run="asRun(row)"
          :busy-id="busyId"
          @detail="emit('detail', $event)"
          @tick="emit('tick', $event)"
          @stop="emit('stop', $event)"
          @delete="emit('delete', $event)"
        />
      </template>
    </el-table-column>
  </el-table>

  <p class="muted">
    实盘通道只支持 KKTrade 本机交易网关；通道/账户未就绪时引擎会拒绝启动或跳过下单，
    不会伪装成交。模拟运行的成交与持仓在「模拟盘」页可见。
  </p>
</template>

<style scoped lang="scss">
.muted {
  margin-top: 10px;
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-sm);
}

.err {
  color: var(--el-color-danger);
}
</style>