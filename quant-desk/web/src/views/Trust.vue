<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { api, errText } from '../api'

const status = ref<any>(null)
const error = ref('')

async function load() {
  try {
    status.value = await api.trust()
    error.value = ''
  } catch (e: any) {
    error.value = errText(e)
  }
}
onMounted(load)

const levelColors: Record<string, string> = {
  L1: '#6b7280', L2: '#f59e0b', L3: '#10b981', L4: '#6366f1',
}

function pct(curr: number, needed: number): number {
  return Math.min(100, Math.round(curr / needed * 100))
}
</script>

<template>
  <div class="qd-page">
    <div v-if="error" class="qd-card">
      <el-alert type="error" :closable="false" :title="error" />
    </div>

    <div v-if="status" class="qd-card">
      <div class="qd-row">
        <h3 style="margin:0;flex:1">信任阶梯</h3>
        <el-button size="small" @click="load">刷新</el-button>
      </div>
      <div class="trust-level">
        <span class="level-badge" :style="{ background: levelColors[status.current_level] }">
          {{ status.current_level }}
        </span>
        <span class="qd-muted">→ 目标 {{ status.target_level }}</span>
        <span v-if="status.dry_run" class="qd-badge" style="background:#fef3c7;color:#92400e;margin-left:12px">DRY-RUN</span>
      </div>
    </div>

    <div v-if="status" class="qd-grid">
      <div class="qd-stat">
        <div class="label">运行时长</div>
        <div class="value">{{ status.days_elapsed }} 天</div>
        <el-progress :percentage="pct(status.days_elapsed, status.days_needed)" :stroke-width="6" />
        <div class="qd-muted">需 ≥ {{ status.days_needed }} 天</div>
      </div>
      <div class="qd-stat">
        <div class="label">T+5 胜率</div>
        <div class="value">{{ status.win_rate }}%</div>
        <el-progress :percentage="pct(status.win_rate, status.win_rate_needed)" :stroke-width="6" />
        <div class="qd-muted">需 ≥ {{ status.win_rate_needed }}%</div>
      </div>
      <div class="qd-stat">
        <div class="label">结算样本</div>
        <div class="value">{{ status.samples }} 条</div>
        <el-progress :percentage="pct(status.samples, status.samples_needed)" :stroke-width="6" />
        <div class="qd-muted">需 ≥ {{ status.samples_needed }} 条</div>
      </div>
      <div class="qd-stat">
        <div class="label">事故记录</div>
        <div class="value" :style="{ color: status.incidents > 0 ? '#ef4444' : '#10b981' }">
          {{ status.incidents }}
        </div>
        <div class="qd-muted">需 = 0 条</div>
      </div>
    </div>

    <div v-if="status" class="qd-card">
      <h3>护栏指标</h3>
      <el-descriptions :column="2" size="small" border>
        <el-descriptions-item v-for="(v, k) in status.guardrails" :key="String(k)" :label="String(k)">
          <span :style="{ color: v > 0 ? '#ef4444' : '#10b981', fontWeight: 600 }">{{ v }}</span>
        </el-descriptions-item>
      </el-descriptions>
    </div>

    <div v-if="status" class="qd-card">
      <h3>升级评估</h3>
      <div v-if="status.can_upgrade" class="qd-muted">
        ✅ 满足所有升级条件。可引导用户关闭 dry_run 进入 {{ status.target_level }}。
      </div>
      <div v-else>
        <div class="qd-muted" style="margin-bottom:8px">阻碍项：</div>
        <ul>
          <li v-for="b in status.blockers" :key="b" class="qd-muted">• {{ b }}</li>
        </ul>
      </div>
    </div>
  </div>
</template>

<style scoped>
.trust-level { display: flex; align-items: center; gap: 10px; margin-top: 10px; }
.level-badge {
  font-size: 28px; font-weight: 700; color: #fff;
  padding: 4px 16px; border-radius: 8px;
}
.qd-badge { padding: 2px 8px; border-radius: 4px; font-size: 11px; font-weight: 600; }
</style>