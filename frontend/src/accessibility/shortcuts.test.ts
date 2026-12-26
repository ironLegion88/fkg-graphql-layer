import { describe, expect, it } from 'vitest'
import { resolveGlobalShortcut } from './shortcuts'

describe('resolveGlobalShortcut', () => {
  it('ignores every shortcut during IME composition', () => {
    for (const key of ['k', 's', 'o', 'z', 'y']) {
      expect(
        resolveGlobalShortcut({
          ctrlKey: true,
          metaKey: false,
          shiftKey: false,
          key,
          isComposing: true,
        }),
      ).toBeNull()
    }
  })

  it('opens the palette with Ctrl+K or Cmd+K from inputs unless another modal is open', () => {
    expect(
      resolveGlobalShortcut({
        ctrlKey: true,
        metaKey: false,
        shiftKey: false,
        key: 'k',
        target: { tagName: 'INPUT' },
      }),
    ).toBe('palette')
    expect(
      resolveGlobalShortcut({
        ctrlKey: false,
        metaKey: true,
        shiftKey: false,
        key: 'K',
        target: { tagName: 'TEXTAREA' },
      }),
    ).toBe('palette')
    expect(
      resolveGlobalShortcut(
        {
          ctrlKey: true,
          metaKey: false,
          shiftKey: false,
          key: 'k',
        },
        { hasOtherModalOpen: true },
      ),
    ).toBeNull()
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
        ).toBeNull()
      }
    }
  })

  it('resolves save, restore, undo, and redo outside editable targets', () => {
    expect(
      resolveGlobalShortcut({ ctrlKey: true, metaKey: false, shiftKey: false, key: 's' }),
    ).toBe('save')
    expect(
      resolveGlobalShortcut({ ctrlKey: true, metaKey: false, shiftKey: false, key: 'o' }),
    ).toBe('restore')
    expect(
      resolveGlobalShortcut({ ctrlKey: true, metaKey: false, shiftKey: false, key: 'z' }),
    ).toBe('undo')
    expect(
      resolveGlobalShortcut({ ctrlKey: true, metaKey: false, shiftKey: true, key: 'z' }),
    ).toBe('redo')
    expect(
      resolveGlobalShortcut({ ctrlKey: false, metaKey: true, shiftKey: false, key: 'y' }),
    ).toBe('redo')
  })

  it('returns null without modifier keys or for unmapped keys', () => {
    expect(
      resolveGlobalShortcut({ ctrlKey: false, metaKey: false, shiftKey: false, key: 'k' }),
    ).toBeNull()
    expect(
      resolveGlobalShortcut({ ctrlKey: true, metaKey: false, shiftKey: false, key: 'x' }),
    ).toBeNull()
  })
})
