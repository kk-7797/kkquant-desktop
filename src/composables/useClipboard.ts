import { invoke, isTauri } from './useTauri'

export function useClipboard() {
  async function write(text: string): Promise<void> {
    if (!isTauri()) {
      await navigator.clipboard.writeText(text)
      return
    }
    await invoke('write_clipboard', { text })
  }

  async function read(): Promise<string> {
    if (!isTauri()) {
      return await navigator.clipboard.readText()
    }
    return await invoke<string>('read_clipboard')
  }

  async function writeStructured(data: Record<string, any>): Promise<void> {
    const text = Object.values(data).join('\t')
    await write(text)
  }

  return { write, read, writeStructured }
}