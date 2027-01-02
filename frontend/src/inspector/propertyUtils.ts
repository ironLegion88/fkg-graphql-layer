export function compactPropertyIri(iri: string): string {
  try {
    if (iri.includes('#')) {
      const parts = iri.split('#')
      return parts[1] || iri
    }
    const lastSlash = iri.lastIndexOf('/')
    if (lastSlash >= 0 && lastSlash < iri.length - 1) {
      return iri.slice(lastSlash + 1)
    }
  } catch {
    // fallback
  }
  return iri
}

export function isTraversablePredicate(
  iri: string,
  traversableNames: readonly string[],
): boolean {
  return traversableNames.includes(compactPropertyIri(iri))
}
