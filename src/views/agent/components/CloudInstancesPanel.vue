<!-- 云端实例会话面板（B3-4-4f）：只读列出本次会话从客户端提交的云端实例，停止动作上抛父层。 -->
<script setup lang="ts">
export interface CloudInstance {
  instanceId: string
  strategyName: string
  at: string
}

defineProps<{
  instances: CloudInstance[]
  stoppingId: string
}>()

const emit = defineEmits<{ (e: 'stop', instanceId: string): void }>()
</script>

<template>
  <section v-if="instances.length" class="cloud-runs">
    <header class="cr-head">
      <b>云端实例（{{ instances.length }}）</b>
      <span class="muted">本页列表只列本机实例；这里只含本次会话从客户端提交的云端实例，历史实例到网页端看。</span>
    </header>
    <ul class="cr-list">
      <li v-for="c in instances" :key="c.instanceId" class="cr-item">
        <div class="cr-main">
          <b>{{ c.strategyName }}</b>
          <span class="cr-id">实例 {{ c.instanceId }}</span>
          <span class="cr-time">提交于 {{ c.at.slice(11, 16) }}</span>
        </div>
        <el-button size="small" :loading="stoppingId === c.instanceId" @click="emit('stop', c.instanceId)">
          停止
        </el-button>
      </li>
    </ul>
  </section>
</template>

<style scoped lang="scss">
.cloud-runs {
  margin-top: 14px;
  padding: 12px 14px;
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-sm);
  background: var(--kk-bg-card);
}

.cr-head {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: baseline;
  margin-bottom: 8px;

  b {
    font-size: var(--kk-font-size-body);
    color: var(--kk-text-primary);
  }

  .muted {
    margin-top: 0;
    flex: 1 1 220px;
  }
}

.cr-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.cr-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 10px;
  border-radius: var(--kk-radius-control);
  background: var(--kk-bg-card-hover);
}

.cr-main {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 12px;
  align-items: baseline;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);

  b {
    font-size: var(--kk-font-size-body);
    color: var(--kk-text-primary);
  }
}

.cr-id,
.cr-time {
  font-variant-numeric: tabular-nums;
}
</style>
