<script setup lang="ts">
/**
 * 进入页（每次启动的第一屏）：单机模式 / 在线模式
 *
 * 不强制登录墙：单机模式点了就能用（不绑定账号、断网可用），在线模式才走登录。
 * 这里不再有"游客"这个概念——两种模式都是完整模式，差别只在数据落在哪、
 * 能不能用云端算力与远程。
 *
 * 每次启动都停在这一页（`userStore.modeChoicePending`），所以下面那张表要把差别
 * 写清楚：用户是拿它当"说明书"看的，不是当装饰。
 */
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useUserStore } from '@/stores/user'
import CloudServiceNoticeDialog from '@/components/business/CloudServiceNoticeDialog.vue'
import RiskDisclosureDialog from '@/components/legal/RiskDisclosureDialog.vue'

const router = useRouter()
const userStore = useUserStore()

/** 只读查看完整风险提示与免责声明（与登录页同一入口、同一份条款正文） */
const riskVisible = ref(false)

/**
 * 选在线模式先弹「云端服务还没部署」：云端运行 / 云端回测 / 托管 / 手机远程
 * 都依赖云端服务器，目前没资金部署，必须把实情说清楚并给出打赏支持的出口。
 * 已经在在线模式且仍有效（恢复上次登录）时不弹，避免每次启动都被拦一道。
 */
const cloudNoticeOpen = ref(false)

/** 两种模式的核心差别（与 §4/§5 能力矩阵同一口径；客户端不设锁、不收费） */
const COMPARISON: Array<{ label: string; standalone: string; online: string }> = [
  { label: '账号', standalone: '不需要，打开即用', online: '需登录（用户名 / 密码）' },
  { label: '本机完整流程', standalone: '全部开放：策略开发 → 回测 → 模拟/实盘 → 复盘 → 导出', online: '同样开放，也走本机引擎' },
  { label: '策略与数据存哪', standalone: '本机文件数据库（.quant-desk）', online: '可存云端，也可只留本机' },
  { label: '策略在哪运行', standalone: '只在本机（本地 Python 引擎）', online: '本机或云端；云端需先把策略转存' },
  { label: '云端算力 / 云端回测', standalone: '不可用（可用本机回测）', online: '暂未部署（经费到位后开放，不收费）' },
  { label: '手机远程监控', standalone: '不可用', online: '暂未部署（同上）' },
  { label: '断网可用', standalone: '完全可用', online: '登录与云端能力不可用，本机仍可用' },
  { label: '数据同步', standalone: '不自动上传', online: '可转存到云端（不自动）' }
]

/**
 * 进单机模式。
 *
 * 已登录/在线态的在线用户点这里**要先确认**：这一步会清 token、切归属、改引擎意图，
 * 属于有后果的原子动作。文档 §4 要求把代价说清楚——本机策略保留、云端策略
 * 不再可见、远程监控失效——不能一键静默把人从在线踢回单机。
 */
async function enterStandalone() {
  // 只要当前是在线模式就要确认——包括"在线但 token 已失效"这一态：那种情况下
  // 归属头仍然指向原账号（文档 §会话失效语义），切单机会清掉 userId，回来时得
  // 重新登录才能认回同一批云端策略。所以不能只看 isLogin。
  if (userStore.isOnline) {
    try {
      await ElMessageBox.confirm(
        '切到单机模式后：本机策略与数据保留；云端策略在单机模式下不再显示；手机远程监控失效。' +
          '重新登录即可回到在线模式（不会自动同步或删除任何数据）。',
        '切到单机模式？',
        { type: 'warning', confirmButtonText: '切到单机', cancelButtonText: '留在在线模式' }
      )
    } catch {
      return // 用户取消：保持在线，什么都不动
    }
  }
  await userStore.refreshModeGuard()
  if (!userStore.switchMode('STANDALONE')) {
    ElMessage.warning(userStore.modeGuardRejection || '请先停止 LIVE 运行实例')
    return
  }
  userStore.confirmModeChoice()
  router.replace('/standalone')
}

function goOnline() {
  // 已经在在线模式且已登录：没必要再让人重登一次，也没必要再弹一遍云端未部署的说明
  if (userStore.isOnline && userStore.isLogin) {
    userStore.confirmModeChoice()
    ElMessage.success('已恢复在线模式（上次登录仍然有效）')
    router.replace(userStore.consumeRedirectPath())
    return
  }
  cloudNoticeOpen.value = true
}

/** 看完说明仍然选择在线模式：先不切模式，登录成功后 setToken 才会落成 ONLINE */
function proceedOnline() {
  cloudNoticeOpen.value = false
  userStore.confirmModeChoice()
  // 登录失败就仍留在原模式，不会出现"模式已切到在线、却没有身份"的空壳态。
  router.push('/login')
}

/** 看完说明回单机模式：与直接点单机卡同一套代价确认 */
function fallbackStandalone() {
  cloudNoticeOpen.value = false
  void enterStandalone()
}
</script>

<template>
  <div class="login-entry">
    <div class="le-card">
      <div class="le-logo">KKQuant</div>
      <p class="le-sub">AI 辅助策略研究 · 个人量化交易桌面端 · 请选择本次要用的模式</p>

      <div class="le-modes">
        <button class="le-mode le-standalone" @click="enterStandalone">
          <span class="le-mode-name">单机模式</span>
          <span class="le-mode-desc">无需登录，断网可用</span>
          <span class="le-mode-points">策略、回测、模拟盘全部在本机；数据只存本机文件</span>
        </button>
        <button class="le-mode le-online" @click="goOnline">
          <span class="le-mode-name">在线模式</span>
          <span class="le-mode-desc">登录后使用云端能力（云端服务筹备部署中）</span>
          <span class="le-mode-points">策略可存云端；本机运行照旧可用；手机远程随云服务一起上线</span>
        </button>
      </div>

      <table class="le-compare">
        <thead>
          <tr>
            <th class="c-label"></th>
            <th class="c-standalone">
              <i class="dot dot-standalone"></i>单机模式
            </th>
            <th class="c-online">
              <i class="dot dot-online"></i>在线模式
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in COMPARISON" :key="row.label">
            <th class="c-label">{{ row.label }}</th>
            <td class="c-standalone">{{ row.standalone }}</td>
            <td class="c-online">{{ row.online }}</td>
          </tr>
        </tbody>
      </table>

      <p class="le-tip">
        两种模式随时可切换：单机模式的数据留在本机，转到在线模式后可以再决定是否同步到云端（不会自动上传）。
        客户端不设锁、不收费；云端运行、云端回测、托管与手机直控云端策略当前还在筹备部署，
        经费到位后开放，届时同样不需要购买或兑换码。
      </p>

      <!-- 这一页是"做选择"的地方，也是实盘能力之前的第一道提醒：风险提示放这里，
           和登录页同一个入口、同一份条款正文，不重复维护第二份文案。 -->
      <div class="le-risk">
        <p class="le-risk-text">
          风险提示：回测与历史收益不代表未来表现；实盘交易存在本金损失风险，是否交易、仓位多少由你自行决策并承担盈亏。
        </p>
        <button type="button" class="le-risk-link" @click="riskVisible = true">
          查看完整《风险提示与免责声明》
        </button>
      </div>
    </div>

    <RiskDisclosureDialog v-model="riskVisible" />

    <CloudServiceNoticeDialog
      v-model="cloudNoticeOpen"
      @continue="proceedOnline"
      @standalone="fallbackStandalone"
    />
  </div>
</template>

<style scoped>
.login-entry {
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 24px;
  overflow-y: auto;
  background: var(--kk-bg-window);
}
.le-card {
  width: 660px;
  padding: 24px 32px 28px;
  border-radius: var(--kk-radius-panel);
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border);
  text-align: center;
  /* 纵向 auto 外边距：放得下时居中，放不下时从顶部开始滚动，不裁掉卡片上沿 */
  margin-block: auto;
  flex: 0 0 auto;
}
.le-logo {
  font-size: var(--kk-font-size-3xl);
  font-weight: 700;
  color: var(--kk-text-primary);
}
.le-sub {
  color: var(--kk-text-muted);
  margin: 8px 0 16px;
  font-size: var(--kk-font-size-body);
}
.le-modes {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.le-mode {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 18px;
  border-radius: var(--kk-radius-card-sm);
  text-align: left;
  cursor: pointer;
}
.le-standalone {
  border: none;
  background: var(--kk-bg-button-primary);
  color: var(--kk-text-on-primary);
}
.le-online {
  border: 1px solid var(--kk-border-control);
  background: transparent;
  color: var(--kk-text-secondary);
}
.le-mode-name {
  font-size: var(--kk-font-size-lg);
  font-weight: 600;
}
.le-mode-desc {
  font-size: var(--kk-font-size-body);
  opacity: 0.9;
}
.le-mode-points {
  font-size: var(--kk-font-size-sm);
  opacity: 0.7;
  line-height: 1.5;
}
.le-compare {
  width: 100%;
  margin-top: 14px;
  border-collapse: collapse;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}
.le-compare th,
.le-compare td {
  padding: 6px 10px;
  text-align: left;
  border-bottom: 1px solid var(--kk-border);
  line-height: 1.5;
}
.le-compare thead th {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-text-primary);
  border-bottom: 1px solid var(--kk-border-control);
}
.le-compare .c-label {
  width: 150px;
  color: var(--kk-text-muted);
  font-weight: 400;
}
.le-compare .c-standalone {
  width: 34%;
}
.le-compare .c-online {
  width: 34%;
}
.dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin-right: 6px;
  vertical-align: middle;
}
.dot-standalone {
  background: var(--kk-bg-button-primary);
}
.dot-online {
  background: var(--kk-text-muted);
}
.le-tip {
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-sm);
  margin-top: 12px;
  line-height: 1.6;
  text-align: left;
}
.le-risk {
  margin-top: 12px;
  padding: 10px 12px;
  border-radius: var(--kk-radius-sm, 8px);
  background: var(--kk-warning-bg);
  text-align: left;
}
.le-risk-text {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  color: color-mix(in srgb, var(--kk-color-warning) 60%, var(--kk-text-primary));
}
.le-risk-link {
  margin-top: 6px;
  padding: 0;
  border: 0;
  background: transparent;
  font: inherit;
  font-size: var(--kk-font-size-sm);
  color: color-mix(in srgb, var(--kk-color-warning) 70%, var(--kk-text-primary));
  text-decoration: underline;
  text-underline-offset: 2px;
  cursor: pointer;
}
.le-risk-link:hover {
  color: var(--kk-text-primary);
}
</style>
