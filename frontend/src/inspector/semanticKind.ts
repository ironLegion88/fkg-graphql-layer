export function isClassKind(kind: string | null | undefined): boolean {
  return kind === 'OWL_CLASS'
}

export function isPropertyKind(kind: string | null | undefined): boolean {
  return kind === 'OBJECT_PROPERTY' || kind === 'DATATYPE_PROPERTY'
}
