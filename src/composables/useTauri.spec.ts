import { describe, it, expect, vi, afterEach } from 'vitest'
import { isTauri, handleTauriError } from './useTauri'

describe('useTauri', () => {
  describe('isTauri', () => {
    afterEach(() => {
      vi.restoreAllMocks()
      if (!('__TAURI_INTERNALS__' in window)) {
        Object.defineProperty(window, '__TAURI_INTERNALS__', {
          configurable: true,
          value: undefined,
          writable: true
        })
        delete (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__
      }
    })

    it('should return true when __TAURI_INTERNALS__ is present', () => {
      Object.defineProperty(window, '__TAURI_INTERNALS__', {
        configurable: true,
        value: {},
        writable: true
      })
      expect(isTauri()).toBe(true)
    })

    it('should return false when __TAURI_INTERNALS__ is absent', () => {
      if ('__TAURI_INTERNALS__' in window) {
        delete (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__
      }
      expect(isTauri()).toBe(false)
    })
  })

  describe('handleTauriError', () => {
    it('should map known error code to Chinese message', () => {
      const result = handleTauriError('disk_full')
      expect(result.code).toBe('disk_full')
      expect(result.message).toBe('磁盘空间不足')
    })

    it('should return the code itself as message for unknown string code', () => {
      const result = handleTauriError('some_unknown_code')
      expect(result.code).toBe('some_unknown_code')
      expect(result.message).toBe('some_unknown_code')
    })

    it('should handle Error instances', () => {
      const err = new Error('something went wrong')
      const result = handleTauriError(err)
      expect(result.code).toBe('unknown')
      expect(result.message).toBe('something went wrong')
    })

    it('should handle unknown error types', () => {
      const result = handleTauriError(42)
      expect(result.code).toBe('unknown')
      expect(result.message).toBe('未知错误')
    })

    it('should handle null', () => {
      const result = handleTauriError(null)
      expect(result.code).toBe('unknown')
      expect(result.message).toBe('未知错误')
    })
  })
})