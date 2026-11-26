/**
 * 窄窗口判定（表格列自适应的唯一来源）
 *
 * 事故背景：桌面端表格统一用 `fixed="right"` 把「操作」列钉在右边。
 * 窗口一窄（侧栏 200px 一扣，内容区只剩 630~720px），列宽合计 850~1170px 的表格
 * 就会把中间几列**压到固定操作列底下**：表头只剩一个字、金额显示成 "100,0"，
 * 用户看到的是"操作按钮没样式 / 数据缺了一列"，实际是列被盖住了。
 *
 * Element Plus 没有"列太多就隐藏次要列"的原生能力，所以在视图层按窗口宽度
 * 隐藏低价值列（ID、通道、开始时间等），保证核心列 + 操作列一定放得下。
 * 阈值 1180：侧栏 200 + 内容区留白后，内容宽约 930，正好是上面几张表的分界。
 */
import { onBeforeUnmount, onMounted, ref } from 'vue'

export function useNarrowViewport(breakpoint = 1180) {
  const narrow = ref(typeof window !== 'undefined' ? window.innerWidth < breakpoint : false)

  const update = () => {
    narrow.value = window.innerWidth < breakpoint
  }

  onMounted(() => {
    update()
    window.addEventListener('resize', update)
  })
  onBeforeUnmount(() => {
    window.removeEventListener('resize', update)
  })

  return narrow
}
