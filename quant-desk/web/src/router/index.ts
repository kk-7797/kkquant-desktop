import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/', redirect: '/chat' },
  { path: '/chat', component: () => import('../views/Chat.vue'), meta: { title: 'Octop 对话' } },
  { path: '/dashboard', component: () => import('../views/Dashboard.vue'), meta: { title: '总览' } },
  { path: '/market', component: () => import('../views/Market.vue'), meta: { title: '行情' } },
  { path: '/trade', component: () => import('../views/Trade.vue'), meta: { title: '交易' } },
  { path: '/backtest', component: () => import('../views/Backtest.vue'), meta: { title: '回测' } },
  { path: '/strategy', component: () => import('../views/Strategy.vue'), meta: { title: '策略' } },
  { path: '/plaza', component: () => import('../views/Plaza.vue'), meta: { title: '策略广场' } },
  { path: '/allocation', component: () => import('../views/Allocation.vue'), meta: { title: '资金分配' } },
  { path: '/advice', component: () => import('../views/Advice.vue'), meta: { title: '建议台账' } },
  { path: '/accounts', component: () => import('../views/Accounts.vue'), meta: { title: '多账户' } },
  { path: '/memory', component: () => import('../views/Memory.vue'), meta: { title: '记忆' } },
  { path: '/trust', component: () => import('../views/Trust.vue'), meta: { title: '信任' } },
  { path: '/events', component: () => import('../views/Events.vue'), meta: { title: '事件流' } },
  { path: '/profile', component: () => import('../views/Profile.vue'), meta: { title: '个人中心' } },
]

export default createRouter({
  history: createWebHistory(),
  routes,
})
