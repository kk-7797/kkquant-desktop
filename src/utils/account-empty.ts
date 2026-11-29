/**
 * 账户页空态的文案与出口。
 *
 * 之前同一件事有三种说法：服务端分支的空表写「服务端还没有账户」，本机分支写「暂无账户」，
 * 当前账户面板写「还没有账户，点右上角「新增账户」添加第一个」。「暂无账户」既不说数据
 * 存在哪、也不说下一步做什么；在线模式回退本机（fallback）时更糟——用户以为"账户没了"，
 * 其实只是服务端连不上、看到的是本机那份。
 *
 * 这里把「数据从哪来 / 是不是压根没读出来」拆成纯函数，表格空态与当前账户面板共用一套口径。
 */
export type AccountsSource = 'local' | 'server' | 'fallback'

/** 空态里给的动作：新建 / 认领本机账户到服务端 / 重试读取 */
export type AccountsEmptyActionKey = 'create' | 'claim' | 'retry'

export interface AccountsEmptyAction {
  key: AccountsEmptyActionKey
  label: string
}

export interface AccountsEmptyCopy {
  /** 一句话说清为什么这里是空的（数据在哪 + 现状），不写空泛的「暂无」 */
  text: string
  actions: AccountsEmptyAction[]
}

/**
 * @param source 数据来源。`server` = 在线且读到服务端台账；`fallback` = 在线但服务端连不上、回退本机；`local` = 单机模式
 * @param opts.hasError 本机账户压根没读出来（引擎没起 / 接口报错），此时不能说「还没有账户」
 */
export function accountsEmptyCopy(
  source: AccountsSource,
  opts: { hasError?: boolean } = {}
): AccountsEmptyCopy {
  if (opts.hasError) {
    return {
      text: '账户没读出来，不是「没有账户」——看上方提示，重试一次通常能恢复。',
      actions: [{ key: 'retry', label: '重试' }]
    }
  }
  if (source === 'server') {
    return {
      text: '服务端台账里还没有账户。本机账户要先「认领」才会出现在这里。',
      actions: [
        { key: 'create', label: '新增账户' },
        { key: 'claim', label: '认领本机账户' }
      ]
    }
  }
  if (source === 'fallback') {
    return {
      text: '服务端连不上，这里只显示本机账户——本机也还没有。',
      actions: [
        { key: 'retry', label: '重连服务端' },
        { key: 'create', label: '新增本机账户' }
      ]
    }
  }
  return {
    text: '本机还没有账户，先建一个。',
    actions: [{ key: 'create', label: '新增账户' }]
  }
}

/** 当前账户面板的空态：只在非服务端台账时出现，讲的是本机当前账户 */
export function currentAccountEmptyText(source: AccountsSource): string {
  return source === 'fallback'
    ? '本机还没有当前账户。服务端恢复前，先用这里的账户跑本机流程。'
    : '本机还没有账户，用右上角「新增账户」添加第一个。'
}
