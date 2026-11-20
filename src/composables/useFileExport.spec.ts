import { describe, it, expect, vi, beforeEach } from 'vitest'
import { useFileExport } from './useFileExport'

vi.mock('./useTauri', () => ({
  isTauri: vi.fn(() => false),
  invoke: vi.fn()
}))

import { isTauri, invoke } from './useTauri'

function mockUrl() {
  const createObjectURL = vi.fn(() => 'blob:url')
  const revokeObjectURL = vi.fn()
  Object.defineProperty(URL, 'createObjectURL', { value: createObjectURL, configurable: true })
  Object.defineProperty(URL, 'revokeObjectURL', { value: revokeObjectURL, configurable: true })
  return { createObjectURL, revokeObjectURL }
}

describe('useFileExport', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(isTauri).mockReturnValue(false)
  })

  describe('exportCSV', () => {
    it('should download blob in browser mode', async () => {
      const { createObjectURL, revokeObjectURL } = mockUrl()
      const { exportCSV } = useFileExport()
      await exportCSV('test.csv', 'a,b\n1,2')
      expect(createObjectURL).toHaveBeenCalledOnce()
      expect(revokeObjectURL).toHaveBeenCalledWith('blob:url')
      expect(invoke).not.toHaveBeenCalled()
    })

    it('should append .csv suffix when missing in tauri mode', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      vi.mocked(invoke).mockResolvedValueOnce('/p/test.csv' as never)
      vi.mocked(invoke).mockResolvedValueOnce(undefined as never)
      const { exportCSV } = useFileExport()
      await exportCSV('test', 'a,b')
      expect(invoke).toHaveBeenNthCalledWith(1, 'open_dialog', {
        mode: 'save',
        filters: [['test.csv', 'csv']]
      })
      expect(invoke).toHaveBeenNthCalledWith(2, 'write_file', { path: '/p/test.csv', content: 'a,b' })
    })

    it('should not write when open_dialog cancelled in tauri mode', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      vi.mocked(invoke).mockResolvedValueOnce(null as never)
      const { exportCSV } = useFileExport()
      await exportCSV('test.csv', 'a,b')
      expect(invoke).toHaveBeenCalledOnce()
    })
  })

  describe('exportExcel', () => {
    it('should download blob in browser mode', async () => {
      const { createObjectURL } = mockUrl()
      const { exportExcel } = useFileExport()
      await exportExcel('report.xlsx', new ArrayBuffer(8))
      expect(createObjectURL).toHaveBeenCalledOnce()
      expect(invoke).not.toHaveBeenCalled()
    })

    it('should invoke write_binary_file with uint8 array in tauri mode', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      vi.mocked(invoke).mockResolvedValueOnce('/p/report.xlsx' as never)
      vi.mocked(invoke).mockResolvedValueOnce(undefined as never)
      const { exportExcel } = useFileExport()
      const buf = new ArrayBuffer(4)
      await exportExcel('report', buf)
      expect(invoke).toHaveBeenNthCalledWith(1, 'open_dialog', {
        mode: 'save',
        filters: [['report.xlsx', 'xlsx']]
      })
      const [, args2] = vi.mocked(invoke).mock.calls[1]
      expect(args2).toMatchObject({ path: '/p/report.xlsx' })
      expect(Array.isArray((args2 as { data: unknown }).data)).toBe(true)
      expect((args2 as { data: number[] }).data).toHaveLength(4)
    })
  })

  describe('importFile', () => {
    it('should invoke read_file and return content in tauri mode', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      vi.mocked(invoke).mockResolvedValueOnce('/p/data.csv' as never)
      vi.mocked(invoke).mockResolvedValueOnce('file content' as never)
      const { importFile } = useFileExport()
      const result = await importFile()
      expect(invoke).toHaveBeenNthCalledWith(1, 'open_dialog', { mode: 'open', filters: null })
      expect(invoke).toHaveBeenNthCalledWith(2, 'read_file', { path: '/p/data.csv' })
      expect(result).toBe('file content')
    })

    it('should return null when open_dialog cancelled in tauri mode', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      vi.mocked(invoke).mockResolvedValueOnce(null as never)
      const { importFile } = useFileExport()
      const result = await importFile()
      expect(result).toBeNull()
      expect(invoke).toHaveBeenCalledOnce()
    })
  })
})