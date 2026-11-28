/**
 * 设置页「高级设置」折叠区在两种模式下的副标题文案。
 *
 * 单机模式下这块内容（服务端 AI 渠道、Agent 接入令牌）本来就配不了，
 * 副标题必须先把这件事说出来，而不是让用户点开才看到一句"属于在线能力"。
 */
export function advancedSectionHint(hasRealLogin: boolean): string {
  return hasRealLogin ? '服务端渠道、接入令牌、工具执行模式' : '需登录在线模式后才可配置'
}
