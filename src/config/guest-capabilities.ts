/**
 * @deprecated 已改名为 `@/config/capabilities`（单机模式 / 在线模式能力矩阵）。
 *
 * 保留这个文件一版，只为灰度期里还没改到的旧引用不至于编译失败（D5 同口径：
 * 旧标识保留一个版本）。新代码请直接 import `@/config/capabilities`。
 */
export {
  STANDALONE_LOCKED_CAPABILITIES as GUEST_LOCKED_CAPABILITIES,
  STANDALONE_LOCKED_TIP as GUEST_LOCKED_TIP
} from './capabilities'

export type { LockedCapability } from './capabilities'
