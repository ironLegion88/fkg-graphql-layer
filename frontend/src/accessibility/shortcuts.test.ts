import { describe, expect, it } from 'vitest'
import commandPaletteSource from '../navigation/CommandPalette.tsx?raw'
import { resolveGlobalShortcut } from './shortcuts'

describe('resolveGlobalShortcut', () => {
  it('ignores every shortcut during IME composition', () => {
    for (const key of ['k', 's', 'o', 'z', 'y']) {
      for (const context of [
        { hasOtherModalOpen: false, isCommandPaletteOpen: false },
        { hasOtherModalOpen: true, isCommandPaletteOpen: false },
        { hasOtherModalOpen: false, isCommandPaletteOpen: true },
      ]) {
        expect(
          resolveGlobalShortcut(
            {
              ctrlKey: true,
              metaKey: false,
              shiftKey: false,
              key,
              isComposing: true,
            },
            context,
          ),
        ).toEqual({ action: null, preventDefault: false })
      }
    }
  })

  it('toggles the palette with Ctrl+K or Cmd+K from inputs unless another modal is open', () => {
    expect(
      resolveGlobalShortcut({
        ctrlKey: true,
        metaKey: false,
        shiftKey: false,
        key: 'k',
        target: { tagName: 'INPUT' },
      }),
    ).toEqual({ action: 'palette', preventDefault: true })
    expect(
      resolveGlobalShortcut(
        {
          ctrlKey: false,
          metaKey: true,
          shiftKey: false,
          key: 'K',
          target: { tagName: 'INPUT' },
        },
        { hasOtherModalOpen: false, isCommandPaletteOpen: true },
      ),
    ).toEqual({ action: 'palette', preventDefault: true })
    expect(
      resolveGlobalShortcut(
        {
          ctrlKey: true,
          metaKey: false,
          shiftKey: false,
          key: 'k',
        },
        { hasOtherModalOpen: true, isCommandPaletteOpen: false },
      ),
    ).toEqual({ action: null, preventDefault: false })
  })

  it('blocks non-palette actions while another modal is open while still preventing browser save/open dialogs', () => {
    const context = { hasOtherModalOpen: true, isCommandPaletteOpen: false }
    for (const key of ['s', 'o']) {
      expect(
        resolveGlobalShortcut({ ctrlKey: true, metaKey: false, shiftKey: false, key }, context),
      ).toEqual({ action: null, preventDefault: true })
      expect(
        resolveGlobalShortcut(
          {
            ctrlKey: true,
            metaKey: false,
            shiftKey: false,
            key,
            target: { tagName: 'INPUT' },
          },
          context,
        ),
      ).toEqual({ action: null, preventDefault: true })
    }
    for (const key of ['z', 'y']) {
      expect(
        resolveGlobalShortcut({ ctrlKey: true, metaKey: false, shiftKey: false, key }, context),
      ).toEqual({ action: null, preventDefault: false })
    }
    expect(
      resolveGlobalShortcut(
        { ctrlKey: true, metaKey: false, shiftKey: true, key: 'z' },
        context,
      ),
    ).toEqual({ action: null, preventDefault: false })
  })

  it('allows only the palette toggle while the command palette is open', () => {
    const context = { hasOtherModalOpen: false, isCommandPaletteOpen: true }
    expect(
      resolveGlobalShortcut({ ctrlKey: true, metaKey: false, shiftKey: false, key: 'k' }, context),
    ).toEqual({ action: 'palette', preventDefault: true })
    for (const key of ['s', 'o', 'z', 'y']) {
      expect(
        resolveGlobalShortcut({ ctrlKey: true, metaKey: false, shiftKey: false, key }, context),
      ).toEqual({ action: null, preventDefault: false })
    }
    expect(
      resolveGlobalShortcut(
        { ctrlKey: true, metaKey: false, shiftKey: true, key: 'z' },
        context,
      ),
    ).toEqual({ action: null, preventDefault: false })
  })

  it('ignores save, restore, undo, and redo inside inputs, selects, and contentEditable elements', () => {
    const targets = [
      { tagName: 'INPUT' },
      { tagName: 'TEXTAREA' },
      { tagName: 'SELECT' },
      { tagName: 'DIV', isContentEditable: true },
    ]
    for (const target of targets) {
      for (const key of ['s', 'o', 'z', 'y']) {
        expect(
          resolveGlobalShortcut({
            ctrlKey: true,
            metaKey: false,
            shiftKey: false,
            key,
            target,
          }),
        ).toEqual({ action: null, preventDefault: false })
      }
    }
  })

  it('resolves save, restore, undo, and redo outside editable targets', () => {
    expect(
      resolveGlobalShortcut({ ctrlKey: true, metaKey: false, shiftKey: false, key: 's' }),
    ).toEqual({ action: 'save', preventDefault: true })
    expect(
      resolveGlobalShortcut({ ctrlKey: true, metaKey: false, shiftKey: false, key: 'o' }),
    ).toEqual({ action: 'restore', preventDefault: true })
    expect(
      resolveGlobalShortcut({ ctrlKey: true, metaKey: false, shiftKey: false, key: 'z' }),
    ).toEqual({ action: 'undo', preventDefault: true })
    expect(
      resolveGlobalShortcut({ ctrlKey: true, metaKey: false, shiftKey: true, key: 'z' }),
    ).toEqual({ action: 'redo', preventDefault: true })
    expect(
      resolveGlobalShortcut({ ctrlKey: false, metaKey: true, shiftKey: false, key: 'y' }),
    ).toEqual({ action: 'redo', preventDefault: true })
  })

  it('returns null without modifier keys or for unmapped keys', () => {
    expect(
      resolveGlobalShortcut({ ctrlKey: false, metaKey: false, shiftKey: false, key: 'k' }),
    ).toEqual({ action: null, preventDefault: false })
    expect(
      resolveGlobalShortcut({ ctrlKey: true, metaKey: false, shiftKey: false, key: 'x' }),
    ).toEqual({ action: null, preventDefault: false })
  })

  it('allows closing the palette and blocks browser save/open when both palette and a dialog are open', () => {
    const context = { hasOtherModalOpen: true, isCommandPaletteOpen: true }
    expect(
      resolveGlobalShortcut({ ctrlKey: true, metaKey: false, shiftKey: false, key: 'k' }, context),
    ).toEqual({ action: 'palette', preventDefault: true })
    for (const key of ['s', 'o']) {
      expect(
        resolveGlobalShortcut({ ctrlKey: true, metaKey: false, shiftKey: false, key }, context),
      ).toEqual({ action: null, preventDefault: true })
    }
    for (const key of ['z', 'y']) {
      expect(
        resolveGlobalShortcut({ ctrlKey: true, metaKey: false, shiftKey: false, key }, context),
      ).toEqual({ action: null, preventDefault: false })
    }
  })

  it('ignores Alt, unexpected Shift, and palette key repeat', () => {
    for (const key of ['k', 's', 'o', 'z', 'y']) {
      expect(
        resolveGlobalShortcut({
          ctrlKey: true,
          metaKey: false,
          shiftKey: false,
          altKey: true,
          key,
        }),
      ).toEqual({ action: null, preventDefault: false })
    }
    for (const key of ['k', 's', 'o', 'y']) {
      expect(
        resolveGlobalShortcut({
          ctrlKey: true,
          metaKey: false,
          shiftKey: true,
          key,
        }),
      ).toEqual({ action: null, preventDefault: false })
    }
    expect(
      resolveGlobalShortcut({
        ctrlKey: true,
        metaKey: false,
        shiftKey: true,
        key: 's',
      }, { hasOtherModalOpen: true, isCommandPaletteOpen: false }),
    ).toEqual({ action: null, preventDefault: false })
    expect(
      resolveGlobalShortcut({
        ctrlKey: true,
        metaKey: false,
        shiftKey: false,
        repeat: true,
        key: 'k',
      }),
    ).toEqual({ action: null, preventDefault: false })
  })

  it('keeps CommandPalette free of its own window keydown listener', () => {
    expect(commandPaletteSource).not.toContain("window.addEventListener('keydown'")
  })
})
