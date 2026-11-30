import { beforeEach, describe, expect, it, vi } from 'vitest'

const gdp = vi.hoisted(() => vi.fn())
const elMessage = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }))
vi.mock('@/api/modules/local', () => ({ getGuestDataPreview: gdp }))
vi.mock('element-plus', () => ({ ElMessage: elMessage }))

import { useGuestDataAdopt, dismissGuestAdopt, finishGuestAdopt } from './useGuestDataAdopt'

function setup() {
  elMessage.success.mockReset()
  elMessage.error.mockReset()
  dismissGuestAdopt()
  const adopt = useGuestDataAdopt()
  adopt.preview.value = null
  adopt.checking.value = false
  return adopt
}

beforeEach(() => {
  gdp.mockReset()
})

describe('useGuestDataAdopt 探针状态机', () => {
  it('已导入过返回 adopted，不弹窗', async () => {
    gdp.mockResolvedValue({ already_adopted: true, total: 3, rows: [] })
    const adopt = setup()
    expect(await adopt.probeGuestData()).toBe('adopted')
    expect(adopt.open.value).toBe(false)
  })

  it('本机无数据返回 empty', async () => {
    gdp.mockResolvedValue({ already_adopted: false, total: 0, rows: [] })
    const adopt = setup()
    expect(await adopt.probeGuestData()).toBe('empty')
    expect(adopt.open.value).toBe(false)
  })

  it('有数据返回 ready 并弹窗、留存预览', async () => {
    gdp.mockResolvedValue({ already_adopted: false, total: 5, rows: [{ a: 1 }] })
    const adopt = setup()
    expect(await adopt.probeGuestData()).toBe('ready')
    expect(adopt.open.value).toBe(true)
    expect(adopt.preview.value?.total).toBe(5)
  })

  it('本机服务未起返回 failed，不抛异常', async () => {
    gdp.mockRejectedValue(new Error('engine down'))
    const adopt = setup()
    expect(await adopt.probeGuestData()).toBe('failed')
    expect(adopt.open.value).toBe(false)
  })

  it('dismiss 关窗；finish 关窗清预览并提示导入条数', async () => {
    gdp.mockResolvedValue({ already_adopted: false, total: 5, rows: [] })
    const adopt = setup()
    await adopt.probeGuestData()

    finishGuestAdopt(12)
    expect(adopt.open.value).toBe(false)
    expect(adopt.preview.value).toBeNull()
    expect(elMessage.success).toHaveBeenCalledWith('已导入 12 条单机模式数据；单机模式的数据仍保留')

    adopt.open.value = true
    dismissGuestAdopt()
    expect(adopt.open.value).toBe(false)
  })
})
