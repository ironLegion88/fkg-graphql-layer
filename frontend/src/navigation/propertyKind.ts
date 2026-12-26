const PROPERTY_KIND_LABELS: Record<string, string> = {
  OBJECT_PROPERTY: 'Object',
  DATATYPE_PROPERTY: 'Datatype',
  ANNOTATION_PROPERTY: 'Annotation',
}

export function formatPropertyKindLabel(kind: string): string {
  return PROPERTY_KIND_LABELS[kind] ?? kind.replace('Property', '')
}
