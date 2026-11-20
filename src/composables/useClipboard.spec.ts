import { describe, it, expect, vi, beforeEach } from 'vitest'
import { useClipboard } from './useClipboard'

vi.mock('./useTauri', () => ({
  isTauri: vi.fn(() => false),
  invoke: vi.fn()
}))

import { isTauri, invoke } from './useTauri'

describe('useClipboard', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(isTauri).mockReturnValue(false)
  })

  describe('write', () => {
    it('should use navigator.clipboard in browser mode', async () => {
      const writeText = vi.fn().mockResolvedValue(undefined)
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: { writeText, readText: vi.fn() }
      })
      const { write } = useClipboard()
      await write('hello')
      expect(writeText).toHaveBeenCalledWith('hello')
    })

    it('should use Tauri invoke in desktop mode', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      vi.mocked(invoke).mockResolvedValue(undefined)
      const { write } = useClipboard()
      await write('hello')
      expect(invoke).toHaveBeenCalledWith('write_clipboard', { text: 'hello' })
    })
  })

  describe('read', () => {
    it('should use navigator.clipboard in browser mode', async () => {
      const readText = vi.fn().mockResolvedValue('clipboard content')
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: { writeText: vi.fn(), readText }
      })
      const { read } = useClipboard()
      const result = await read()
      expect(readText).toHaveBeenCalled()
      expect(result).toBe('clipboard content')
    })

    it('should use Tauri invoke in desktop mode', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      vi.mocked(invoke).mockResolvedValue('tauri content')
      const { read } = useClipboard()
      const result = await read()
      expect(invoke).toHaveBeenCalledWith('read_clipboard')
      expect(result).toBe('tauri content')
    })
  })

  describe('writeStructured', () => {
    it('should join values with tab and write', async () => {
      const writeText = vi.fn().mockResolvedValue(undefined)
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: { writeText, readText: vi.fn() }
      })
      const { writeStructured } = useClipboard()
      await writeStructured({ a: '1', b: '2', c: '3' })
      expect(writeText).toHaveBeenCalledWith('1\t2\t3')
    })
  })
})