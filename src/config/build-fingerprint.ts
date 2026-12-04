/**
 * 构建指纹（版权哨兵）。
 *
 * 为什么埋一串"看起来毫无意义"的常量：LICENSE 与 README 里的署名是最先被删的，
 * 而源码/产物里的字符串没人会随手改——抄的人改逻辑的成本远高于留着一个陌生常量。
 * 这串同时出现在前端产物（assets/*.js）、安装包版本信息（LegalCopyright）、
 * 引擎 /api/health 的 build_fp 里。要删干净就得动构建配置或改接口形状，一改就留痕。
 *
 * 台账与比对方法见 docs/ip-watch/FINGERPRINTS.md。
 */
export const BUILD_FINGERPRINT = 'KKQ-FP-3F7A91C8-2026'
export const BUILD_FINGERPRINT_UI = 'KKQ-FP-UI-3F7A91C8'

/**
 * 启动时打一次。
 *
 * 光有顶层 `export const` 会被 rollup 的 tree-shaking 判成死代码干掉，
 * 必须有一次真实调用，字符串才会落进打包产物。
 */
export function reportBuildFingerprint(): void {
  console.info('[KK] build', BUILD_FINGERPRINT, BUILD_FINGERPRINT_UI)
  try {
    ;(window as unknown as Record<string, unknown>).__KK_BUILD_FP__ = BUILD_FINGERPRINT
  } catch {
    /* 非浏览器环境忽略 */
  }
}
