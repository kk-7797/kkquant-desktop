import { invoke, isTauri } from './useTauri'

export function useFileExport() {
  async function exportCSV(filename: string, content: string): Promise<void> {
    if (!isTauri()) {
      downloadBlob(filename, content, 'text/csv;charset=utf-8')
      return
    }
    const path = await invoke<string | null>('open_dialog', {
      mode: 'save',
      filters: [[filename.endsWith('.csv') ? filename : `${filename}.csv`, 'csv']]
    })
    if (path) {
      await invoke('write_file', { path, content })
    }
  }

  async function exportExcel(filename: string, data: ArrayBuffer): Promise<void> {
    if (!isTauri()) {
      downloadBlob(filename, data, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
      return
    }
    const path = await invoke<string | null>('open_dialog', {
      mode: 'save',
      filters: [[filename.endsWith('.xlsx') ? filename : `${filename}.xlsx`, 'xlsx']]
    })
    if (path) {
      await invoke('write_binary_file', { path, data: Array.from(new Uint8Array(data)) })
    }
  }

  async function importFile(): Promise<string | null> {
    if (!isTauri()) {
      return new Promise((resolve) => {
        const input = document.createElement('input')
        input.type = 'file'
        input.onchange = () => {
          const file = input.files?.[0]
          if (file) {
            const reader = new FileReader()
            reader.onload = () => resolve(reader.result as string)
            reader.readAsText(file)
          } else resolve(null)
        }
        input.click()
      })
    }
    const path = await invoke<string | null>('open_dialog', {
      mode: 'open',
      filters: null
    })
    if (!path) return null
    return await invoke<string>('read_file', { path })
  }

  async function saveAs(filename: string, content: string): Promise<void> {
    if (!isTauri()) {
      downloadBlob(filename, content, 'application/octet-stream')
      return
    }
    const path = await invoke<string | null>('open_dialog', {
      mode: 'save',
      filters: [[filename, '*']]
    })
    if (path) {
      await invoke('write_file', { path, content })
    }
  }

  function downloadBlob(filename: string, data: BlobPart, mime: string) {
    const blob = new Blob([data], { type: mime })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.click()
    URL.revokeObjectURL(url)
  }

  return { exportCSV, exportExcel, importFile, saveAs }
}