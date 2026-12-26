export type GlobalShortcut = 'palette' | 'save' | 'restore' | 'undo' | 'redo'

export interface ShortcutEventInput {
  ctrlKey: boolean
  metaKey: boolean
  shiftKey: boolean
  key: string
  isComposing?: boolean
  target?: {
    tagName?: string
    isContentEditable?: boolean
  } | null
}

export interface ShortcutContext {
  hasOtherModalOpen: boolean
}

export function resolveGlobalShortcut(
  event: ShortcutEventInput,
  context: ShortcutContext = { hasOtherModalOpen: false },
): GlobalShortcut | null {
  if (event.isComposing) return null
  if (!event.ctrlKey && !event.metaKey) return null

  const key = event.key.toLowerCase()
  if (key === 'k') {
    if (context.hasOtherModalOpen) return null
    return 'palette'
  }

  const tagName = event.target?.tagName?.toLowerCase()
  const isEditable =
    tagName === 'input' ||
    tagName === 'textarea' ||
    tagName === 'select' ||
    Boolean(event.target?.isContentEditable)
  if (isEditable) return null

  if (key === 's') return 'save'
  if (key === 'o') return 'restore'
  if (key === 'z') return event.shiftKey ? 'redo' : 'undo'
  if (key === 'y') return 'redo'
  return null
}
