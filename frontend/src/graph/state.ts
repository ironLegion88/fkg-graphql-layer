import type {
  ExplorerSession,
  GraphEntity,
  GraphExpansion,
  GraphPath,
  GraphRelationship,
  TraversalDirection,
} from '../interfaces/models'

export interface ExpansionFilterOptions {
  direction?: TraversalDirection
  relations?: readonly string[]
  includeInferred?: boolean
}

export function canonicalExpansionFilterKey(options: ExpansionFilterOptions = {}): string {
  const dir = options.direction ?? 'BOTH'
  const rels = Array.from(
    new Set((options.relations ?? []).map((r) => r.trim()).filter(Boolean)),
  ).sort()
  const inferred = options.includeInferred ?? true
  return JSON.stringify({ d: dir, r: rels, i: inferred })
}

export function entityFilterCursorKey(
  entityId: string,
  options: ExpansionFilterOptions = {},
): string {
  return `${entityId}::${canonicalExpansionFilterKey(options)}`
}

export interface ExplorerGraph {
  entities: Record<string, GraphEntity>
  relationships: Record<string, GraphRelationship>
}

export interface VisibleGraphLimits {
  maxNodes: number
  maxEdges: number
}

export interface CursorChange {
  cursorKey: string
  previousCursor: string | null
  nextCursor: string | null
}

export interface ConfirmedEntityFilters {
  panelFilterKey: string
  filters: ExpansionFilterOptions[]
}

export interface ConfirmedFilterChange {
  entityId: string
  previous: ConfirmedEntityFilters | null
  next: ConfirmedEntityFilters | null
}

export interface ExpansionRecord {
  centerId: string
  requestId?: number
  addedNodeIds: string[]
  addedRelationshipIds: string[]
  addedEntities?: Record<string, GraphEntity>
  addedRelationships?: Record<string, GraphRelationship>
  removedNodeIds?: string[]
  removedRelationshipIds?: string[]
  removedEntities?: Record<string, GraphEntity>
  removedRelationships?: Record<string, GraphRelationship>
  removedPinnedNodeIds?: string[]
  cursorKey?: string
  previousCursor?: string | null
  nextCursor?: string | null
  cursorChanges?: CursorChange[]
  confirmedFilterChanges?: ConfirmedFilterChange[]
}

export interface MergeExpansionResult {
  graph: ExplorerGraph
  record: ExpansionRecord
  rejectedNodes: number
  rejectedRelationships: number
  limitReached: boolean
}

export interface CapGraphResult {
  graph: ExplorerGraph
  rejectedNodes: number
  rejectedRelationships: number
  limitReached: boolean
}

export interface UndoRedoStack {
  undoStack: ExpansionRecord[]
  redoStack: ExpansionRecord[]
}

export interface DrillDownBreadcrumb {
  classIri: string
  label: string
  instanceCount: number
}

export interface PendingExpansionTarget {
  filter: ExpansionFilterOptions
  cursor: string
}

export interface ExpansionTarget {
  filter: ExpansionFilterOptions
  cursor: string | null
}

export interface ExecuteExpansionTargetsOptions {
  initialGraph: ExplorerGraph
  targets: ReadonlyArray<ExpansionTarget>
  limits?: VisibleGraphLimits
  initialCursors?: Record<string, string | null>
  confirmedFilters?: ConfirmedEntityFilters | null
  fetchExpansion: (target: ExpansionTarget) => Promise<GraphExpansion>
  isActive: () => boolean
  onExpansion: (
    expansion: GraphExpansion,
    target: ExpansionTarget,
    index: number,
    confirmedFilters?: ConfirmedEntityFilters | null,
  ) => void
}

export async function executeExpansionTargets(
  options: ExecuteExpansionTargetsOptions,
): Promise<void> {
  const limits = options.limits ?? DEFAULT_VISIBLE_LIMITS
  let currentGraph = options.initialGraph
  let currentCursors = options.initialCursors ? { ...options.initialCursors } : {}
  let pendingConfirmedFilters = options.confirmedFilters

  for (let index = 0; index < options.targets.length; index++) {
    if (!options.isActive()) break
    if (
      Object.keys(currentGraph.entities).length >= limits.maxNodes ||
      Object.keys(currentGraph.relationships).length >= limits.maxEdges
    ) {
      break
    }
    const target = options.targets[index]
    const expansion = await options.fetchExpansion(target)
    if (!options.isActive()) break
    const result = mergeExpansion(currentGraph, expansion, limits)
    currentGraph = result.graph

    const cursorKey = entityFilterCursorKey(expansion.center.id, target.filter)
    const previousCursor = currentCursors[cursorKey] ?? null
    const nextCursor = result.limitReached ? null : expansion.page_info.next_cursor
    currentCursors = withCursorValue(currentCursors, cursorKey, nextCursor)

    const hasChanges =
      result.record.addedNodeIds.length > 0 || result.record.addedRelationshipIds.length > 0
    const cursorChanged = previousCursor !== nextCursor
    const shouldAttachConfirmed =
      pendingConfirmedFilters !== undefined &&
      (hasChanges || cursorChanged || index === options.targets.length - 1)
    const confirmedForStep = shouldAttachConfirmed ? pendingConfirmedFilters : undefined
    if (shouldAttachConfirmed) {
      pendingConfirmedFilters = undefined
    }

    options.onExpansion(expansion, target, index, confirmedForStep)
  }
}

export interface PreviewExpansionPlan {
  mode: 'all' | 'subset'
  buckets: ExpansionFilterOptions[]
}

export function getPendingExpansionTargets(
  entityId: string,
  panelFilter: ExpansionFilterOptions,
  nextCursorByFilter: Record<string, string | null>,
  confirmedFiltersByEntity: Record<string, ConfirmedEntityFilters>,
): PendingExpansionTarget[] {
  const panelKey = canonicalExpansionFilterKey(panelFilter)
  const confirmed = confirmedFiltersByEntity[entityId]
  if (confirmed && confirmed.panelFilterKey === panelKey) {
    const targets: PendingExpansionTarget[] = []
    const seenKeys = new Set<string>()
    for (const filter of confirmed.filters) {
      const key = entityFilterCursorKey(entityId, filter)
      if (seenKeys.has(key)) continue
      seenKeys.add(key)
      const cursor = nextCursorByFilter[key]
      if (cursor) {
        targets.push({ filter, cursor })
      }
    }
    return targets
  }

  const panelCursor = nextCursorByFilter[entityFilterCursorKey(entityId, panelFilter)]
  if (panelCursor) {
    return [{ filter: panelFilter, cursor: panelCursor }]
  }

  return []
}

export function planPreviewExpansion(
  selectedGroups: ReadonlyArray<{ relation: string; direction: TraversalDirection }>,
  previewGroups: ReadonlyArray<{ relation: string; direction: TraversalDirection }>,
  includeInferred: boolean,
): PreviewExpansionPlan {
  if (selectedGroups.length === 0) {
    return { mode: 'subset', buckets: [] }
  }

  const allGroupsSelected =
    previewGroups.length > 0 &&
    previewGroups.every((pg) =>
      selectedGroups.some((sg) => sg.relation === pg.relation && sg.direction === pg.direction),
    )

  if (allGroupsSelected) {
    return { mode: 'all', buckets: [] }
  }

  const chosenRelations = Array.from(new Set(selectedGroups.map((g) => g.relation)))
  const hasOutgoing = selectedGroups.some((g) => g.direction === 'OUTGOING' || g.direction === 'BOTH')
  const hasIncoming = selectedGroups.some((g) => g.direction === 'INCOMING' || g.direction === 'BOTH')
  const chosenDirection: TraversalDirection =
    hasOutgoing && hasIncoming ? 'BOTH' : hasOutgoing ? 'OUTGOING' : 'INCOMING'

  const leaksUnselected = previewGroups.some((pg) => {
    const isSelected = selectedGroups.some(
      (sg) => sg.relation === pg.relation && sg.direction === pg.direction,
    )
    if (isSelected || !chosenRelations.includes(pg.relation)) {
      return false
    }
    return chosenDirection === 'BOTH' || pg.direction === 'BOTH' || chosenDirection === pg.direction
  })

  if (!leaksUnselected) {
    return {
      mode: 'subset',
      buckets: [
        {
          direction: chosenDirection,
          relations: chosenRelations,
          includeInferred,
        },
      ],
    }
  }

  const buckets: ExpansionFilterOptions[] = []
  for (const dir of ['OUTGOING', 'INCOMING', 'BOTH'] as const) {
    const rels = Array.from(
      new Set(selectedGroups.filter((g) => g.direction === dir).map((g) => g.relation)),
    )
    if (rels.length > 0) {
      buckets.push({ direction: dir, relations: rels, includeInferred })
    }
  }

  return { mode: 'subset', buckets }
}

export interface GraphWorkspaceState {
  graph: ExplorerGraph
  selectedId: string | null
  selectedRelationship: GraphRelationship | null
  undoRedoStack: UndoRedoStack
  nextCursorByFilter: Record<string, string | null>
  confirmedFiltersByEntity: Record<string, ConfirmedEntityFilters>
  pinnedNodeIds: string[]
  notice: string | null
  latestRequestId: number
  drillDownBreadcrumb: DrillDownBreadcrumb | null
  selectedClusterIri: string | null
}

export type GraphWorkspaceAction =
  | { type: 'BEGIN_INSPECT_ENTITY'; entity: GraphEntity; requestId: number }
  | { type: 'BEGIN_EXPANSION_REQUEST'; requestId: number }
  | {
      type: 'APPLY_EXPANSION'
      expansion: GraphExpansion
      requestId: number
      pushHistory?: boolean
      filterOptions?: ExpansionFilterOptions
      preserveNotice?: boolean
      confirmedFilters?: ConfirmedEntityFilters | null
    }
  | { type: 'EXPANSION_FAILED'; requestId: number; message: string }
  | {
      type: 'COMMIT_MULTI_HOP_RECORD'
      requestId: number
      record: ExpansionRecord
      limitReached?: boolean
    }
  | { type: 'SELECT_EXISTING_ENTITY'; id: string | null }
  | { type: 'SELECT_RELATIONSHIP'; relationship: GraphRelationship | null }
  | { type: 'TOGGLE_PIN_NODE'; nodeId: string }
  | { type: 'UNDO' }
  | { type: 'REDO' }
  | { type: 'COLLAPSE_NODE_EXPANSION'; nodeId: string }
  | { type: 'REMOVE_NODE'; nodeId: string }
  | { type: 'REMOVE_RELATIONSHIP'; relationship: GraphRelationship }
  | { type: 'HIGHLIGHT_PATH'; path: GraphPath }
  | {
      type: 'BEGIN_DRILL_DOWN'
      requestId: number
      breadcrumb: DrillDownBreadcrumb
    }
  | {
      type: 'DRILL_DOWN_REPLACE'
      entities: Record<string, GraphEntity>
      selectedId: string | null
      requestId: number
    }
  | {
      type: 'RESTORE_DEEP_LINK'
      entities: Record<string, GraphEntity>
      preferredSelectedId: string | null
    }
  | {
      type: 'RESTORE_SESSION'
      session: ExplorerSession
      source: 'auto' | 'manual'
    }
  | {
      type: 'RESET_GRAPH'
      notice?: string | null
      clearBreadcrumb?: boolean
    }
  | { type: 'CLEAR_CURSORS' }
  | {
      type: 'SET_CONFIRMED_FILTERS'
      entityId: string
      panelFilter: ExpansionFilterOptions
      filters: ExpansionFilterOptions[]
    }
  | { type: 'SET_NOTICE'; notice: string | null }
  | { type: 'APPEND_NOTICE'; notice: string }
  | { type: 'CLEAR_BREADCRUMB' }
  | { type: 'SELECT_CLUSTER'; classIri: string | null }

const GRAPH_MUTATION_ACTIONS = new Set<GraphWorkspaceAction['type']>([
  'BEGIN_INSPECT_ENTITY',
  'APPLY_EXPANSION',
  'COMMIT_MULTI_HOP_RECORD',
  'UNDO',
  'REDO',
  'COLLAPSE_NODE_EXPANSION',
  'REMOVE_NODE',
  'REMOVE_RELATIONSHIP',
  'HIGHLIGHT_PATH',
  'DRILL_DOWN_REPLACE',
  'RESTORE_SESSION',
  'RESET_GRAPH',
])

export function isGraphMutationAction(action: GraphWorkspaceAction): boolean {
  return GRAPH_MUTATION_ACTIONS.has(action.type)
}

export function shouldClearPendingCompatibility(action: GraphWorkspaceAction): boolean {
  if (!isGraphMutationAction(action)) return false
  if (action.type === 'RESTORE_SESSION' && action.source === 'auto') return false
  return true
}

export const initialUndoRedoStack: UndoRedoStack = {
  undoStack: [],
  redoStack: [],
}

export const DEFAULT_VISIBLE_LIMITS: VisibleGraphLimits = {
  maxNodes: 500,
  maxEdges: 1_000,
}

export const emptyGraph: ExplorerGraph = {
  entities: {},
  relationships: {},
}

export const initialGraphWorkspaceState: GraphWorkspaceState = {
  graph: emptyGraph,
  selectedId: null,
  selectedRelationship: null,
  undoRedoStack: initialUndoRedoStack,
  nextCursorByFilter: {},
  confirmedFiltersByEntity: {},
  pinnedNodeIds: [],
  notice: null,
  latestRequestId: 0,
  drillDownBreadcrumb: null,
  selectedClusterIri: null,
}

export function relationshipKey(relationship: GraphRelationship): string {
  return `${relationship.source.id}|${relationship.relation}|${relationship.target.id}`
}

export function capGraphToLimits(
  entities: Record<string, GraphEntity>,
  relationships: Record<string, GraphRelationship>,
  limits: VisibleGraphLimits = DEFAULT_VISIBLE_LIMITS,
): CapGraphResult {
  const keptEntities: Record<string, GraphEntity> = {}
  const keptRelationships: Record<string, GraphRelationship> = {}
  let rejectedNodes = 0
  let rejectedRelationships = 0

  for (const [id, entity] of Object.entries(entities)) {
    if (keptEntities[id]) {
      keptEntities[id] = entity
    } else if (Object.keys(keptEntities).length < limits.maxNodes) {
      keptEntities[id] = entity
    } else {
      rejectedNodes += 1
    }
  }

  for (const [key, rel] of Object.entries(relationships)) {
    if (!keptEntities[rel.source.id] || !keptEntities[rel.target.id]) {
      rejectedRelationships += 1
      continue
    }
    if (keptRelationships[key]) {
      keptRelationships[key] = rel
    } else if (Object.keys(keptRelationships).length < limits.maxEdges) {
      keptRelationships[key] = rel
    } else {
      rejectedRelationships += 1
    }
  }

  return {
    graph: { entities: keptEntities, relationships: keptRelationships },
    rejectedNodes,
    rejectedRelationships,
    limitReached: rejectedNodes > 0 || rejectedRelationships > 0,
  }
}

export function addStandaloneEntity(
  graph: ExplorerGraph,
  entity: GraphEntity,
  limits: VisibleGraphLimits = DEFAULT_VISIBLE_LIMITS,
): ExplorerGraph {
  if (graph.entities[entity.id]) {
    return {
      ...graph,
      entities: { ...graph.entities, [entity.id]: entity },
    }
  }
  if (Object.keys(graph.entities).length >= limits.maxNodes) {
    return graph
  }
  return {
    ...graph,
    entities: { ...graph.entities, [entity.id]: entity },
  }
}

export function mergeExpansion(
  graph: ExplorerGraph,
  expansion: GraphExpansion,
  limits: VisibleGraphLimits = DEFAULT_VISIBLE_LIMITS,
): MergeExpansionResult {
  const entities = { ...graph.entities }
  const relationships = { ...graph.relationships }
  const addedNodeIds: string[] = []
  const addedRelationshipIds: string[] = []
  const addedEntities: Record<string, GraphEntity> = {}
  const addedRelationships: Record<string, GraphRelationship> = {}
  let rejectedNodes = 0
  let rejectedRelationships = 0

  const candidates = uniqueEntities([
    expansion.center,
    ...expansion.nodes,
    ...expansion.relationships.flatMap((relationship) => [
      relationship.source,
      relationship.target,
    ]),
  ])
  for (const entity of candidates) {
    if (entities[entity.id]) {
      entities[entity.id] = entity
    } else if (Object.keys(entities).length < limits.maxNodes) {
      entities[entity.id] = entity
      addedNodeIds.push(entity.id)
      addedEntities[entity.id] = entity
    } else {
      rejectedNodes += 1
    }
  }

  for (const relationship of expansion.relationships) {
    const key = relationshipKey(relationship)
    if (relationships[key]) {
      relationships[key] = relationship
    } else if (!entities[relationship.source.id] || !entities[relationship.target.id]) {
      rejectedRelationships += 1
    } else if (Object.keys(relationships).length < limits.maxEdges) {
      relationships[key] = relationship
      addedRelationshipIds.push(key)
      addedRelationships[key] = relationship
    } else {
      rejectedRelationships += 1
    }
  }

  return {
    graph: { entities, relationships },
    record: {
      centerId: expansion.center.id,
      addedNodeIds,
      addedRelationshipIds,
      addedEntities,
      addedRelationships,
    },
    rejectedNodes,
    rejectedRelationships,
    limitReached: rejectedNodes > 0 || rejectedRelationships > 0,
  }
}

export function undoExpansion(
  graph: ExplorerGraph,
  record: ExpansionRecord,
  limits: VisibleGraphLimits = DEFAULT_VISIBLE_LIMITS,
): ExplorerGraph {
  const relationships = { ...graph.relationships }
  for (const relationshipId of record.addedRelationshipIds) {
    delete relationships[relationshipId]
  }

  const entities = { ...graph.entities }
  for (const entityId of record.addedNodeIds) {
    const remainsConnected = Object.values(relationships).some(
      (relationship) =>
        relationship.source.id === entityId || relationship.target.id === entityId,
    )
    if (!remainsConnected) {
      delete entities[entityId]
    }
  }

  if (record.removedEntities) {
    for (const [id, entity] of Object.entries(record.removedEntities)) {
      if (entities[id]) {
        entities[id] = entity
      } else if (Object.keys(entities).length < limits.maxNodes) {
        entities[id] = entity
      }
    }
  }

  if (record.removedRelationships) {
    for (const [key, relationship] of Object.entries(record.removedRelationships)) {
      if (
        entities[relationship.source.id] &&
        entities[relationship.target.id] &&
        (relationships[key] || Object.keys(relationships).length < limits.maxEdges)
      ) {
        relationships[key] = relationship
      }
    }
  }

  return { entities, relationships }
}

export function redoExpansion(
  graph: ExplorerGraph,
  record: ExpansionRecord,
  limits: VisibleGraphLimits = DEFAULT_VISIBLE_LIMITS,
): ExplorerGraph {
  const entities = { ...graph.entities }
  const relationships = { ...graph.relationships }

  if (record.addedEntities) {
    for (const [id, entity] of Object.entries(record.addedEntities)) {
      if (entities[id] || Object.keys(entities).length < limits.maxNodes) {
        entities[id] = entity
      }
    }
  }

  if (record.addedRelationships) {
    for (const [key, relationship] of Object.entries(record.addedRelationships)) {
      if (
        entities[relationship.source.id] &&
        entities[relationship.target.id] &&
        (relationships[key] || Object.keys(relationships).length < limits.maxEdges)
      ) {
        relationships[key] = relationship
      }
    }
  }

  if (record.removedRelationshipIds) {
    for (const relId of record.removedRelationshipIds) {
      delete relationships[relId]
    }
  }

  if (record.removedNodeIds) {
    const removedSet = new Set(record.removedNodeIds)
    for (const nodeId of removedSet) {
      delete entities[nodeId]
    }
    for (const [key, relationship] of Object.entries(relationships)) {
      if (removedSet.has(relationship.source.id) || removedSet.has(relationship.target.id)) {
        delete relationships[key]
      }
    }
  }

  return { entities, relationships }
}

export function collapseExpansion(
  graph: ExplorerGraph,
  record: ExpansionRecord,
): ExplorerGraph {
  return undoExpansion(graph, record)
}

export function pushUndoExpansion(
  stack: UndoRedoStack,
  record: ExpansionRecord,
  maxHistory = 20,
): UndoRedoStack {
  return {
    undoStack: [...stack.undoStack.slice(-(maxHistory - 1)), record],
    redoStack: [],
  }
}

export function applyUndo(
  graph: ExplorerGraph,
  stack: UndoRedoStack,
  limits: VisibleGraphLimits = DEFAULT_VISIBLE_LIMITS,
): { graph: ExplorerGraph; stack: UndoRedoStack; undoneRecord: ExpansionRecord | null } {
  if (stack.undoStack.length === 0) {
    return { graph, stack, undoneRecord: null }
  }
  const undoneRecord = stack.undoStack[stack.undoStack.length - 1]
  const newGraph = undoExpansion(graph, undoneRecord, limits)
  return {
    graph: newGraph,
    stack: {
      undoStack: stack.undoStack.slice(0, -1),
      redoStack: [...stack.redoStack, undoneRecord],
    },
    undoneRecord,
  }
}

export function applyRedo(
  graph: ExplorerGraph,
  stack: UndoRedoStack,
  limits: VisibleGraphLimits = DEFAULT_VISIBLE_LIMITS,
): { graph: ExplorerGraph; stack: UndoRedoStack; redoneRecord: ExpansionRecord | null } {
  if (stack.redoStack.length === 0) {
    return { graph, stack, redoneRecord: null }
  }
  const redoneRecord = stack.redoStack[stack.redoStack.length - 1]
  const newGraph = redoExpansion(graph, redoneRecord, limits)
  return {
    graph: newGraph,
    stack: {
      undoStack: [...stack.undoStack, redoneRecord],
      redoStack: stack.redoStack.slice(0, -1),
    },
    redoneRecord,
  }
}

/**
 * Remove a specific node and all connected edges from the visible graph (GE-005).
 */
export function removeNode(
  graph: ExplorerGraph,
  nodeId: string,
): ExplorerGraph {
  if (!graph.entities[nodeId]) {
    return graph
  }

  const entities = { ...graph.entities }
  delete entities[nodeId]

  const relationships = { ...graph.relationships }
  for (const [key, relationship] of Object.entries(relationships)) {
    if (relationship.source.id === nodeId || relationship.target.id === nodeId) {
      delete relationships[key]
    }
  }

  return { entities, relationships }
}

/**
 * Collapse the latest expansion involving a specific node (GE-005).
 */
export function collapseNodeExpansion(
  graph: ExplorerGraph,
  nodeId: string,
  stack: UndoRedoStack,
): { graph: ExplorerGraph; stack: UndoRedoStack; collapsedRecord: ExpansionRecord | null } {
  const index = stack.undoStack.findLastIndex(
    (record) =>
      (record.addedNodeIds.length > 0 || record.addedRelationshipIds.length > 0) &&
      (record.centerId === nodeId || record.addedNodeIds.includes(nodeId)),
  )
  if (index === -1) {
    return { graph, stack, collapsedRecord: null }
  }

  const record = stack.undoStack[index]
  const newGraph = undoExpansion(graph, record)
  const newUndoStack = [
    ...stack.undoStack.slice(0, index),
    ...stack.undoStack.slice(index + 1),
  ]
  const isTopOfUndoStack = index === stack.undoStack.length - 1

  return {
    graph: newGraph,
    stack: {
      undoStack: newUndoStack,
      redoStack: isTopOfUndoStack ? [...stack.redoStack, record] : stack.redoStack,
    },
    collapsedRecord: record,
  }
}

export function relationshipsForEntity(
  graph: ExplorerGraph,
  entityId: string,
): GraphRelationship[] {
  return Object.values(graph.relationships)
    .filter(
      (relationship) =>
        relationship.source.id === entityId || relationship.target.id === entityId,
    )
    .sort((left, right) => {
      const relationOrder = left.relation.localeCompare(right.relation)
      if (relationOrder !== 0) {
        return relationOrder
      }
      return relationshipKey(left).localeCompare(relationshipKey(right))
    })
}

function reconcileSelectionAndPins(
  graph: ExplorerGraph,
  selectedId: string | null,
  selectedRelationship: GraphRelationship | null,
  pinnedNodeIds: string[],
): {
  selectedId: string | null
  selectedRelationship: GraphRelationship | null
  pinnedNodeIds: string[]
} {
  const nextSelectedId = selectedId && graph.entities[selectedId] ? selectedId : null
  const nextSelectedRelationship =
    selectedRelationship && graph.relationships[relationshipKey(selectedRelationship)]
      ? selectedRelationship
      : null
  const nextPinnedNodeIds = Array.from(
    new Set(pinnedNodeIds.filter((id) => Boolean(graph.entities[id]))),
  )
  return {
    selectedId: nextSelectedId,
    selectedRelationship: nextSelectedRelationship,
    pinnedNodeIds: nextPinnedNodeIds,
  }
}

function buildPathExpansion(path: GraphPath): GraphExpansion {
  const relationships: GraphRelationship[] = []
  if (path.steps && path.steps.length > 0) {
    for (const step of path.steps) {
      relationships.push({
        source: step.source,
        target: step.target,
        relation: step.relation,
        predicate_iri: step.predicate_iri,
        predicate_label: step.predicate_label || step.relation,
        is_inferred: step.is_inferred,
        source_graph: step.source_graph,
        explanation_handle: step.explanation_handle,
      })
    }
  } else {
    for (let i = 0; i < path.relations.length; i++) {
      const source = path.entities[i]
      const target = path.entities[i + 1]
      const relation = path.relations[i]
      if (!source || !target) continue
      relationships.push({
        source,
        target,
        relation,
        predicate_iri: null,
        predicate_label: relation,
        is_inferred: false,
        source_graph: null,
        explanation_handle: null,
      })
    }
  }

  return {
    center: path.entities[0],
    nodes: path.entities.slice(1),
    relationships,
    page_info: { truncated: false, next_cursor: null },
  }
}

export function graphWorkspaceReducer(
  state: GraphWorkspaceState,
  action: GraphWorkspaceAction,
  limits: VisibleGraphLimits = DEFAULT_VISIBLE_LIMITS,
): GraphWorkspaceState {
  switch (action.type) {
    case 'BEGIN_INSPECT_ENTITY': {
      const alreadyInGraph = Boolean(state.graph.entities[action.entity.id])
      const nextGraph = addStandaloneEntity(state.graph, action.entity, limits)
      if (!alreadyInGraph && !nextGraph.entities[action.entity.id]) {
        return {
          ...state,
          latestRequestId: action.requestId,
          notice: `Visible graph limit reached (${limits.maxNodes} nodes / ${limits.maxEdges} edges). Undo or reset before expanding further.`,
        }
      }
      return {
        ...state,
        graph: nextGraph,
        selectedId: action.entity.id,
        selectedRelationship: null,
        notice: null,
        latestRequestId: action.requestId,
      }
    }

    case 'BEGIN_EXPANSION_REQUEST':
      return {
        ...state,
        latestRequestId: action.requestId,
        notice: null,
      }

    case 'APPLY_EXPANSION': {
      if (action.requestId !== state.latestRequestId) {
        return state
      }
      const result = mergeExpansion(state.graph, action.expansion, limits)
      const pushHistory = action.pushHistory ?? true
      const hasChanges =
        result.record.addedNodeIds.length > 0 ||
        result.record.addedRelationshipIds.length > 0
      const cursorKey = entityFilterCursorKey(action.expansion.center.id, action.filterOptions)
      const previousCursor = state.nextCursorByFilter[cursorKey] ?? null
      const nextCursor = result.limitReached ? null : action.expansion.page_info.next_cursor
      const centerId = action.expansion.center.id
      const previousConfirmed = state.confirmedFiltersByEntity[centerId] ?? null
      const hasConfirmedUpdate = action.confirmedFilters !== undefined
      const nextConfirmed = hasConfirmedUpdate
        ? action.confirmedFilters && action.confirmedFilters.filters.length > 0
          ? action.confirmedFilters
          : null
        : previousConfirmed
      const confirmedChanged =
        hasConfirmedUpdate && !confirmedFiltersEqual(previousConfirmed, nextConfirmed)
      const confirmedFilterChanges: ConfirmedFilterChange[] | undefined = confirmedChanged
        ? [{ entityId: centerId, previous: previousConfirmed, next: nextConfirmed }]
        : undefined
      const recordWithCursor: ExpansionRecord = {
        ...result.record,
        requestId: action.requestId,
        cursorKey,
        previousCursor,
        nextCursor,
        cursorChanges: [{ cursorKey, previousCursor, nextCursor }],
        confirmedFilterChanges,
      }
      const topUndo = state.undoRedoStack.undoStack[state.undoRedoStack.undoStack.length - 1]
      const shouldMergeWithTop =
        pushHistory &&
        topUndo !== undefined &&
        topUndo.requestId !== undefined &&
        topUndo.requestId === action.requestId
      const cursorChanged = previousCursor !== nextCursor
      const nextStack = shouldMergeWithTop
        ? hasChanges || cursorChanged || confirmedChanged
          ? {
              undoStack: [
                ...state.undoRedoStack.undoStack.slice(0, -1),
                mergeExpansionRecords(topUndo, recordWithCursor),
              ],
              redoStack: [],
            }
          : state.undoRedoStack
        : pushHistory && (hasChanges || cursorChanged)
          ? pushUndoExpansion(state.undoRedoStack, recordWithCursor)
          : state.undoRedoStack
      const nextCursors = withCursorValue(state.nextCursorByFilter, cursorKey, nextCursor)
      const nextConfirmedFilters = hasConfirmedUpdate
        ? withConfirmedFilters(state.confirmedFiltersByEntity, centerId, nextConfirmed)
        : state.confirmedFiltersByEntity
      const computedNotice = result.limitReached
        ? `Visible graph limit reached (${limits.maxNodes} nodes / ${limits.maxEdges} edges). Undo or reset before expanding further.`
        : action.expansion.page_info.truncated
          ? 'More relationships are available for this entity.'
          : null
      const nextNotice = action.preserveNotice
        ? state.notice?.includes('Visible graph limit reached')
          ? state.notice
          : computedNotice ?? state.notice
        : computedNotice
      return {
        ...state,
        graph: result.graph,
        undoRedoStack: nextStack,
        nextCursorByFilter: nextCursors,
        confirmedFiltersByEntity: nextConfirmedFilters,
        notice: nextNotice,
      }
    }

    case 'EXPANSION_FAILED':
      if (action.requestId !== state.latestRequestId) {
        return state
      }
      return {
        ...state,
        notice: action.message,
      }

    case 'COMMIT_MULTI_HOP_RECORD': {
      if (action.requestId !== state.latestRequestId) {
        return state
      }
      const hasChanges =
        action.record.addedNodeIds.length > 0 ||
        action.record.addedRelationshipIds.length > 0
      const nextStack = hasChanges
        ? pushUndoExpansion(state.undoRedoStack, action.record)
        : state.undoRedoStack
      return {
        ...state,
        undoRedoStack: nextStack,
        notice: action.limitReached
          ? `Visible graph limit reached (${limits.maxNodes} nodes / ${limits.maxEdges} edges). Multi-hop traversal truncated.`
          : state.notice,
      }
    }

    case 'SELECT_EXISTING_ENTITY': {
      if (action.id === null) {
        return {
          ...state,
          selectedId: null,
          selectedRelationship: null,
        }
      }
      return {
        ...state,
        selectedId: state.graph.entities[action.id] ? action.id : state.selectedId,
        selectedRelationship: null,
      }
    }

    case 'SELECT_RELATIONSHIP':
      return {
        ...state,
        selectedRelationship: action.relationship,
        selectedId:
          action.relationship && state.graph.entities[action.relationship.source.id]
            ? action.relationship.source.id
            : state.selectedId,
      }

    case 'TOGGLE_PIN_NODE': {
      const entity = state.graph.entities[action.nodeId]
      if (!entity) {
        return state
      }
      const isPinned = state.pinnedNodeIds.includes(action.nodeId)
      const nextPinned = isPinned
        ? state.pinnedNodeIds.filter((id) => id !== action.nodeId)
        : [...state.pinnedNodeIds, action.nodeId]
      const label = entity.label || action.nodeId
      return {
        ...state,
        pinnedNodeIds: nextPinned,
        notice: isPinned ? `Unpinned "${label}".` : `Pinned "${label}" position in place.`,
      }
    }

    case 'UNDO': {
      const { graph: newGraph, stack: newStack, undoneRecord } = applyUndo(
        state.graph,
        state.undoRedoStack,
        limits,
      )
      if (!undoneRecord) {
        return state
      }
      const nextCursors = applyCursorChanges(state.nextCursorByFilter, undoneRecord, 'undo')
      const nextConfirmedFilters = applyConfirmedFilterChanges(
        state.confirmedFiltersByEntity,
        undoneRecord,
        'undo',
      )
      const candidatePins = [
        ...state.pinnedNodeIds,
        ...(undoneRecord.removedPinnedNodeIds ?? []),
      ]
      const reconciled = reconcileSelectionAndPins(
        newGraph,
        state.selectedId,
        state.selectedRelationship,
        candidatePins,
      )
      return {
        ...state,
        graph: newGraph,
        undoRedoStack: newStack,
        nextCursorByFilter: nextCursors,
        confirmedFiltersByEntity: nextConfirmedFilters,
        ...reconciled,
        latestRequestId: state.latestRequestId + 1,
        notice: null,
      }
    }

    case 'REDO': {
      const { graph: newGraph, stack: newStack, redoneRecord } = applyRedo(
        state.graph,
        state.undoRedoStack,
        limits,
      )
      if (!redoneRecord) {
        return state
      }
      const nextCursors = applyCursorChanges(state.nextCursorByFilter, redoneRecord, 'redo')
      const nextConfirmedFilters = applyConfirmedFilterChanges(
        state.confirmedFiltersByEntity,
        redoneRecord,
        'redo',
      )
      const removedPinsSet = new Set(redoneRecord.removedPinnedNodeIds ?? [])
      const candidatePins = state.pinnedNodeIds.filter((id) => !removedPinsSet.has(id))
      const reconciled = reconcileSelectionAndPins(
        newGraph,
        state.selectedId,
        state.selectedRelationship,
        candidatePins,
      )
      const missedNodes = Object.keys(redoneRecord.addedEntities ?? {}).some(
        (id) => !newGraph.entities[id],
      )
      const missedEdges = Object.keys(redoneRecord.addedRelationships ?? {}).some(
        (key) => !newGraph.relationships[key],
      )
      return {
        ...state,
        graph: newGraph,
        undoRedoStack: newStack,
        nextCursorByFilter: nextCursors,
        confirmedFiltersByEntity: nextConfirmedFilters,
        ...reconciled,
        latestRequestId: state.latestRequestId + 1,
        notice:
          missedNodes || missedEdges
            ? `Visible graph limit reached (${limits.maxNodes} nodes / ${limits.maxEdges} edges). Redo truncated.`
            : null,
      }
    }

    case 'COLLAPSE_NODE_EXPANSION': {
      const { graph: newGraph, stack: newStack, collapsedRecord } = collapseNodeExpansion(
        state.graph,
        action.nodeId,
        state.undoRedoStack,
      )
      if (!collapsedRecord) {
        return {
          ...state,
          notice: 'No expansions found to collapse for the selected node.',
        }
      }
      const collapsedIndex = state.undoRedoStack.undoStack.indexOf(collapsedRecord)
      const laterConfirmedEntities = new Set<string>()
      let relinkedUndoStack = newStack.undoStack
      if (collapsedIndex !== -1) {
        const relinkByEntity = new Map<string, ConfirmedEntityFilters | null>()
        for (const change of collapsedRecord.confirmedFilterChanges ?? []) {
          relinkByEntity.set(change.entityId, change.previous)
        }
        relinkedUndoStack = newStack.undoStack.map((record, i) => {
          if (i < collapsedIndex || !record.confirmedFilterChanges) {
            return record
          }
          let changed = false
          const nextChanges = record.confirmedFilterChanges.map((change) => {
            laterConfirmedEntities.add(change.entityId)
            if (relinkByEntity.has(change.entityId)) {
              const relinkedPrevious = relinkByEntity.get(change.entityId) ?? null
              relinkByEntity.delete(change.entityId)
              changed = true
              return { ...change, previous: relinkedPrevious }
            }
            return change
          })
          return changed ? { ...record, confirmedFilterChanges: nextChanges } : record
        })
      }
      const nextCursors = applyCursorChanges(state.nextCursorByFilter, collapsedRecord, 'undo')
      const confirmedRecord =
        collapsedRecord.confirmedFilterChanges && laterConfirmedEntities.size > 0
          ? {
              ...collapsedRecord,
              confirmedFilterChanges: collapsedRecord.confirmedFilterChanges.filter(
                (change) => !laterConfirmedEntities.has(change.entityId),
              ),
            }
          : collapsedRecord
      const nextConfirmedFilters = applyConfirmedFilterChanges(
        state.confirmedFiltersByEntity,
        confirmedRecord,
        'undo',
      )
      const reconciled = reconcileSelectionAndPins(
        newGraph,
        state.selectedId,
        state.selectedRelationship,
        state.pinnedNodeIds,
      )
      return {
        ...state,
        graph: newGraph,
        undoRedoStack:
          relinkedUndoStack === newStack.undoStack
            ? newStack
            : { ...newStack, undoStack: relinkedUndoStack },
        nextCursorByFilter: nextCursors,
        confirmedFiltersByEntity: nextConfirmedFilters,
        ...reconciled,
        latestRequestId: state.latestRequestId + 1,
        notice: 'Collapsed expansion involving selected node.',
      }
    }

    case 'REMOVE_NODE': {
      const targetEntity = state.graph.entities[action.nodeId]
      if (!targetEntity) {
        return state
      }
      const removedRelationships: Record<string, GraphRelationship> = {}
      for (const [key, rel] of Object.entries(state.graph.relationships)) {
        if (rel.source.id === action.nodeId || rel.target.id === action.nodeId) {
          removedRelationships[key] = rel
        }
      }
      const newGraph = removeNode(state.graph, action.nodeId)
      const wasPinned = state.pinnedNodeIds.includes(action.nodeId)
      const cursorPrefix = `${action.nodeId}::`
      const removedCursorChanges: CursorChange[] = Object.entries(state.nextCursorByFilter)
        .filter(([key, value]) => key.startsWith(cursorPrefix) && value !== null)
        .map(([cursorKey, previousCursor]) => ({
          cursorKey,
          previousCursor,
          nextCursor: null,
        }))
      const previousConfirmed = state.confirmedFiltersByEntity[action.nodeId] ?? null
      const removalRecord: ExpansionRecord = {
        centerId: action.nodeId,
        addedNodeIds: [],
        addedRelationshipIds: [],
        removedNodeIds: [action.nodeId],
        removedRelationshipIds: Object.keys(removedRelationships),
        removedEntities: { [action.nodeId]: targetEntity },
        removedRelationships,
        removedPinnedNodeIds: wasPinned ? [action.nodeId] : undefined,
        cursorChanges: removedCursorChanges.length > 0 ? removedCursorChanges : undefined,
        confirmedFilterChanges: previousConfirmed
          ? [{ entityId: action.nodeId, previous: previousConfirmed, next: null }]
          : undefined,
      }
      const nextCursors = clearEntityCursors(state.nextCursorByFilter, action.nodeId)
      const nextConfirmedFilters = omitEntityKey(state.confirmedFiltersByEntity, action.nodeId)
      const reconciled = reconcileSelectionAndPins(
        newGraph,
        state.selectedId === action.nodeId ? null : state.selectedId,
        state.selectedRelationship,
        state.pinnedNodeIds.filter((id) => id !== action.nodeId),
      )
      const label = targetEntity.label || action.nodeId
      return {
        ...state,
        graph: newGraph,
        undoRedoStack: pushUndoExpansion(state.undoRedoStack, removalRecord),
        nextCursorByFilter: nextCursors,
        confirmedFiltersByEntity: nextConfirmedFilters,
        ...reconciled,
        latestRequestId: state.latestRequestId + 1,
        notice: `Removed "${label}" and connected edges from canvas.`,
      }
    }

    case 'REMOVE_RELATIONSHIP': {
      const key = relationshipKey(action.relationship)
      const existing = state.graph.relationships[key]
      if (!existing) {
        return state
      }
      const nextRelationships = { ...state.graph.relationships }
      delete nextRelationships[key]
      const newGraph: ExplorerGraph = {
        entities: state.graph.entities,
        relationships: nextRelationships,
      }
      const removalRecord: ExpansionRecord = {
        centerId: existing.source.id,
        addedNodeIds: [],
        addedRelationshipIds: [],
        removedNodeIds: [],
        removedRelationshipIds: [key],
        removedRelationships: { [key]: existing },
      }
      const nextSelectedRel =
        state.selectedRelationship && relationshipKey(state.selectedRelationship) === key
          ? null
          : state.selectedRelationship
      return {
        ...state,
        graph: newGraph,
        undoRedoStack: pushUndoExpansion(state.undoRedoStack, removalRecord),
        selectedRelationship: nextSelectedRel,
        latestRequestId: state.latestRequestId + 1,
        notice: `Removed relationship "${existing.relation}".`,
      }
    }

    case 'HIGHLIGHT_PATH': {
      if (action.path.entities.length === 0) {
        return state
      }
      const result = mergeExpansion(state.graph, buildPathExpansion(action.path), limits)
      const hasChanges =
        result.record.addedNodeIds.length > 0 ||
        result.record.addedRelationshipIds.length > 0
      const nextStack = hasChanges
        ? pushUndoExpansion(state.undoRedoStack, result.record)
        : state.undoRedoStack
      const firstId = action.path.entities[0].id
      const nextSelectedId = result.graph.entities[firstId]
        ? firstId
        : state.selectedId && result.graph.entities[state.selectedId]
          ? state.selectedId
          : null
      return {
        ...state,
        graph: result.graph,
        undoRedoStack: nextStack,
        selectedId: nextSelectedId,
        selectedRelationship: null,
        latestRequestId: state.latestRequestId + 1,
        notice: result.limitReached
          ? `Visible graph limit reached (${limits.maxNodes} nodes / ${limits.maxEdges} edges). Path highlight truncated.`
          : `Highlighted path with ${action.path.entities.length} nodes and ${action.path.relations.length} hops.`,
      }
    }

    case 'BEGIN_DRILL_DOWN':
      return {
        ...state,
        latestRequestId: action.requestId,
        drillDownBreadcrumb: action.breadcrumb,
        notice: null,
      }

    case 'DRILL_DOWN_REPLACE': {
      if (action.requestId !== state.latestRequestId) {
        return state
      }
      const capped = capGraphToLimits(action.entities, {}, limits)
      const nextSelectedId =
        action.selectedId && capped.graph.entities[action.selectedId]
          ? action.selectedId
          : Object.keys(capped.graph.entities)[0] ?? null
      return {
        ...state,
        graph: capped.graph,
        selectedId: nextSelectedId,
        selectedRelationship: null,
        undoRedoStack: initialUndoRedoStack,
        nextCursorByFilter: {},
        confirmedFiltersByEntity: {},
        pinnedNodeIds: [],
        notice: capped.limitReached
          ? `Visible graph limit reached (${limits.maxNodes} nodes / ${limits.maxEdges} edges). Class view truncated.`
          : null,
      }
    }

    case 'RESTORE_DEEP_LINK': {
      const totalCount = Object.keys(action.entities).length
      const capped = capGraphToLimits(action.entities, {}, limits)
      const keptCount = Object.keys(capped.graph.entities).length
      const nextSelectedId =
        action.preferredSelectedId && capped.graph.entities[action.preferredSelectedId]
          ? action.preferredSelectedId
          : Object.keys(capped.graph.entities)[0] ?? null
      return {
        ...state,
        graph: capped.graph,
        selectedId: nextSelectedId,
        selectedRelationship: null,
        undoRedoStack: initialUndoRedoStack,
        nextCursorByFilter: {},
        confirmedFiltersByEntity: {},
        pinnedNodeIds: [],
        drillDownBreadcrumb: null,
        latestRequestId: state.latestRequestId + 1,
        notice: capped.limitReached
          ? `Loaded ${keptCount} of ${totalCount} entities from shared link (visible graph limit reached: ${limits.maxNodes} nodes / ${limits.maxEdges} edges).`
          : `Loaded ${keptCount} entities from shared link.`,
      }
    }

    case 'RESTORE_SESSION': {
      const totalEntities = Object.keys(action.session.entities).length
      const capped = capGraphToLimits(
        action.session.entities,
        action.session.relationships,
        limits,
      )
      const keptNodes = Object.keys(capped.graph.entities).length
      const keptEdges = Object.keys(capped.graph.relationships).length
      const nextSelectedId =
        action.session.selected_id && capped.graph.entities[action.session.selected_id]
          ? action.session.selected_id
          : Object.keys(capped.graph.entities)[0] ?? null
      const nextPinned = Array.from(
        new Set(
          (action.session.pinned_nodes ?? []).filter((id) =>
            Boolean(capped.graph.entities[id]),
          ),
        ),
      )
      const notice =
        action.source === 'auto'
          ? capped.limitReached
            ? `Restored active session (${keptNodes} nodes, ${keptEdges} edges; visible graph limit reached: ${limits.maxNodes} nodes / ${limits.maxEdges} edges).`
            : `Restored active session (${keptNodes} nodes).`
          : capped.limitReached
            ? `Restored session "${action.session.name || 'Untitled'}" (${keptNodes} of ${totalEntities} entities, ${keptEdges} edges; visible graph limit reached: ${limits.maxNodes} nodes / ${limits.maxEdges} edges).`
            : `Restored session "${action.session.name || 'Untitled'}" (${keptNodes} entities).`
      return {
        ...state,
        graph: capped.graph,
        selectedId: nextSelectedId,
        selectedRelationship: null,
        undoRedoStack: initialUndoRedoStack,
        nextCursorByFilter: {},
        confirmedFiltersByEntity: {},
        pinnedNodeIds: nextPinned,
        drillDownBreadcrumb: null,
        latestRequestId: state.latestRequestId + 1,
        notice,
      }
    }

    case 'RESET_GRAPH':
      return {
        ...state,
        graph: emptyGraph,
        selectedId: null,
        selectedRelationship: null,
        undoRedoStack: initialUndoRedoStack,
        nextCursorByFilter: {},
        confirmedFiltersByEntity: {},
        pinnedNodeIds: [],
        latestRequestId: state.latestRequestId + 1,
        drillDownBreadcrumb: action.clearBreadcrumb ? null : state.drillDownBreadcrumb,
        notice: action.notice ?? null,
      }

    case 'CLEAR_CURSORS':
      return {
        ...state,
        nextCursorByFilter: {},
        confirmedFiltersByEntity: {},
      }

    case 'SET_CONFIRMED_FILTERS': {
      const next = { ...state.confirmedFiltersByEntity }
      if (action.filters.length === 0) {
        delete next[action.entityId]
      } else {
        next[action.entityId] = {
          panelFilterKey: canonicalExpansionFilterKey(action.panelFilter),
          filters: action.filters,
        }
      }
      return {
        ...state,
        confirmedFiltersByEntity: next,
      }
    }

    case 'SET_NOTICE':
      return {
        ...state,
        notice: action.notice,
      }

    case 'APPEND_NOTICE': {
      const next = action.notice.trim()
      if (!next) {
        return state
      }
      return {
        ...state,
        notice: state.notice ? `${state.notice} ${next}` : next,
      }
    }

    case 'CLEAR_BREADCRUMB':
      return {
        ...state,
        drillDownBreadcrumb: null,
      }

    case 'SELECT_CLUSTER':
      return {
        ...state,
        selectedClusterIri: action.classIri,
      }

    default:
      return state
  }
}

function mergeExpansionRecords(base: ExpansionRecord, next: ExpansionRecord): ExpansionRecord {
  const cursorMap = new Map<string, CursorChange>()
  const addChanges = (record: ExpansionRecord) => {
    const changes: CursorChange[] =
      record.cursorChanges && record.cursorChanges.length > 0
        ? record.cursorChanges
        : record.cursorKey
          ? [
              {
                cursorKey: record.cursorKey,
                previousCursor: record.previousCursor ?? null,
                nextCursor: record.nextCursor ?? null,
              },
            ]
          : []
    for (const change of changes) {
      const existing = cursorMap.get(change.cursorKey)
      if (existing) {
        cursorMap.set(change.cursorKey, {
          cursorKey: change.cursorKey,
          previousCursor: existing.previousCursor,
          nextCursor: change.nextCursor,
        })
      } else {
        cursorMap.set(change.cursorKey, change)
      }
    }
  }
  addChanges(base)
  addChanges(next)

  const confirmedMap = new Map<string, ConfirmedFilterChange>()
  const addConfirmedChanges = (record: ExpansionRecord) => {
    for (const change of record.confirmedFilterChanges ?? []) {
      const existing = confirmedMap.get(change.entityId)
      if (existing) {
        confirmedMap.set(change.entityId, {
          entityId: change.entityId,
          previous: existing.previous,
          next: change.next,
        })
      } else {
        confirmedMap.set(change.entityId, change)
      }
    }
  }
  addConfirmedChanges(base)
  addConfirmedChanges(next)

  const addedEntities = { ...(base.addedEntities ?? {}), ...(next.addedEntities ?? {}) }
  const addedRelationships = {
    ...(base.addedRelationships ?? {}),
    ...(next.addedRelationships ?? {}),
  }

  return {
    ...base,
    addedNodeIds: Array.from(new Set([...base.addedNodeIds, ...next.addedNodeIds])),
    addedRelationshipIds: Array.from(
      new Set([...base.addedRelationshipIds, ...next.addedRelationshipIds]),
    ),
    addedEntities: Object.keys(addedEntities).length > 0 ? addedEntities : undefined,
    addedRelationships: Object.keys(addedRelationships).length > 0 ? addedRelationships : undefined,
    cursorChanges: Array.from(cursorMap.values()),
    confirmedFilterChanges:
      confirmedMap.size > 0 ? Array.from(confirmedMap.values()) : undefined,
  }
}

function confirmedFiltersEqual(
  a: ConfirmedEntityFilters | null,
  b: ConfirmedEntityFilters | null,
): boolean {
  if (a === b) return true
  if (!a || !b) return false
  if (a.panelFilterKey !== b.panelFilterKey) return false
  if (a.filters.length !== b.filters.length) return false
  return a.filters.every(
    (filter, i) => canonicalExpansionFilterKey(filter) === canonicalExpansionFilterKey(b.filters[i]),
  )
}

function withConfirmedFilters(
  confirmedByEntity: Record<string, ConfirmedEntityFilters>,
  entityId: string,
  value: ConfirmedEntityFilters | null | undefined,
): Record<string, ConfirmedEntityFilters> {
  if (!value || value.filters.length === 0) {
    return omitEntityKey(confirmedByEntity, entityId)
  }
  return {
    ...confirmedByEntity,
    [entityId]: value,
  }
}

function applyConfirmedFilterChanges(
  confirmedByEntity: Record<string, ConfirmedEntityFilters>,
  record: ExpansionRecord,
  direction: 'undo' | 'redo',
): Record<string, ConfirmedEntityFilters> {
  if (!record.confirmedFilterChanges || record.confirmedFilterChanges.length === 0) {
    return confirmedByEntity
  }
  let next = confirmedByEntity
  for (const change of record.confirmedFilterChanges) {
    next = withConfirmedFilters(
      next,
      change.entityId,
      direction === 'undo' ? change.previous : change.next,
    )
  }
  return next
}

function applyCursorChanges(
  cursors: Record<string, string | null>,
  record: ExpansionRecord,
  direction: 'undo' | 'redo',
): Record<string, string | null> {
  if (record.cursorChanges && record.cursorChanges.length > 0) {
    let next = cursors
    for (const change of record.cursorChanges) {
      next = withCursorValue(
        next,
        change.cursorKey,
        direction === 'undo' ? change.previousCursor : change.nextCursor,
      )
    }
    return next
  }
  if (record.cursorKey) {
    return withCursorValue(
      cursors,
      record.cursorKey,
      direction === 'undo' ? record.previousCursor : record.nextCursor,
    )
  }
  return direction === 'undo' ? clearEntityCursors(cursors, record.centerId) : cursors
}

function withCursorValue(
  cursors: Record<string, string | null>,
  key: string,
  value: string | null | undefined,
): Record<string, string | null> {
  const next = { ...cursors }
  if (value) {
    next[key] = value
  } else {
    delete next[key]
  }
  return next
}

function clearEntityCursors(
  cursors: Record<string, string | null>,
  entityId: string,
): Record<string, string | null> {
  const prefix = `${entityId}::`
  const next: Record<string, string | null> = {}
  for (const [k, v] of Object.entries(cursors)) {
    if (!k.startsWith(prefix)) {
      next[k] = v
    }
  }
  return next
}

function omitEntityKey<T>(
  record: Record<string, T>,
  entityId: string,
): Record<string, T> {
  if (!(entityId in record)) {
    return record
  }
  const next = { ...record }
  delete next[entityId]
  return next
}

function uniqueEntities(entities: GraphEntity[]): GraphEntity[] {
  const unique: Record<string, GraphEntity> = {}
  for (const entity of entities) {
    unique[entity.id] = entity
  }
  return Object.values(unique)
}
