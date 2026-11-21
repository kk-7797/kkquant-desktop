<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { api, type Health } from '../api'

const props = defineProps<{ health: Health | null }>()
const sessions = ref<any[]>([])
const risk = ref<any>(null)
const trust = ref<any>(null)
const adviceStats = ref<any>(null)
const recentAlerts = ref<any[]>([])

watch(() => props.health, (h) => {
  sessions.value = h?.trader?.sessions ?? []
  risk.value = h?.risk ?? null
}, { immediate: true, deep: true })

async function reload() {
  try {
    const [r, t, s, a] = await Promise.all([
      api.risk(), api.trust(), api.adviceStats('week'), api.alertsList(),
    ])
    risk.value = r
    trust.value = t
    adviceStats.value = s
    recentAlerts.value = (a.items ?? []).slice(0, 5)
  } catch { /* 后端可能未完全启动 */ }
}
onMounted(() => reload())

const levelColors: Record<string, string> = {
  L1: '#6b7280', L2: '#f59e0b', L3: '#10b981', L4: '#6366f1',
}
</script>

<template>
  <div class="qd-page">
    <div class="qd-grid">
      <div class="qd-stat">
        <div class="label">行情网关（FQGate）</div>
        <div class="value" :style="{ color: props.health?.market?.online ? '#10b981' : '#ef4444' }">
          {{ props.health?.market?.online ? '在线' : '离线' }}
        </div>
        <div class="qd-muted qd-mono">{{ props.health?.market?.base_url || '-' }}</div>
      </div>
      <div class="qd-stat">
        <div class="label">交易通道</div>
        <div class="value" :style="{ color: props.health?.trader?.online ? '#10b981' : '#ef4444' }">
          {{ props.health?.trader?.online ? '在线' : '离线' }}
        </div>
        <div class="qd-muted">{{ sessions.length }} 个会话</div>
      </div>
      <div class="qd-stat">
        <div class="label">风控模式</div>
        <div class="value" :style="{ color: risk?.dry_run ? '#f59e0b' : '#10b981' }">
          {{ risk?.dry_run ? 'DRY-RUN' : '实盘' }}
        </div>
        <div class="qd-muted">dry_run 开启时只审计不下单</div>
      </div>
      <div class="qd-stat">
        <div class="label">信任等级</div>
        <div class="value" :style="{ color: levelColors[trust?.current_level] || '#9ca3af' }">
          {{ trust?.current_level || '—' }}
        </div>
        <div class="qd-muted">→ 目标 {{ trust?.target_level || '—' }}</div>
      </div>
    </div>

    <div v-if="adviceStats" class="qd-grid">
      <div class="qd-stat">
        <div class="label">本周建议</div>
        <div class="value">{{ adviceStats.total }}</div>
        <div class="qd-muted">采纳 {{ adviceStats.accepted }} · 拒绝 {{ adviceStats.rejected }}</div>
      </div>
      <div class="qd-stat">
        <div class="label">采纳率</div>
        <div class="value">{{ adviceStats.accept_rate }}%</div>
      </div>
      <div class="qd-stat">
        <div class="label">T+5 胜率</div>
        <div class="value">{{ adviceStats.win_rate }}%</div>
        <div class="qd-muted">已结算 {{ adviceStats.settled }} 条</div>
      </div>
      <div class="qd-stat">
        <div class="label">平均收益</div>
        <div class="value" :style="{ color: (adviceStats.avg_pnl_pct ?? 0) >= 0 ? '#ef4444' : '#10b981' }">
          {{ adviceStats.avg_pnl_pct }}%
        </div>
      </div>
    </div>

    <div v-if="trust" class="qd-card">
      <h3>信任阶梯进度</h3>
      <el-descriptions :column="2" size="small" border>
        <el-descriptions-item label="当前等级">
          <span :style="{ color: levelColors[trust.current_level], fontWeight: 600 }">
            {{ trust.current_level }}
          </span>
        </el-descriptions-item>
        <el-descriptions-item label="目标等级">{{ trust.target_level }}</el-descriptions-item>
        <el-descriptions-item label="运行时长">
          {{ trust.days_elapsed }} / {{ trust.days_needed }} 天
        </el-descriptions-item>
        <el-descriptions-item label="T+5 胜率">
          {{ trust.win_rate }}% / 需 {{ trust.win_rate_needed }}%
        </el-descriptions-item>
        <el-descriptions-item label="结算样本">
          {{ trust.samples }} / 需 {{ trust.samples_needed }} 条
        </el-descriptions-item>
        <el-descriptions-item label="事故记录">{{ trust.incidents }}</el-descriptions-item>
      </el-descriptions>
      <div v-if="trust.can_upgrade" class="qd-muted" style="margin-top:8px;color:#10b981">
        ✅ 满足升级条件，可引导用户进入 {{ trust.target_level }}
      </div>
      <div v-else-if="trust.blockers?.length" class="qd-muted" style="margin-top:8px">
        阻碍：{{ trust.blockers.join('；') }}
      </div>
    </div>

    <div class="qd-card">
      <h3>交易通道会话</h3>
      <el-table :data="sessions" size="small" empty-text="没有交易通道在线">
        <el-table-column prop="label" label="名称" />
        <el-table-column prop="account_name" label="账户" />
        <el-table-column prop="device_id" label="设备 ID" />
        <el-table-column prop="connected_secs" label="已连接(秒)" width="110" />
      </el-table>
      <div v-if="!sessions.length" class="qd-muted" style="margin-top:10px">
        使用 guling 通道时需启动 guling-trader，并在其 config.json 中设置
        <code>ws_endpoint = "127.0.0.1:18788"</code>，即可自动完成本机配对。
      </div>
    </div>

    <div class="qd-card">
      <h3>风控闸门</h3>
      <el-descriptions :column="2" size="small" border>
        <el-descriptions-item label="dry_run">{{ risk?.dry_run }}</el-descriptions-item>
        <el-descriptions-item label="标的白名单">
          {{ risk?.allowed_symbols?.join(', ') || '不限' }}
        </el-descriptions-item>
        <el-descriptions-item label="单笔金额上限">
          {{ risk?.max_order_value ?? '不限' }}
        </el-descriptions-item>
        <el-descriptions-item label="单笔数量上限">{{ risk?.max_qty ?? '不限' }}</el-descriptions-item>
        <el-descriptions-item label="日内累计上限">{{ risk?.daily_cap ?? '不限' }}</el-descriptions-item>
        <el-descriptions-item label="当日已成交笔数">{{ risk?.orders ?? 0 }}</el-descriptions-item>
      </el-descriptions>
    </div>

    <div v-if="recentAlerts.length" class="qd-card">
      <h3>最近告警</h3>
      <el-table :data="recentAlerts" size="small">
        <el-table-column prop="level" label="级别" width="60" />
        <el-table-column prop="message" label="内容" />
        <el-table-column prop="triggered_at" label="时间" width="180" />
      </el-table>
    </div>
  </div>
</template>
