<template>
  <div class="login-container">
    <header
      v-if="!isTauri"
      class="login-titlebar"
      data-tauri-drag-region
    >
      <span
        class="tb-title"
        data-tauri-drag-region
      >KKQuant</span>
      <div class="tb-controls">
        <button
          class="tb-btn"
          title="最小化"
          @click="onMinimize"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M5 12h14" />
          </svg>
        </button>
        <button
          class="tb-btn"
          title="最大化"
          @click="onMaximize"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <rect x="5" y="5" width="14" height="14" rx="1" />
          </svg>
        </button>
        <button
          class="tb-btn tb-close"
          title="关闭"
          @click="onClose"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M18 6L6 18M6 6l12 12" />
          </svg>
        </button>
      </div>
    </header>

    <div class="login-body">
      <div class="login-card">
      <h2>KKQuant</h2>
      <el-form :model="form" @submit.prevent="handleLogin">
        <el-form-item>
          <el-input v-model="form.username" placeholder="用户名" prefix-icon="User" />
        </el-form-item>
        <el-form-item>
          <el-input v-model="form.password" type="password" placeholder="密码" prefix-icon="Lock" show-password />
        </el-form-item>
        <el-form-item v-if="captchaEnabled">
          <div class="captcha-row">
            <el-input
              v-model="form.captchaCode"
              placeholder="验证码"
              maxlength="6"
              class="captcha-input"
            />
            <div class="captcha-box" @click="loadCaptcha" title="点击刷新验证码">
              <img
                v-if="captchaImg && !captchaLoading"
                :src="captchaImg"
                class="captcha-img"
                @error="onCaptchaImgError"
              />
              <div v-else-if="captchaLoading" class="captcha-placeholder">
                <el-icon class="is-loading"><Loading /></el-icon>
              </div>
              <div v-else class="captcha-placeholder">
                <el-icon><RefreshRight /></el-icon>
                <span>点击刷新</span>
              </div>
            </div>
          </div>
          <div v-if="captchaError" class="captcha-hint" style="color: var(--el-color-danger)">
            {{ captchaError }}，点击「换一张」重试
          </div>
          <div class="captcha-hint" @click="loadCaptcha">看不清？换一张</div>
        </el-form-item>
        <el-form-item>
          <el-checkbox v-model="form.rememberMe">记住我</el-checkbox>
        </el-form-item>
        <el-button type="primary" :loading="loading" @click="handleLogin" style="width:100%">登录</el-button>
        <!-- div 不能键盘聚焦：Tab 走不到、回车打不开，这里必须是真按钮 -->
        <button v-if="isTauri" type="button" class="server-config-link" @click="openServerDialog">服务器设置</button>
      </el-form>

      <!-- 风险提示：登录页是进入实盘能力前的最后一道提醒，放在卡片内常驻；
           详情走只读弹窗复用首启免责正文，不重复维护第二份条款。 -->
      <div class="login-risk">
        <p class="login-risk-text">
          风险提示：回测与历史收益不代表未来表现；实盘交易存在本金损失风险，是否交易、仓位多少由你自行决策并承担盈亏。
        </p>
        <button type="button" class="login-risk-link" @click="riskVisible = true">
          查看完整《风险提示与免责声明》
        </button>
      </div>

      <!-- 单机模式出口：登录页不是墙。上一版没有这个入口，会话失效后停在登录页就无路可退，
           用户看到的就是"点开就要登录、没有单机模式"。 -->
      <div class="mode-exit">
        <span class="mode-exit-tip">不想登录？</span>
        <button class="mode-exit-link" @click="useStandalone">改用单机模式（无需登录）</button>
      </div>
      <div class="mode-exit-sub">
        <button class="mode-exit-link is-subtle" @click="backToModeEntry">返回模式选择</button>
      </div>
      </div>
    </div>

    <el-dialog v-model="serverDialogVisible" title="服务器设置" width="460px" append-to-body>
      <el-form label-width="90px" @submit.prevent>
        <el-form-item label="网关地址">
          <el-input v-model="serverUrlInput" placeholder="http://localhost:9999" clearable />
        </el-form-item>
        <div class="server-config-tip">
          这里填 KKQuant 自己的账号服务地址，默认 http://localhost:9999（含协议与端口）。
          行情端 8787、交易端 17800 各有自己的设置项，不要填在这里；保存后立即生效，无需重启客户端。
        </div>
      </el-form>
      <template #footer>
        <el-button @click="serverDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="saveServerConfig">保存</el-button>
      </template>
    </el-dialog>

    <RiskDisclosureDialog v-model="riskVisible" />
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Loading, RefreshRight } from '@element-plus/icons-vue'
import { login, getCaptcha, getCaptchaConfig } from '@/api/auth'
import { useUserStore } from '@/stores/user'
import { getApiBaseUrl, setApiBaseUrl, isTauriEnv } from '@/config/server'
import { resolveLoginLanding } from '@/utils/loginLanding'
import { resolveLoginError } from '@/utils/login-error'
import { useWindow } from '@/composables/useWindow'
import RiskDisclosureDialog from '@/components/legal/RiskDisclosureDialog.vue'

const router = useRouter()
const userStore = useUserStore()
const loading = ref(false)
const captchaEnabled = ref(false)
const captchaImg = ref('')
const captchaLoading = ref(false)
const captchaError = ref('')
const isTauri = isTauriEnv()
const serverDialogVisible = ref(false)
const serverUrlInput = ref('')
/** 只读查看完整风险提示与免责声明（与首启门槛分开） */
const riskVisible = ref(false)

const { minimize, maximize, close } = useWindow()

function onMinimize() {
  minimize().catch(() => console.warn('[Login] minimize unavailable in browser mode'))
}
function onMaximize() {
  maximize().catch(() => console.warn('[Login] maximize unavailable in browser mode'))
}
function onClose() {
  close().catch(() => console.warn('[Login] close unavailable in browser mode'))
}
const form = ref({
  username: '',
  password: '',
  captchaCode: '',
  captchaKey: '',
  rememberMe: false
})

function captchaErrText(e: unknown): string {
  const err = e as { response?: { data?: { msg?: string } }; message?: string } | null
  return err?.response?.data?.msg || err?.message || '请求异常'
}

onMounted(async () => {
  try {
    const res: any = await getCaptchaConfig()
    captchaEnabled.value = res.data?.data?.enabled ?? res.data?.enabled ?? true
    if (captchaEnabled.value) await loadCaptcha()
  } catch (e) {
    // 配置读取失败不能当作「不需要验证码」直接隐藏输入框，按开启处理并提示原因
    captchaEnabled.value = true
    captchaError.value = `验证码配置读取失败：${captchaErrText(e)}`
    await loadCaptcha()
  }
})

async function loadCaptcha() {
  if (captchaLoading.value) return
  captchaLoading.value = true
  captchaError.value = ''
  try {
    const res: any = await getCaptcha()
    const payload = res.data?.data ?? res.data ?? {}
    captchaImg.value = payload.captchaImage || payload.img || ''
    form.value.captchaKey = payload.captchaKey || payload.key || ''
  } catch (e) {
    captchaImg.value = ''
    captchaError.value = `验证码加载失败：${captchaErrText(e)}`
  } finally {
    captchaLoading.value = false
  }
}

function onCaptchaImgError() {
  captchaImg.value = ''
}

function openServerDialog() {
  serverUrlInput.value = getApiBaseUrl()
  serverDialogVisible.value = true
}

async function saveServerConfig() {
  try {
    await setApiBaseUrl(serverUrlInput.value)
    serverDialogVisible.value = false
    ElMessage.success(`服务器地址已保存：${getApiBaseUrl()}`)
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message : '保存失败')
  }
}

/**
 * 回模式选择页。
 *
 * 只导航，不动任何状态：从登录页退出去时用户还没做选择，这一步不该顺手清 token
 * 或改模式——选择页上点"单机模式"才是有后果的原子动作（那里有代价确认）。
 */
function backToModeEntry() {
  router.replace('/login-entry').catch(() => {})
}

/**
 * 从登录页直接切到单机模式。
 *
 * 为什么登录页也要有这么个入口：会话失效时守卫会把在线用户送到 /login（文档要求，
 * 不许悄悄降级成单机）。但如果登录页只有登录框，一个只想在本机跑策略的用户就
 * 被锁死了——这跟 D1"单机模式不绑账号"直接冲突。所以这里给一条明路，且保留下
 * 代价确认：本机数据保留、云端策略不再显示、远程监控失效。
 */
async function useStandalone() {
  if (userStore.isLogin || userStore.isOnline) {
    try {
      await ElMessageBox.confirm(
        '切到单机模式后：本机策略与数据保留；云端策略在单机模式下不再显示；手机远程监控失效。' +
          '重新登录即可回到在线模式（不会自动同步或删除任何数据）。',
        '切到单机模式？',
        { type: 'warning', confirmButtonText: '切到单机', cancelButtonText: '留在登录页' }
      )
    } catch {
      return // 取消：留在登录页，什么都不动
    }
  }
  await userStore.refreshModeGuard()
  if (!userStore.switchMode('STANDALONE')) {
    ElMessage.warning(userStore.modeGuardRejection || '请先停止 LIVE 运行实例')
    return
  }
  router.replace('/standalone').catch(() => {})
}

/**
 * 从登录响应里解析**真实生效租户**。
 *
 * 后端 `/auth/login` 的契约是 `tenants[] + activeTenant`（见 AuthSupportService.attachTenantContext），
 * **没有 `tenantId` 这个键**。这里若直接写 `payload.tenantId || 'default'`，取到的永远是 'default'，
 * 之后所有请求都会带 `X-Tenant-Id: default`；网关 TenantPropagationFilter 校验该值必须在该用户
 * 可访问租户集合内，不属于就直接 403 —— 表现为"登录成功提示闪一下，又被踢回登录页"，
 * 而且因为守卫把 403 当成会话失效处理，界面上不会有任何错误提示。
 */
function resolveLoginTenant(payload: any): string {
  const direct = payload?.activeTenant || payload?.tenantId
  if (direct && String(direct).trim()) return String(direct).trim()
  const list = Array.isArray(payload?.tenants) ? payload.tenants : []
  const chosen =
    list.find((t: any) => t?.active) ||
    list.find((t: any) => t?.status === '0') ||
    list[0]
  const code = chosen?.tenantCode || chosen?.tenantId
  return code && String(code).trim() ? String(code).trim() : 'default'
}

/** 登录后回跳目标：深链优先；无深链时按空间类型分流，避免企业账号落到个人工作台 */
function resolveAfterLogin(): string {
  return resolveLoginLanding(userStore.spaceType, userStore.consumeRedirectPath())
}

async function handleLogin() {
  if (!form.value.username || !form.value.password) {
    ElMessage.warning('请输入用户名和密码')
    return
  }
  loading.value = true
  try {
    const res: any = await login(form.value)
    const payload = res.data?.data ?? {}
    if (!payload.token) {
      // 响应体不符合预期时明确报错，不要写入空 token 把界面留在一个"假登录"状态
      throw new Error('登录响应缺少 token，请检查网关返回结构')
    }
    // 先落身份、最后落 token：setToken 会把模式切成 ONLINE 并立刻同步归属头，
    // 如果它在 userId 之前执行，会出现一瞬间"在线模式 + 空账号 id"的归属头，
    // 那一下的本机查询会命中 0 行（工作台像"数据丢了"）。守卫只认 token，
    // 所以 token 放最后不影响跳转判定。
    userStore.setUserInfo({
      userId: payload.userId,
      username: payload.username,
      nickname: payload.nickname,
      tenantId: resolveLoginTenant(payload)
    })
    // 空间类型决定形态：个人/社区进 Agent 工作台，企业进后台菜单
    userStore.setSpaceType(payload?.activeSpace?.spaceType || '')
    userStore.setToken(payload.token)
    // 菜单/权限在守卫里拉，这里不重复请求；失败原因由守卫给出提示
    const target = resolveAfterLogin()
    await router.push(target).catch(() => {})
    // history 改写可能被浏览器节流/受限容器拦掉：路由状态已切、地址栏却仍停在 /login，
    // 刷新还会回到登录页 —— 用户看到的就是"登录成功但没跳转"。这里做一次落地兜底。
    if (location.pathname === '/login' || location.pathname === '/login-entry') {
      location.replace(target)
      return
    }
    // 跳转是否真的落地要复核：守卫可能在拉菜单时把会话踢掉并 next('/login')，
    // 这时 push 会正常 resolve，但人还停在登录页 —— 不能再报"登录成功"掩盖问题。
    const landed = router.currentRoute.value.path
    if (userStore.token && landed !== '/login' && landed !== '/login-entry') {
      ElMessage.success('登录成功')
    } else {
      ElMessage.warning('登录已通过，但进入主页被拦截，请把当前页面地址、账号与控制台报错发给开发排查')
    }
  } catch (e) {
    // 分流：连不上网关 / 地址不是登录接口 / 账号密码错 / 服务端 5xx，四种下一步动作不同
    const view = resolveLoginError(e, getApiBaseUrl())
    ElMessage.error(view.text)
    if (view.hint) ElMessage.warning(view.hint)
    // 网关类问题直接把「服务器设置」摆到面前，不让用户自己在菜单里找
    if (view.kind === 'network' || view.kind === 'endpoint') openServerDialog()
    if (captchaEnabled.value) await loadCaptcha()
  } finally {
    loading.value = false
  }
}
</script>

<style scoped lang="scss">
.server-config-link {
  display: block;
  width: 100%;
  margin-top: 12px;
  padding: 4px 0;
  border: 0;
  background: transparent;
  text-align: center;
  font: inherit;
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);
  cursor: pointer;
  user-select: none;

  &:hover {
    color: var(--el-color-primary);
  }

  &:focus-visible {
    outline: 2px solid var(--el-color-primary);
    outline-offset: 2px;
    border-radius: var(--kk-radius-xs);
  }
}

.server-config-tip {
  margin: 0 0 8px 90px;
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);
  line-height: 1.5;
}

.mode-exit {
  margin-top: 18px;
  padding-top: 14px;
  border-top: 1px solid var(--kk-border-highlight, var(--kk-a-w-080));
  text-align: center;
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);
}

.login-risk {
  margin-top: 16px;
  padding: 10px 12px;
  border-radius: var(--kk-radius-sm, 8px);
  background: var(--kk-warning-bg);
  text-align: left;
}
.login-risk-text {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  color: color-mix(in srgb, var(--kk-color-warning) 60%, var(--kk-text-primary));
}
.login-risk-link {
  margin-top: 6px;
  padding: 0;
  border: 0;
  background: transparent;
  font: inherit;
  font-size: var(--kk-font-size-sm);
  /* 不用 --el-color-primary：深色主题的蓝落在警示底色上对比度太低 */
  color: color-mix(in srgb, var(--kk-color-warning) 70%, var(--kk-text-primary));
  text-decoration: underline;
  text-underline-offset: 2px;
  cursor: pointer;

  &:hover {
    color: var(--kk-text-primary);
  }
}
.mode-exit-tip {
  margin-right: 4px;
}
.mode-exit-link {
  border: none;
  background: transparent;
  padding: 0;
  font-size: var(--kk-font-size-sm);
  /* 深色主题的纯 primary 蓝压在深底上只有 3.4 左右（AA 要 4.5），向正文色提一档 */
  color: color-mix(in srgb, var(--el-color-primary) 65%, var(--kk-text-primary));
  cursor: pointer;
  &:hover { text-decoration: underline; }
}
.mode-exit-sub {
  margin-top: 8px;
  text-align: center;
  .mode-exit-link.is-subtle {
    color: var(--el-text-color-secondary);
  }
}

.login-container {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background: var(--bg-content);
  transition: background-color var(--transition-base);
}

.login-titlebar {
  height: var(--kk-titlebar-h, 40px);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 12px;
  flex-shrink: 0;
  user-select: none;
}

.tb-title {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--text-secondary);
}

.tb-controls {
  display: flex;
  gap: 4px;
}

.tb-btn {
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  border: none;
  background: transparent;
  border-radius: var(--kk-radius-sm, 6px);
  color: var(--text-secondary);
  cursor: pointer;
  transition: all var(--kk-transition-fast, 0.15s);
  svg { width: 14px; height: 14px; }
  &:hover {
    background: var(--kk-bg-hover, var(--kk-a-b-060));
    color: var(--text-primary);
  }
}

.tb-close:hover {
  background: var(--kk-color-danger);
  color: var(--kk-text-primary);
}

.login-body {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 0;
}
.login-card {
  width: 380px;
  padding: 40px;
  background: var(--kk-bg-glass);
  backdrop-filter: var(--kk-backdrop-blur);
  border: 1px solid var(--kk-border-highlight);
  border-radius: var(--radius-xl);
  box-shadow: var(--kk-shadow-glass);
  transition: background-color var(--transition-base), box-shadow var(--transition-base);
  h2 {
    text-align: center;
    margin-bottom: 24px;
    color: var(--text-primary);
    font-size: var(--font-size-2xl);
    font-weight: 700;
    background: linear-gradient(135deg, var(--icon-blue), var(--icon-purple));
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
  }
}
.captcha-row {
  display: flex;
  gap: 8px;
  width: 100%;
  align-items: center;
}
.captcha-input {
  flex: 1;
}
.captcha-box {
  width: 110px;
  height: 40px;
  flex-shrink: 0;
  border: 1px solid var(--border-base);
  border-radius: var(--kk-radius-control);
  background: var(--bg-content);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  overflow: hidden;
  transition: border-color 0.2s, box-shadow 0.2s;
  &:hover {
    border-color: var(--icon-blue);
    box-shadow: 0 0 0 2px var(--kk-a-x5b9bd5-200);
  }
}
.captcha-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.captcha-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  color: var(--text-secondary);
  font-size: var(--kk-font-size-sm);
  .el-icon {
    font-size: var(--kk-font-size-lg);
  }
}
.captcha-hint {
  margin-top: 6px;
  font-size: var(--kk-font-size-sm);
  color: var(--text-secondary);
  cursor: pointer;
  user-select: none;
  text-align: right;
  width: 100%;
  &:hover {
    color: var(--icon-blue);
  }
}
</style>