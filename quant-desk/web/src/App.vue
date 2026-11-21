<script setup lang="ts">
import { onMounted, onUnmounted, ref, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, type Health } from './api'

const route = useRoute()
const router = useRouter()

const health = ref<Health | null>(null)
const loadError = ref('')
let timer: number | undefined

async function refresh() {
  try {
    health.value = await api.health()
    loadError.value = ''
  } catch (e: any) {
    loadError.value = e?.message ?? '无法连接后端'
  }
}

onMounted(() => {
  refresh()
  timer = window.setInterval(refresh, 10000)
})
onUnmounted(() => timer && window.clearInterval(timer))

// Octop 智能体状态
const agentOnline = computed(() => health.value?.market?.online || health.value?.trader?.online)
const agentMood = computed(() => {
  if (!health.value) return { text: '连接中…', color: '#9ca3af' }
  if (health.value.risk?.dry_run) return { text: '模拟训练中', color: '#f59e0b' }
  if (health.value.market?.online && health.value.trader?.online) return { text: '全速交易', color: '#10b981' }
  if (health.value.market?.online) return { text: '仅看盘', color: '#a78bfa' }
  return { text: '待命中', color: '#6b7280' }
})

// 导航分组：以 Agent 能力为中心组织，而非传统功能菜单
const navGroups = [
  {
    title: '对话与思考',
    icon: '🧠',
    items: [
      { path: '/chat', label: 'Octop 对话', icon: '💬', hint: '自然语言驱动一切' },
      { path: '/memory', label: '记忆', icon: '🧩', hint: 'Agent 的长期记忆' },
      { path: '/trust', label: '信任', icon: '🤝', hint: '权限升级阶梯' },
      { path: '/advice', label: '建议台账', icon: '📋', hint: 'AI 建议与采纳记录' },
      { path: '/events', label: '事件流', icon: '📡', hint: '实时感知市场' },
    ],
  },
  {
    title: '交易执行',
    icon: '⚡',
    items: [
      { path: '/dashboard', label: '总览', icon: '📊', hint: '账户与风控全景' },
      { path: '/market', label: '行情', icon: '📈', hint: 'K 线与实时快照' },
      { path: '/trade', label: '交易', icon: '🛒', hint: '下单 / 撤单 / 查单' },
      { path: '/accounts', label: '多账户', icon: '💼', hint: '多账号切换' },
      { path: '/allocation', label: '资金分配', icon: '💰', hint: '仓位管理' },
    ],
  },
  {
    title: '策略研究',
    icon: '🔬',
    items: [
      { path: '/backtest', label: '回测', icon: '🧪', hint: '历史回测验证' },
      { path: '/strategy', label: '策略', icon: '⚙️', hint: '策略配置' },
      { path: '/plaza', label: '策略广场', icon: '🌐', hint: '社区策略' },
    ],
  },
]

// 每个页面的 Octop 智能提示：让每个功能页都有 Agent 陪伴感
const pageHints: Record<string, { title: string; suggestion: string; action: string }> = {
  '/chat': { title: '对话即操作', suggestion: '直接告诉我你想做什么——看盘、下单、复盘、风控，一句话搞定。', action: '试试：帮我看看 600000' },
  '/dashboard': { title: '总览全景', suggestion: '我可以帮你解读账户状态、风控指标和信任等级。', action: '问 Octop：我的账户现在怎么样？' },
  '/market': { title: '行情洞察', suggestion: '想看哪只票的走势？告诉我代码，我帮你拉 K 线并解读。', action: '问 Octop：分析一下 600519' },
  '/trade': { title: '交易执行', suggestion: '不想手动填单？直接对我说「买入 600000 1000 股」，我会走风控后下单。', action: '问 Octop：我要下单' },
  '/backtest': { title: '策略回测', suggestion: '有策略想法？告诉我逻辑，我帮你写回测并分析结果。', action: '问 Octop：帮我回测一个均线策略' },
  '/strategy': { title: '策略管理', suggestion: '需要调整策略参数？告诉我你的想法，我来帮你配置。', action: '问 Octop：优化我的策略' },
  '/plaza': { title: '策略广场', suggestion: '想找什么样的策略？告诉我风格偏好，我帮你筛选。', action: '问 Octop：推荐稳健型策略' },
  '/allocation': { title: '资金分配', suggestion: '仓位怎么调？告诉我目标，我帮你算最优分配。', action: '问 Octop：帮我重新分配仓位' },
  '/advice': { title: '建议台账', suggestion: '想看历史建议的表现？告诉我时间段，我帮你复盘。', action: '问 Octop：复盘我最近的建议' },
  '/accounts': { title: '多账户', suggestion: '多账户管理有疑问？告诉我需求，我帮你统筹。', action: '问 Octop：我的多账户情况' },
  '/memory': { title: 'Agent 记忆', suggestion: '想让我记住什么偏好或规则？直接告诉我。', action: '问 Octop：记住我喜欢做短线' },
  '/trust': { title: '信任阶梯', suggestion: '想了解怎么升级权限？我来解释信任等级的要求。', action: '问 Octop：怎么升到 L3？' },
  '/events': { title: '事件流', suggestion: '关注特定事件？告诉我条件，我帮你监控。', action: '问 Octop：监控我的自选股异动' },
  '/profile': { title: '个人中心', suggestion: '在这里设置你的昵称、Octop 偏好和交易默认值，我会记住。', action: '问 Octop：你能记住我的偏好吗？' },
}

const currentHint = computed(() => {
  return pageHints[route.path] ?? { title: 'Octop 在线', suggestion: '有什么我可以帮你的？', action: '去和 Octop 聊聊' }
})

function goChat() {
  router.push('/chat')
}
</script>

<template>
  <div class="qd-layout">
    <aside class="qd-aside">
      <!-- Octop 智能体身份卡 -->
      <div class="qd-agent-card">
        <div class="qd-agent-avatar">
          <svg viewBox="0 0 64 64" width="44" height="44">
            <defs>
              <linearGradient id="qdOctoGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stop-color="#818cf8" />
                <stop offset="100%" stop-color="#a78bfa" />
              </linearGradient>
              <linearGradient id="qdOctoGradDark" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stop-color="#6366f1" />
                <stop offset="100%" stop-color="#8b5cf6" />
              </linearGradient>
            </defs>
            <ellipse cx="32" cy="24" rx="18" ry="20" fill="url(#qdOctoGradDark)"/>
            <path d="M16 40 C11 49 11 55 18 58 C23 55 21 48 21 42 Z" fill="url(#qdOctoGrad)"/>
            <path d="M24 44 C19 53 21 59 28 60 C33 57 30 50 29 44 Z" fill="url(#qdOctoGrad)"/>
            <path d="M32 46 C27 55 29 61 36 60 C41 57 38 50 37 46 Z" fill="url(#qdOctoGrad)"/>
            <path d="M40 44 C45 53 43 59 36 60 C31 57 34 50 35 44 Z" fill="url(#qdOctoGrad)"/>
            <path d="M48 40 C53 49 53 55 46 58 C41 55 43 48 43 42 Z" fill="url(#qdOctoGrad)"/>
            <ellipse cx="25" cy="22" rx="3.4" ry="4" fill="#fff"/>
            <ellipse cx="39" cy="22" rx="3.4" ry="4" fill="#fff"/>
            <circle cx="25.5" cy="23" r="1.9" fill="#1e1b4b"/>
            <circle cx="39.5" cy="23" r="1.9" fill="#1e1b4b"/>
            <circle cx="24.7" cy="21.8" r="0.75" fill="#fff"/>
            <circle cx="38.7" cy="21.8" r="0.75" fill="#fff"/>
          </svg>
          <span class="qd-agent-pulse" :class="agentOnline ? 'on' : 'off'" />
        </div>
        <div class="qd-agent-info">
          <div class="qd-agent-name">Octop</div>
          <div class="qd-agent-role">首席量化交易员</div>
          <div class="qd-agent-mood" :style="{ color: agentMood.color }">
            <span class="qd-mood-dot" :style="{ background: agentMood.color }" />
            {{ agentMood.text }}
          </div>
        </div>
      </div>

      <!-- 分组导航 -->
      <nav class="qd-nav">
        <div v-for="group in navGroups" :key="group.title" class="qd-nav-group">
          <div class="qd-nav-group-title">
            <span class="qd-nav-group-icon">{{ group.icon }}</span>
            {{ group.title }}
          </div>
          <router-link
            v-for="n in group.items"
            :key="n.path"
            :to="n.path"
            class="qd-nav-item"
          >
            <span class="qd-nav-icon">{{ n.icon }}</span>
            <span class="qd-nav-label">{{ n.label }}</span>
          </router-link>
        </div>
      </nav>

      <!-- 底部：Agent 能力摘要 + 个人中心入口 -->
      <div class="qd-aside-foot">
        <div class="qd-foot-title">Octop 能做什么</div>
        <div class="qd-foot-tags">
          <span>盘前简报</span>
          <span>个股诊断</span>
          <span>智能下单</span>
          <span>盘后复盘</span>
          <span>信号扫描</span>
          <span>风险体检</span>
        </div>
        <div class="qd-foot-muted">对 Octop 说「帮我…」即可</div>
        <router-link to="/profile" class="qd-profile-entry" :class="{ active: route.path === '/profile' }">
          <svg viewBox="0 0 64 64" width="22" height="22">
            <defs>
              <linearGradient id="qdFootOcto" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stop-color="#818cf8" />
                <stop offset="100%" stop-color="#a78bfa" />
              </linearGradient>
            </defs>
            <ellipse cx="32" cy="24" rx="18" ry="20" fill="url(#qdFootOcto)"/>
            <ellipse cx="25" cy="22" rx="3.4" ry="4" fill="#fff"/>
            <ellipse cx="39" cy="22" rx="3.4" ry="4" fill="#fff"/>
            <circle cx="25.5" cy="23" r="1.9" fill="#1e1b4b"/>
            <circle cx="39.5" cy="23" r="1.9" fill="#1e1b4b"/>
          </svg>
          <span>个人中心</span>
          <span class="qd-profile-arrow">›</span>
        </router-link>
      </div>
    </aside>

    <div class="qd-main">
      <header class="qd-header">
        <div class="qd-header-left">
          <span class="qd-header-agent">
            <svg viewBox="0 0 64 64" width="20" height="20">
              <defs>
                <linearGradient id="qdHdrOcto" x1="0%" y1="0%" x2="100%" y2="100%">
                  <stop offset="0%" stop-color="#818cf8" />
                  <stop offset="100%" stop-color="#a78bfa" />
                </linearGradient>
              </defs>
              <ellipse cx="32" cy="24" rx="18" ry="20" fill="url(#qdHdrOcto)"/>
              <ellipse cx="25" cy="22" rx="3.4" ry="4" fill="#fff"/>
              <ellipse cx="39" cy="22" rx="3.4" ry="4" fill="#fff"/>
              <circle cx="25.5" cy="23" r="1.9" fill="#1e1b4b"/>
              <circle cx="39.5" cy="23" r="1.9" fill="#1e1b4b"/>
            </svg>
            {{ agentMood.text }}
          </span>
          <div class="qd-status">
            <span class="qd-dot" :class="health?.market?.online ? 'on' : 'off'" />
            行情 {{ health?.market?.online ? '在线' : '离线' }}
            <span class="qd-dot" :class="health?.trader?.online ? 'on' : 'off'" style="margin-left:14px" />
            交易通道 {{ health?.trader?.online ? '在线' : '离线' }}
            <span v-if="health?.risk?.dry_run" class="qd-badge warn">DRY-RUN</span>
          </div>
        </div>
        <div class="qd-muted qd-mono">{{ health?.market?.base_url }} · API :18788</div>
      </header>

      <el-alert v-if="loadError" type="error" :closable="false" :title="`后端未连接：${loadError}`"
                description="请先启动：python -m uvicorn quant_desk.api.app:app --port 18788" />

      <!-- Octop 页面智能提示：每个功能页都有 Agent 陪伴 -->
      <div v-if="route.path !== '/chat'" class="qd-page-hint">
        <div class="qd-hint-avatar">
          <svg viewBox="0 0 64 64" width="28" height="28">
            <defs>
              <linearGradient id="qdHintOcto" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stop-color="#818cf8" />
                <stop offset="100%" stop-color="#a78bfa" />
              </linearGradient>
            </defs>
            <ellipse cx="32" cy="24" rx="18" ry="20" fill="url(#qdHintOcto)"/>
            <ellipse cx="25" cy="22" rx="3.4" ry="4" fill="#fff"/>
            <ellipse cx="39" cy="22" rx="3.4" ry="4" fill="#fff"/>
            <circle cx="25.5" cy="23" r="1.9" fill="#1e1b4b"/>
            <circle cx="39.5" cy="23" r="1.9" fill="#1e1b4b"/>
          </svg>
        </div>
        <div class="qd-hint-body">
          <div class="qd-hint-title">{{ currentHint.title }}</div>
          <div class="qd-hint-text">{{ currentHint.suggestion }}</div>
        </div>
        <button class="qd-hint-action" @click="goChat">
          <span>{{ currentHint.action }}</span>
          <span class="qd-hint-arrow">→</span>
        </button>
      </div>

      <main class="qd-content">
        <router-view v-slot="{ Component }">
          <component :is="Component" :health="health" />
        </router-view>
      </main>
    </div>
  </div>
</template>

<style scoped>
.qd-layout { display: flex; height: 100vh; overflow: hidden; }

/* ===== 侧边栏：深海风格，以 Agent 为中心 ===== */
.qd-aside {
  width: 230px;
  background: linear-gradient(180deg, #1e1b4b 0%, #0f172a 100%);
  color: #e5e7eb;
  display: flex; flex-direction: column;
  box-shadow: 2px 0 16px rgba(99,102,241,.18);
  overflow: hidden;
}

/* Agent 身份卡 */
.qd-agent-card {
  display: flex; align-items: center; gap: 12px;
  padding: 18px 16px 16px;
  border-bottom: 1px solid rgba(129,140,248,.2);
  background: radial-gradient(ellipse at top, rgba(99,102,241,.15), transparent 70%);
  flex-shrink: 0;
}
.qd-agent-avatar { position: relative; flex-shrink: 0; }
.qd-agent-avatar svg { filter: drop-shadow(0 2px 6px rgba(99,102,241,.5)); }
.qd-agent-pulse {
  position: absolute; right: -2px; bottom: -2px;
  width: 12px; height: 12px; border-radius: 50%;
  border: 2px solid #1e1b4b;
}
.qd-agent-pulse.on {
  background: #10b981;
  box-shadow: 0 0 8px rgba(16,185,129,.7);
  animation: pulse 2s infinite;
}
.qd-agent-pulse.off { background: #6b7280; }
@keyframes pulse {
  0%, 100% { box-shadow: 0 0 6px rgba(16,185,129,.6); }
  50% { box-shadow: 0 0 12px rgba(16,185,129,.9); }
}
.qd-agent-info { min-width: 0; }
.qd-agent-name {
  font-size: 16px; font-weight: 700;
  background: linear-gradient(135deg, #a5b4fc, #c4b5fd);
  -webkit-background-clip: text; background-clip: text; color: transparent;
}
.qd-agent-role { font-size: 11px; color: #9ca3af; margin-top: 1px; }
.qd-agent-mood {
  font-size: 12px; margin-top: 4px;
  display: flex; align-items: center; gap: 5px;
}
.qd-mood-dot { width: 6px; height: 6px; border-radius: 50%; }

/* 导航分组 */
.qd-nav { flex: 1; padding: 12px 8px; overflow-y: auto; }
.qd-nav-group { margin-bottom: 16px; }
.qd-nav-group-title {
  display: flex; align-items: center; gap: 6px;
  font-size: 11px; font-weight: 600;
  color: #6b7280; text-transform: uppercase; letter-spacing: .8px;
  padding: 8px 10px 6px;
}
.qd-nav-group-icon { font-size: 13px; }
.qd-nav-item {
  display: flex; align-items: center; gap: 10px;
  padding: 9px 12px; margin: 2px 0;
  color: #9ca3af; text-decoration: none; font-size: 13.5px;
  border-radius: 8px;
  border-left: 3px solid transparent;
  transition: all .2s ease;
}
.qd-nav-item:hover {
  color: #c7d2fe; background: rgba(99,102,241,.12);
  transform: translateX(2px);
}
.qd-nav-item.router-link-active {
  color: #fff; background: rgba(99,102,241,.22);
  border-left-color: #a78bfa;
  box-shadow: inset 0 0 14px rgba(139,92,246,.2);
}
.qd-nav-icon { font-size: 15px; width: 18px; text-align: center; }
.qd-nav-label { flex: 1; }

/* 底部能力标签 */
.qd-aside-foot {
  padding: 14px 14px 16px;
  border-top: 1px solid rgba(129,140,248,.15);
  background: rgba(15,23,42,.5);
  flex-shrink: 0;
}
.qd-foot-title { font-size: 11px; color: #6b7280; margin-bottom: 8px; font-weight: 600; }
.qd-foot-tags { display: flex; flex-wrap: wrap; gap: 5px; }
.qd-foot-tags span {
  font-size: 10.5px; padding: 3px 8px;
  background: rgba(99,102,241,.18); color: #a5b4fc;
  border-radius: 10px; border: 1px solid rgba(129,140,248,.25);
}
.qd-foot-muted { font-size: 10.5px; color: #6b7280; margin-top: 8px; font-style: italic; }

/* 个人中心底部入口 */
.qd-profile-entry {
  display: flex; align-items: center; gap: 8px;
  margin-top: 12px; padding: 9px 12px;
  background: rgba(99,102,241,.12);
  border: 1px solid rgba(129,140,248,.25);
  border-radius: 8px;
  text-decoration: none; color: #c7d2fe;
  font-size: 13px; font-weight: 500;
  transition: all .2s;
}
.qd-profile-entry:hover {
  background: rgba(99,102,241,.22);
  border-color: rgba(167,139,250,.5);
  color: #fff;
}
.qd-profile-entry.active {
  background: rgba(99,102,241,.3);
  border-color: #a78bfa;
  color: #fff;
  box-shadow: inset 0 0 10px rgba(139,92,246,.25);
}
.qd-profile-arrow { margin-left: auto; font-size: 16px; color: #818cf8; }

/* ===== 主区域 ===== */
.qd-main { flex: 1; display: flex; flex-direction: column; min-width: 0; }
.qd-header {
  display: flex; justify-content: space-between; align-items: center;
  padding: 10px 18px;
  background: linear-gradient(135deg, #0f172a, #1e293b);
  color: #e5e7eb;
  border-bottom: 1px solid rgba(129,140,248,.2);
}
.qd-header-left { display: flex; align-items: center; gap: 20px; }
.qd-header-agent {
  display: flex; align-items: center; gap: 7px;
  font-size: 13px; color: #a5b4fc; font-weight: 500;
}
.qd-header .qd-muted { color: #9ca3af; }
.qd-status { display: flex; align-items: center; font-size: 13px; }
.qd-dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; margin-right: 6px; }
.qd-dot.on { background: #10b981; box-shadow: 0 0 6px rgba(16,185,129,.6); }
.qd-dot.off { background: #ef4444; }
.qd-badge {
  margin-left: 12px; padding: 2px 8px; border-radius: 4px;
  font-size: 11px; font-weight: 600;
}
.qd-badge.warn { background: #fef3c7; color: #92400e; }

/* Octop 页面智能提示条 */
.qd-page-hint {
  display: flex; align-items: center; gap: 14px;
  margin: 14px 18px 0; padding: 14px 18px;
  background: linear-gradient(135deg, rgba(99,102,241,.08), rgba(139,92,246,.05));
  border: 1px solid rgba(99,102,241,.2);
  border-radius: 12px;
  position: relative;
  overflow: hidden;
}
.qd-page-hint::before {
  content: '';
  position: absolute; left: 0; top: 0; bottom: 0;
  width: 3px;
  background: linear-gradient(180deg, #6366f1, #a78bfa);
}
.qd-hint-avatar {
  flex-shrink: 0;
  width: 40px; height: 40px;
  display: flex; align-items: center; justify-content: center;
  background: rgba(99,102,241,.1);
  border-radius: 50%;
}
.qd-hint-body { flex: 1; min-width: 0; }
.qd-hint-title {
  font-size: 13px; font-weight: 600;
  color: #4f46e5; margin-bottom: 2px;
}
.qd-hint-text {
  font-size: 12.5px; color: #6b7280; line-height: 1.5;
}
.qd-hint-action {
  flex-shrink: 0;
  display: flex; align-items: center; gap: 6px;
  padding: 8px 16px;
  background: linear-gradient(135deg, #6366f1, #8b5cf6);
  color: #fff; border: none; border-radius: 8px;
  font-size: 12.5px; font-weight: 500; cursor: pointer;
  transition: all .2s;
  box-shadow: 0 2px 8px rgba(99,102,241,.3);
}
.qd-hint-action:hover {
  transform: translateY(-1px);
  box-shadow: 0 4px 12px rgba(99,102,241,.45);
}
.qd-hint-arrow { transition: transform .2s; }
.qd-hint-action:hover .qd-hint-arrow { transform: translateX(3px); }

.qd-content { flex: 1; overflow: auto; }

/* 滚动条美化 */
.qd-nav::-webkit-scrollbar { width: 5px; }
.qd-nav::-webkit-scrollbar-track { background: transparent; }
.qd-nav::-webkit-scrollbar-thumb { background: rgba(129,140,248,.3); border-radius: 3px; }
</style>
