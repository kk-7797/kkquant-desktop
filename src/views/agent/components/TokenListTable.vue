<script setup lang="ts">
import { tokenScopeText } from '@/utils/settings-advanced'
import type { AgentTokenRow } from '@/api/modules/agent-token'

defineProps<{
  tokens: AgentTokenRow[]
}>()

const emit = defineEmits<{
  (e: 'rotate', row: AgentTokenRow): void
  (e: 'revoke', row: AgentTokenRow): void
}>()
</script>

<template>
  <el-table :data="tokens" size="small" empty-text="还没有令牌" class="token-table">
    <el-table-column prop="name" label="名称" min-width="120" />
    <el-table-column prop="tokenPrefix" label="前缀" min-width="130" />
    <el-table-column label="权限" min-width="110">
      <template #default="{ row }">{{ tokenScopeText(row as AgentTokenRow) }}</template>
    </el-table-column>
    <el-table-column label="状态" width="86">
      <template #default="{ row }">
        <el-tag size="small" :type="row.active ? 'success' : 'info'">{{ row.active ? '生效' : '已吊销' }}</el-tag>
      </template>
    </el-table-column>
    <el-table-column label="到期" min-width="110">
      <template #default="{ row }">{{ row.expiresAt ? row.expiresAt.slice(0, 10) : '—' }}</template>
    </el-table-column>
    <el-table-column label="操作" width="140">
      <template #default="{ row }">
        <template v-if="row.active">
          <el-button size="small" @click="emit('rotate', row as AgentTokenRow)">轮换</el-button>
          <el-button size="small" type="danger" plain @click="emit('revoke', row as AgentTokenRow)">吊销</el-button>
        </template>
        <span v-else class="muted">—</span>
      </template>
    </el-table-column>
  </el-table>
</template>

<style scoped lang="scss">
.token-table {
  margin: 10px 0 12px;
}

.muted {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}
</style>
