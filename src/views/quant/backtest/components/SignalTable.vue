<template>
  <el-table :data="rows" stripe size="small" :max-height="maxHeight">
    <el-table-column prop="date" label="日期" width="110" />
    <el-table-column label="标的" width="100">
      <template #default="{ row }">
        <TickerCell :code="row.symbol" />
      </template>
    </el-table-column>
    <el-table-column label="信号" width="80">
      <template #default="{ row }">
        <el-tag size="small" :type="row.action === 'BUY' ? 'success' : row.action === 'SELL' ? 'danger' : 'info'">
          {{ row.action === 'BUY' ? '买入' : row.action === 'SELL' ? '卖出' : row.action }}
        </el-tag>
      </template>
    </el-table-column>
    <el-table-column label="价格" width="110" align="right">
      <template #default="{ row }">
        <NumberCell :value="row.price" :decimals="4" />
      </template>
    </el-table-column>
    <el-table-column label="数量" width="90" align="right">
      <template #default="{ row }">
        <NumberCell :value="row.quantity" :decimals="0" />
      </template>
    </el-table-column>
    <el-table-column prop="reason" label="原因" min-width="120" show-overflow-tooltip />
  </el-table>
</template>

<script setup lang="ts">
/**
 * SignalTable —— 回测信号明细表（B2-2）。
 * 启动回测抽屉右栏与详情「信号日志」两处复用；标的走 TickerCell，价格/数量走 NumberCell，
 * 缺值由单元格占位语兜底，不补 0。
 */
import TickerCell from '@/components/business/TickerCell.vue'
import NumberCell from '@/components/business/NumberCell.vue'

withDefaults(defineProps<{
  rows: Array<Record<string, unknown>>
  maxHeight?: number
}>(), { maxHeight: 300 })
</script>
