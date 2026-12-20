/**
 * 数据导入弹窗（B3-9）：数据集列表刷新失败显式告警并可重试。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const getDataImportSpecs = vi.fn()
const getDataImportDatasets = vi.fn()
vi.mock('@/api/modules/data-capability', () => ({
  getDataImportSpecs: (...a: unknown[]) => getDataImportSpecs(...a),
  getDataImportDatasets: (...a: unknown[]) => getDataImportDatasets(...a),
  importDataFile: vi.fn(),
  previewDataImport: vi.fn(),
  deleteDataImportDataset: vi.fn(),
}))
vi.mock('@/composables/useTauri', () => ({ invoke: vi.fn(), isTauri: () => false }))
vi.mock('element-plus', () => ({ ElMessage: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() }, ElMessageBox: { confirm: vi.fn() } }))

import DataImportDialog from '../DataImportDialog.vue'

const stubs = {
  'el-dialog': { template: '<div class="dialog-stub"><slot /><slot name="footer" /></div>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-select': { template: '<div><slot /></div>' },
  'el-option': true,
  'el-input': true,
  'el-table': true,
  'el-table-column': true,
  'el-tooltip': { template: '<span><slot /></span>' },
}

beforeEach(() => {
  vi.clearAllMocks()
  getDataImportSpecs.mockResolvedValue({
    capabilities: [{ capability: 'fundamental.report', label: '财务', required: [], optional: [] }],
  })
})

describe('B3-9 数据导入弹窗', () => {
  it('数据集列表刷新失败显式告警，重试后恢复', async () => {
    getDataImportDatasets
      .mockRejectedValueOnce(new Error('datasets 500'))
      .mockResolvedValueOnce({
        datasets: [{ id: 1, name: '财务数据', capability: 'fundamental.report', rowCount: 2, symbolCount: 1, format: 'csv', startDate: '', endDate: '' }],
      })
    const w = mount(DataImportDialog, { props: { open: false }, global: { stubs, directives: { loading: {} } } })
    await w.setProps({ open: true })
    await flushPromises()
    expect(w.text()).toContain('数据集列表刷新失败：datasets 500')
    const alert = w.findAll('.alert-stub').find((a) => a.text().includes('数据集列表刷新失败'))!
    await alert.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('数据集列表刷新失败')
    expect(w.text()).toContain('财务数据')
    w.unmount()
  })
})