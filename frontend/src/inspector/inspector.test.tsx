import { describe, expect, it } from 'vitest'
import { renderToString } from 'react-dom/server'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ResourceInspector } from './ResourceInspector'
import { ClassInspector } from './ClassInspector'
import { PropertyInspector } from './PropertyInspector'
import { isTraversablePredicate } from './propertyUtils'
import { ConsistencyPanel } from './ConsistencyPanel'
import { ProvenancePanel } from './ProvenancePanel'
import { InspectorPanel } from './InspectorPanel'
import {
  findImageUri,
  formatDatatype,
  isClassKind,
  isPropertyKind,
  safeExternalUrl,
} from './semanticKind'
import type {
  ResourceMetadata,
  ClassInfo,
  PropertyInfo,
  BuildStatus,
  GraphRelationship,
} from '../interfaces/models'

function createTestQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
        staleTime: Infinity,
      },
    },
  })
}

describe('Semantic Inspector Components', () => {
  const mockResourceMetadata: ResourceMetadata = {
    iri: 'http://example.org/wine#ChateauMargaux',
    compact_iri: {
      full_iri: 'http://example.org/wine#ChateauMargaux',
      prefix: 'wine',
      local_name: 'ChateauMargaux',
    },
    semantic_kind: 'NAMED_INDIVIDUAL',
    asserted_types: ['http://example.org/wine#Bordeaux'],
    inferred_types: ['http://example.org/wine#Wine', 'http://example.org/wine#RedWine'],
    labels: [
      { value: 'Château Margaux', language: 'fr', predicate_iri: 'rdfs:label' },
      { value: 'Chateau Margaux', language: 'en', predicate_iri: 'rdfs:label' },
    ],
    preferred_label: 'Château Margaux',
    descriptions: [
      { value: 'Premier Grand Cru Classé wine estate.', language: 'en', predicate_iri: 'rdfs:comment' },
    ],
    annotations: [
      { predicate_iri: 'http://xmlns.com/foaf/0.1/depiction', value: 'https://example.org/margaux.jpg', language: null },
      { predicate_iri: 'rdfs:seeAlso', value: 'https://en.wikipedia.org/wiki/Ch%C3%A2teau_Margaux', language: null },
    ],
    source_graphs: ['urn:fkg:graph:asserted'],
    build_id: 'bld_1234567890',
  }

  const mockClassInfo: ClassInfo = {
    iri: 'http://example.org/wine#Wine',
    compact_iri: { full_iri: 'http://example.org/wine#Wine', prefix: 'wine', local_name: 'Wine' },
    label: 'Wine',
    direct_parents: ['http://www.w3.org/2002/07/owl#Thing'],
    all_ancestors: ['http://www.w3.org/2002/07/owl#Thing'],
    direct_children: ['http://example.org/wine#RedWine', 'http://example.org/wine#WhiteWine'],
    all_descendants: ['http://example.org/wine#RedWine', 'http://example.org/wine#WhiteWine'],
    equivalent_classes: ['http://example.org/wine#BeverageWine'],
    disjoint_classes: ['http://example.org/wine#Beer'],
    instance_count: 52,
    annotations: [
      { predicate_iri: 'rdfs:comment', value: 'An alcoholic beverage made of fermented grape juice.', language: 'en' },
    ],
    restrictions: ['hasMaker some Winery', 'hasColor value Red'],
  }

  const mockPropertyInfo: PropertyInfo = {
    iri: 'http://example.org/wine#hasMaker',
    compact_iri: { full_iri: 'http://example.org/wine#hasMaker', prefix: 'wine', local_name: 'hasMaker' },
    label: 'has maker',
    property_kind: 'OBJECT_PROPERTY',
    domains: ['http://example.org/wine#Wine'],
    ranges: ['http://example.org/wine#Winery'],
    inverse_of: 'http://example.org/wine#producesWine',
    equivalent_properties: [],
    sub_properties: [],
    super_properties: [],
    characteristics: ['Functional', 'Asymmetric'],
    usage_count: 142,
    annotations: [
      { predicate_iri: 'rdfs:comment', value: 'Relates a wine to its producing winery.', language: 'en' },
    ],
  }

  const mockBuildStatus: BuildStatus = {
    build_id: 'bld_ca3f45ba12d4',
    status: 'ready',
    consistency: 'consistent',
    triple_count: 3648,
    inferred_count: 791,
    semantic_profile: 'wine-profile',
    reasoner_status: 'completed',
    reasoner_name: 'HermiT',
    validation_summary: 'Passed',
    unsatisfiable_classes: [],
    unsupported_constructs: [],
    findings: [],
  }

  const mockRelationship: GraphRelationship = {
    relation: 'hasMaker',
    source: { __typename: 'Wine', id: 'wine:Margaux', label: 'Château Margaux', description: null },
    target: { __typename: 'Winery', id: 'winery:MargauxEstate', label: 'Margaux Estate', description: null },
    predicate_iri: 'http://example.org/wine#hasMaker',
    predicate_label: 'has maker',
    is_inferred: false,
    source_graph: 'urn:fkg:graph:asserted',
    explanation_handle: null,
  }

  const mockInferredRelationship: GraphRelationship = {
    relation: 'locatedIn',
    source: { __typename: 'Wine', id: 'wine:Margaux', label: 'Château Margaux', description: null },
    target: { __typename: 'Region', id: 'region:France', label: 'France', description: null },
    predicate_iri: 'http://example.org/wine#locatedIn',
    predicate_label: 'located in',
    is_inferred: true,
    source_graph: 'urn:fkg:graph:inferred',
    explanation_handle: 'expl_transitive_locatedIn_987',
  }

  // 1. Resource Inspector Tests
  it('ResourceInspector renders preferred label, IRIs, multilingual labels, descriptions, and annotations', () => {
    const html = renderToString(<ResourceInspector metadata={mockResourceMetadata} />)
    expect(html).toContain('Château Margaux')
    expect(html).toContain('wine:ChateauMargaux')
    expect(html).toContain('http://example.org/wine#ChateauMargaux')
    expect(html).toContain('Premier Grand Cru Classé')
    expect(html).toContain('lang-tag')
    expect(html).toContain('fr')
    expect(html).toContain('en')
    expect(html).toContain('https://example.org/margaux.jpg')
    expect(html).toContain('urn:fkg:graph:asserted')
    expect(html).toContain('build:')
    expect(html).toContain('bld_123456')
  })

  // 2. AC-106 Non-Color Cues Test for Asserted vs Inferred Types
  it('ResourceInspector distinguishes asserted and inferred types with non-color cues (icon + text labels)', () => {
    const html = renderToString(<ResourceInspector metadata={mockResourceMetadata} />)
    // Non-color cues: Asserted text label + Inferred text label
    expect(html).toContain('Asserted Type')
    expect(html).toContain('Inferred Type')
    expect(html).toContain('Bordeaux')
    expect(html).toContain('RedWine')
    expect(html).toContain('asserted-row')
    expect(html).toContain('inferred-row')
  })

  it('ResourceInspector treats OWL_CLASS semantic_kind as a class for Class View actions', () => {
    const classMeta: ResourceMetadata = {
      ...mockResourceMetadata,
      iri: 'http://example.org/wine#Wine',
      preferred_label: 'Wine',
      semantic_kind: 'OWL_CLASS',
      asserted_types: [],
      inferred_types: [],
    }
    const html = renderToString(
      <ResourceInspector metadata={classMeta} onInspectClass={() => {}} />,
    )
    expect(html).toContain('Class View')
    expect(html).toContain('resource-kind-badge owl_class')
  })

  // 3. Class Inspector Tests
  it('ClassInspector renders class hierarchy, equivalent classes, disjoints, restrictions, and instance count', () => {
    const html = renderToString(<ClassInspector classInfo={mockClassInfo} />)
    expect(html).toContain('Wine')
    expect(html).toContain('52')
    expect(html).toContain('instances')
    expect(html).toContain('Superclasses')
    expect(html).toContain('Thing')
    expect(html).toContain('Direct Subclasses')
    expect(html).toContain('RedWine')
    expect(html).toContain('WhiteWine')
    expect(html).toContain('BeverageWine')
    expect(html).toContain('Beer')
    expect(html).toContain('hasMaker some Winery')
    expect(html).toContain('hasColor value Red')
  })

  // 4. Property Inspector Tests
  it('PropertyInspector renders property kind, domain, range, characteristics, inverse, and usage count', () => {
    const html = renderToString(<PropertyInspector propertyInfo={mockPropertyInfo} />)
    expect(html).toContain('has maker')
    expect(html).toContain('OBJECT_PROPERTY')
    expect(html).toContain('142')
    expect(html).toContain('uses')
    expect(html).toContain('Domain')
    expect(html).toContain('Range')
    expect(html).toContain('Wine')
    expect(html).toContain('Winery')
    expect(html).toContain('producesWine')
    expect(html).toContain('Functional')
    expect(html).toContain('Asymmetric')
  })

  it('PropertyInspector hides Filter by Predicate when onFilterByProperty is omitted and matches traversable names', () => {
    expect(isTraversablePredicate('http://example.org/wine#locatedIn', ['hasMaker', 'locatedIn'])).toBe(true)
    expect(isTraversablePredicate('http://example.org/wine#hasColor', ['hasMaker', 'locatedIn'])).toBe(false)
    expect(isTraversablePredicate('http://example.org/wine/locatedIn', ['locatedIn'])).toBe(true)

    const withoutFilter = renderToString(<PropertyInspector propertyInfo={mockPropertyInfo} />)
    expect(withoutFilter).not.toContain('Filter by Predicate')

    const withFilter = renderToString(
      <PropertyInspector propertyInfo={mockPropertyInfo} onFilterByProperty={() => {}} />,
    )
    expect(withFilter).toContain('Filter by Predicate')
  })

  // 5. Consistency Panel Tests
  it('ConsistencyPanel renders build status, consistency check, reasoner profile, and metrics', () => {
    const html = renderToString(<ConsistencyPanel buildStatus={mockBuildStatus} />)
    expect(html).toContain('Ontology is Consistent')
    expect(html).toContain('3,648')
    expect(html).toContain('791')
    expect(html).toContain('bld_ca3f45ba12d4')
    expect(html).toContain('HermiT')
    expect(html).toContain('All classes are satisfiable (0 unsatisfiable classes)')
    expect(html).toContain('All OWL 2 constructs in profile are supported')
  })

  it('ConsistencyPanel renders warnings and unsatisfiable classes when present', () => {
    const inconsistentStatus: BuildStatus = {
      ...mockBuildStatus,
      consistency: 'inconsistent',
      unsatisfiable_classes: ['http://example.org/wine#SourWine'],
      unsupported_constructs: ['SelfRestriction'],
      findings: [
        { severity: 'error', message: 'Contradiction in disjoint classes', focus_node: 'wine:SourWine', source_shape: null },
      ],
    }

    const html = renderToString(<ConsistencyPanel buildStatus={inconsistentStatus} />)
    expect(html).toContain('Logical Inconsistency Detected')
    expect(html).toContain('SourWine')
    expect(html).toContain('SelfRestriction')
    expect(html).toContain('Contradiction in disjoint classes')
  })

  it('ConsistencyPanel reports unknown without inventing HermiT or Passed when unverified', () => {
    const unknownStatus: BuildStatus = {
      build_id: 'bld_unknown_1',
      status: 'unknown',
      consistency: 'unknown',
      triple_count: 3648,
      inferred_count: 791,
      semantic_profile: 'fkg-wine',
      reasoner_status: null,
      reasoner_name: null,
      validation_summary: null,
      unsatisfiable_classes: [],
      unsupported_constructs: [],
      findings: [],
    }

    const html = renderToString(<ConsistencyPanel buildStatus={unknownStatus} />)
    expect(html).toContain('unknown')
    expect(html.toLowerCase()).not.toContain('hermit')
    expect(html).not.toContain('Passed')
    expect(html).not.toContain('completed')
    expect(html).not.toContain('All classes are satisfiable')
    expect(html).not.toContain('All OWL 2 constructs in profile are supported')
  })

  // 6. Provenance Panel Tests (AC-106 Non-Color Cues)
  it('ProvenancePanel distinguishes asserted facts with solid border and check icon', () => {
    const html = renderToString(
      <ProvenancePanel
        selectedRelationship={mockRelationship}
        activeBuildId="bld_ca3f45ba"
        reasonerName="HermiT"
      />,
    )
    expect(html).toContain('Asserted Fact (Direct Axiom)')
    expect(html).toContain('Château Margaux')
    expect(html).toContain('Margaux Estate')
    expect(html).toContain('has maker')
    expect(html).toContain('urn:fkg:graph:asserted')
    expect(html).toContain('This is an asserted fact directly declared in the ontology')
  })

  it('ProvenancePanel distinguishes inferred facts with non-color cues and Why explanation action', () => {
    const html = renderToString(
      <ProvenancePanel
        selectedRelationship={mockInferredRelationship}
        activeBuildId="bld_ca3f45ba"
        reasonerName="HermiT"
      />,
    )
    // Non-color cue: text label + icon
    expect(html).toContain('Inferred Fact (Derived Semantic)')
    expect(html).toContain('France')
    expect(html).toContain('urn:fkg:graph:inferred')
    expect(html).toContain('Why is this inferred? (View Proof)')
    expect(html).toContain('expl_transitive_locatedIn_987')
  })

  it('ProvenancePanel reports unknown instead of HermiT or asserted graph when provenance fields are null', () => {
    const unknownSourceInferredRel: GraphRelationship = {
      relation: 'locatedIn',
      source: { __typename: 'Wine', id: 'wine:Margaux', label: 'Château Margaux', description: null },
      target: { __typename: 'Region', id: 'region:France', label: 'France', description: null },
      predicate_iri: 'http://example.org/wine#locatedIn',
      predicate_label: 'located in',
      is_inferred: true,
      source_graph: null,
      explanation_handle: null,
    }

    const html = renderToString(
      <ProvenancePanel
        selectedRelationship={unknownSourceInferredRel}
        activeBuildId="bld_ca3f45ba"
        reasonerName={null}
      />,
    )
    expect(html).toContain('unknown')
    expect(html).not.toContain('urn:fkg:graph:asserted')
    expect(html).not.toContain('HermiT 1.4.3')
    expect(html).not.toContain('Verified consistent')
  })

  // 7. InspectorPanel Integration & State Tests
  it('InspectorPanel renders empty state when no entity is selected', () => {
    const queryClient = createTestQueryClient()
    const html = renderToString(
      <QueryClientProvider client={queryClient}>
        <InspectorPanel selectedId={null} />
      </QueryClientProvider>,
    )
    expect(html).toContain('No Entity Selected')
    expect(html).toContain('View Build Consistency')
  })

  it('InspectorPanel renders tab bar with all 5 inspector options', () => {
    const queryClient = createTestQueryClient()
    const html = renderToString(
      <QueryClientProvider client={queryClient}>
        <InspectorPanel selectedId="wine:Margaux" />
      </QueryClientProvider>,
    )
    expect(html).toContain('Resource')
    expect(html).toContain('Class')
    expect(html).toContain('Property')
    expect(html).toContain('Provenance')
    expect(html).toContain('Consistency')
  })

  it('InspectorPanel and ResourceInspector do not treat ClassicWine individual as a class', () => {
    const classicWine: ResourceMetadata = {
      ...mockResourceMetadata,
      iri: 'http://example.org/ClassicWine',
      semantic_kind: 'NAMED_INDIVIDUAL',
      asserted_types: ['http://example.org/ClassicWine'],
      inferred_types: [],
      annotations: [],
    }
    const queryClient = createTestQueryClient()
    queryClient.setQueryData(['resource-metadata', classicWine.iri], classicWine)
    const panelHtml = renderToString(
      <QueryClientProvider client={queryClient}>
        <InspectorPanel selectedId={classicWine.iri} />
      </QueryClientProvider>,
    )
    expect(panelHtml).toMatch(/id="tab-resource"[^>]*aria-selected="true"/)
    expect(panelHtml).toMatch(/id="tab-class"[^>]*aria-selected="false"/)

    const resourceHtml = renderToString(
      <ResourceInspector metadata={classicWine} onInspectClass={() => {}} />,
    )
    expect(resourceHtml).not.toContain('Class View')
  })

  it('InspectorPanel does not auto-open Property tab for annotation or RDF properties', () => {
    for (const kind of ['ANNOTATION_PROPERTY', 'RDF_PROPERTY']) {
      const propMeta: ResourceMetadata = {
        ...mockResourceMetadata,
        iri: `http://example.org/${kind}`,
        semantic_kind: kind,
        asserted_types: [`http://example.org/${kind}`],
        inferred_types: [],
        annotations: [],
      }
      const queryClient = createTestQueryClient()
      queryClient.setQueryData(['resource-metadata', propMeta.iri], propMeta)
      const panelHtml = renderToString(
        <QueryClientProvider client={queryClient}>
          <InspectorPanel selectedId={propMeta.iri} />
        </QueryClientProvider>,
      )
      expect(panelHtml).toMatch(/id="tab-resource"[^>]*aria-selected="true"/)
      expect(panelHtml).toMatch(/id="tab-property"[^>]*aria-selected="false"/)

      const resourceHtml = renderToString(
        <ResourceInspector metadata={propMeta} onInspectProperty={() => {}} />,
      )
      expect(resourceHtml).not.toContain('Property View')
    }

    const propNamedIndividual: ResourceMetadata = {
      ...mockResourceMetadata,
      iri: 'http://example.org/hasProperty',
      semantic_kind: 'NAMED_INDIVIDUAL',
      asserted_types: ['http://example.org/hasProperty'],
      inferred_types: [],
      annotations: [],
    }
    const individualHtml = renderToString(
      <ResourceInspector metadata={propNamedIndividual} onInspectProperty={() => {}} />,
    )
    expect(individualHtml).not.toContain('Property View')
  })

  it('ResourceInspector blocks unsafe URLs in img src and a href', () => {
    const unsafeMeta: ResourceMetadata = {
      ...mockResourceMetadata,
      annotations: [
        { predicate_iri: 'http://xmlns.com/foaf/0.1/depiction', value: 'javascript:alert(1)//x.png', language: null },
        { predicate_iri: 'http://xmlns.com/foaf/0.1/thumbnail', value: 'data:image/svg+xml,<svg/>', language: null },
        { predicate_iri: 'https://fkg-india.org/ontology/recipes#sourceUrl', value: 'JaVaScRiPt:alert(1)', language: null },
        { predicate_iri: 'https://fkg-india.org/ontology/recipes#sourceUrl', value: '  https://example.org/leading-space', language: null },
        { predicate_iri: 'https://fkg-india.org/ontology/recipes#sourceUrl', value: '\u0001javascript:alert(1)', language: null },
        { predicate_iri: 'https://fkg-india.org/ontology/recipes#sourceUrl', value: 'java\tscript:alert(1)', language: null },
        { predicate_iri: 'https://fkg-india.org/ontology/recipes#sourceUrl', value: 'http:/evil.example/path', language: null },
        { predicate_iri: 'https://fkg-india.org/ontology/recipes#sourceUrl', value: 'http://good.example@evil.example/path', language: null },
        { predicate_iri: 'https://fkg-india.org/ontology/recipes#sourceUrl', value: 'https://example.org/\u202egpj.exe', language: null },
        { predicate_iri: 'https://fkg-india.org/ontology/recipes#sourceUrl', value: 'https://example.org/\u200bpath', language: null },
        { predicate_iri: 'https://fkg-india.org/ontology/recipes#sourceUrl', value: `https://example.org/${'a'.repeat(2030)}`, language: null },
      ],
    }
    const html = renderToString(<ResourceInspector metadata={unsafeMeta} />)
    expect(html).not.toContain('<img')
    expect(html).not.toContain('<a ')
  })

  it('ResourceInspector renders normalized safeUrl as both href and link text', () => {
    const idnMeta: ResourceMetadata = {
      ...mockResourceMetadata,
      annotations: [
        {
          predicate_iri: 'https://fkg-india.org/ontology/recipes#sourceUrl',
          value: 'https://münchen.de/straße',
          language: null,
        },
        {
          predicate_iri: 'https://fkg-india.org/ontology/recipes#sourceUrl',
          value: 'HtTpS://example.org/mixed',
          language: null,
        },
      ],
    }
    const html = renderToString(<ResourceInspector metadata={idnMeta} />)
    expect(html).toContain('href="https://xn--mnchen-3ya.de/stra%C3%9Fe"')
    expect(html).toContain('>https://xn--mnchen-3ya.de/stra%C3%9Fe</a>')
    expect(html).toContain('href="https://example.org/mixed"')
    expect(html).toContain('>https://example.org/mixed</a>')
    expect(html).not.toContain('href="HtTpS://example.org/mixed"')
  })

  it('ResourceInspector renders sourceUrl ending in .jpg as a safe link, not an image', () => {
    const sourceUrlImageMeta: ResourceMetadata = {
      ...mockResourceMetadata,
      annotations: [
        {
          predicate_iri: 'https://fkg-india.org/ontology/recipes#sourceUrl',
          value: 'https://example.org/recipes/photo.jpg',
          language: null,
        },
      ],
    }
    const html = renderToString(<ResourceInspector metadata={sourceUrlImageMeta} />)
    expect(html).not.toContain('<img')
    expect(html).toContain('href="https://example.org/recipes/photo.jpg"')
    expect(html).toContain('target="_blank"')
    expect(html).toContain('rel="noopener noreferrer"')
  })

  it('ResourceInspector reports no source graph recorded when provenance is empty', () => {
    const emptyProvMeta: ResourceMetadata = {
      ...mockResourceMetadata,
      source_graphs: [],
      build_id: null,
    }
    const html = renderToString(<ResourceInspector metadata={emptyProvMeta} />)
    expect(html).toContain('No source graph recorded')
    expect(html).not.toContain('Default store graph')
  })

  it('semanticKind helpers enforce exact kinds, safe URLs, image predicates, and compact datatypes', () => {
    expect(isClassKind('OWL_CLASS')).toBe(true)
    expect(isClassKind('owl_class')).toBe(false)
    expect(isClassKind('NAMED_INDIVIDUAL')).toBe(false)
    expect(isClassKind(undefined)).toBe(false)

    expect(isPropertyKind('OBJECT_PROPERTY')).toBe(true)
    expect(isPropertyKind('DATATYPE_PROPERTY')).toBe(true)
    expect(isPropertyKind('ANNOTATION_PROPERTY')).toBe(false)
    expect(isPropertyKind('RDF_PROPERTY')).toBe(false)

    expect(safeExternalUrl('https://example.org/recipes/test-sprout-bowl')).toBe(
      'https://example.org/recipes/test-sprout-bowl',
    )
    expect(safeExternalUrl('http://example.org/a')).toBe('http://example.org/a')
    expect(safeExternalUrl('HtTpS://example.org/mixed')).toBe('https://example.org/mixed')
    expect(safeExternalUrl('https://münchen.de/straße')).toBe(
      'https://xn--mnchen-3ya.de/stra%C3%9Fe',
    )
    expect(safeExternalUrl('https://example.org/@chef')).toBe('https://example.org/@chef')
    const maxLenUrl = `https://example.org/${'a'.repeat(2048 - 'https://example.org/'.length)}`
    expect(maxLenUrl.length).toBe(2048)
    expect(safeExternalUrl(maxLenUrl)).toBe(maxLenUrl)

    for (const bad of [
      '',
      'javascript:alert(1)',
      'JaVaScRiPt:alert(1)',
      'javascript:alert(1)//x.png',
      'data:text/html,<script>alert(1)</script>',
      'data:image/svg+xml,<svg/>',
      'DaTa:image/png;base64,AAAA',
      'vbscript:msgbox(1)',
      'ftp://example.org/file',
      'http:/evil.example/path',
      'http:evil.example/path',
      'http:///evil.example/path',
      'http:\\\\evil.example/path',
      'http://',
      'https://?query=1',
      'https://#frag',
      'http://good.example@evil.example/path',
      'https://good.example:pass@evil.example/',
      'http://@evil.example/path',
      'http://:@evil.example/path',
      ' https://example.org/leading-space',
      '\thttps://example.org/leading-tab',
      '  javascript:alert(1)',
      'https://example.org/\nnewline',
      '\u0000https://example.org/nul',
      '\u0001javascript:alert(1)',
      'java\tscript:alert(1)',
      'https://example.org/del\u007f',
      'https://example.org/\u0085nel',
      'https://example.org/\u200bzwsp',
      'https://example.org/\u202egpj.exe',
      'https://example.org/\u2066bidi\u2069',
      'https://example.org/\u061calm',
      'https://example.org/\u2060wj',
      'https://example.org/\ufeffbom',
      `https://example.org/${'a'.repeat(2049 - 'https://example.org/'.length)}`,
      'not a url',
    ]) {
      expect(safeExternalUrl(bad)).toBeNull()
    }

    const imgMeta: ResourceMetadata = {
      ...mockResourceMetadata,
      annotations: [
        { predicate_iri: 'http://xmlns.com/foaf/0.1/depiction', value: 'javascript:alert(1)//x.png', language: null },
        { predicate_iri: 'http://xmlns.com/foaf/0.1/thumbnail', value: 'data:image/svg+xml,<svg/>', language: null },
        { predicate_iri: 'https://fkg-india.org/ontology/recipes#sourceUrl', value: 'https://example.org/photo.jpg', language: null },
        { predicate_iri: 'http://example.org/sourceImageUrl', value: 'https://example.org/photo.png', language: null },
      ],
    }
    expect(findImageUri(imgMeta)).toBeNull()
    expect(
      findImageUri({
        ...mockResourceMetadata,
        annotations: [
          { predicate_iri: 'http://xmlns.com/foaf/0.1/depiction', value: 'https://example.org/margaux.jpg', language: null },
        ],
      }),
    ).toBe('https://example.org/margaux.jpg')
    for (const pred of [
      'https://schema.org/thumbnailUrl',
      'https://schema.org/logo',
      'http://xmlns.com/foaf/0.1/img',
    ]) {
      expect(
        findImageUri({
          ...mockResourceMetadata,
          annotations: [{ predicate_iri: pred, value: 'https://example.org/icon.png', language: null }],
        }),
      ).toBe('https://example.org/icon.png')
    }

    expect(formatDatatype('http://www.w3.org/2001/XMLSchema#integer')).toBe('xsd:integer')
    expect(formatDatatype('http://www.w3.org/2001/XMLSchema#string')).toBe('xsd:string')
    expect(formatDatatype('http://www.w3.org/1999/02/22-rdf-syntax-ns#langString', null)).toBe('rdf:langString')
    expect(formatDatatype('http://www.w3.org/1999/02/22-rdf-syntax-ns#langString', undefined)).toBe('rdf:langString')
    expect(formatDatatype('http://www.w3.org/1999/02/22-rdf-syntax-ns#langString', 'hi')).toBeNull()
    expect(formatDatatype('http://www.w3.org/2001/XMLSchema#')).toBe('http://www.w3.org/2001/XMLSchema#')
    expect(formatDatatype('http://www.w3.org/1999/02/22-rdf-syntax-ns#')).toBe('http://www.w3.org/1999/02/22-rdf-syntax-ns#')
    expect(formatDatatype('http://example.org/custom#unit')).toBe('unit')
    expect(formatDatatype(null)).toBeNull()
    expect(formatDatatype(undefined)).toBeNull()
  })

  it('ResourceInspector renders datatype chips, hides redundant rdf:langString, and tags rows', () => {
    const typedMeta: ResourceMetadata = {
      ...mockResourceMetadata,
      annotations: [
        {
          predicate_iri: 'https://fkg-india.org/ontology/recipes#prepTimeMinutes',
          value: '15',
          language: null,
          datatype: 'http://www.w3.org/2001/XMLSchema#integer',
        },
        {
          predicate_iri: 'http://www.w3.org/2004/02/skos/core#altLabel',
          value: 'अंकुरित दाल',
          language: 'hi',
          datatype: 'http://www.w3.org/1999/02/22-rdf-syntax-ns#langString',
        },
      ],
    }
    const html = renderToString(<ResourceInspector metadata={typedMeta} />)
    expect(html).toContain('data-testid="annotation-row"')
    expect(html).toContain('data-predicate="https://fkg-india.org/ontology/recipes#prepTimeMinutes"')
    expect(html).toContain('xsd:integer')
    expect(html).toContain('title="http://www.w3.org/2001/XMLSchema#integer"')
    expect(html).toContain('@<!-- -->hi')
    expect(html).not.toContain('rdf:langString')
  })

  it('InspectorPanel defaults to the Class tab when cached metadata has semantic_kind OWL_CLASS', () => {
    const queryClient = createTestQueryClient()
    const classIri = 'http://example.org/wine#Wine'
    const classMeta: ResourceMetadata = {
      ...mockResourceMetadata,
      iri: classIri,
      preferred_label: 'Wine',
      semantic_kind: 'OWL_CLASS',
      asserted_types: [],
      inferred_types: [],
    }
    queryClient.setQueryData(['resource-metadata', classIri], classMeta)
    const html = renderToString(
      <QueryClientProvider client={queryClient}>
        <InspectorPanel selectedId={classIri} />
      </QueryClientProvider>,
    )
    expect(html).toMatch(/id="tab-class"[^>]*aria-selected="true"/)
  })

  it('ResourceInspector shortens the build chip id and lowercases the kind badge class', () => {
    const buildId = 'bld_0123456789abcdef'
    const meta: ResourceMetadata = {
      ...mockResourceMetadata,
      semantic_kind: 'OBJECT_PROPERTY',
      build_id: buildId,
    }
    const html = renderToString(<ResourceInspector metadata={meta} />)
    expect(html).toContain(`title="Store Build: ${buildId}"`)
    expect(html).toContain('<span>build:<!-- -->bld_012345</span>')
    expect(html).toContain('class="resource-kind-badge object_property"')
  })
})
