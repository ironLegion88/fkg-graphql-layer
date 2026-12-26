import { buildSchema, execute, Kind, parse, validate } from 'graphql'
import type { FieldNode, OperationDefinitionNode } from 'graphql'
import { describe, expect, it } from 'vitest'
import sdl from '../../../docs/schema.graphql?raw'
import pathBuilderSource from '../exploration/PathBuilder.tsx?raw'
import entityComparisonSource from '../exploration/EntityComparison.tsx?raw'
import commandPaletteSource from '../navigation/CommandPalette.tsx?raw'
import { mockEntities, mockGraphQLResponse } from '../testing/mockGraphQL'
import { graphDocuments } from './graph'

const schema = buildSchema(sdl)
const iri = mockEntities.recipeBiryani.id

const variableTable: Record<keyof typeof graphDocuments, Record<string, unknown>> = {
  GetActiveProfile: {},
  SearchEntities: { query: 'biryani' },
  ExpandGraph: { id: iri, direction: 'BOTH', includeInferred: true },
  ListClasses: { limit: 10, offset: 0 },
  ListProperties: { limit: 10, offset: 0 },
  GetClassInfo: { iri: 'http://foodkg.org/ontology/food#Recipe' },
  GetPropertyInfo: { iri: 'http://foodkg.org/ontology/food#hasIngredient' },
  GetResourceMetadata: { iri },
  GetExpansionPreview: { id: iri },
  AdvancedSearch: { options: { query: 'biryani' } },
  GetBuildStatus: {},
  FindPath: { sourceId: iri, targetId: mockEntities.dishBiryani.id },
  CompareEntities: { idA: iri, idB: mockEntities.dishBiryani.id },
  GetExplanation: { handle: 'h1' },
  GetOverview: {},
  GetClassInstances: { classIri: 'http://foodkg.org/ontology/food#Recipe', limit: 5 },
}

function rootFields(document: string): string[] {
  const operation = parse(document).definitions.find(
    (definition): definition is OperationDefinitionNode =>
      definition.kind === Kind.OPERATION_DEFINITION,
  )
  return (operation?.selectionSet.selections ?? [])
    .filter((selection): selection is FieldNode => selection.kind === Kind.FIELD)
    .map((field) => field.alias?.value ?? field.name.value)
}

// The mock carries __typename only so interface fields can resolve; it is not part of the contract.
function withoutTypename(value: unknown): unknown {
  return JSON.parse(JSON.stringify(value), (key, entry) => (key === '__typename' ? undefined : entry))
}

describe('frontend documents against the API contract', () => {
  it.each(Object.entries(graphDocuments))('%s is valid against docs/schema.graphql', (_name, document) => {
    expect(validate(schema, parse(document))).toEqual([])
  })

  it.each(Object.entries(graphDocuments))('%s executes against its mock response', async (name, document) => {
    const variables = variableTable[name as keyof typeof graphDocuments]
    const { data } = mockGraphQLResponse(document, variables)
    const result = await execute({
      schema,
      document: parse(document),
      rootValue: data,
      variableValues: variables,
    })

    expect(result.errors).toBeUndefined()
    const expected = Object.fromEntries(rootFields(document).map((key) => [key, data[key]]))
    expect(withoutTypename(result.data)).toEqual(withoutTypename(expected))
  })

  it('avoids legacy query fields in graph documents', () => {
    const legacyFields = new Set([
      'get_wine',
      'search_entities',
      'get_neighbors',
      'get_relationships',
      'expand',
    ])
    const offendingDocuments = Object.entries(graphDocuments)
      .filter(([, document]) => {
        const operation = parse(document).definitions.find(
          (definition): definition is OperationDefinitionNode =>
            definition.kind === Kind.OPERATION_DEFINITION,
        )
        return (operation?.selectionSet.selections ?? []).some(
          (selection) => selection.kind === Kind.FIELD && legacyFields.has(selection.name.value),
        )
      })
      .map(([name]) => name)

    expect(offendingDocuments).toEqual([])
  })

  it('avoids legacy searchEntities imports in panels', () => {
    const legacyImport = /import\s*\{[^}]*\bsearchEntities\b[^}]*\}\s*from\s*['"]\.\.\/api\/graph['"]/
    const offendingPanels = [
      ['PathBuilder.tsx', pathBuilderSource],
      ['EntityComparison.tsx', entityComparisonSource],
      ['CommandPalette.tsx', commandPaletteSource],
    ]
      .filter(([, source]) => legacyImport.test(source))
      .map(([filename]) => filename)

    expect(offendingPanels).toEqual([])
  })
})
