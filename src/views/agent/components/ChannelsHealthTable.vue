<script setup lang="ts">
export interface ChannelVO {
  channelId?: string
  channelName?: string
  providerCode?: string
  model?: string
  healthStatus?: string
  hasApiKey?: boolean
  apiKeyMasked?: string
  scenes?: string[]
  lastTest?: { testedAt?: string; message?: string; ok?: boolean }
}

defineProps<{
  channels: ChannelVO[]
  /** 当前正在测试的渠道 id（空串表示无） */
  testing: string
}>()

const emit = defineEmits<{ (e: 'test', channelId?: string): void }>()
</script>

<template>
  <el-table :data="channels" size="small" empty-text="暂无渠道">
    <el-table-column label="渠道" min-width="150">
      <template #default="{ row }">
        <div class="ch-name">{{ row.channelName || row.channelId }}</div>
        <div class="ch-sub">{{ row.model || row.providerCode }}</div>
      </template>
    </el-table-column>
    <el-table-column label="健康 / 测试" width="130">
      <template #default="{ row }">
        <div class="health-cell">
          <el-tag size="small" :type="row.healthStatus === 'UP' ? 'success' : 'danger'">
            {{ row.healthStatus || '—' }}
          </el-tag>
          <el-button
            size="small"
            link
            type="primary"
            :loading="testing === (row.channelId || '')"
            @click="emit('test', row.channelId)"
          >
            测试
          </el-button>
        </div>
      </template>
    </el-table-column>
    <el-table-column label="密钥" width="130">
      <template #default="{ row }">
        <el-tag v-if="row.hasApiKey && row.apiKeyMasked" size="small" type="info">
          {{ row.apiKeyMasked }}
        </el-tag>
        <el-tag v-else size="small" type="warning">未配置密钥</el-tag>
      </template>
    </el-table-column>
    <el-table-column label="最近测试" min-width="180" show-overflow-tooltip>
      <template #default="{ row }">
        <span v-if="row.lastTest?.testedAt" class="ch-sub">
          {{ row.lastTest.testedAt }} · {{ row.lastTest.message || (row.lastTest.ok ? 'OK' : '失败') }}
        </span>
        <span v-else class="ch-sub">未测试</span>
      </template>
    </el-table-column>
  </el-table>
</template>

<style scoped lang="scss">
.health-cell {
  display: flex;
  align-items: center;
  gap: 4px;
}

.ch-name {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-primary);
}

.ch-sub {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}
</style>
