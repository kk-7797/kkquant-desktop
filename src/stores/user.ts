import { defineStore } from 'pinia'
import { getUserMenu, getUserPerms } from '@/api/auth'
import { reportMarketIdentity } from '@/api/modules/local'
import { secureStorage } from '@/utils/storage'
import { setOwnerContext } from '@/config/ownerContext'
import { invoke, isTauri } from '@/composables/useTauri'
import type { SysMenu } from '@/router/dynamic'
import { clearStrategyNameCache } from '@/utils/strategy-name'

/**
 * 会话模式（会话级属性，两态）：
 * - `STANDALONE` 单机模式：不绑定账号、不起云侧请求、全部在本机运行
 * - `ONLINE`     在线模式：已登录，可用云端存储 / 云端算力 / 托管 / 远程
 *
 * 注意：**运行位置不是模式**。`local | cloud` 是策略级属性（`runTarget`），
 * 单机模式恒为本地；在线模式两种都可以（"单机 + 云端运行"是无意义组合）。
 * 企业态是空间维度（`spaceType`），不是第三种会话模式。
 */
export type SessionMode = 'STANDALONE' | 'ONLINE'

/** 旧值 → 新值（PA-02 起用 GUEST/SIGNED_IN，本轮改名，双读一版后只留新值） */
const LEGACY_SESSION_MODES: Record<string, SessionMode> = {
  GUEST: 'STANDALONE',
  SIGNED_IN: 'ONLINE',
}

/** 空间类型（与后端 SpaceContextHolder 常量一致）：个人 / 社区 / 企业 */
type SpaceType = 'PERSONAL' | 'COMMUNITY' | 'ENTERPRISE' | ''

interface UserInfo {
  userId: string
  username: string
  nickname: string
  tenantId: string
}

/** 本机模式切换守卫快照（由 /api/runtime/providers 刷新，AC-12） */
interface ModeGuardState {
  canSwitchToStandalone: boolean
  liveRunCount: number
  unconfirmedOrderCount: number
  reason: string
}

/**
 * 读取会话模式：兼容旧值，并把结果写回新值。
 *
 * 三个坑：
 * 1. 老用户存的 `GUEST` / `SIGNED_IN` 必须映射过来，否则升级后模式"丢"（表现为
 *    要么被当成在线、要么被当成单机，两种都会丢数据归属）。
 * 2. 早于 PA-02 的安装只存了 token、没存过 `session_mode`。此时**不能**当单机模式：
 *    界面是单机态却攥着一个能联网的 token，零出网口径（T21）当场就红。按 ONLINE 处理。
 * 3. 反过来，"在线模式但 token 已清"（`expireLogin()` 之后、或用户退出登录还没选模式）
 *    必须**保持 ONLINE**。不能因为没 token 就当成没存过模式——那等于重启后又把
 *    用户悄悄降级成单机，上一轮刚修掉的语义会被启动这一下抹掉。
 */
function readSessionMode(): SessionMode {
  const raw = String(secureStorage.get('session_mode') || '').toUpperCase()
  const valid = (value: string): value is SessionMode =>
    value === 'STANDALONE' || value === 'ONLINE'
  const fallback: SessionMode = secureStorage.get('token') ? 'ONLINE' : 'STANDALONE'
  const mode: SessionMode = valid(raw) ? raw : (LEGACY_SESSION_MODES[raw] ?? fallback)
  if (raw !== mode) secureStorage.set('session_mode', mode)
  return mode
}

/** 标记"同一个窗口实例"：应用冷启动时 window.name 为空，页面重载时保留 */
const RUN_WINDOW_NAME = 'kk-run-instance'

/**
 * 本次运行是否还要先选模式。
 *
 * 判定靠 window.name：WebView 新建窗口（= 应用冷启动）时为空，页面被重载时保留。
 *  - 冷启动（**从未选过模式**，首次安装）→ 先选一次；
 *  - 冷启动但本机已存过 `session_mode` → 直接进上次那个模式，不再拦（2026-11-17 口径）：
 *    用户已经把"每次打开先选一次"当成打扰，模式是可以随时主动切换的设置项，不是每次
 *    启动的必答题；
 *  - 重载（history 兜底、页面刷新）→ 沿用本窗口里已做的选择，不把用户刚点过的卡
 *    当成"没选过"（"点一下左侧菜单被弹回选择页"的直接原因）。
 *
 * 不能只用 `performance.navigation.type === 'reload'`：`location.replace()` 造成的重载
 * 在 WebView2 里被算作 navigate，刚选完模式的人会被再打回入口页（真机实测）。
 */
function hasStoredSessionMode(): boolean {
  const raw = String(secureStorage.get('session_mode') || '').toUpperCase()
  return raw === 'STANDALONE' || raw === 'ONLINE'
}

function readModeChoicePending(): boolean {
  // 已经选过（无论单机还是在线）就不再拦启动：上次的模式就是默认落点
  if (hasStoredSessionMode()) return false
  try {
    if (window.name === RUN_WINDOW_NAME && sessionStorage.getItem('kk.modeChoiceConfirmed') === '1') {
      return false
    }
  } catch {
    /* 取不到就按"还没选"处理 */
  }
  return true
}

/** 模块初始化时登记窗口实例：重载后 window.name 仍在 → 说明这不是冷启动 */
try {
  if (!window.name) window.name = RUN_WINDOW_NAME
} catch {
  /* 隐私模式不可写：忽略，最坏情况是重载后要再选一次 */
}

/**
 * 告诉桌面运行时"本机引擎该不该常驻"。
 * 单机模式必起；在线模式默认不起（全云运行、关机也在跑），用户在本机跑策略时按需拉起。
 * 失败静默：引擎起不来是运行时的事，不该让模式切换本身报错卡住界面。
 */
function syncEngineIntent(mode: SessionMode): void {
  if (!isTauri()) return
  // Promise.resolve 包一层：测试里 invoke 可能被 mock 成同步 undefined，
  // 直接 .catch 会抛 TypeError，把"模式切换"这种本地动作变成失败。
  try {
    void Promise.resolve(invoke('configure_local_runtime', { enabled: mode === 'STANDALONE' }))
      .catch(() => {})
  } catch {
    /* 非 Tauri 环境 / 命令未注册：静默 */
  }
}

export const useUserStore = defineStore('user', {
  state: () => ({
    token: secureStorage.get('token') || '',
    userId: secureStorage.get('user_id') || '',
    username: secureStorage.get('username') || '',
    nickname: secureStorage.get('nickname') || '',
    tenantId: secureStorage.get('tenant_id') || 'default',
    permissions: [] as string[],
    menuTree: [] as SysMenu[],
    menuLoaded: false,
    // 登录前被拦截的深链目标，登录成功后回跳，避免冷直达落到首页
    redirectPath: '' as string,
    // 会话两态：STANDALONE（单机，无账号）/ ONLINE（在线，已登录接云侧）
    sessionMode: readSessionMode(),
    // 守卫默认放行：只有明确探测到 LIVE 实例/未确认资金动作才拒绝切换。
    // 探测不到本机引擎时保持上次结果，不擅自放行新的 LIVE 实例。
    modeGuard: {
      canSwitchToStandalone: true,
      liveRunCount: 0,
      unconfirmedOrderCount: 0,
      reason: '',
    } as ModeGuardState,
    modeGuardRejection: '',
    /**
     * 本次启动是否还没选过模式。
     *
     * 产品裁决（2026-11-16 真机反馈）：**每次打开客户端都先停在模式选择页**，
     * 即使上次是在线模式且 token 还有效——否则用户看到的永远是上次那个壳，
     * 两个模式的差别被藏起来了。用户点任一张卡（`confirmModeChoice`）之后本次运行
     * 就不再拦。
     *
     * 取值除了内存态还看一份 sessionStorage（`kk.modeChoiceConfirmed`）：打包态里
     * 页面可能被整页重载（受限容器 history 兜底、用户按刷新），内存态会丢；若只认
     * 内存，"刚选完模式"就成了"没选过"，点一下左侧菜单就被弹回入口页（真机事故）。
     * sessionStorage 活到本次 WebView 会话结束，应用重启即清空，仍然守住"每次启动先选"。
     */
    modeChoicePending: readModeChoicePending(),
    /** 当前活动空间类型：个人(PERSONAL)/社区(COMMUNITY)进 Agent 工作台，企业(ENTERPRISE)进后台 */
    spaceType: (secureStorage.get('space_type') as SpaceType) || ''
  }),
  getters: {
    /** 有 token = 已登录。**不要**用它判定模式（token 过期时仍是"在线（受限）"） */
    isLogin: (state) => !!state.token,
    isStandalone: (state) => state.sessionMode === 'STANDALONE',
    isOnline: (state) => state.sessionMode === 'ONLINE',
    /**
     * @deprecated 旧名（游客态）。改用 `isStandalone`；保留一版只为灰度期里的旧调用点。
     */
    isGuest: (state) => state.sessionMode === 'STANDALONE',
    /**
     * 个人端形态：个人 / 社区空间，以及**没有选中任何空间**的账号。
     *
     * 本项目是个人客户端：登录响应里 `activeSpace` 为空时（如只有个人空间的账号，
     * 或后端还没下发空间列表），不能退成企业形态——那会得到「个人工作台内容 +
     * 企业图标活动栏 + 企业侧栏」的混搭壳：侧栏点进去全是 404（`暂无子菜单`、
     * `页面不存在`），看上去就是"有些页面没有 / 一片空白"。所以默认按个人端走，
     * 只有显式拿到 ENTERPRISE 空间才进企业后台形态。
     */
    isPersonalMode: (state) => state.spaceType !== 'ENTERPRISE'
  },
  actions: {
    /** 本次运行已在模式选择页做过选择（点过任一张卡），之后的导航不再回入口 */
    confirmModeChoice() {
      this.modeChoicePending = false
      // 页面被整页重载（history 兜底、用户刷新）时内存态会丢，于是"刚选过模式"会被判成
      // "还没选"，直接被弹回入口页。这里额外落两处标记：sessionStorage 记录"已选"，
      // window.name 记录"同一个窗口实例"。两者都在应用冷启动时失效（新窗口 name 为空），
      // 仍然满足"每次启动先选模式"。
      try {
        window.name = RUN_WINDOW_NAME
        sessionStorage.setItem('kk.modeChoiceConfirmed', '1')
      } catch {
        /* 隐私模式不可写：忽略，最坏情况是重载后要再选一次 */
      }
    },
    setToken(token: string) {
      this.token = token
      this.sessionMode = 'ONLINE'
      secureStorage.set('token', token)
      secureStorage.set('session_mode', 'ONLINE')
      this.syncOwnerContext()
      syncEngineIntent('ONLINE')
    },
    /**
     * 切换会话模式（原子）：模式 + 归属上下文 + 引擎意图 + 旧 token 清理，一次落定。
     *
     * 为什么必须原子：分两步写（先改模式再清 token）会出现中间态——界面已是单机模式、
     * token 却还在，此时任何一次本机请求都可能带着账号身份，也可能被某个页面当成
     * 在线态去调云侧接口。
     *
     * `ONLINE` 只是"进入在线模式"，登录成功后 `setToken` 才真正完成身份切换。
     */
    /** 刷新本机模式切换守卫；失败时保持上次结果（不擅自放行）。 */
    async refreshModeGuard() {
      try {
        const { localJson } = await import('@/api/modules/local/http')
        const body = await localJson<{
          mode_guard?: {
            can_switch_to_standalone?: boolean
            live_run_count?: number
            unconfirmed_order_count?: number
            reason?: string
          }
        }>('/api/runtime/providers')
        const g = body?.mode_guard
        if (g) {
          this.modeGuard = {
            canSwitchToStandalone: g.can_switch_to_standalone !== false,
            liveRunCount: Number(g.live_run_count || 0),
            unconfirmedOrderCount: Number(g.unconfirmed_order_count || 0),
            reason: String(g.reason || ''),
          }
        }
      } catch {
        // 本机引擎未起：保持上次结果，不擅自放行新的 LIVE 实例
      }
    },
    switchMode(next: SessionMode): boolean {
      if (this.sessionMode === 'ONLINE' && next === 'STANDALONE'
          && !this.modeGuard.canSwitchToStandalone) {
        this.modeGuardRejection =
          this.modeGuard.reason || '请先停止 LIVE 运行实例并确认资金动作'
        return false
      }
      this.modeGuardRejection = ''
      if (next === 'STANDALONE') {
        this.token = ''
        this.userId = ''
        this.username = ''
        this.nickname = ''
        this.permissions = []
        this.menuTree = []
        this.menuLoaded = false
        this.spaceType = ''
        // 租户也要回到默认：useQuantStream 的跨租户事件判定直接读落盘的
        // kk_tenant_id，残留旧租户会把新会话的正常事件误判成"跨租户"丢掉；
        // 设置页也会显示上一个账号的租户。与 token 一起原子清理，别留半套身份。
        this.tenantId = 'default'
        secureStorage.remove('token')
        secureStorage.remove('user_id')
        secureStorage.remove('username')
        secureStorage.remove('nickname')
        secureStorage.remove('space_type')
        secureStorage.remove('tenant_id')
        // 策略名称缓存按账号共享同一份 localStorage：退出登录必须清，避免把上一个账号的名称带过来
        clearStrategyNameCache()
      }
      this.sessionMode = next
      secureStorage.set('session_mode', next)
      this.syncOwnerContext()
      syncEngineIntent(next)
      return true
    },
    /** @deprecated 用 `switchMode`；保留一版兼容旧调用（旧值自动映射） */
    setSessionMode(mode: SessionMode | 'GUEST' | 'SIGNED_IN') {
      const next: SessionMode =
        mode === 'GUEST' ? 'STANDALONE' : mode === 'SIGNED_IN' ? 'ONLINE' : mode
      this.switchMode(next)
    },
    /**
     * 把当前模式翻译成本机库归属并写入（唯一写入口）。
     * 在线模式带账号 id；单机模式恒为空——否则退出登录后本机数据会串到账号行。
     */
    syncOwnerContext() {
      setOwnerContext(this.isOnline ? 'ACCOUNT' : 'STANDALONE', this.isOnline ? this.userId : '')
    },
    setUserInfo(info: UserInfo) {
      this.userId = String(info.userId || '')
      this.username = info.username || ''
      this.nickname = info.nickname || ''
      this.tenantId = info.tenantId || 'default'
      secureStorage.set('user_id', this.userId)
      secureStorage.set('username', this.username)
      secureStorage.set('nickname', this.nickname)
      secureStorage.set('tenant_id', this.tenantId)
      this.syncOwnerContext()
      this.reportAccountToEngine()
    },
    /**
     * 把登录账号告诉本机引擎，否则 kkdate 用量页只认得出「Python 脚本」。
     *
     * 只登记、不认证：账号在 kkdate 侧标为「自报」。单机模式没有账号，跳过；
     * 失败静默——上报账号掉了不该影响登录本身。
     */
    reportAccountToEngine() {
      const account = this.username.trim()
      if (!account || !this.isOnline) return
      // 登录流程是「先落身份、最后落 token」：等这一刻的微任务再报，免得把还没拿到
      // 令牌的会话当成在用账号；没令牌就不报（单机/未登录态一律不出网）。
      void Promise.resolve()
        .then(() => (this.isLogin ? reportMarketIdentity(account) : undefined))
        .catch(() => undefined)
    },
    setPermissions(perms: string[]) {
      this.permissions = perms
    },
    setSpaceType(type: string) {
      const upper = String(type || '').toUpperCase()
      this.spaceType = (upper === 'PERSONAL' || upper === 'COMMUNITY' || upper === 'ENTERPRISE'
        ? upper
        : '') as SpaceType
      secureStorage.set('space_type', this.spaceType)
    },
    setRedirectPath(path: string) {
      this.redirectPath = path
    },
    /** 取出并清空深链目标；无深链时回 Agent 工作台（企业账号仍可从活动栏进后台菜单） */
    consumeRedirectPath(): string {
      const target = this.redirectPath || '/workbench'
      this.redirectPath = ''
      return target
    },
    async fetchMenuAndPerms() {
      // 刷新页面后是「带令牌恢复会话」而不是重新登录，这条路径也必须把账号告诉引擎，
      // 否则重启一次桌面端，kkdate 用量页又只剩「Python 脚本」。
      this.reportAccountToEngine()
      // 个人端不加载企业菜单树：既不需要侧栏，也不该把 /system、/monitor、/scheduler
      // 这些后台页注册成可访问路由。权限仍照常拉，接口鉴权不受影响。
      const permsRes = await getUserPerms()
      this.permissions = permsRes?.data?.data || []
      if (this.isPersonalMode) {
        this.menuTree = []
      } else {
        // base.ts 拦截器返回 AxiosResponse：res.data = R<T> body，业务数据在 body.data
        const menuRes = await getUserMenu()
        this.menuTree = menuRes?.data?.data || []
      }
      this.menuLoaded = true
    },
    /**
     * 登录态失效（401 / 会话过期）：**只清凭证，不改会话模式**。
     *
     * 为什么不能复用 `resetToken()`：那会把模式切成 `STANDALONE`，也就是"悄悄
     * 退回单机"——文档明确禁止（用户会以为"云端策略丢了"，其实是重新登录就行）。
     * 更实际的问题是归属：模式一变，本机请求就不再带 `X-Owner-Scope: ACCOUNT`，
     * 校验期间仍在跑的请求会落到 `GUEST` 行，于是「在线时写的策略」和「失效后
     * 自动保存的策略」分属两个归属。
     *
     * 所以这里保留 `sessionMode=ONLINE` 与 `userId`：归属头仍然指向同一账号，
     * 只是 token 失效、云侧调用会 401，界面引导重新登录。
     */
    expireLogin() {
      this.token = ''
      this.permissions = []
      this.menuTree = []
      this.menuLoaded = false
      secureStorage.remove('token')
      this.syncOwnerContext()
    },
    /** 退出登录 / 登录态失效：回落单机模式（清 token、清归属） */
    resetToken() {
      this.switchMode('STANDALONE')
    }
  }
})
