export type GlobalShortcut = 'palette' | 'save' | 'restore' | 'undo' | 'redo'

export interface GlobalShortcutDecision {
  action: GlobalShortcut | null
  preventDefault: boolean
}

export interface ShortcutEventInput {
  ctrlKey: boolean
  metaKey: boolean
  shiftKey: boolean
  altKey?: boolean
  repeat?: boolean
  key: string
  isComposing?: boolean
  target?: {
    tagName?: string
    isContentEditable?: boolean
  } | null
}

export interface ShortcutContext {
  hasOtherModalOpen: boolean
  isCommandPaletteOpen?: boolean
}

const NO_ACTION: GlobalShortcutDecision = { action: null, preventDefault: false }
const PREVENT_ONLY: GlobalShortcutDecision = { action: null, preventDefault: true }

export function resolveGlobalShortcut(
  event: ShortcutEventInput,
  context: ShortcutContext = { hasOtherModalOpen: false, isCommandPaletteOpen: false },
): GlobalShortcutDecision {
  if (event.isComposing) return NO_ACTION
  if (event.altKey) return NO_ACTION
  if (!event.ctrlKey && !event.metaKey) return NO_ACTION

  const key = event.key.toLowerCase()
  if (key === 'k') {
    if (event.shiftKey || event.repeat) return NO_ACTION
    if (context.hasOtherModalOpen && !context.isCommandPaletteOpen) return NO_ACTION
    return { action: 'palette', preventDefault: true }
  }

  if (context.hasOtherModalOpen) {
    if ((key === 's' || key === 'o') && !event.shiftKey) return PREVENT_ONLY
    return NO_ACTION
  }

  if (context.isCommandPaletteOpen) return NO_ACTION

  const tagName = event.target?.tagName?.toLowerCase()
  const isEditable =
    tagName === 'input' ||
    tagName === 'textarea' ||
    tagName === 'select' ||
    Boolean(event.target?.isContentEditable)
  if (isEditable) return NO_ACTION

  if (key === 's') return event.shiftKey ? NO_ACTION : { action: 'save', preventDefault: true }
  if (key === 'o') return event.shiftKey ? NO_ACTION : { action: 'restore', preventDefault: true }
  if (key === 'z') return { action: event.shiftKey ? 'redo' : 'undo', preventDefault: true }
  if (key === 'y') return event.shiftKey ? NO_ACTION : { action: 'redo', preventDefault: true }
  return NO_ACTION
}
