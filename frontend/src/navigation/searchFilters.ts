export function matchesNamespaceFilter(
  entityId: string,
  selectedNamespace: string,
  prefixes: ReadonlyArray<{ prefix: string; iri: string }>,
): boolean {
  if (selectedNamespace === 'ALL') return true
  if (selectedNamespace.endsWith(':')) {
    const prefix = selectedNamespace.slice(0, -1)
    const entry = prefixes.find((p) => p.prefix === prefix)
    return entityId.startsWith(entry ? entry.iri : selectedNamespace)
  }
  if (selectedNamespace.includes(':')) {
    return entityId.startsWith(selectedNamespace)
  }
  return entityId.toLowerCase().includes(selectedNamespace.toLowerCase())
}
