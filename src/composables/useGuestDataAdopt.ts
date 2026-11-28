/**
 * 单机模式数据导入：弹窗状态与「查一次有没有」的动作集中在这里。
 *
 * 以前只有 Layout 在登录后弹一次，用户点「稍后」会写 localStorage 永久不再弹——
 * 于是他既没有第二次机会，也找不到数据在哪儿。现在设置页「同步与提醒」里有一个
 * 常驻入口（查看并导入），两处共用同一份状态，不会出现两个弹窗各说各话。
 */
import { ref } from 'vue'
import { ElMessage } from 'element-plus'

import { getGuestDataPreview, type GuestDataPreview } from '@/api/modules/local'

const open = ref(false)
const preview = ref<GuestDataPreview | null>(null)
const checking = ref(false)

/** 探查结果：ready 已弹出；empty 本机没有数据；adopted 当前账号已导过；failed 本机服务没起 */
export type AdoptProbe = 'ready' | 'empty' | 'adopted' | 'failed'

/** 查一次单机数据预览；有内容才弹窗。不抛异常，失败归为 failed。 */
export async function probeGuestData(): Promise<AdoptProbe> {
  if (checking.value) return 'failed'
  checking.value = true
  try {
    const p = await getGuestDataPreview()
    if (p.already_adopted) return 'adopted'
    if (!p.total || p.total <= 0) return 'empty'
    preview.value = p
    open.value = true
    return 'ready'
  } catch {
    // 本机引擎没起：登录后那条自动提示不能反过来挡住主界面，手动入口则给出明确反馈
    return 'failed'
  } finally {
    checking.value = false
  }
}

/** 弹窗「稍后」/手动关闭 */
export function dismissGuestAdopt() {
  open.value = false
}

/** 导入成功：关窗 + 清空预览 + 一条结果提示 */
export function finishGuestAdopt(copied: number) {
  open.value = false
  preview.value = null
  ElMessage.success(`已导入 ${copied} 条单机模式数据；单机模式的数据仍保留`)
}

export function useGuestDataAdopt() {
  return { open, preview, checking, probeGuestData, dismissGuestAdopt, finishGuestAdopt }
}
