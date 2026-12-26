import { describe, expect, it } from 'vitest'

import type { ExplorerSession, GraphEntity, GraphExpansion, GraphPath, GraphRelationship } from '../interfaces/models'
import {
  applyRedo,
  applyUndo,
  canonicalExpansionFilterKey,
  capGraphToLimits,
  collapseExpansion,
  collapseNodeExpansion,
  emptyGraph,
  entityFilterCursorKey,
  executeExpansionTargets,
  getPendingExpansionTargets,
  graphWorkspaceReducer,
  initialGraphWorkspaceState,
  initialUndoRedoStack,
  isGraphMutationAction,
  mergeExpansion,
  planPreviewExpansion,
  pushUndoExpansion,
  redoExpansion,
  relationshipKey,
  relationshipsForEntity,
  removeNode,
  shouldClearPendingCompatibility,
  undoExpansion,
} from './state'

function entity(id: string): GraphEntity {
  return { __typename: 'Wine', id, label: id, description: null }
}

function relationship(source: GraphEntity, target: GraphEntity, relation: string, is_inferred = false): GraphRelationship {
  return {
    source,
    target,
    relation,
    predicate_iri: null,
    predicate_label: null,
    is_inferred,
    source_graph: null,
    explanation_handle: null,
  }
}

function expansion(center: GraphEntity, relationships: GraphRelationship[]): GraphExpansion {
  return {
    center,
    nodes: relationships.map((edge) => edge.target),
    relationships,
    page_info: { truncated: false, next_cursor: null },
  }
}

describe('bounded graph state', () => {
  it('enforces node and edge limits without dangling relationships', () => {
    const center = entity('center')
    const edges = [
      relationship(center, entity('one'), 'related'),
      relationship(center, entity('two'), 'related'),
      relationship(center, entity('three'), 'related'),
    ]

    const result = mergeExpansion(emptyGraph, expansion(center, edges), {
      maxNodes: 2,
      maxEdges: 1,
    })

    expect(Object.keys(result.graph.entities)).toEqual(['center', 'one'])
    expect(Object.keys(result.graph.relationships)).toHaveLength(1)
    expect(result.rejectedNodes).toBe(2)
    expect(result.rejectedRelationships).toBe(2)
    expect(result.limitReached).toBe(true)
  })

  it('deduplicates repeated nodes and relationships', () => {
    const center = entity('center')
    const edge = relationship(center, entity('one'), 'related')
    const first = mergeExpansion(emptyGraph, expansion(center, [edge]))
    const second = mergeExpansion(first.graph, expansion(center, [edge]))

    expect(Object.keys(second.graph.entities)).toHaveLength(2)
    expect(Object.keys(second.graph.relationships)).toHaveLength(1)
    expect(second.record.addedNodeIds).toEqual([])
    expect(second.record.addedRelationshipIds).toEqual([])
  })

  it('collapses introduced elements but retains nodes used by later edges', () => {
    const center = entity('center')
    const shared = entity('shared')
    const firstEdge = relationship(center, shared, 'first')
    const first = mergeExpansion(emptyGraph, expansion(center, [firstEdge]))
    const laterCenter = entity('later')
    const laterEdge = relationship(laterCenter, shared, 'second')
    const later = mergeExpansion(first.graph, expansion(laterCenter, [laterEdge]))

    const collapsed = collapseExpansion(later.graph, first.record)

    expect(collapsed.relationships[relationshipKey(firstEdge)]).toBeUndefined()
    expect(collapsed.entities.shared).toEqual(shared)
    expect(collapsed.relationships[relationshipKey(laterEdge)]).toEqual(laterEdge)
  })

  it('returns selected relationships in stable relation order', () => {
    const center = entity('center')
    const edges = [
      relationship(center, entity('two'), 'zeta'),
      relationship(center, entity('one'), 'alpha'),
    ]
    const graph = mergeExpansion(emptyGraph, expansion(center, edges)).graph

    expect(relationshipsForEntity(graph, center.id).map((edge) => edge.relation)).toEqual([
      'alpha',
      'zeta',
    ])
  })

  describe('undo and redo expansions (GE-004)', () => {
    it('removes introduced nodes and edges on undo, and restores on redo', () => {
      const center = entity('root')
      const target = entity('child')
      const edge = relationship(center, target, 'linksTo')
      const merged = mergeExpansion(emptyGraph, expansion(center, [edge]))

      expect(merged.graph.entities.child).toBeDefined()
      expect(merged.graph.relationships[relationshipKey(edge)]).toBeDefined()

      // Undo expansion
      const undone = undoExpansion(merged.graph, merged.record)
      expect(undone.entities.child).toBeUndefined()
      expect(undone.relationships[relationshipKey(edge)]).toBeUndefined()
      // Center node was also newly added in this expansion
      expect(undone.entities.root).toBeUndefined()

      // Redo expansion
      const redone = redoExpansion(undone, merged.record)
      expect(redone.entities.child).toEqual(target)
      expect(redone.entities.root).toEqual(center)
      expect(redone.relationships[relationshipKey(edge)]).toEqual(edge)
    })

    it('preserves shared nodes during undo when another relationship references them', () => {
      const center1 = entity('n1')
      const center2 = entity('n2')
      const shared = entity('shared')
      const edge1 = relationship(center1, shared, 'rel1')
      const edge2 = relationship(center2, shared, 'rel2')

      const step1 = mergeExpansion(emptyGraph, expansion(center1, [edge1]))
      const step2 = mergeExpansion(step1.graph, expansion(center2, [edge2]))

      // Undo step 1
      const undone = undoExpansion(step2.graph, step1.record)
      expect(undone.relationships[relationshipKey(edge1)]).toBeUndefined()
      expect(undone.relationships[relationshipKey(edge2)]).toBeDefined()
      expect(undone.entities.shared).toEqual(shared)
    })

    it('manages undo/redo stack transitions correctly', () => {
      let stack = initialUndoRedoStack
      const n1 = entity('node1')
      const n2 = entity('node2')
      const exp1 = mergeExpansion(emptyGraph, expansion(n1, [relationship(n1, n2, 'rel')]))

      stack = pushUndoExpansion(stack, exp1.record)
      expect(stack.undoStack).toHaveLength(1)
      expect(stack.redoStack).toHaveLength(0)

      // Apply undo
      const undoResult = applyUndo(exp1.graph, stack)
      expect(undoResult.undoneRecord).not.toBeNull()
      expect(undoResult.stack.undoStack).toHaveLength(0)
      expect(undoResult.stack.redoStack).toHaveLength(1)
      expect(undoResult.graph.entities.node2).toBeUndefined()

      // Apply redo
      const redoResult = applyRedo(undoResult.graph, undoResult.stack)
      expect(redoResult.redoneRecord).not.toBeNull()
      expect(redoResult.stack.undoStack).toHaveLength(1)
      expect(redoResult.stack.redoStack).toHaveLength(0)
      expect(redoResult.graph.entities.node2).toEqual(n2)
    })

    it('clears redo stack when a new expansion is pushed', () => {
      let stack = initialUndoRedoStack
      const n1 = entity('node1')
      const n2 = entity('node2')
      const n3 = entity('node3')
      const exp1 = mergeExpansion(emptyGraph, expansion(n1, [relationship(n1, n2, 'rel1')]))
      const exp2 = mergeExpansion(exp1.graph, expansion(n2, [relationship(n2, n3, 'rel2')]))

      stack = pushUndoExpansion(stack, exp1.record)
      const undoRes = applyUndo(exp1.graph, stack)
      expect(undoRes.stack.redoStack).toHaveLength(1)

      // New expansion should clear redoStack
      stack = pushUndoExpansion(undoRes.stack, exp2.record)
      expect(stack.undoStack).toHaveLength(1)
      expect(stack.redoStack).toHaveLength(0)
    })
  })

  describe('node and expansion manipulation (GE-005)', () => {
    it('removes a node and its attached relationships', () => {
      const a = entity('a')
      const b = entity('b')
      const c = entity('c')
      const edgeAB = relationship(a, b, 'toB')
      const edgeBC = relationship(b, c, 'toC')

      const g = mergeExpansion(emptyGraph, expansion(a, [edgeAB, edgeBC])).graph
      expect(Object.keys(g.entities)).toHaveLength(3)

      const afterRemove = removeNode(g, 'b')
      expect(afterRemove.entities.b).toBeUndefined()
      expect(afterRemove.entities.a).toEqual(a)
      expect(afterRemove.entities.c).toEqual(c)
      expect(afterRemove.relationships[relationshipKey(edgeAB)]).toBeUndefined()
      expect(afterRemove.relationships[relationshipKey(edgeBC)]).toBeUndefined()
    })

    it('collapses the latest expansion involving a node', () => {
      const root = entity('root')
      const leaf1 = entity('leaf1')
      const leaf2 = entity('leaf2')
      const exp1 = mergeExpansion(emptyGraph, expansion(root, [relationship(root, leaf1, 'branch1')]))
      const exp2 = mergeExpansion(exp1.graph, expansion(leaf1, [relationship(leaf1, leaf2, 'branch2')]))

      let stack = pushUndoExpansion(initialUndoRedoStack, exp1.record)
      stack = pushUndoExpansion(stack, exp2.record)

      // Collapse expansion involving leaf1
      const res = collapseNodeExpansion(exp2.graph, 'leaf1', stack)
      expect(res.collapsedRecord).not.toBeNull()
      expect(res.graph.entities.leaf2).toBeUndefined()
      expect(res.graph.entities.leaf1).toEqual(leaf1)
      expect(res.stack.undoStack).toHaveLength(1)
      expect(res.stack.undoStack[0].centerId).toBe('root')
    })
  })

  describe('graphWorkspaceReducer and visible budget enforcement (C1, C2)', () => {
    it('select-then-undo keeps the selected center entity and redo restores neighbors', () => {
      const root = entity('BancroftChardonnay')
      const winery = entity('Bancroft')
      const region = entity('NapaRegion')
      const exp = expansion(root, [
        relationship(root, winery, 'hasMaker'),
        relationship(root, region, 'locatedIn'),
      ])

      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: root,
        requestId: 1,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: exp,
        requestId: 1,
      })
      expect(Object.keys(state.graph.entities)).toHaveLength(3)
      expect(Object.keys(state.graph.relationships)).toHaveLength(2)

      state = graphWorkspaceReducer(state, { type: 'UNDO' })
      expect(Object.keys(state.graph.entities)).toEqual(['BancroftChardonnay'])
      expect(Object.keys(state.graph.relationships)).toHaveLength(0)
      expect(state.selectedId).toBe('BancroftChardonnay')

      state = graphWorkspaceReducer(state, { type: 'REDO' })
      expect(Object.keys(state.graph.entities)).toHaveLength(3)
      expect(Object.keys(state.graph.relationships)).toHaveLength(2)
      expect(state.selectedId).toBe('BancroftChardonnay')
    })

    it('ignores stale APPLY_EXPANSION, EXPANSION_FAILED, and DRILL_DOWN_REPLACE responses', () => {
      const alsace = entity('AlsaceRegion')
      const french = entity('FrenchRegion')
      const arroyo = entity('ArroyoGrandeRegion')
      const california = entity('CaliforniaRegion')

      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: alsace,
        requestId: 1,
      })
      state = graphWorkspaceReducer(state, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: arroyo,
        requestId: 2,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: expansion(arroyo, [relationship(arroyo, california, 'locatedIn')]),
        requestId: 2,
      })
      expect(Object.keys(state.graph.entities)).toHaveLength(3)

      const afterStaleSuccess = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: expansion(alsace, [relationship(alsace, french, 'locatedIn')]),
        requestId: 1,
      })
      expect(afterStaleSuccess).toBe(state)
      expect(afterStaleSuccess.graph.entities.FrenchRegion).toBeUndefined()

      const afterStaleError = graphWorkspaceReducer(state, {
        type: 'EXPANSION_FAILED',
        requestId: 1,
        message: 'Delayed error',
      })
      expect(afterStaleError).toBe(state)

      const afterStaleDrillDown = graphWorkspaceReducer(state, {
        type: 'DRILL_DOWN_REPLACE',
        entities: { [french.id]: french },
        selectedId: french.id,
        requestId: 1,
      })
      expect(afterStaleDrillDown).toBe(state)
    })

    it('advances latestRequestId on UNDO, REDO, RESET_GRAPH, RESTORE_SESSION, and RESTORE_DEEP_LINK', () => {
      const a = entity('a')
      const b = entity('b')
      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: a,
        requestId: 1,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: expansion(a, [relationship(a, b, 'rel')]),
        requestId: 1,
      })

      const inFlightId = 2
      state = graphWorkspaceReducer(state, { type: 'BEGIN_EXPANSION_REQUEST', requestId: inFlightId })

      const afterUndo = graphWorkspaceReducer(state, { type: 'UNDO' })
      expect(afterUndo.latestRequestId).toBeGreaterThan(inFlightId)
      expect(
        graphWorkspaceReducer(afterUndo, {
          type: 'APPLY_EXPANSION',
          expansion: expansion(a, [relationship(a, entity('late'), 'rel')]),
          requestId: inFlightId,
        }),
      ).toBe(afterUndo)

      const afterRedo = graphWorkspaceReducer(afterUndo, { type: 'REDO' })
      expect(afterRedo.latestRequestId).toBeGreaterThan(afterUndo.latestRequestId)

      const afterReset = graphWorkspaceReducer(afterRedo, { type: 'RESET_GRAPH' })
      expect(afterReset.latestRequestId).toBeGreaterThan(afterRedo.latestRequestId)

      const afterDeepLink = graphWorkspaceReducer(afterReset, {
        type: 'RESTORE_DEEP_LINK',
        entities: { a },
        preferredSelectedId: 'a',
      })
      expect(afterDeepLink.latestRequestId).toBeGreaterThan(afterReset.latestRequestId)

      const session: ExplorerSession = {
        version: '1.0.0',
        profile_id: 'fkg-wine',
        build_id: null,
        created_at: '2026-12-07T00:00:00Z',
        updated_at: '2026-12-07T00:00:00Z',
        entities: { a },
        relationships: {},
        selected_id: 'a',
        camera: { zoom: 1, pan: { x: 0, y: 0 } },
        pinned_nodes: [],
        layout_name: 'breadthfirst',
        direction: 'BOTH',
        include_inferred: true,
      }
      const afterSession = graphWorkspaceReducer(afterDeepLink, {
        type: 'RESTORE_SESSION',
        session,
        source: 'manual',
      })
      expect(afterSession.latestRequestId).toBeGreaterThan(afterDeepLink.latestRequestId)
    })

    it('replaces existing graph on DRILL_DOWN_REPLACE, enforces limits, and merges subsequent expansions', () => {
      const prior = entity('BancroftChardonnay')
      const priorNeighbor = entity('NapaRegion')
      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: prior,
        requestId: 1,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: expansion(prior, [relationship(prior, priorNeighbor, 'locatedIn')]),
        requestId: 1,
      })

      const w1 = entity('ClosDeLaPoussie')
      const w2 = entity('ChateauDYquem')
      const w3 = entity('ExtraWinery')
      state = graphWorkspaceReducer(state, {
        type: 'BEGIN_DRILL_DOWN',
        requestId: 2,
        breadcrumb: { classIri: 'wine:Winery', label: 'Winery', instanceCount: 3 },
      })
      state = graphWorkspaceReducer(
        state,
        {
          type: 'DRILL_DOWN_REPLACE',
          entities: { [w1.id]: w1, [w2.id]: w2, [w3.id]: w3 },
          selectedId: w1.id,
          requestId: 2,
        },
        { maxNodes: 2, maxEdges: 10 },
      )
      expect(Object.keys(state.graph.entities)).toEqual(['ClosDeLaPoussie', 'ChateauDYquem'])
      expect(state.undoRedoStack.undoStack).toHaveLength(0)
      expect(state.notice).toContain('limit reached')

      const wine = entity('ClosDeLaPoussieSancerre')
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: expansion(w1, [relationship(wine, w1, 'hasMaker')]),
        requestId: 2,
      })
      expect(Object.keys(state.graph.entities)).toHaveLength(3)
      expect(Object.keys(state.graph.relationships)).toHaveLength(1)
    })

    it('caps RESTORE_DEEP_LINK at 500 entities and selects a valid kept node', () => {
      const entities: Record<string, GraphEntity> = {}
      for (let i = 1; i <= 600; i++) {
        const id = `wine:Entity_${String(i).padStart(3, '0')}`
        entities[id] = entity(id)
      }

      const state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'RESTORE_DEEP_LINK',
        entities,
        preferredSelectedId: 'wine:Entity_550',
      })

      expect(Object.keys(state.graph.entities)).toHaveLength(500)
      expect(Object.keys(state.graph.relationships)).toHaveLength(0)
      expect(state.selectedId).toBe('wine:Entity_001')
      expect(state.notice).toContain('500')
      expect(state.notice).toContain('limit reached')
    })

    it('caps RESTORE_SESSION at 500/1000, drops dangling edges, and reconciles pins and selection', () => {
      const entities: Record<string, GraphEntity> = {}
      for (let i = 1; i <= 600; i++) {
        const id = `wine:Entity_${String(i).padStart(3, '0')}`
        entities[id] = entity(id)
      }
      const relationships: Record<string, GraphRelationship> = {}
      // Add an edge involving an entity beyond the 500 cap first
      const danglingRel = relationship(entities['wine:Entity_001'], entities['wine:Entity_599'], 'locatedIn')
      relationships[relationshipKey(danglingRel)] = danglingRel
      for (let k = 0; k < 1100; k++) {
        const srcIdx = (k % 500) + 1
        const step = Math.floor(k / 500) + 1
        const tgtIdx = ((srcIdx - 1 + step) % 500) + 1
        const rel = relationship(
          entities[`wine:Entity_${String(srcIdx).padStart(3, '0')}`],
          entities[`wine:Entity_${String(tgtIdx).padStart(3, '0')}`],
          'locatedIn',
        )
        relationships[relationshipKey(rel)] = rel
      }

      const cappedCheck = capGraphToLimits(entities, relationships)
      expect(cappedCheck.rejectedNodes).toBe(100)
      expect(cappedCheck.rejectedRelationships).toBe(101)

      const session: ExplorerSession = {
        version: '1.0.0',
        profile_id: 'fkg-wine',
        build_id: null,
        created_at: '2026-12-07T00:00:00Z',
        updated_at: '2026-12-07T00:00:00Z',
        entities,
        relationships,
        selected_id: 'wine:Entity_580',
        camera: { zoom: 1, pan: { x: 0, y: 0 } },
        pinned_nodes: ['wine:Entity_001', 'wine:Entity_580'],
        layout_name: 'breadthfirst',
        direction: 'BOTH',
        include_inferred: true,
        name: 'Large Session',
      }

      const state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'RESTORE_SESSION',
        session,
        source: 'manual',
      })

      expect(Object.keys(state.graph.entities)).toHaveLength(500)
      expect(Object.keys(state.graph.relationships)).toHaveLength(1000)
      expect(state.graph.relationships[relationshipKey(danglingRel)]).toBeUndefined()
      expect(state.selectedId).toBe('wine:Entity_001')
      expect(state.pinnedNodeIds).toEqual(['wine:Entity_001'])
      expect(state.undoRedoStack.undoStack).toHaveLength(0)
      expect(state.notice).toContain('limit reached')
    })

    it('HIGHLIGHT_PATH enforces 500/1000 limits, preserves step direction/provenance, and is undoable', () => {
      const seedEntities: Record<string, GraphEntity> = {}
      const seedRelationships: Record<string, GraphRelationship> = {}
      for (let i = 1; i <= 498; i++) {
        seedEntities[`n${i}`] = entity(`n${i}`)
      }
      for (let i = 1; i <= 497; i++) {
        const rel = relationship(seedEntities[`n${i}`], seedEntities[`n${i + 1}`], 'next')
        seedRelationships[relationshipKey(rel)] = rel
      }
      for (let i = 1; i <= 497; i++) {
        const rel = relationship(seedEntities[`n${i}`], seedEntities[`n${((i + 1) % 498) + 1}`], 'jump')
        seedRelationships[relationshipKey(rel)] = rel
      }
      for (let i = 1; i <= 5; i++) {
        const rel = relationship(seedEntities[`n${i}`], seedEntities[`n${i + 10}`], 'extra')
        seedRelationships[relationshipKey(rel)] = rel
      }
      expect(Object.keys(seedRelationships)).toHaveLength(999)

      const startState = {
        ...initialGraphWorkspaceState,
        graph: { entities: seedEntities, relationships: seedRelationships },
      }

      const p0 = entity('USRegion')
      const p1 = entity('CaliforniaRegion')
      const p2 = entity('NapaRegion')
      const p3 = entity('BancroftChardonnay')
      const path: GraphPath = {
        entities: [p0, p1, p2, p3],
        relations: ['locatedIn', 'locatedIn', 'locatedIn'],
        steps: [
          {
            source: p1,
            target: p0,
            relation: 'locatedIn',
            direction: 'INCOMING',
            predicate_iri: 'wine:locatedIn',
            predicate_label: 'locatedIn',
            is_inferred: true,
            source_graph: 'urn:fkg:graph:inferred',
            explanation_handle: null,
          },
          {
            source: p2,
            target: p1,
            relation: 'locatedIn',
            direction: 'INCOMING',
            predicate_iri: 'wine:locatedIn',
            predicate_label: 'locatedIn',
            is_inferred: false,
            source_graph: 'urn:fkg:graph:asserted',
            explanation_handle: null,
          },
          {
            source: p3,
            target: p2,
            relation: 'locatedIn',
            direction: 'INCOMING',
            predicate_iri: 'wine:locatedIn',
            predicate_label: 'locatedIn',
            is_inferred: false,
            source_graph: 'urn:fkg:graph:asserted',
            explanation_handle: null,
          },
        ],
      }

      const highlighted = graphWorkspaceReducer(startState, {
        type: 'HIGHLIGHT_PATH',
        path,
      })

      expect(Object.keys(highlighted.graph.entities)).toHaveLength(500)
      expect(Object.keys(highlighted.graph.relationships)).toHaveLength(1000)
      const keptEdge = highlighted.graph.relationships[`${p1.id}|locatedIn|${p0.id}`]
      expect(keptEdge).toBeDefined()
      expect(keptEdge.is_inferred).toBe(true)
      expect(keptEdge.source_graph).toBe('urn:fkg:graph:inferred')
      expect(highlighted.notice).toContain('limit reached')

      const undone = graphWorkspaceReducer(highlighted, { type: 'UNDO' })
      expect(Object.keys(undone.graph.entities)).toHaveLength(498)
      expect(Object.keys(undone.graph.relationships)).toHaveLength(999)

      // Empty path is a safe no-op
      expect(
        graphWorkspaceReducer(startState, {
          type: 'HIGHLIGHT_PATH',
          path: { entities: [], relations: [] },
        }),
      ).toBe(startState)
    })

    it('REMOVE_NODE prunes pins and edges, and UNDO restores node, edges, and pin state', () => {
      const a = entity('a')
      const b = entity('b')
      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: a,
        requestId: 1,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: expansion(a, [relationship(a, b, 'rel')]),
        requestId: 1,
      })
      state = graphWorkspaceReducer(state, { type: 'TOGGLE_PIN_NODE', nodeId: 'b' })
      expect(state.pinnedNodeIds).toEqual(['b'])

      state = graphWorkspaceReducer(state, { type: 'REMOVE_NODE', nodeId: 'b' })
      expect(state.graph.entities.b).toBeUndefined()
      expect(Object.keys(state.graph.relationships)).toHaveLength(0)
      expect(state.pinnedNodeIds).toEqual([])

      // Collapse must not reverse a deletion record
      const collapseAttempt = graphWorkspaceReducer(state, {
        type: 'COLLAPSE_NODE_EXPANSION',
        nodeId: 'b',
      })
      expect(collapseAttempt.graph.entities.b).toBeUndefined()

      // Undo restores node b, its edge, and its pin state
      const restored = graphWorkspaceReducer(state, { type: 'UNDO' })
      expect(restored.graph.entities.b).toEqual(b)
      expect(Object.keys(restored.graph.relationships)).toHaveLength(1)
      expect(restored.pinnedNodeIds).toEqual(['b'])

      // Redo re-applies removal of node b and pin state
      const reRemoved = graphWorkspaceReducer(restored, { type: 'REDO' })
      expect(reRemoved.graph.entities.b).toBeUndefined()
      expect(reRemoved.pinnedNodeIds).toEqual([])
    })
  })

  describe('cursor-per-filter state (C3)', () => {
    it('canonicalizes filter options deterministically regardless of relation order or whitespace', () => {
      expect(
        canonicalExpansionFilterKey({
          direction: 'BOTH',
          relations: [' madeFromGrape ', 'hasMaker', 'hasMaker', ''],
          includeInferred: true,
        }),
      ).toBe(canonicalExpansionFilterKey({ relations: ['hasMaker', 'madeFromGrape'] }))
      expect(canonicalExpansionFilterKey()).toBe('{"d":"BOTH","r":[],"i":true}')
    })

    it('stores cursors independently per entity and filter and preserves lossless undo/redo', () => {
      const meal = entity('MealType_Fasting_Meal')
      const r1 = entity('Recipe_1')
      const r2 = entity('Recipe_2')
      const r3 = entity('Recipe_3')
      const bothFilter = { direction: 'BOTH' as const, relations: [], includeInferred: true }
      const outFilter = { direction: 'OUTGOING' as const, relations: [], includeInferred: true }
      const bothKey = entityFilterCursorKey(meal.id, bothFilter)
      const outKey = entityFilterCursorKey(meal.id, outFilter)

      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: meal,
        requestId: 1,
      })

      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: meal,
          nodes: [r1],
          relationships: [relationship(r1, meal, 'hasMealType')],
          page_info: { truncated: true, next_cursor: 'cursor-both-p2' },
        },
        requestId: 1,
        filterOptions: bothFilter,
      })
      expect(state.nextCursorByFilter[bothKey]).toBe('cursor-both-p2')
      expect(state.nextCursorByFilter[outKey]).toBeUndefined()
      expect(state.notice).toBe('More relationships are available for this entity.')

      // Different filter does not clobber the BOTH cursor
      state = graphWorkspaceReducer(state, {
        type: 'BEGIN_EXPANSION_REQUEST',
        requestId: 2,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: meal,
          nodes: [r2],
          relationships: [relationship(meal, r2, 'pair')],
          page_info: { truncated: true, next_cursor: 'cursor-out-p2' },
        },
        requestId: 2,
        filterOptions: outFilter,
      })
      expect(state.nextCursorByFilter[bothKey]).toBe('cursor-both-p2')
      expect(state.nextCursorByFilter[outKey]).toBe('cursor-out-p2')

      // Advancing BOTH page 2 clears BOTH cursor while leaving OUTGOING intact
      state = graphWorkspaceReducer(state, {
        type: 'BEGIN_EXPANSION_REQUEST',
        requestId: 3,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: meal,
          nodes: [r3],
          relationships: [relationship(r3, meal, 'hasMealType')],
          page_info: { truncated: false, next_cursor: null },
        },
        requestId: 3,
        filterOptions: bothFilter,
      })
      expect(state.nextCursorByFilter[bothKey]).toBeUndefined()
      expect(state.nextCursorByFilter[outKey]).toBe('cursor-out-p2')

      // Undo page 2 restores cursor-both-p2; redo clears it again
      const undoneP2 = graphWorkspaceReducer(state, { type: 'UNDO' })
      expect(undoneP2.nextCursorByFilter[bothKey]).toBe('cursor-both-p2')
      expect(undoneP2.nextCursorByFilter[outKey]).toBe('cursor-out-p2')

      const redoneP2 = graphWorkspaceReducer(undoneP2, { type: 'REDO' })
      expect(redoneP2.nextCursorByFilter[bothKey]).toBeUndefined()
      expect(redoneP2.nextCursorByFilter[outKey]).toBe('cursor-out-p2')
    })

    it('clears cursor when visible limit is reached, preserves bucket notices, and prunes on remove/collapse', () => {
      const a = entity('EntityA')
      const b = entity('EntityB')
      const n1 = entity('N1')
      const n2 = entity('N2')
      const keyA = entityFilterCursorKey(a.id, { direction: 'OUTGOING' })
      const keyB = entityFilterCursorKey(b.id, { direction: 'INCOMING' })

      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: a,
        requestId: 1,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: a,
          nodes: [n1],
          relationships: [relationship(a, n1, 'relA')],
          page_info: { truncated: true, next_cursor: 'cursor-a-1' },
        },
        requestId: 1,
        filterOptions: { direction: 'OUTGOING' },
      })
      // Second sequential bucket (non-truncated) with preserveNotice keeps truncation notice
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: a,
          nodes: [n2],
          relationships: [relationship(n2, a, 'relB')],
          page_info: { truncated: false, next_cursor: null },
        },
        requestId: 1,
        filterOptions: { direction: 'INCOMING' },
        preserveNotice: true,
      })
      expect(state.notice).toBe('More relationships are available for this entity.')
      expect(state.nextCursorByFilter[keyA]).toBe('cursor-a-1')

      // Collapse a separate later expansion on EntityA: earlier OUTGOING cursor stays intact
      const nLater = entity('NLater')
      state = graphWorkspaceReducer(state, {
        type: 'BEGIN_EXPANSION_REQUEST',
        requestId: 2,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: a,
          nodes: [nLater],
          relationships: [relationship(nLater, a, 'relLater')],
          page_info: { truncated: false, next_cursor: null },
        },
        requestId: 2,
        filterOptions: { direction: 'INCOMING' },
      })
      state = graphWorkspaceReducer(state, { type: 'COLLAPSE_NODE_EXPANSION', nodeId: nLater.id })
      expect(state.nextCursorByFilter[keyA]).toBe('cursor-a-1')

      // Add EntityB cursor then remove EntityA -> only EntityA keys are pruned
      state = graphWorkspaceReducer(state, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: b,
        requestId: 99,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: b,
          nodes: [n2],
          relationships: [relationship(n2, b, 'relB')],
          page_info: { truncated: true, next_cursor: 'cursor-b-1' },
        },
        requestId: 99,
        filterOptions: { direction: 'INCOMING' },
      })
      state = graphWorkspaceReducer(state, { type: 'REMOVE_NODE', nodeId: a.id })
      expect(state.nextCursorByFilter[keyA]).toBeUndefined()
      expect(state.nextCursorByFilter[keyB]).toBe('cursor-b-1')

      // Visible limit reached clears cursor
      const cappedState = graphWorkspaceReducer(
        state,
        {
          type: 'APPLY_EXPANSION',
          expansion: {
            center: b,
            nodes: [entity('N3'), entity('N4')],
            relationships: [
              relationship(b, entity('N3'), 'relC'),
              relationship(b, entity('N4'), 'relD'),
            ],
            page_info: { truncated: true, next_cursor: 'cursor-b-2' },
          },
          requestId: state.latestRequestId,
          filterOptions: { direction: 'INCOMING' },
        },
        { maxNodes: 3, maxEdges: 10 },
      )
      expect(cappedState.nextCursorByFilter[keyB]).toBeUndefined()
      expect(cappedState.notice).toContain('Visible graph limit reached')
    })

    it('records one undo entry for a multi-bucket preview confirmation', () => {
      const hub = entity('PreviewHub')
      const outNeighbor = entity('OutDish')
      const inNeighbor = entity('InRecipe')
      const outFilter = { direction: 'OUTGOING' as const, relations: ['pairsWellWith'] }
      const inFilter = { direction: 'INCOMING' as const, relations: ['hasCuisine'] }

      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: hub,
        requestId: 1,
      })
      state = graphWorkspaceReducer(state, {
        type: 'BEGIN_EXPANSION_REQUEST',
        requestId: 2,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [outNeighbor],
          relationships: [relationship(hub, outNeighbor, 'pairsWellWith')],
          page_info: { truncated: false, next_cursor: null },
        },
        requestId: 2,
        filterOptions: outFilter,
        preserveNotice: false,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [inNeighbor],
          relationships: [relationship(inNeighbor, hub, 'hasCuisine')],
          page_info: { truncated: true, next_cursor: 'cursor-in-p2' },
        },
        requestId: 2,
        filterOptions: inFilter,
        preserveNotice: true,
      })

      expect(Object.keys(state.graph.entities)).toHaveLength(3)
      expect(Object.keys(state.graph.relationships)).toHaveLength(2)
      expect(state.undoRedoStack.undoStack).toHaveLength(1)

      const undone = graphWorkspaceReducer(state, { type: 'UNDO' })
      expect(Object.keys(undone.graph.entities)).toEqual([hub.id])
      expect(Object.keys(undone.graph.relationships)).toHaveLength(0)
    })

    it('keeps a cursor-only bucket in the same undo step and restores all bucket cursors', () => {
      const hub = entity('PreviewHub')
      const existing = entity('ExistingDish')
      const added = entity('AddedRecipe')
      const filterA = { direction: 'OUTGOING' as const, relations: ['pairsWellWith'] }
      const filterB = { direction: 'INCOMING' as const, relations: ['hasCuisine'] }
      const keyA = entityFilterCursorKey(hub.id, filterA)
      const keyB = entityFilterCursorKey(hub.id, filterB)

      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: hub,
        requestId: 1,
      })
      // Seed existing node+edge and an initial cursor on filterB
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [existing],
          relationships: [relationship(hub, existing, 'pairsWellWith')],
          page_info: { truncated: false, next_cursor: null },
        },
        requestId: 1,
        filterOptions: filterA,
        pushHistory: false,
      })
      state = graphWorkspaceReducer(state, {
        type: 'BEGIN_EXPANSION_REQUEST',
        requestId: 2,
      })
      // Bucket 1 adds nothing new, only moves filterA's cursor from null -> 'cursor-a-p2'
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [existing],
          relationships: [relationship(hub, existing, 'pairsWellWith')],
          page_info: { truncated: true, next_cursor: 'cursor-a-p2' },
        },
        requestId: 2,
        filterOptions: filterA,
      })
      // Bucket 2 adds a new node and sets filterB's cursor
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [added],
          relationships: [relationship(added, hub, 'hasCuisine')],
          page_info: { truncated: true, next_cursor: 'cursor-b-p2' },
        },
        requestId: 2,
        filterOptions: filterB,
        preserveNotice: true,
      })

      expect(state.undoRedoStack.undoStack).toHaveLength(1)
      expect(state.nextCursorByFilter[keyA]).toBe('cursor-a-p2')
      expect(state.nextCursorByFilter[keyB]).toBe('cursor-b-p2')

      // One undo rolls back BOTH distinct bucket cursors and the added node
      const undone = graphWorkspaceReducer(state, { type: 'UNDO' })
      expect(Object.keys(undone.graph.entities)).toEqual([hub.id, existing.id])
      expect(undone.nextCursorByFilter[keyA]).toBeUndefined()
      expect(undone.nextCursorByFilter[keyB]).toBeUndefined()

      const redone = graphWorkspaceReducer(undone, { type: 'REDO' })
      expect(redone.nextCursorByFilter[keyA]).toBe('cursor-a-p2')
      expect(redone.nextCursorByFilter[keyB]).toBe('cursor-b-p2')
    })

    it('preserves the original previousCursor when merging two updates to the same cursor key', () => {
      const hub = entity('PreviewHub')
      const n1 = entity('N1')
      const n2 = entity('N2')
      const filter = { direction: 'OUTGOING' as const, relations: ['pairsWellWith'] }
      const key = entityFilterCursorKey(hub.id, filter)

      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: hub,
        requestId: 1,
      })
      // Seed initial cursor 'cursor-0'
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [],
          relationships: [],
          page_info: { truncated: true, next_cursor: 'cursor-0' },
        },
        requestId: 1,
        filterOptions: filter,
        pushHistory: false,
      })
      expect(state.nextCursorByFilter[key]).toBe('cursor-0')

      // Two updates to the same cursor key within requestId 2: cursor-0 -> cursor-1 -> cursor-2
      state = graphWorkspaceReducer(state, { type: 'BEGIN_EXPANSION_REQUEST', requestId: 2 })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [n1],
          relationships: [relationship(hub, n1, 'pairsWellWith')],
          page_info: { truncated: true, next_cursor: 'cursor-1' },
        },
        requestId: 2,
        filterOptions: filter,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [n2],
          relationships: [relationship(hub, n2, 'pairsWellWith')],
          page_info: { truncated: true, next_cursor: 'cursor-2' },
        },
        requestId: 2,
        filterOptions: filter,
      })

      expect(state.undoRedoStack.undoStack).toHaveLength(1)
      expect(state.nextCursorByFilter[key]).toBe('cursor-2')

      // Undo must restore 'cursor-0', not the intermediate 'cursor-1'
      const undone = graphWorkspaceReducer(state, { type: 'UNDO' })
      expect(undone.nextCursorByFilter[key]).toBe('cursor-0')

      const redone = graphWorkspaceReducer(undone, { type: 'REDO' })
      expect(redone.nextCursorByFilter[key]).toBe('cursor-2')
    })

    it('stops multi-bucket expansion before fetching another bucket once node or edge limits are reached', async () => {
      const hub = entity('Hub')
      const n1 = entity('N1')
      const n2 = entity('N2')
      const n3 = entity('N3')
      const initialGraph = {
        entities: { [hub.id]: hub },
        relationships: {},
      }
      const targets = [
        { filter: { direction: 'OUTGOING' as const, relations: ['r1'] }, cursor: null },
        { filter: { direction: 'INCOMING' as const, relations: ['r2'] }, cursor: null },
      ]

      const fetchedNodeLimits: number[] = []
      await executeExpansionTargets({
        initialGraph,
        targets,
        limits: { maxNodes: 3, maxEdges: 10 },
        isActive: () => true,
        fetchExpansion: async (target) => {
          fetchedNodeLimits.push(fetchedNodeLimits.length)
          if (target.filter.direction === 'OUTGOING') {
            return {
              center: hub,
              nodes: [n1, n2],
              relationships: [relationship(hub, n1, 'r1'), relationship(hub, n2, 'r1')],
              page_info: { truncated: false, next_cursor: null },
            }
          }
          return {
            center: hub,
            nodes: [n3],
            relationships: [relationship(n3, hub, 'r2')],
            page_info: { truncated: false, next_cursor: null },
          }
        },
        onExpansion: () => {},
      })
      expect(fetchedNodeLimits).toHaveLength(1)

      const fetchedEdgeLimits: number[] = []
      await executeExpansionTargets({
        initialGraph: {
          entities: { [hub.id]: hub, [n1.id]: n1, [n2.id]: n2 },
          relationships: {},
        },
        targets,
        limits: { maxNodes: 10, maxEdges: 1 },
        isActive: () => true,
        fetchExpansion: async (target) => {
          fetchedEdgeLimits.push(fetchedEdgeLimits.length)
          if (target.filter.direction === 'OUTGOING') {
            return {
              center: hub,
              nodes: [],
              relationships: [relationship(hub, n1, 'r1')],
              page_info: { truncated: false, next_cursor: null },
            }
          }
          return {
            center: hub,
            nodes: [],
            relationships: [relationship(n2, hub, 'r2')],
            page_info: { truncated: false, next_cursor: null },
          }
        },
        onExpansion: () => {},
      })
      expect(fetchedEdgeLimits).toHaveLength(1)
    })

    it('keeps one undo record and restores cursors across partial failure in a multi-bucket confirmation', () => {
      const hub = entity('PreviewHub')
      const outNeighbor = entity('OutDish')
      const outFilter = { direction: 'OUTGOING' as const, relations: ['pairsWellWith'] }
      const outKey = entityFilterCursorKey(hub.id, outFilter)

      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: hub,
        requestId: 1,
      })
      state = graphWorkspaceReducer(state, {
        type: 'BEGIN_EXPANSION_REQUEST',
        requestId: 2,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [outNeighbor],
          relationships: [relationship(hub, outNeighbor, 'pairsWellWith')],
          page_info: { truncated: true, next_cursor: 'cursor-out-p2' },
        },
        requestId: 2,
        filterOptions: outFilter,
      })
      state = graphWorkspaceReducer(state, {
        type: 'EXPANSION_FAILED',
        requestId: 2,
        message: 'Second bucket failed.',
      })

      expect(state.undoRedoStack.undoStack).toHaveLength(1)
      expect(state.nextCursorByFilter[outKey]).toBe('cursor-out-p2')
      expect(state.notice).toBe('Second bucket failed.')

      const undone = graphWorkspaceReducer(state, { type: 'UNDO' })
      expect(Object.keys(undone.graph.entities)).toEqual([hub.id])
      expect(undone.nextCursorByFilter[outKey]).toBeUndefined()

      const redone = graphWorkspaceReducer(undone, { type: 'REDO' })
      expect(Object.keys(redone.graph.entities)).toHaveLength(2)
      expect(redone.nextCursorByFilter[outKey]).toBe('cursor-out-p2')
    })

    it('APPEND_NOTICE keeps existing notice and isGraphMutationAction ignores non-mutating actions', () => {
      const a = entity('EntityA')
      const base = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'RESTORE_DEEP_LINK',
        entities: { [a.id]: a },
        preferredSelectedId: a.id,
      })
      const warned = graphWorkspaceReducer(base, {
        type: 'APPEND_NOTICE',
        notice: 'Profile mismatch: expected wine.',
      })
      expect(warned.notice).toContain('Loaded 1 entities from shared link.')
      expect(warned.notice).toContain('Profile mismatch: expected wine.')

      expect(isGraphMutationAction({ type: 'SELECT_EXISTING_ENTITY', id: a.id })).toBe(false)
      expect(isGraphMutationAction({ type: 'RESTORE_DEEP_LINK', entities: {}, preferredSelectedId: null })).toBe(false)
      expect(isGraphMutationAction({ type: 'APPEND_NOTICE', notice: 'x' })).toBe(false)
      expect(isGraphMutationAction({ type: 'BEGIN_INSPECT_ENTITY', entity: a, requestId: 1 })).toBe(true)
      expect(isGraphMutationAction({ type: 'UNDO' })).toBe(true)
      expect(isGraphMutationAction({ type: 'REMOVE_NODE', nodeId: a.id })).toBe(true)
      expect(isGraphMutationAction({ type: 'COLLAPSE_NODE_EXPANSION', nodeId: a.id })).toBe(true)
      expect(isGraphMutationAction({ type: 'RESET_GRAPH' })).toBe(true)

      const dummySession: ExplorerSession = {
        version: '1.0.0',
        profile_id: 'fkg-wine',
        build_id: 'b1',
        created_at: '2026-12-07T00:00:00.000Z',
        updated_at: '2026-12-07T00:00:00.000Z',
        entities: { [a.id]: a },
        relationships: {},
        selected_id: a.id,
        camera: { zoom: 1, pan: { x: 0, y: 0 } },
        pinned_nodes: [],
        layout_name: 'breadthfirst',
        direction: 'BOTH',
        include_inferred: true,
      }
      expect(
        shouldClearPendingCompatibility({ type: 'RESTORE_SESSION', session: dummySession, source: 'auto' }),
      ).toBe(false)
      expect(
        shouldClearPendingCompatibility({ type: 'RESTORE_SESSION', session: dummySession, source: 'manual' }),
      ).toBe(true)
      expect(shouldClearPendingCompatibility({ type: 'SELECT_EXISTING_ENTITY', id: a.id })).toBe(false)
      expect(shouldClearPendingCompatibility({ type: 'RESTORE_DEEP_LINK', entities: {}, preferredSelectedId: null })).toBe(false)
      expect(shouldClearPendingCompatibility({ type: 'UNDO' })).toBe(true)
      expect(shouldClearPendingCompatibility({ type: 'REDO' })).toBe(true)
      expect(shouldClearPendingCompatibility({ type: 'COLLAPSE_NODE_EXPANSION', nodeId: a.id })).toBe(true)
      expect(shouldClearPendingCompatibility({ type: 'REMOVE_NODE', nodeId: a.id })).toBe(true)
      expect(shouldClearPendingCompatibility({ type: 'BEGIN_INSPECT_ENTITY', entity: a, requestId: 1 })).toBe(true)
      expect(shouldClearPendingCompatibility({ type: 'RESET_GRAPH' })).toBe(true)
    })

    it('plans subset confirmations and continues confirmed cursors until exhausted or removed', () => {
      const hub = entity('Hub')
      const outFilter = { direction: 'OUTGOING' as const, relations: ['pairsWellWith'], includeInferred: true }
      const inFilter = { direction: 'INCOMING' as const, relations: ['hasCuisine'], includeInferred: true }
      const panelFilter = { direction: 'BOTH' as const, relations: [], includeInferred: true }

      const subsetPlan = planPreviewExpansion(
        [
          { relation: 'hasCuisine', direction: 'INCOMING' },
          { relation: 'pairsWellWith', direction: 'OUTGOING' },
        ],
        [
          { relation: 'hasCuisine', direction: 'INCOMING' },
          { relation: 'pairsWellWith', direction: 'INCOMING' },
          { relation: 'pairsWellWith', direction: 'OUTGOING' },
        ],
        true,
      )
      expect(subsetPlan).toEqual({ mode: 'subset', buckets: [outFilter, inFilter] })

      const allPlan = planPreviewExpansion(
        [{ relation: 'hasCuisine', direction: 'INCOMING' }],
        [{ relation: 'hasCuisine', direction: 'INCOMING' }],
        true,
      )
      expect(allPlan).toEqual({ mode: 'all', buckets: [] })

      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: hub,
        requestId: 1,
      })
      state = graphWorkspaceReducer(state, {
        type: 'SET_CONFIRMED_FILTERS',
        entityId: hub.id,
        panelFilter,
        filters: subsetPlan.buckets,
      })
      state = graphWorkspaceReducer(state, {
        type: 'BEGIN_EXPANSION_REQUEST',
        requestId: 2,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [entity('Dish1')],
          relationships: [relationship(hub, entity('Dish1'), 'pairsWellWith')],
          page_info: { truncated: false, next_cursor: null },
        },
        requestId: 2,
        filterOptions: outFilter,
      })
      state = graphWorkspaceReducer(state, {
        type: 'BEGIN_EXPANSION_REQUEST',
        requestId: 3,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [entity('Recipe1')],
          relationships: [relationship(entity('Recipe1'), hub, 'hasCuisine')],
          page_info: { truncated: true, next_cursor: 'cursor-in-p2' },
        },
        requestId: 3,
        filterOptions: inFilter,
      })

      expect(
        getPendingExpansionTargets(hub.id, panelFilter, state.nextCursorByFilter, state.confirmedFiltersByEntity),
      ).toEqual([{ filter: inFilter, cursor: 'cursor-in-p2' }])

      // Undo clears the confirmed cursor so Load more stops
      const undone = graphWorkspaceReducer(state, { type: 'UNDO' })
      expect(
        getPendingExpansionTargets(hub.id, panelFilter, undone.nextCursorByFilter, undone.confirmedFiltersByEntity),
      ).toEqual([])

      // Redo restores the confirmed cursor
      const redone = graphWorkspaceReducer(undone, { type: 'REDO' })
      expect(
        getPendingExpansionTargets(hub.id, panelFilter, redone.nextCursorByFilter, redone.confirmedFiltersByEntity),
      ).toEqual([{ filter: inFilter, cursor: 'cursor-in-p2' }])

      // Exhausting cursor clears Load more
      const exhausted = graphWorkspaceReducer(
        redone,
        {
          type: 'APPLY_EXPANSION',
          expansion: {
            center: hub,
            nodes: [entity('Recipe2')],
            relationships: [relationship(entity('Recipe2'), hub, 'hasCuisine')],
            page_info: { truncated: false, next_cursor: null },
          },
          requestId: redone.latestRequestId,
          filterOptions: inFilter,
        },
      )
      expect(
        getPendingExpansionTargets(hub.id, panelFilter, exhausted.nextCursorByFilter, exhausted.confirmedFiltersByEntity),
      ).toEqual([])

      // Removing the entity clears both cursors and confirmed filters
      const removed = graphWorkspaceReducer(redone, { type: 'REMOVE_NODE', nodeId: hub.id })
      expect(removed.confirmedFiltersByEntity[hub.id]).toBeUndefined()
      expect(
        getPendingExpansionTargets(hub.id, panelFilter, removed.nextCursorByFilter, removed.confirmedFiltersByEntity),
      ).toEqual([])
    })

    it('prefers a newer confirmed subset over an older panel cursor and ignores it when panel filters change', () => {
      const hub = entity('Hub')
      const panelFilter = { direction: 'BOTH' as const, relations: [], includeInferred: true }
      const subsetFilter = { direction: 'INCOMING' as const, relations: ['hasCuisine'], includeInferred: true }
      const changedDirection = { direction: 'OUTGOING' as const, relations: [], includeInferred: true }
      const changedRelation = { direction: 'BOTH' as const, relations: ['hasIngredient'], includeInferred: true }
      const changedInferred = { direction: 'BOTH' as const, relations: [], includeInferred: false }

      // Step 1: Expand with panel filter leaving an older panel cursor
      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: hub,
        requestId: 1,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [entity('PanelNode1')],
          relationships: [relationship(hub, entity('PanelNode1'), 'hasIngredient')],
          page_info: { truncated: true, next_cursor: 'cursor-panel-p2' },
        },
        requestId: 1,
        filterOptions: panelFilter,
      })
      expect(
        getPendingExpansionTargets(hub.id, panelFilter, state.nextCursorByFilter, state.confirmedFiltersByEntity),
      ).toEqual([{ filter: panelFilter, cursor: 'cursor-panel-p2' }])

      // Step 2: Confirm a subset under the same panel filter (newer than panel cursor)
      state = graphWorkspaceReducer(state, {
        type: 'BEGIN_EXPANSION_REQUEST',
        requestId: 2,
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [entity('SubsetNode1')],
          relationships: [relationship(entity('SubsetNode1'), hub, 'hasCuisine')],
          page_info: { truncated: true, next_cursor: 'cursor-subset-p2' },
        },
        requestId: 2,
        filterOptions: subsetFilter,
        confirmedFilters: {
          panelFilterKey: canonicalExpansionFilterKey(panelFilter),
          filters: [subsetFilter],
        },
      })
      expect(
        getPendingExpansionTargets(hub.id, panelFilter, state.nextCursorByFilter, state.confirmedFiltersByEntity),
      ).toEqual([{ filter: subsetFilter, cursor: 'cursor-subset-p2' }])

      // Step 3: Changing direction, relations, or includeInferred ignores the old subset
      expect(
        getPendingExpansionTargets(hub.id, changedDirection, state.nextCursorByFilter, state.confirmedFiltersByEntity),
      ).toEqual([])
      expect(
        getPendingExpansionTargets(hub.id, changedRelation, state.nextCursorByFilter, state.confirmedFiltersByEntity),
      ).toEqual([])
      expect(
        getPendingExpansionTargets(hub.id, changedInferred, state.nextCursorByFilter, state.confirmedFiltersByEntity),
      ).toEqual([])

      // If the changed filter itself has a panel cursor, that panel cursor is returned
      const withChangedCursor = graphWorkspaceReducer(
        graphWorkspaceReducer(state, { type: 'BEGIN_EXPANSION_REQUEST', requestId: 3 }),
        {
          type: 'APPLY_EXPANSION',
          expansion: {
            center: hub,
            nodes: [entity('OutNode1')],
            relationships: [relationship(hub, entity('OutNode1'), 'hasIngredient')],
            page_info: { truncated: true, next_cursor: 'cursor-out-p2' },
          },
          requestId: 3,
          filterOptions: changedDirection,
        },
      )
      expect(
        getPendingExpansionTargets(
          hub.id,
          changedDirection,
          withChangedCursor.nextCursorByFilter,
          withChangedCursor.confirmedFiltersByEntity,
        ),
      ).toEqual([{ filter: changedDirection, cursor: 'cursor-out-p2' }])

      // Step 4: Exhausting the confirmed subset does not fall back to the stale panel cursor
      const exhausted = graphWorkspaceReducer(
        graphWorkspaceReducer(state, { type: 'BEGIN_EXPANSION_REQUEST', requestId: 4 }),
        {
          type: 'APPLY_EXPANSION',
          expansion: {
            center: hub,
            nodes: [entity('SubsetNode2')],
            relationships: [relationship(entity('SubsetNode2'), hub, 'hasCuisine')],
            page_info: { truncated: false, next_cursor: null },
          },
          requestId: 4,
          filterOptions: subsetFilter,
        },
      )
      expect(
        getPendingExpansionTargets(hub.id, panelFilter, exhausted.nextCursorByFilter, exhausted.confirmedFiltersByEntity),
      ).toEqual([])

      // Step 5: An explicit expansion with the panel filter clears the confirmed subset so the panel cursor wins
      const explicitPanel = graphWorkspaceReducer(
        graphWorkspaceReducer(state, { type: 'BEGIN_EXPANSION_REQUEST', requestId: 5 }),
        {
          type: 'APPLY_EXPANSION',
          expansion: {
            center: hub,
            nodes: [entity('PanelNode2')],
            relationships: [relationship(hub, entity('PanelNode2'), 'hasIngredient')],
            page_info: { truncated: true, next_cursor: 'cursor-panel-p3' },
          },
          requestId: 5,
          filterOptions: panelFilter,
          confirmedFilters: null,
        },
      )
      expect(explicitPanel.confirmedFiltersByEntity[hub.id]).toBeUndefined()
      expect(
        getPendingExpansionTargets(
          hub.id,
          panelFilter,
          explicitPanel.nextCursorByFilter,
          explicitPanel.confirmedFiltersByEntity,
        ),
      ).toEqual([{ filter: panelFilter, cursor: 'cursor-panel-p3' }])
    })

    it('restores confirmedFiltersByEntity together with cursors on undo, redo, and collapse', () => {
      const hub = entity('Hub')
      const panelFilter = { direction: 'BOTH' as const, relations: [], includeInferred: true }
      const subsetA = { direction: 'INCOMING' as const, relations: ['hasCuisine'], includeInferred: true }
      const subsetB = { direction: 'OUTGOING' as const, relations: ['pairsWellWith'], includeInferred: true }
      const panelKey = canonicalExpansionFilterKey(panelFilter)

      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: hub,
        requestId: 1,
      })
      // Confirm subset A
      state = graphWorkspaceReducer(state, { type: 'BEGIN_EXPANSION_REQUEST', requestId: 2 })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [entity('A1')],
          relationships: [relationship(entity('A1'), hub, 'hasCuisine')],
          page_info: { truncated: true, next_cursor: 'cursor-a-1' },
        },
        requestId: 2,
        filterOptions: subsetA,
        confirmedFilters: { panelFilterKey: panelKey, filters: [subsetA] },
      })
      // Confirm subset B
      state = graphWorkspaceReducer(state, { type: 'BEGIN_EXPANSION_REQUEST', requestId: 3 })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [entity('B1')],
          relationships: [relationship(hub, entity('B1'), 'pairsWellWith')],
          page_info: { truncated: true, next_cursor: 'cursor-b-1' },
        },
        requestId: 3,
        filterOptions: subsetB,
        confirmedFilters: { panelFilterKey: panelKey, filters: [subsetB] },
      })
      expect(
        getPendingExpansionTargets(hub.id, panelFilter, state.nextCursorByFilter, state.confirmedFiltersByEntity),
      ).toEqual([{ filter: subsetB, cursor: 'cursor-b-1' }])

      // Undo B -> subset A and cursor-a-1 are both restored
      const undoneB = graphWorkspaceReducer(state, { type: 'UNDO' })
      expect(
        getPendingExpansionTargets(hub.id, panelFilter, undoneB.nextCursorByFilter, undoneB.confirmedFiltersByEntity),
      ).toEqual([{ filter: subsetA, cursor: 'cursor-a-1' }])

      // Redo B -> subset B and cursor-b-1 are both restored
      const redoneB = graphWorkspaceReducer(undoneB, { type: 'REDO' })
      expect(
        getPendingExpansionTargets(hub.id, panelFilter, redoneB.nextCursorByFilter, redoneB.confirmedFiltersByEntity),
      ).toEqual([{ filter: subsetB, cursor: 'cursor-b-1' }])

      // Confirm "all groups" clears confirmed filters; undo restores subset B
      const allExpanded = graphWorkspaceReducer(
        graphWorkspaceReducer(redoneB, { type: 'BEGIN_EXPANSION_REQUEST', requestId: 4 }),
        {
          type: 'APPLY_EXPANSION',
          expansion: {
            center: hub,
            nodes: [entity('All1')],
            relationships: [relationship(hub, entity('All1'), 'hasIngredient')],
            page_info: { truncated: true, next_cursor: 'cursor-all-1' },
          },
          requestId: 4,
          filterOptions: panelFilter,
          confirmedFilters: null,
        },
      )
      expect(allExpanded.confirmedFiltersByEntity[hub.id]).toBeUndefined()
      const undoneAll = graphWorkspaceReducer(allExpanded, { type: 'UNDO' })
      expect(
        getPendingExpansionTargets(hub.id, panelFilter, undoneAll.nextCursorByFilter, undoneAll.confirmedFiltersByEntity),
      ).toEqual([{ filter: subsetB, cursor: 'cursor-b-1' }])

      // Collapse B restores subset A
      const collapsedB = graphWorkspaceReducer(redoneB, { type: 'COLLAPSE_NODE_EXPANSION', nodeId: 'B1' })
      expect(
        getPendingExpansionTargets(
          hub.id,
          panelFilter,
          collapsedB.nextCursorByFilter,
          collapsedB.confirmedFiltersByEntity,
        ),
      ).toEqual([{ filter: subsetA, cursor: 'cursor-a-1' }])

      // Removing hub clears confirmed filters; undo restores them
      const removed = graphWorkspaceReducer(redoneB, { type: 'REMOVE_NODE', nodeId: hub.id })
      expect(removed.confirmedFiltersByEntity[hub.id]).toBeUndefined()
      const undoneRemove = graphWorkspaceReducer(removed, { type: 'UNDO' })
      expect(
        getPendingExpansionTargets(
          hub.id,
          panelFilter,
          undoneRemove.nextCursorByFilter,
          undoneRemove.confirmedFiltersByEntity,
        ),
      ).toEqual([{ filter: subsetB, cursor: 'cursor-b-1' }])
    })

    it('keeps a newer subset and its cursor when collapsing an older subset', () => {
      const hub = entity('Hub')
      const panelFilter = { direction: 'BOTH' as const, relations: [], includeInferred: true }
      const subsetA = { direction: 'INCOMING' as const, relations: ['hasCuisine'], includeInferred: true }
      const subsetB = { direction: 'OUTGOING' as const, relations: ['pairsWellWith'], includeInferred: true }
      const panelKey = canonicalExpansionFilterKey(panelFilter)
      const keyA = entityFilterCursorKey(hub.id, subsetA)
      const keyB = entityFilterCursorKey(hub.id, subsetB)

      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: hub,
        requestId: 1,
      })
      state = graphWorkspaceReducer(state, { type: 'BEGIN_EXPANSION_REQUEST', requestId: 2 })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [entity('A1')],
          relationships: [relationship(entity('A1'), hub, 'hasCuisine')],
          page_info: { truncated: true, next_cursor: 'cursor-a' },
        },
        requestId: 2,
        filterOptions: subsetA,
        confirmedFilters: { panelFilterKey: panelKey, filters: [subsetA] },
      })
      state = graphWorkspaceReducer(state, { type: 'BEGIN_EXPANSION_REQUEST', requestId: 3 })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [entity('B1')],
          relationships: [relationship(hub, entity('B1'), 'pairsWellWith')],
          page_info: { truncated: true, next_cursor: 'cursor-b' },
        },
        requestId: 3,
        filterOptions: subsetB,
        confirmedFilters: { panelFilterKey: panelKey, filters: [subsetB] },
      })

      const collapsedOlder = graphWorkspaceReducer(state, {
        type: 'COLLAPSE_NODE_EXPANSION',
        nodeId: 'A1',
      })
      expect(collapsedOlder.graph.entities['A1']).toBeUndefined()
      expect(collapsedOlder.graph.entities['B1']).toBeDefined()
      expect(collapsedOlder.nextCursorByFilter[keyA]).toBeUndefined()
      expect(collapsedOlder.nextCursorByFilter[keyB]).toBe('cursor-b')
      expect(
        getPendingExpansionTargets(
          hub.id,
          panelFilter,
          collapsedOlder.nextCursorByFilter,
          collapsedOlder.confirmedFiltersByEntity,
        ),
      ).toEqual([{ filter: subsetB, cursor: 'cursor-b' }])
    })

    it('does not push an undo entry when a confirmation changes only confirmedFiltersByEntity', () => {
      const hub = entity('Hub')
      const panelFilter = { direction: 'BOTH' as const, relations: [], includeInferred: true }
      const subsetFilter = { direction: 'INCOMING' as const, relations: ['hasCuisine'], includeInferred: true }
      const panelKey = canonicalExpansionFilterKey(panelFilter)

      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: hub,
        requestId: 1,
      })
      expect(state.undoRedoStack.undoStack).toHaveLength(0)

      state = graphWorkspaceReducer(state, { type: 'BEGIN_EXPANSION_REQUEST', requestId: 2 })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [],
          relationships: [],
          page_info: { truncated: false, next_cursor: null },
        },
        requestId: 2,
        filterOptions: subsetFilter,
        confirmedFilters: { panelFilterKey: panelKey, filters: [subsetFilter] },
      })

      expect(state.confirmedFiltersByEntity[hub.id]).toEqual({
        panelFilterKey: panelKey,
        filters: [subsetFilter],
      })
      expect(state.undoRedoStack.undoStack).toHaveLength(0)
    })

    it('preserves the original previous confirmedFilters when merging two updates in one request', () => {
      const hub = entity('Hub')
      const panelFilter = { direction: 'BOTH' as const, relations: [], includeInferred: true }
      const subsetA = { direction: 'INCOMING' as const, relations: ['hasCuisine'], includeInferred: true }
      const subsetB = { direction: 'OUTGOING' as const, relations: ['pairsWellWith'], includeInferred: true }
      const subsetC = { direction: 'OUTGOING' as const, relations: ['hasIngredient'], includeInferred: true }
      const panelKey = canonicalExpansionFilterKey(panelFilter)

      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: hub,
        requestId: 1,
      })
      state = graphWorkspaceReducer(state, { type: 'BEGIN_EXPANSION_REQUEST', requestId: 2 })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [entity('A1')],
          relationships: [relationship(entity('A1'), hub, 'hasCuisine')],
          page_info: { truncated: true, next_cursor: 'cursor-a' },
        },
        requestId: 2,
        filterOptions: subsetA,
        confirmedFilters: { panelFilterKey: panelKey, filters: [subsetA] },
      })

      state = graphWorkspaceReducer(state, { type: 'BEGIN_EXPANSION_REQUEST', requestId: 3 })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [entity('B1')],
          relationships: [relationship(hub, entity('B1'), 'pairsWellWith')],
          page_info: { truncated: true, next_cursor: 'cursor-b' },
        },
        requestId: 3,
        filterOptions: subsetB,
        confirmedFilters: { panelFilterKey: panelKey, filters: [subsetB] },
      })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [entity('C1')],
          relationships: [relationship(hub, entity('C1'), 'hasIngredient')],
          page_info: { truncated: true, next_cursor: 'cursor-c' },
        },
        requestId: 3,
        filterOptions: subsetC,
        confirmedFilters: { panelFilterKey: panelKey, filters: [subsetC] },
      })

      expect(state.undoRedoStack.undoStack).toHaveLength(2)
      expect(
        getPendingExpansionTargets(hub.id, panelFilter, state.nextCursorByFilter, state.confirmedFiltersByEntity),
      ).toEqual([{ filter: subsetC, cursor: 'cursor-c' }])

      const undone = graphWorkspaceReducer(state, { type: 'UNDO' })
      expect(
        getPendingExpansionTargets(
          hub.id,
          panelFilter,
          undone.nextCursorByFilter,
          undone.confirmedFiltersByEntity,
        ),
      ).toEqual([{ filter: subsetA, cursor: 'cursor-a' }])

      const redone = graphWorkspaceReducer(undone, { type: 'REDO' })
      expect(
        getPendingExpansionTargets(
          hub.id,
          panelFilter,
          redone.nextCursorByFilter,
          redone.confirmedFiltersByEntity,
        ),
      ).toEqual([{ filter: subsetC, cursor: 'cursor-c' }])
    })

    it('records and undoes confirmedFilters when the first bucket of a multi-bucket confirmation is empty', async () => {
      const hub = entity('Hub')
      const panelFilter = { direction: 'BOTH' as const, relations: [], includeInferred: true }
      const subsetA = { direction: 'INCOMING' as const, relations: ['hasCuisine'], includeInferred: true }
      const subsetB0 = { direction: 'OUTGOING' as const, relations: ['hasPairing'], includeInferred: true }
      const subsetB1 = { direction: 'OUTGOING' as const, relations: ['pairsWellWith'], includeInferred: true }
      const panelKey = canonicalExpansionFilterKey(panelFilter)
      const confirmedB = { panelFilterKey: panelKey, filters: [subsetB0, subsetB1] }

      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: hub,
        requestId: 1,
      })
      state = graphWorkspaceReducer(state, { type: 'BEGIN_EXPANSION_REQUEST', requestId: 2 })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [entity('A1')],
          relationships: [relationship(entity('A1'), hub, 'hasCuisine')],
          page_info: { truncated: true, next_cursor: 'cursor-a' },
        },
        requestId: 2,
        filterOptions: subsetA,
        confirmedFilters: { panelFilterKey: panelKey, filters: [subsetA] },
      })

      state = graphWorkspaceReducer(state, { type: 'BEGIN_EXPANSION_REQUEST', requestId: 3 })
      await executeExpansionTargets({
        initialGraph: state.graph,
        targets: [
          { filter: subsetB0, cursor: null },
          { filter: subsetB1, cursor: null },
        ],
        initialCursors: state.nextCursorByFilter,
        confirmedFilters: confirmedB,
        isActive: () => true,
        fetchExpansion: async (target) => {
          if (target.filter === subsetB0) {
            return {
              center: hub,
              nodes: [],
              relationships: [],
              page_info: { truncated: false, next_cursor: null },
            }
          }
          return {
            center: hub,
            nodes: [entity('B1')],
            relationships: [relationship(hub, entity('B1'), 'pairsWellWith')],
            page_info: { truncated: true, next_cursor: 'cursor-b1' },
          }
        },
        onExpansion: (exp, { filter }, index, stepConfirmedFilters) => {
          state = graphWorkspaceReducer(state, {
            type: 'APPLY_EXPANSION',
            expansion: exp,
            requestId: 3,
            filterOptions: filter,
            preserveNotice: index > 0,
            confirmedFilters: stepConfirmedFilters,
          })
        },
      })

      expect(state.graph.entities['B1']).toBeDefined()
      expect(state.confirmedFiltersByEntity[hub.id]).toEqual(confirmedB)

      const undone = graphWorkspaceReducer(state, { type: 'UNDO' })
      expect(undone.graph.entities['B1']).toBeUndefined()
      expect(undone.graph.entities['A1']).toBeDefined()
      expect(
        getPendingExpansionTargets(
          hub.id,
          panelFilter,
          undone.nextCursorByFilter,
          undone.confirmedFiltersByEntity,
        ),
      ).toEqual([{ filter: subsetA, cursor: 'cursor-a' }])
    })

    it('re-links previous confirmedFilters and omits older collapsed records from redo', () => {
      const hub = entity('Hub')
      const panelFilter = { direction: 'BOTH' as const, relations: [], includeInferred: true }
      const subsetA = { direction: 'INCOMING' as const, relations: ['hasCuisine'], includeInferred: true }
      const subsetB = { direction: 'OUTGOING' as const, relations: ['pairsWellWith'], includeInferred: true }
      const subsetC = { direction: 'OUTGOING' as const, relations: ['hasIngredient'], includeInferred: true }
      const panelKey = canonicalExpansionFilterKey(panelFilter)

      let state = graphWorkspaceReducer(initialGraphWorkspaceState, {
        type: 'BEGIN_INSPECT_ENTITY',
        entity: hub,
        requestId: 1,
      })
      state = graphWorkspaceReducer(state, { type: 'BEGIN_EXPANSION_REQUEST', requestId: 2 })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [entity('A1')],
          relationships: [relationship(entity('A1'), hub, 'hasCuisine')],
          page_info: { truncated: true, next_cursor: 'cursor-a' },
        },
        requestId: 2,
        filterOptions: subsetA,
        confirmedFilters: { panelFilterKey: panelKey, filters: [subsetA] },
      })
      state = graphWorkspaceReducer(state, { type: 'BEGIN_EXPANSION_REQUEST', requestId: 3 })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [entity('B1')],
          relationships: [relationship(hub, entity('B1'), 'pairsWellWith')],
          page_info: { truncated: true, next_cursor: 'cursor-b' },
        },
        requestId: 3,
        filterOptions: subsetB,
        confirmedFilters: { panelFilterKey: panelKey, filters: [subsetB] },
      })
      state = graphWorkspaceReducer(state, { type: 'BEGIN_EXPANSION_REQUEST', requestId: 4 })
      state = graphWorkspaceReducer(state, {
        type: 'APPLY_EXPANSION',
        expansion: {
          center: hub,
          nodes: [entity('C1')],
          relationships: [relationship(hub, entity('C1'), 'hasIngredient')],
          page_info: { truncated: true, next_cursor: 'cursor-c' },
        },
        requestId: 4,
        filterOptions: subsetC,
        confirmedFilters: { panelFilterKey: panelKey, filters: [subsetC] },
      })

      // (a) Collapse middle subset B1
      const afterCollapseB = graphWorkspaceReducer(state, {
        type: 'COLLAPSE_NODE_EXPANSION',
        nodeId: 'B1',
      })
      expect(afterCollapseB.undoRedoStack.redoStack).toHaveLength(0)

      const undoC = graphWorkspaceReducer(afterCollapseB, { type: 'UNDO' })
      expect(
        getPendingExpansionTargets(
          hub.id,
          panelFilter,
          undoC.nextCursorByFilter,
          undoC.confirmedFiltersByEntity,
        ),
      ).toEqual([{ filter: subsetA, cursor: 'cursor-a' }])

      const undoA = graphWorkspaceReducer(undoC, { type: 'UNDO' })
      let redone = graphWorkspaceReducer(undoA, { type: 'REDO' })
      redone = graphWorkspaceReducer(redone, { type: 'REDO' })
      redone = graphWorkspaceReducer(redone, { type: 'REDO' })
      expect(redone.graph.entities['B1']).toBeUndefined()
      expect(
        getPendingExpansionTargets(
          hub.id,
          panelFilter,
          redone.nextCursorByFilter,
          redone.confirmedFiltersByEntity,
        ),
      ).toEqual([{ filter: subsetC, cursor: 'cursor-c' }])

      // (b) Collapse oldest subset A1
      const afterCollapseA = graphWorkspaceReducer(state, {
        type: 'COLLAPSE_NODE_EXPANSION',
        nodeId: 'A1',
      })
      expect(afterCollapseA.undoRedoStack.redoStack).toHaveLength(0)

      let undoneFromA = graphWorkspaceReducer(afterCollapseA, { type: 'UNDO' })
      undoneFromA = graphWorkspaceReducer(undoneFromA, { type: 'UNDO' })
      expect(undoneFromA.confirmedFiltersByEntity[hub.id]).toBeUndefined()
      expect(
        getPendingExpansionTargets(
          hub.id,
          panelFilter,
          undoneFromA.nextCursorByFilter,
          undoneFromA.confirmedFiltersByEntity,
        ),
      ).toEqual([])

      let redoneFromA = graphWorkspaceReducer(undoneFromA, { type: 'REDO' })
      redoneFromA = graphWorkspaceReducer(redoneFromA, { type: 'REDO' })
      redoneFromA = graphWorkspaceReducer(redoneFromA, { type: 'REDO' })
      expect(redoneFromA.graph.entities['A1']).toBeUndefined()
      expect(
        getPendingExpansionTargets(
          hub.id,
          panelFilter,
          redoneFromA.nextCursorByFilter,
          redoneFromA.confirmedFiltersByEntity,
        ),
      ).toEqual([{ filter: subsetC, cursor: 'cursor-c' }])
    })
  })
})