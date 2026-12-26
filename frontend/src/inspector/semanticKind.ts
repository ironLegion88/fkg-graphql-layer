import type { ResourceMetadata } from '../interfaces/models'

const XSD_NAMESPACE = 'http://www.w3.org/2001/XMLSchema#'
const RDF_NAMESPACE = 'http://www.w3.org/1999/02/22-rdf-syntax-ns#'
const RDF_LANG_STRING = `${RDF_NAMESPACE}langString`

const KNOWN_IMAGE_PREDICATE_NAMES = new Set([
  'depiction',
  'image',
  'thumbnail',
  'thumbnailurl',
  'logo',
  'img',
])

export function isClassKind(kind: string | null | undefined): boolean {
  return kind === 'OWL_CLASS'
}

export function isPropertyKind(kind: string | null | undefined): boolean {
  return kind === 'OBJECT_PROPERTY' || kind === 'DATATYPE_PROPERTY'
}

function localName(iri: string): string {
  if (iri.includes('#')) {
    const parts = iri.split('#')
    return parts[parts.length - 1] || iri
  }
  const lastSlash = iri.lastIndexOf('/')
  if (lastSlash >= 0 && lastSlash < iri.length - 1) {
    return iri.slice(lastSlash + 1)
  }
  return iri
}

const MAX_EXTERNAL_URL_LENGTH = 2048
const HTTP_SCHEME_PREFIX_RE = /^https?:\/\//i

function hasForbiddenUrlChars(value: string): boolean {
  for (let i = 0; i < value.length; i += 1) {
    const code = value.charCodeAt(i)
    if (
      code <= 0x1f ||
      (code >= 0x7f && code <= 0x9f) ||
      code === 0x061c ||
      (code >= 0x200b && code <= 0x200f) ||
      (code >= 0x202a && code <= 0x202e) ||
      code === 0x2060 ||
      (code >= 0x2066 && code <= 0x2069) ||
      code === 0xfeff
    ) {
      return true
    }
  }
  return false
}

export function safeExternalUrl(raw: string): string | null {
  if (
    raw.length === 0 ||
    raw.length > MAX_EXTERNAL_URL_LENGTH ||
    raw.trim() !== raw ||
    hasForbiddenUrlChars(raw) ||
    !HTTP_SCHEME_PREFIX_RE.test(raw)
  ) {
    return null
  }
  const afterScheme = raw.replace(HTTP_SCHEME_PREFIX_RE, '')
  const authorityEnd = afterScheme.search(/[/\\?#]/)
  const authority = authorityEnd >= 0 ? afterScheme.slice(0, authorityEnd) : afterScheme
  if (authority.length === 0 || authority.includes('@') || /\s/.test(authority)) {
    return null
  }
  try {
    const parsed = new URL(raw)
    if (
      (parsed.protocol === 'http:' || parsed.protocol === 'https:') &&
      parsed.hostname.length > 0 &&
      parsed.username === '' &&
      parsed.password === ''
    ) {
      return parsed.href
    }
  } catch {
    return null
  }
  return null
}

export function isImagePredicate(predicateIri: string): boolean {
  return KNOWN_IMAGE_PREDICATE_NAMES.has(localName(predicateIri).toLowerCase())
}

export function findImageUri(metadata: ResourceMetadata): string | null {
  for (const ann of metadata.annotations) {
    if (!isImagePredicate(ann.predicate_iri)) {
      continue
    }
    const safeUrl = safeExternalUrl(ann.value)
    if (safeUrl !== null) {
      return safeUrl
    }
  }
  return null
}

export function formatDatatype(
  iri: string | null | undefined,
  language?: string | null,
): string | null {
  if (!iri) {
    return null
  }
  if (language && iri === RDF_LANG_STRING) {
    return null
  }
  if (iri.startsWith(XSD_NAMESPACE)) {
    const suffix = iri.slice(XSD_NAMESPACE.length)
    return suffix ? `xsd:${suffix}` : iri
  }
  if (iri.startsWith(RDF_NAMESPACE)) {
    const suffix = iri.slice(RDF_NAMESPACE.length)
    return suffix ? `rdf:${suffix}` : iri
  }
  return localName(iri)
}
