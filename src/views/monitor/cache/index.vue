<template>
  <div class="page-container">
    <TitleArea title="缓存监控" description="Redis 实例运行指标" :loading="loading" show-refresh @refresh="load">
      <template #actions>
        <el-button type="warning" :loading="cleaning" @click="clean">清理缓存</el-button>
      </template>
    </TitleArea>

    <StateBlock v-if="errorMsg" type="error" :title="`缓存监控加载失败：${errorMsg}`">
      <el-button type="primary" @click="load">重试</el-button>
    </StateBlock>

    <template v-else>
    <el-row :gutter="16" class="stat-row">
      <el-col :span="8" v-for="s in stats" :key="s.label">
        <el-card shadow="hover" class="stat-card">
          <div class="stat-label">{{ s.label }}</div>
          <div class="stat-value">{{ s.value }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" class="section-card">
      <template #header>指标明细</template>
      <el-descriptions :column="2" border>
        <el-descriptions-item v-for="m in metrics" :key="m.label" :label="m.label">
          {{ m.value }}
        </el-descriptions-item>
      </el-descriptions>
    </el-card>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import TitleArea from '@/components/business/TitleArea.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { getCacheMonitor, clearCache } from '@/api/modules/monitor'

const loading = ref(false)
const cleaning = ref(false)
const raw = ref<any>(null)
const errorMsg = ref('')

const stats = computed(() => {
  const d = raw.value || {}
  return [
    { label: 'Redis 版本', value: d.redis_version ?? '-' },
    { label: '已用内存', value: d.used_memory_human ?? '-' },
    { label: '连接客户端', value: d.connected_clients ?? '-' },
    { label: 'Key 总数', value: d.dbSize ?? '-' },
    { label: '命令处理总量', value: d.total_commands_processed ?? '-' },
    { label: '命中率', value: hitRate.value }
  ]
})

const hitRate = computed(() => {
  const d = raw.value || {}
  const hits = Number(d.keyspace_hits ?? 0)
  const misses = Number(d.keyspace_misses ?? 0)
  const total = hits + misses
  return total > 0 ? `${((hits / total) * 100).toFixed(2)}%` : '-'
})

const metrics = computed(() => {
  const d = raw.value || {}
  return [
    { label: 'redis_version', value: d.redis_version ?? '-' },
    { label: 'used_memory_human', value: d.used_memory_human ?? '-' },
    { label: 'connected_clients', value: d.connected_clients ?? '-' },
    { label: 'dbSize', value: d.dbSize ?? '-' },
    { label: 'total_commands_processed', value: d.total_commands_processed ?? '-' },
    { label: 'keyspace_hits', value: d.keyspace_hits ?? '-' },
    { label: 'keyspace_misses', value: d.keyspace_misses ?? '-' }
  ]
})

async function load() {
  loading.value = true
  errorMsg.value = ''
  try {
    const res: any = await getCacheMonitor()
    const d = res?.data?.data ?? {}
    if (d.error) {
      errorMsg.value = typeof d.error === 'string' ? d.error : '缓存服务异常'
      raw.value = null
    } else {
      raw.value = d
    }
  } catch (e: any) {
    errorMsg.value = e?.response?.data?.msg || e?.message || '缓存监控加载失败'
  } finally {
    loading.value = false
  }
}

async function clean() {
  try {
    cleaning.value = true
    await clearCache()
    ElMessage.success('缓存已清理')
    await load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '清理失败')
  } finally {
    cleaning.value = false
  }
}

onMounted(load)
</script>

<style scoped lang="scss">
.err-alert {
  margin-bottom: 16px;
}
.stat-row {
  margin-bottom: 16px;
}
.stat-card {
  border-radius: var(--kk-radius-sm);
  text-align: center;
}
.stat-label {
  font-size: var(--kk-font-size-body);
  color: var(--el-text-color-regular);
}
.stat-value {
  font-size: var(--kk-font-size-2xl);
  font-weight: 700;
  margin-top: 6px;
}
.section-card {
  border-radius: var(--kk-radius-sm);
}
</style>
