import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { useGlobalShortcut } from './useGlobalShortcut'

vi.mock('./useTauri', () => ({
  isTauri: vi.fn(() => false)
}))

import { isTauri } from './useTauri'

describe('useGlobalShortcut', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(isTauri).mockReturnValue(false)
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  describe('registerWebFallback', () => {
    it('should add keydown listener for Alt+1~8', () => {
      const addSpy = vi.spyOn(window, 'addEventListener')
      const onSwitch = vi.fn()
      const { registerWebFallback } = useGlobalShortcut(onSwitch)
      registerWebFallback()
      expect(addSpy).toHaveBeenCalledWith('keydown', expect.any(Function))
    })

    it('should call onSwitchRoute with correct route on Alt+1', () => {
      const onSwitch = vi.fn()
      const { registerWebFallback } = useGlobalShortcut(onSwitch)
      registerWebFallback()

      const event = new KeyboardEvent('keydown', { altKey: true, key: '1' })
      const preventDefaultSpy = vi.spyOn(event, 'preventDefault')
      window.dispatchEvent(event)

      expect(preventDefaultSpy).toHaveBeenCalled()
      expect(onSwitch).toHaveBeenCalledWith('/home')
    })

    it('should call onSwitchRoute with correct route on Alt+4', () => {
      const onSwitch = vi.fn()
      const { registerWebFallback } = useGlobalShortcut(onSwitch)
      registerWebFallback()

      const event = new KeyboardEvent('keydown', { altKey: true, key: '4' })
      window.dispatchEvent(event)

      expect(onSwitch).toHaveBeenCalledWith('/quant/instance')
    })

    it('should not trigger on non-Alt keys', () => {
      const onSwitch = vi.fn()
      const { registerWebFallback } = useGlobalShortcut(onSwitch)
      registerWebFallback()

      window.dispatchEvent(new KeyboardEvent('keydown', { key: '1' }))
      expect(onSwitch).not.toHaveBeenCalled()
    })

    it('should not trigger on Alt+9 (out of range)', () => {
      const onSwitch = vi.fn()
      const { registerWebFallback } = useGlobalShortcut(onSwitch)
      registerWebFallback()

      window.dispatchEvent(new KeyboardEvent('keydown', { altKey: true, key: '9' }))
      expect(onSwitch).not.toHaveBeenCalled()
    })
  })

  describe('init', () => {
    it('should call registerWebFallback when not in Tauri', async () => {
      vi.mocked(isTauri).mockReturnValue(false)
      const addSpy = vi.spyOn(window, 'addEventListener')
      const onSwitch = vi.fn()
      const { init } = useGlobalShortcut(onSwitch)
      await init()
      expect(addSpy).toHaveBeenCalledWith('keydown', expect.any(Function))
    })

    it('should call register when in Tauri', async () => {
      vi.mocked(isTauri).mockReturnValue(true)
      const onSwitch = vi.fn()
      const { init } = useGlobalShortcut(onSwitch)
      await init()
    })
  })

  describe('SHORTCUT_MAP', () => {
    it('should expose SHORTCUT_MAP with 8 entries', () => {
      const { SHORTCUT_MAP } = useGlobalShortcut(vi.fn())
      expect(Object.keys(SHORTCUT_MAP)).toHaveLength(8)
      expect(SHORTCUT_MAP.home.route).toBe('/home')
      expect(SHORTCUT_MAP.instance.route).toBe('/quant/instance')
    })
  })
})