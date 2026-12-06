/**
 * 许可强制开关（发行版策略）。
 *
 * 产品口径（2026-12-05 用户确认）：**普通用户安装即可使用**，不搞激活码、
 * 不做功能锁。所以默认 `false`：许可只作为"状态展示"，不拦任何入口。
 *
 * 只有受控发行版（企业/定制/试用到期停实盘）才把 `LICENSE_ENFORCEMENT_DEFAULT`
 * 改成 `true` 重新打包；临时验证可在控制台执行
 *   localStorage.setItem('kkquant.licenseEnforce', '1')
 * 再刷新，等价于开启（仅本机、仅调试用）。
 */
export const LICENSE_ENFORCEMENT_DEFAULT = false

const OVERRIDE_KEY = 'kkquant.licenseEnforce'

export function isLicenseEnforcementEnabled(): boolean {
  if (LICENSE_ENFORCEMENT_DEFAULT) return true
  try {
    return typeof localStorage !== 'undefined' && localStorage.getItem(OVERRIDE_KEY) === '1'
  } catch {
    return false
  }
}
