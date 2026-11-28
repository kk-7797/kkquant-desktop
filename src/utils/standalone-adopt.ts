/**
 * 设置页「单机模式数据」入口的文案与反馈。
 *
 * 背景：登录后弹的「发现单机模式下保存的数据」点「稍后」会被记进 localStorage，
 * 之后再也不弹，用户既改不了主意也不知道数据在哪儿。设置页这里给一个常驻入口，
 * 顺带把「导入是复制、不会覆盖」讲清楚；单机模式下照样显示，只是按钮不可点，
 * 让还没登录的人也知道这些数据将来能搬进账号。
 *
 * 文案刻意短：这一行落在「同步与提醒」卡的窄列里，长句会把卡片撑成一整块空白。
 */
export type AdoptProbeResult = 'ready' | 'empty' | 'adopted' | 'failed'

export interface AdoptProbeFeedback {
  type: 'info' | 'warning'
  text: string
}

export function adoptEntryDesc(online: boolean): string {
  if (online) return '复制一份到当前账号；单机那份保留，账号已有数据不被覆盖'
  return '只在本机；登录在线模式后可复制一份到账号（不覆盖已有数据）'
}

/** 手动点入口后的反馈：ready 已弹窗不提示；其余三种分别说清原因 */
export function adoptProbeFeedback(result: AdoptProbeResult): AdoptProbeFeedback | null {
  switch (result) {
    case 'ready':
      return null
    case 'empty':
      return { type: 'info', text: '没有可导入的单机模式数据：本机这个账号下没有策略、回测或记忆' }
    case 'adopted':
      return { type: 'info', text: '这批单机数据已经导入过当前账号，不用再导一次' }
    case 'failed':
      return { type: 'warning', text: '读不到本机数据：本机引擎没起来或没响应，稍后再试' }
  }
}
