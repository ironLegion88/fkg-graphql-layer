import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  CircleAlert,
  Crosshair,
  LoaderCircle,
  Network,
  RotateCcw,
  Undo2,
  Redo2,
  Minimize2,
  Trash2,
  Search,
  FolderTree,
  Binary,
  Layers,
  X,
  Focus,
  Pin,
  PinOff,
  Table,
  Play,
  Route,
  GitCompare,
  FolderSync,
  Sparkles,
  ArrowLeft,
} from 'lucide-react'
import './App.css'
import {
  SessionManager,
  serializeSession,
  saveToLocalStorage,
  loadFromLocalStorage,
  clearLocalStorage,
  getAutoSaveEnabled,
  setAutoSaveEnabled,
  parseDeepLink,
  updateBrowserUrl,
  checkCompatibility,
  checkDeepLinkCompatibility,
  type DeepLinkState,
  type ExplorerSession,
} from './session'
import { VisibleGraphTable } from './views/VisibleGraphTable'
import { GraphSummary } from './accessibility/GraphSummary'
import { ReducedMotionProvider, ReducedMotionToggle } from './accessibility/ReducedMotion'
import {
  type GraphEntity,
  type GraphRelationship,
  type GraphPath,
  type ExpansionRequest,
  type TraversalDirection,
  type ExpansionPreview,
  type PreviewGroup,
  expandGraph,
  fetchProfile,
  getExpansionPreview,
  fetchOverview,
  fetchClassInstances,
  MAX_RELATIONS,
} from './api/graph'
import { isWebGL2Supported } from './graph/webglDetect'
import { LazyCosmosOverview } from './graph/LazyCosmosOverview'
import { InspectorPanel } from './inspector'
import { PathBuilder, EntityComparison, ExplanationPanel } from './exploration'
import CytoscapeGraph, { type GraphRendererHandle } from './graph/CytoscapeGraph'
import { ExpansionPreviewDialog } from './graph/ExpansionPreviewDialog'
import {
  canonicalExpansionFilterKey,
  DEFAULT_VISIBLE_LIMITS,
  entityFilterCursorKey,
  executeExpansionTargets,
  getPendingExpansionTargets,
  graphWorkspaceReducer,
  initialGraphWorkspaceState,
  mergeExpansion as mergeGraphExpansion,
  planPreviewExpansion,
  relationshipsForEntity,
  shouldClearPendingCompatibility,
  type ConfirmedEntityFilters,
  type ExpansionFilterOptions,
  type ExpansionRecord,
  type GraphWorkspaceAction,
} from './graph/state'
import { AppShell } from './shell/AppShell'
import { SearchPanel } from './navigation/SearchPanel'
import { ClassTree } from './navigation/ClassTree'
import { PropertyBrowser } from './navigation/PropertyBrowser'
import { CommandPalette, type CommandPaletteAction } from './navigation/CommandPalette'
import { SemanticLegend } from './navigation/SemanticLegend'
import { LanguageSelector } from './navigation/LanguageSelector'

type NavTab = 'search' | 'classes' | 'properties' | 'paths' | 'compare'

function isAbortError(err: unknown): boolean {
  if (err instanceof DOMException && err.name === 'AbortError') return true
  if (err instanceof Error && err.name === 'AbortError') return true
  return false
}

function App() {
  const [workspace, rawDispatch] = useReducer(
    (state: typeof initialGraphWorkspaceState, action: GraphWorkspaceAction) =>
      graphWorkspaceReducer(state, action),
    initialGraphWorkspaceState,
  )
  const autoSaveSuspendedRef = useRef(false)
  const pendingDeepLinkRef = useRef<DeepLinkState | null>(null)
  const pendingRestoredSessionRef = useRef<ExplorerSession | null>(null)
  const dispatch = useCallback((action: GraphWorkspaceAction) => {
    if (shouldClearPendingCompatibility(action)) {
      autoSaveSuspendedRef.current = false
      pendingDeepLinkRef.current = null
      pendingRestoredSessionRef.current = null
    }
    rawDispatch(action)
  }, [])
  const {
    graph,
    selectedId,
    selectedRelationship,
    undoRedoStack,
    nextCursorByFilter,
    confirmedFiltersByEntity,
    pinnedNodeIds,
    notice,
    drillDownBreadcrumb,
    selectedClusterIri,
  } = workspace
  const workspaceRef = useRef(workspace)
  useEffect(() => {
    workspaceRef.current = workspace
  })

  const [direction, setDirection] = useState<TraversalDirection>('BOTH')
  const [selectedRelations, setSelectedRelations] = useState<string[]>([])
  const [includeInferred, setIncludeInferred] = useState(true)
  const [activeNavTab, setActiveNavTab] = useState<NavTab>('search')
  const [currentLanguage, setCurrentLanguage] = useState('en')
  const [isCommandPaletteOpen, setIsCommandPaletteOpen] = useState(false)
  const [pinnedForComparison, setPinnedForComparison] = useState<GraphEntity[]>([])
  const [isExplanationOpen, setIsExplanationOpen] = useState(false)
  const [explanationHandle, setExplanationHandle] = useState<string | null>(null)
  const [explanationRelationship, setExplanationRelationship] = useState<GraphRelationship | null>(null)
  const [isPreviewDialogOpen, setIsPreviewDialogOpen] = useState(false)
  const [expansionPreview, setExpansionPreview] = useState<ExpansionPreview | null>(null)
  const [isPreviewLoading, setIsPreviewLoading] = useState(false)
  const [previewTargetEntity, setPreviewTargetEntity] = useState<GraphEntity | null>(null)
  const [isMultiHopMode, setIsMultiHopMode] = useState(false)
  const [traversalDepth, setTraversalDepth] = useState<number>(2)
  const [isMultiHopExpanding, setIsMultiHopExpanding] = useState(false)
  const [multiHopProgress, setMultiHopProgress] = useState<{
    currentHop: number
    totalHops: number
    visitedCount: number
  } | null>(null)
  const multiHopAbortController = useRef<AbortController | null>(null)
  const expansionSeqRef = useRef(0)
  const expandAbortRef = useRef<AbortController | null>(null)
  const drillDownAbortRef = useRef<AbortController | null>(null)
  const [activeExpansionId, setActiveExpansionId] = useState<number | null>(null)
  const isExpanding = activeExpansionId !== null
  const [layoutName, setLayoutName] = useState<string>('breadthfirst')
  const webglSupported = useMemo(() => isWebGL2Supported(), [])

  // On mobile (<768px), textual VisibleGraphTable is the primary accessible view (AX-007)
  const [centerViewMode, setCenterViewMode] = useState<'canvas' | 'overview' | 'table'>(() => {
    if (typeof window !== 'undefined' && window.innerWidth < 768) {
      return 'table'
    }
    return 'canvas'
  })

  // Switch to table view when entering mobile breakpoint (AX-007)
  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return
    const mql = window.matchMedia('(max-width: 767px)')
    const handleMediaChange = (e: MediaQueryListEvent) => {
      if (e.matches) {
        setCenterViewMode('table')
      }
    }
    if (mql.addEventListener) {
      mql.addEventListener('change', handleMediaChange)
      return () => mql.removeEventListener('change', handleMediaChange)
    }
  }, [])

  const rendererRef = useRef<GraphRendererHandle | null>(null)
  const [isSessionManagerOpen, setIsSessionManagerOpen] = useState(false)
  const [sessionManagerTab, setSessionManagerTab] = useState<'save' | 'restore' | 'share'>('save')
  const [sessionCamera, setSessionCamera] = useState<{ zoom: number; pan: { x: number; y: number } } | undefined>(undefined)
  const [sessionNodePositions, setSessionNodePositions] = useState<Record<string, { x: number; y: number }> | undefined>(undefined)
  const [autoSaveEnabled, setAutoSaveEnabledState] = useState<boolean>(() => getAutoSaveEnabled())
  const initialRestoreDone = useRef(false)

  useEffect(() => {
    if (isSessionManagerOpen) {
      setSessionCamera(rendererRef.current?.getCamera())
      setSessionNodePositions(rendererRef.current?.getNodePositions())
    }
  }, [isSessionManagerOpen])

  const handleToggleAutoSave = (enabled: boolean) => {
    setAutoSaveEnabledState(enabled)
    setAutoSaveEnabled(enabled)
  }

  const {
    data: profile,
    isLoading: isProfileLoading,
    error: profileError,
  } = useQuery({
    queryKey: ['active-profile'],
    queryFn: () => fetchProfile(),
  })

  const {
    data: overviewData,
    isLoading: isOverviewLoading,
    error: overviewError,
  } = useQuery({
    queryKey: ['ontology-overview'],
    queryFn: () => fetchOverview(),
    enabled: centerViewMode === 'overview',
  })

  // WebGL 2 GPU fallback (AC-111, RC-006): if overview mode is active but WebGL is unsupported, fallback
  useEffect(() => {
    if (centerViewMode === 'overview' && !webglSupported) {
      setCenterViewMode('canvas')
      dispatch({
        type: 'SET_NOTICE',
        notice: 'GPU acceleration unavailable. Showing table and detail views.',
      })
    }
  }, [centerViewMode, webglSupported, dispatch])

  // Graceful fallback on overview fetch error
  useEffect(() => {
    if (overviewError && centerViewMode === 'overview') {
      dispatch({
        type: 'SET_NOTICE',
        notice: 'Failed to load ontology overview data. Switched to table view.',
      })
      setCenterViewMode('table')
    }
  }, [overviewError, centerViewMode, dispatch])

  // Initial load: parse Deep Link parameters or auto-restore from browser localStorage (SE-002, OP-009)
  useEffect(() => {
    if (initialRestoreDone.current) return
    initialRestoreDone.current = true

    // Check deep link URL hash first
    const deepLink = parseDeepLink()
    if (deepLink && deepLink.entities && deepLink.entities.length > 0) {
      pendingDeepLinkRef.current = deepLink
      autoSaveSuspendedRef.current = true
      updateBrowserUrl({})

      if (deepLink.layout) setLayoutName(deepLink.layout)
      if (deepLink.direction) setDirection(deepLink.direction)
      if (deepLink.inferred !== undefined) setIncludeInferred(deepLink.inferred)

      const initialEntities: Record<string, GraphEntity> = {}
      for (const iri of deepLink.entities) {
        const shortName = iri.includes('#') ? iri.split('#')[1] : iri.split('/').pop() || iri
        initialEntities[iri] = {
          __typename: 'OntologyEntity',
          id: iri,
          label: shortName,
          description: null,
        }
      }
      dispatch({
        type: 'RESTORE_DEEP_LINK',
        entities: initialEntities,
        preferredSelectedId: deepLink.selected ?? null,
      })
      return
    }

    // Otherwise, auto-restore active session from browser storage if present (SE-002)
    const saved = loadFromLocalStorage()
    if (saved && Object.keys(saved.entities).length > 0) {
      pendingRestoredSessionRef.current = saved
      autoSaveSuspendedRef.current = true
      dispatch({ type: 'RESTORE_SESSION', session: saved, source: 'auto' })
      if (saved.layout_name) setLayoutName(saved.layout_name)
      if (saved.direction) setDirection(saved.direction)
      if (saved.include_inferred !== undefined) setIncludeInferred(saved.include_inferred)

      window.setTimeout(() => {
        if (saved.node_positions && rendererRef.current?.setNodePositions) {
          rendererRef.current.setNodePositions(saved.node_positions)
        }
        if (saved.camera && rendererRef.current?.setCamera) {
          rendererRef.current.setCamera(saved.camera)
        }
      }, 150)
    }
  }, [dispatch])

  // Check pending deep link or auto-restored session compatibility once the active profile loads
  useEffect(() => {
    if (!profile) return

    if (pendingDeepLinkRef.current) {
      const deepLink = pendingDeepLinkRef.current
      pendingDeepLinkRef.current = null
      const warnings = checkDeepLinkCompatibility(deepLink, profile, profile.build_id)
      if (warnings.length > 0) {
        rawDispatch({
          type: 'APPEND_NOTICE',
          notice: warnings.join(' '),
        })
      }
      return
    }

    if (pendingRestoredSessionRef.current) {
      const saved = pendingRestoredSessionRef.current
      pendingRestoredSessionRef.current = null
      const compat = checkCompatibility(saved, profile, profile.build_id)
      const messages = [...compat.errors, ...compat.warnings]
      if (messages.length > 0) {
        autoSaveSuspendedRef.current = true
        rawDispatch({
          type: 'APPEND_NOTICE',
          notice: messages.join(' '),
        })
      } else {
        autoSaveSuspendedRef.current = false
      }
    }
  }, [profile])

  // Auto-save to localStorage with 2-second debounce (SE-002)
  useEffect(() => {
    if (!autoSaveEnabled || autoSaveSuspendedRef.current) return
    const entityCount = Object.keys(graph.entities).length
    if (entityCount === 0) return

    const timer = window.setTimeout(() => {
      if (autoSaveSuspendedRef.current) return
      const camera = rendererRef.current?.getCamera()
      const node_positions = rendererRef.current?.getNodePositions()
      const session = serializeSession({
        profile_id: profile?.metadata?.package_id || 'unknown-profile',
        build_id: profile?.build_id || null,
        entities: graph.entities,
        relationships: graph.relationships,
        selected_id: selectedId,
        camera,
        pinned_nodes: pinnedNodeIds,
        layout_name: layoutName,
        direction,
        include_inferred: includeInferred,
        node_positions,
      })
      saveToLocalStorage(session)
    }, 2000)

    return () => window.clearTimeout(timer)
  }, [
    graph,
    selectedId,
    layoutName,
    direction,
    includeInferred,
    pinnedNodeIds,
    autoSaveEnabled,
    profile?.metadata?.package_id,
    profile?.build_id,
  ])

  // Global keyboard shortcuts: Ctrl+K (Palette), Ctrl+S (Save), Ctrl+O (Open/Restore)
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setIsCommandPaletteOpen(true)
        return
      }

      const target = e.target as HTMLElement | null
      const isInput =
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable)

      if (isInput) return

      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
        e.preventDefault()
        setSessionManagerTab('save')
        setIsSessionManagerOpen(true)
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'o') {
        e.preventDefault()
        setSessionManagerTab('restore')
        setIsSessionManagerOpen(true)
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [])

  const RELATION_OPTIONS = useMemo(() => {
    return profile?.predicates.filter((p) => !p.hidden && p.traversable).map((p) => p.name) || []
  }, [profile])

  const categoryColors = useMemo(() => {
    return profile?.categories.reduce((acc, cat) => {
      if (cat.color) {
        acc[cat.name.toLowerCase()] = cat.color
      }
      return acc
    }, {} as Record<string, string>)
  }, [profile])

  const selectedEntity = selectedId ? graph.entities[selectedId] : undefined
  const activeFilterOptions = useMemo<ExpansionFilterOptions>(
    () => ({ direction, relations: selectedRelations, includeInferred }),
    [direction, selectedRelations, includeInferred],
  )
  const activeExpansionTargets = useMemo(
    () =>
      selectedEntity
        ? getPendingExpansionTargets(
            selectedEntity.id,
            activeFilterOptions,
            nextCursorByFilter,
            confirmedFiltersByEntity,
          )
        : [],
    [selectedEntity, activeFilterOptions, nextCursorByFilter, confirmedFiltersByEntity],
  )
  const activeSelectedCursor = activeExpansionTargets[0]?.cursor ?? null
  const nodeCount = Object.keys(graph.entities).length
  const edgeCount = Object.keys(graph.relationships).length
  const inferredCount = useMemo(() => {
    return Object.values(graph.relationships).filter((rel) => rel.is_inferred).length
  }, [graph.relationships])
  const visibleRelationships = selectedEntity
    ? relationshipsForEntity(graph, selectedEntity.id)
    : []

  const abortActiveRequests = useCallback(() => {
    if (expandAbortRef.current) {
      expandAbortRef.current.abort()
      expandAbortRef.current = null
    }
    if (drillDownAbortRef.current) {
      drillDownAbortRef.current.abort()
      drillDownAbortRef.current = null
    }
    if (multiHopAbortController.current) {
      multiHopAbortController.current.abort()
      multiHopAbortController.current = null
    }
  }, [])

  const nextRequestId = useCallback(() => {
    expansionSeqRef.current =
      Math.max(expansionSeqRef.current, workspaceRef.current.latestRequestId) + 1
    return expansionSeqRef.current
  }, [])

  const invalidateInFlightRequests = useCallback(() => {
    abortActiveRequests()
    nextRequestId()
    setActiveExpansionId(null)
    setIsPreviewLoading(false)
  }, [abortActiveRequests, nextRequestId])

  function expansionRequest(id: string, cursor: string | null): ExpansionRequest {
    return {
      id,
      cursor,
      direction,
      relations: selectedRelations,
      includeInferred,
    }
  }

  async function inspectEntity(entity: GraphEntity) {
    pendingDeepLinkRef.current = null
    pendingRestoredSessionRef.current = null
    abortActiveRequests()
    const reqId = nextRequestId()
    const controller = new AbortController()
    expandAbortRef.current = controller
    const filterOptions: ExpansionFilterOptions = {
      direction,
      relations: selectedRelations,
      includeInferred,
    }
    setActiveExpansionId(reqId)
    dispatch({ type: 'BEGIN_INSPECT_ENTITY', entity, requestId: reqId })
    try {
      const expansion = await expandGraph(
        expansionRequest(entity.id, null),
        controller.signal,
      )
      dispatch({
        type: 'APPLY_EXPANSION',
        expansion,
        requestId: reqId,
        filterOptions,
        confirmedFilters: null,
      })
    } catch (err) {
      if (isAbortError(err)) return
      dispatch({
        type: 'EXPANSION_FAILED',
        requestId: reqId,
        message: 'The graph service could not load relationships for this entity.',
      })
    } finally {
      if (expandAbortRef.current === controller) {
        expandAbortRef.current = null
      }
      if (reqId === expansionSeqRef.current) {
        setActiveExpansionId(null)
      }
    }
  }

  async function performExpansion(
    id: string,
    cursor: string | null = null,
    dir: TraversalDirection = direction,
    relations: string[] = selectedRelations,
    inferred: boolean = includeInferred,
    preserveNotice = false,
    confirmedFilters?: ConfirmedEntityFilters | null,
  ) {
    abortActiveRequests()
    const reqId = nextRequestId()
    const controller = new AbortController()
    expandAbortRef.current = controller
    const filterOptions: ExpansionFilterOptions = {
      direction: dir,
      relations,
      includeInferred: inferred,
    }
    setActiveExpansionId(reqId)
    dispatch({ type: 'BEGIN_EXPANSION_REQUEST', requestId: reqId })
    try {
      const expansion = await expandGraph(
        {
          id,
          cursor,
          direction: dir,
          relations: relations.length > 0 ? relations : undefined,
          includeInferred: inferred,
        },
        controller.signal,
      )
      dispatch({
        type: 'APPLY_EXPANSION',
        expansion,
        requestId: reqId,
        filterOptions,
        preserveNotice,
        confirmedFilters,
      })
    } catch (err) {
      if (isAbortError(err)) return
      dispatch({
        type: 'EXPANSION_FAILED',
        requestId: reqId,
        message: 'The graph service could not load relationships for this entity.',
      })
    } finally {
      if (expandAbortRef.current === controller) {
        expandAbortRef.current = null
      }
      if (reqId === expansionSeqRef.current) {
        setActiveExpansionId(null)
      }
    }
  }

  async function runExpansionTargets(
    entityId: string,
    targets: Array<{ filter: ExpansionFilterOptions; cursor: string | null }>,
    confirmedFilters?: ConfirmedEntityFilters | null,
  ) {
    abortActiveRequests()
    const reqId = nextRequestId()
    const controller = new AbortController()
    expandAbortRef.current = controller
    setActiveExpansionId(reqId)
    dispatch({ type: 'BEGIN_EXPANSION_REQUEST', requestId: reqId })

    try {
      await executeExpansionTargets({
        initialGraph: workspaceRef.current.graph,
        targets,
        limits: DEFAULT_VISIBLE_LIMITS,
        isActive: () => !controller.signal.aborted && reqId === expansionSeqRef.current,
        fetchExpansion: ({ filter, cursor }) =>
          expandGraph(
            {
              id: entityId,
              cursor,
              direction: filter.direction ?? 'BOTH',
              relations:
                filter.relations && filter.relations.length > 0 ? [...filter.relations] : undefined,
              includeInferred: filter.includeInferred ?? true,
            },
            controller.signal,
          ),
        onExpansion: (expansion, { filter }, index) => {
          dispatch({
            type: 'APPLY_EXPANSION',
            expansion,
            requestId: reqId,
            filterOptions: filter,
            preserveNotice: index > 0,
            confirmedFilters: index === 0 ? confirmedFilters : undefined,
          })
        },
      })
    } catch (err) {
      if (isAbortError(err)) return
      dispatch({
        type: 'EXPANSION_FAILED',
        requestId: reqId,
        message: 'The graph service could not load relationships for this entity.',
      })
    } finally {
      if (expandAbortRef.current === controller) {
        expandAbortRef.current = null
      }
      if (reqId === expansionSeqRef.current) {
        setActiveExpansionId(null)
      }
    }
  }

  async function expandSelected(forcePreview = false) {
    if (!selectedEntity) {
      return
    }
    const targetEntity = selectedEntity
    const targetFilter: ExpansionFilterOptions = {
      direction,
      relations: selectedRelations,
      includeInferred,
    }
    const pendingTargets = getPendingExpansionTargets(
      targetEntity.id,
      targetFilter,
      workspaceRef.current.nextCursorByFilter,
      workspaceRef.current.confirmedFiltersByEntity,
    )

    if (!forcePreview && pendingTargets.length > 0) {
      if (pendingTargets.length === 1) {
        const only = pendingTargets[0]
        await performExpansion(
          targetEntity.id,
          only.cursor,
          only.filter.direction ?? 'BOTH',
          only.filter.relations ? [...only.filter.relations] : [],
          only.filter.includeInferred ?? true,
        )
      } else {
        await runExpansionTargets(targetEntity.id, pendingTargets)
      }
      return
    }

    const targetCursor =
      workspaceRef.current.nextCursorByFilter[entityFilterCursorKey(targetEntity.id, targetFilter)] ?? null

    abortActiveRequests()
    const reqId = nextRequestId()
    const controller = new AbortController()
    expandAbortRef.current = controller
    dispatch({ type: 'BEGIN_EXPANSION_REQUEST', requestId: reqId })
    setIsPreviewLoading(true)
    setPreviewTargetEntity(targetEntity)

    try {
      const preview = await getExpansionPreview(
        targetEntity.id,
        targetFilter,
        controller.signal,
      )
      if (controller.signal.aborted || reqId !== expansionSeqRef.current) {
        return
      }
      setExpansionPreview(preview)
      setIsPreviewLoading(false)

      // GE-003, GQ-108: If total count is small (< 10) and preview not explicitly forced, auto-expand
      if (preview.total_count < 10 && !forcePreview) {
        await performExpansion(
          targetEntity.id,
          targetCursor,
          direction,
          selectedRelations,
          includeInferred,
          false,
          null,
        )
        setPreviewTargetEntity(null)
        setExpansionPreview(null)
      } else {
        // High-degree node or forced preview: show preview dialog
        setIsPreviewDialogOpen(true)
      }
    } catch (err) {
      setIsPreviewLoading(false)
      if (isAbortError(err) || reqId !== expansionSeqRef.current) {
        setPreviewTargetEntity(null)
        setExpansionPreview(null)
        return
      }
      // Fallback to direct expansion if preview query encounters an error
      await performExpansion(
        targetEntity.id,
        targetCursor,
        direction,
        selectedRelations,
        includeInferred,
        false,
        null,
      )
      setPreviewTargetEntity(null)
      setExpansionPreview(null)
    } finally {
      if (expandAbortRef.current === controller) {
        expandAbortRef.current = null
      }
      if (reqId === expansionSeqRef.current) {
        setIsPreviewLoading(false)
      }
    }
  }

  async function handleConfirmPreviewExpand(selectedGroups: PreviewGroup[]) {
    if (!previewTargetEntity) return
    const targetEntity = previewTargetEntity
    const previewSnapshot = expansionPreview
    setIsPreviewDialogOpen(false)
    setPreviewTargetEntity(null)
    setExpansionPreview(null)

    if (selectedGroups.length === 0) {
      return
    }

    const previewGroups = previewSnapshot?.groups ?? []
    const plan = planPreviewExpansion(selectedGroups, previewGroups, includeInferred)

    if (plan.mode === 'all') {
      const activeCursor =
        workspaceRef.current.nextCursorByFilter[
          entityFilterCursorKey(targetEntity.id, {
            direction,
            relations: selectedRelations,
            includeInferred,
          })
        ] ?? null
      await performExpansion(
        targetEntity.id,
        activeCursor,
        direction,
        selectedRelations,
        includeInferred,
        false,
        null,
      )
      return
    }

    const panelFilterKey = canonicalExpansionFilterKey({
      direction,
      relations: selectedRelations,
      includeInferred,
    })
    const confirmedFilters: ConfirmedEntityFilters = {
      panelFilterKey,
      filters: plan.buckets,
    }
    const targets = plan.buckets.map((bucket) => ({
      filter: bucket,
      cursor:
        workspaceRef.current.nextCursorByFilter[entityFilterCursorKey(targetEntity.id, bucket)] ??
        null,
    }))
    if (targets.length === 1) {
      const only = targets[0]
      await performExpansion(
        targetEntity.id,
        only.cursor,
        only.filter.direction ?? 'BOTH',
        only.filter.relations ? [...only.filter.relations] : [],
        only.filter.includeInferred ?? true,
        false,
        confirmedFilters,
      )
      return
    }
    await runExpansionTargets(targetEntity.id, targets, confirmedFilters)
  }

  function cancelMultiHop() {
    invalidateInFlightRequests()
    setIsMultiHopExpanding(false)
    setMultiHopProgress(null)
    dispatch({ type: 'SET_NOTICE', notice: 'Multi-hop traversal cancelled by user.' })
  }

  async function executeMultiHopExpansion(rootEntity: GraphEntity, depth: number) {
    if (depth <= 1) {
      await expandSelected(false)
      return
    }

    abortActiveRequests()
    const reqId = nextRequestId()
    const controller = new AbortController()
    multiHopAbortController.current = controller
    dispatch({ type: 'BEGIN_EXPANSION_REQUEST', requestId: reqId })
    setIsMultiHopExpanding(true)

    let currentGraph = workspaceRef.current.graph
    const visited = new Set<string>([rootEntity.id])
    let frontier = [rootEntity.id]
    const allAddedNodeIds: string[] = []
    const allAddedRelationshipIds: string[] = []
    const allAddedEntities: Record<string, GraphEntity> = {}
    const allAddedRelationships: Record<string, GraphRelationship> = {}
    let limitReached = false

    try {
      for (let hop = 1; hop <= depth; hop++) {
        if (controller.signal.aborted || reqId !== expansionSeqRef.current) break
        if (frontier.length === 0) break

        setMultiHopProgress({
          currentHop: hop,
          totalHops: depth,
          visitedCount: visited.size,
        })

        const nextFrontier: string[] = []

        for (const nodeId of frontier) {
          if (controller.signal.aborted || reqId !== expansionSeqRef.current) break

          // AC-105: Hard visible limits check before expanding
          if (
            Object.keys(currentGraph.entities).length >= DEFAULT_VISIBLE_LIMITS.maxNodes ||
            Object.keys(currentGraph.relationships).length >= DEFAULT_VISIBLE_LIMITS.maxEdges
          ) {
            limitReached = true
            break
          }

          const expansion = await expandGraph(
            {
              id: nodeId,
              direction,
              relations: selectedRelations.length > 0 ? selectedRelations : undefined,
              includeInferred,
            },
            controller.signal,
          )

          if (controller.signal.aborted || reqId !== expansionSeqRef.current) break

          const result = mergeGraphExpansion(currentGraph, expansion, DEFAULT_VISIBLE_LIMITS)
          currentGraph = result.graph

          allAddedNodeIds.push(...result.record.addedNodeIds)
          allAddedRelationshipIds.push(...result.record.addedRelationshipIds)
          if (result.record.addedEntities) {
            Object.assign(allAddedEntities, result.record.addedEntities)
          }
          if (result.record.addedRelationships) {
            Object.assign(allAddedRelationships, result.record.addedRelationships)
          }

          for (const neighborId of result.record.addedNodeIds) {
            if (!visited.has(neighborId)) {
              visited.add(neighborId)
              nextFrontier.push(neighborId)
            }
          }

          dispatch({
            type: 'APPLY_EXPANSION',
            expansion,
            requestId: reqId,
            pushHistory: false,
            filterOptions: {
              direction,
              relations: selectedRelations,
              includeInferred,
            },
            confirmedFilters: null,
          })

          if (result.limitReached) {
            limitReached = true
            break
          }
        }

        if (limitReached) break
        frontier = nextFrontier
      }

      if (!controller.signal.aborted && reqId === expansionSeqRef.current) {
        const consolidatedRecord: ExpansionRecord = {
          centerId: rootEntity.id,
          addedNodeIds: Array.from(new Set(allAddedNodeIds)),
          addedRelationshipIds: Array.from(new Set(allAddedRelationshipIds)),
          addedEntities: allAddedEntities,
          addedRelationships: allAddedRelationships,
        }
        dispatch({
          type: 'COMMIT_MULTI_HOP_RECORD',
          requestId: reqId,
          record: consolidatedRecord,
          limitReached,
        })
      }
    } catch (err) {
      if (!isAbortError(err) && !controller.signal.aborted) {
        dispatch({
          type: 'EXPANSION_FAILED',
          requestId: reqId,
          message: 'Multi-hop traversal encountered an error.',
        })
      }
    } finally {
      if (multiHopAbortController.current === controller) {
        multiHopAbortController.current = null
        setIsMultiHopExpanding(false)
        setMultiHopProgress(null)
      }
    }
  }

  const resetGraph = useCallback(() => {
    pendingDeepLinkRef.current = null
    pendingRestoredSessionRef.current = null
    invalidateInFlightRequests()
    setDirection('BOTH')
    setSelectedRelations([])
    setIncludeInferred(true)
    dispatch({ type: 'RESET_GRAPH' })
    updateBrowserUrl({})
  }, [invalidateInFlightRequests, dispatch])

  const handleRestoreSession = useCallback(
    (session: ExplorerSession) => {
      pendingDeepLinkRef.current = null
      pendingRestoredSessionRef.current = null
      invalidateInFlightRequests()
      dispatch({ type: 'RESTORE_SESSION', session, source: 'manual' })
      if (session.layout_name) setLayoutName(session.layout_name)
      if (session.direction) setDirection(session.direction)
      if (session.include_inferred !== undefined) setIncludeInferred(session.include_inferred)

      window.setTimeout(() => {
        if (session.node_positions && rendererRef.current?.setNodePositions) {
          rendererRef.current.setNodePositions(session.node_positions)
        }
        if (session.camera && rendererRef.current?.setCamera) {
          rendererRef.current.setCamera(session.camera)
        }
      }, 100)
    },
    [invalidateInFlightRequests, dispatch],
  )

  const handleClearSession = useCallback(() => {
    pendingDeepLinkRef.current = null
    pendingRestoredSessionRef.current = null
    invalidateInFlightRequests()
    dispatch({
      type: 'RESET_GRAPH',
      notice: 'Graph and active session cleared.',
      clearBreadcrumb: true,
    })
    clearLocalStorage()
    updateBrowserUrl({})
  }, [invalidateInFlightRequests, dispatch])

  const handleDrillDownToClass = async (classIri: string) => {
    pendingDeepLinkRef.current = null
    pendingRestoredSessionRef.current = null
    abortActiveRequests()
    const reqId = nextRequestId()
    const controller = new AbortController()
    drillDownAbortRef.current = controller

    const cluster = overviewData?.clusters.find((c) => c.class_iri === classIri)
    const classLabel =
      cluster?.label ||
      (classIri.includes('#') ? classIri.split('#')[1] : classIri.split('/').pop() || classIri)
    dispatch({
      type: 'BEGIN_DRILL_DOWN',
      requestId: reqId,
      breadcrumb: {
        classIri,
        label: classLabel,
        instanceCount: cluster?.instance_count || 0,
      },
    })

    try {
      // Fetch bounded instances for the class (RC-005)
      const instances = await fetchClassInstances(classIri, 50, controller.signal)
      if (controller.signal.aborted || reqId !== expansionSeqRef.current) {
        return
      }

      if (instances && instances.length > 0) {
        const newEntities: Record<string, GraphEntity> = {}
        for (const inst of instances) {
          newEntities[inst.id] = inst
        }
        dispatch({
          type: 'DRILL_DOWN_REPLACE',
          entities: newEntities,
          selectedId: instances[0].id,
          requestId: reqId,
        })
        setCenterViewMode('canvas')
        void inspectEntity(instances[0])
      } else {
        const classEntity: GraphEntity = {
          __typename: 'OntologyEntity',
          id: classIri,
          label: classLabel,
          description: null,
          kind: 'Class',
        }
        dispatch({
          type: 'DRILL_DOWN_REPLACE',
          entities: { [classIri]: classEntity },
          selectedId: classIri,
          requestId: reqId,
        })
        setCenterViewMode('canvas')
        void inspectEntity(classEntity)
      }
    } catch (err) {
      if (isAbortError(err)) return
      console.error('Failed to drill down to class instances:', err)
      dispatch({
        type: 'EXPANSION_FAILED',
        requestId: reqId,
        message: `Failed to load instances for class ${classIri}`,
      })
    } finally {
      if (drillDownAbortRef.current === controller) {
        drillDownAbortRef.current = null
      }
    }
  }

  function fitGraph() {
    rendererRef.current?.fit()
  }

  function focusSelected() {
    if (selectedId) {
      rendererRef.current?.focusNode(selectedId)
    }
  }

  function togglePinSelectedNode() {
    if (!selectedId) return
    dispatch({ type: 'TOGGLE_PIN_NODE', nodeId: selectedId })
  }

  const handleUndo = useCallback(() => {
    invalidateInFlightRequests()
    dispatch({ type: 'UNDO' })
  }, [invalidateInFlightRequests, dispatch])

  const handleRedo = useCallback(() => {
    invalidateInFlightRequests()
    dispatch({ type: 'REDO' })
  }, [invalidateInFlightRequests, dispatch])

  function handleCollapseSelectedExpansion() {
    if (!selectedId) return
    invalidateInFlightRequests()
    dispatch({ type: 'COLLAPSE_NODE_EXPANSION', nodeId: selectedId })
  }

  function handleRemoveSelectedNode() {
    if (!selectedId) return
    invalidateInFlightRequests()
    dispatch({ type: 'REMOVE_NODE', nodeId: selectedId })
  }

  // Keyboard shortcut listener for Undo (Ctrl+Z) and Redo (Ctrl+Shift+Z / Ctrl+Y)
  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null
      const tagName = target?.tagName?.toLowerCase()
      if (tagName === 'input' || tagName === 'textarea' || tagName === 'select') return

      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'z') {
        if (event.shiftKey) {
          event.preventDefault()
          handleRedo()
        } else {
          event.preventDefault()
          handleUndo()
        }
      } else if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'y') {
        event.preventDefault()
        handleRedo()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [handleRedo, handleUndo])

  function toggleRelation(relation: string) {
    setSelectedRelations((current) => {
      if (current.includes(relation)) {
        return current.filter((value) => value !== relation)
      }
      if (current.length >= MAX_RELATIONS) {
        return current
      }
      return [...current, relation]
    })
  }

  function changeDirection(value: TraversalDirection) {
    setDirection(value)
  }

  function changeInferenceFilter(value: boolean) {
    setIncludeInferred(value)
  }

  function handleHighlightPath(path: GraphPath) {
    pendingDeepLinkRef.current = null
    pendingRestoredSessionRef.current = null
    invalidateInFlightRequests()
    dispatch({ type: 'HIGHLIGHT_PATH', path })
    setCenterViewMode('canvas')
    setTimeout(() => {
      rendererRef.current?.fit()
    }, 100)
  }

  function handlePinForComparison(entity: GraphEntity) {
    if (!pinnedForComparison.some((p) => p.id === entity.id)) {
      setPinnedForComparison((prev) => [...prev, entity])
      dispatch({
        type: 'SET_NOTICE',
        notice: `Pinned "${entity.label || entity.id}" for comparison.`,
      })
    }
  }

  function handleUnpinFromComparison(entityId: string) {
    setPinnedForComparison((prev) => prev.filter((p) => p.id !== entityId))
  }

  function handleOpenExplanation(handle: string, rel?: GraphRelationship | null) {
    setExplanationHandle(handle)
    setExplanationRelationship(rel || selectedRelationship || null)
    setIsExplanationOpen(true)
  }

  // Command palette actions
  const commandActions: CommandPaletteAction[] = [
    {
      id: 'tab-search',
      title: 'Switch to Search Tab',
      subtitle: 'Search individual entities',
      shortcut: 'S',
      onSelect: () => setActiveNavTab('search'),
    },
    {
      id: 'tab-classes',
      title: 'Switch to Classes Tree',
      subtitle: 'Browse ontology class hierarchy',
      shortcut: 'C',
      onSelect: () => setActiveNavTab('classes'),
    },
    {
      id: 'tab-properties',
      title: 'Switch to Properties Browser',
      subtitle: 'Browse object and datatype properties',
      shortcut: 'P',
      onSelect: () => setActiveNavTab('properties'),
    },
    {
      id: 'tab-paths',
      title: 'Switch to Path Builder',
      subtitle: 'Find bounded shortest path between entities (UW-004)',
      onSelect: () => setActiveNavTab('paths'),
    },
    {
      id: 'tab-compare',
      title: 'Switch to Entity Comparison',
      subtitle: 'Compare shared and unique features between entities (UW-005)',
      onSelect: () => setActiveNavTab('compare'),
    },
    {
      id: 'pin-current-comparison',
      title: 'Pin Selected Entity for Comparison',
      subtitle: selectedEntity ? `Pin "${selectedEntity.label || selectedEntity.id}"` : 'No entity selected',
      onSelect: () => {
        if (selectedEntity) handlePinForComparison(selectedEntity)
      },
    },
    {
      id: 'graph-fit',
      title: 'Fit Graph View',
      subtitle: 'Zoom to fit all visible nodes on canvas',
      shortcut: 'F',
      onSelect: fitGraph,
    },
    {
      id: 'graph-undo',
      title: 'Undo Last Expansion',
      subtitle: 'Roll back the latest expanded neighborhood',
      shortcut: 'Ctrl+Z',
      onSelect: handleUndo,
    },
    {
      id: 'graph-redo',
      title: 'Redo Expansion',
      subtitle: 'Reapply the previously undone expansion',
      shortcut: 'Ctrl+Shift+Z',
      onSelect: handleRedo,
    },
    {
      id: 'graph-reset',
      title: 'Reset Graph Canvas',
      subtitle: 'Clear all nodes and start fresh',
      onSelect: resetGraph,
    },
    ...(selectedEntity
      ? [
          {
            id: 'graph-expand-selected',
            title: `Expand "${selectedEntity.label}"`,
            subtitle: `Load relationships for ${selectedEntity.id}`,
            shortcut: 'E',
            onSelect: () => void expandSelected(),
          },
          {
            id: 'graph-focus-selected',
            title: `Focus "${selectedEntity.label}"`,
            subtitle: 'Center camera and zoom to selected node',
            onSelect: focusSelected,
          },
          {
            id: 'graph-pin-selected',
            title: pinnedNodeIds.includes(selectedEntity.id)
              ? `Unpin "${selectedEntity.label}"`
              : `Pin "${selectedEntity.label}" in place`,
            subtitle: 'Toggle fixed position lock for selected node',
            onSelect: togglePinSelectedNode,
          },
          {
            id: 'graph-collapse-selected',
            title: `Collapse "${selectedEntity.label}" expansion`,
            subtitle: 'Undo the latest expansion involving this node',
            onSelect: handleCollapseSelectedExpansion,
          },
          {
            id: 'graph-remove-node',
            title: `Remove "${selectedEntity.label}"`,
            subtitle: 'Remove node and its incident edges from canvas',
            onSelect: handleRemoveSelectedNode,
          },
        ]
      : []),
    {
      id: 'layout-breadthfirst',
      title: 'Layout: Breadthfirst Tree',
      subtitle: 'Organize nodes in hierarchical tree layout',
      onSelect: () => {
        setLayoutName('breadthfirst')
        rendererRef.current?.runLayout('breadthfirst')
      },
    },
    {
      id: 'layout-cose',
      title: 'Layout: CoSE Force-Directed',
      subtitle: 'Organize nodes with physics/force simulation',
      onSelect: () => {
        setLayoutName('cose')
        rendererRef.current?.runLayout('cose')
      },
    },
    {
      id: 'layout-dagre',
      title: 'Layout: Dagre Hierarchical DAG',
      subtitle: 'Organize nodes in directed acyclic layers',
      onSelect: () => {
        setLayoutName('dagre')
        rendererRef.current?.runLayout('dagre')
      },
    },
    {
      id: 'layout-circle',
      title: 'Layout: Circle',
      subtitle: 'Arrange all nodes in a circle',
      onSelect: () => {
        setLayoutName('circle')
        rendererRef.current?.runLayout('circle')
      },
    },
    {
      id: 'session-save',
      title: 'Save Session...',
      subtitle: 'Save graph state to browser storage or export file (Ctrl+S)',
      shortcut: 'Ctrl+S',
      onSelect: () => {
        setSessionManagerTab('save')
        setIsSessionManagerOpen(true)
      },
    },
    {
      id: 'session-restore',
      title: 'Restore Session...',
      subtitle: 'Load session from browser storage or file (Ctrl+O)',
      shortcut: 'Ctrl+O',
      onSelect: () => {
        setSessionManagerTab('restore')
        setIsSessionManagerOpen(true)
      },
    },
    {
      id: 'session-share',
      title: 'Share Deep Link...',
      subtitle: 'Generate and copy shareable URL for current graph',
      onSelect: () => {
        setSessionManagerTab('share')
        setIsSessionManagerOpen(true)
      },
    },
  ]

  // Left Navigation Panel Content
  const navigationContent = (
    <div className="nav-panel-wrapper">
      <div className="nav-tab-bar" role="tablist" aria-label="Ontology Navigation Views">
        <button
          type="button"
          role="tab"
          id="tab-search-btn"
          aria-selected={activeNavTab === 'search'}
          aria-controls="tab-search-panel"
          className={`nav-tab-btn ${activeNavTab === 'search' ? 'active' : ''}`}
          onClick={() => setActiveNavTab('search')}
        >
          <Search size={14} aria-hidden="true" />
          <span>Search</span>
        </button>
        <button
          type="button"
          role="tab"
          id="tab-classes-btn"
          aria-selected={activeNavTab === 'classes'}
          aria-controls="tab-classes-panel"
          className={`nav-tab-btn ${activeNavTab === 'classes' ? 'active' : ''}`}
          onClick={() => setActiveNavTab('classes')}
        >
          <FolderTree size={14} aria-hidden="true" />
          <span>Classes</span>
        </button>
        <button
          type="button"
          role="tab"
          id="tab-properties-btn"
          aria-selected={activeNavTab === 'properties'}
          aria-controls="tab-properties-panel"
          className={`nav-tab-btn ${activeNavTab === 'properties' ? 'active' : ''}`}
          onClick={() => setActiveNavTab('properties')}
        >
          <Binary size={14} aria-hidden="true" />
          <span>Properties</span>
        </button>
        <button
          type="button"
          role="tab"
          id="tab-paths-btn"
          aria-selected={activeNavTab === 'paths'}
          aria-controls="tab-paths-panel"
          className={`nav-tab-btn ${activeNavTab === 'paths' ? 'active' : ''}`}
          onClick={() => setActiveNavTab('paths')}
          title="Find bounded shortest paths (UW-004)"
        >
          <Route size={14} aria-hidden="true" />
          <span>Paths</span>
        </button>
        <button
          type="button"
          role="tab"
          id="tab-compare-btn"
          aria-selected={activeNavTab === 'compare'}
          aria-controls="tab-compare-panel"
          className={`nav-tab-btn ${activeNavTab === 'compare' ? 'active' : ''}`}
          onClick={() => setActiveNavTab('compare')}
          title="Compare entity features (UW-005)"
        >
          <GitCompare size={14} aria-hidden="true" />
          <span>Compare</span>
        </button>
      </div>

      <div className="nav-tab-content">
        {activeNavTab === 'search' && (
          <div id="tab-search-panel" role="tabpanel" aria-labelledby="tab-search-btn">
            <SearchPanel
              profile={profile}
              onSelectEntity={(entity) => void inspectEntity(entity)}
              selectedEntityId={selectedId}
            />
          </div>
        )}

        {activeNavTab === 'classes' && (
          <div id="tab-classes-panel" role="tabpanel" aria-labelledby="tab-classes-btn">
            <ClassTree
              onSelectClass={(iri, label) => {
                const classEntity: GraphEntity = {
                  __typename: 'OntologyEntity',
                  id: iri,
                  label,
                  description: null,
                  kind: 'Class',
                }
                void inspectEntity(classEntity)
              }}
              selectedIri={selectedId}
            />
          </div>
        )}

        {activeNavTab === 'properties' && (
          <div id="tab-properties-panel" role="tabpanel" aria-labelledby="tab-properties-btn">
            <PropertyBrowser
              onSelectProperty={(iri, label) => {
                const propertyEntity: GraphEntity = {
                  __typename: 'OntologyEntity',
                  id: iri,
                  label,
                  description: null,
                  kind: 'Property',
                }
                void inspectEntity(propertyEntity)
              }}
              selectedIri={selectedId}
            />
          </div>
        )}

        {activeNavTab === 'paths' && (
          <div id="tab-paths-panel" role="tabpanel" aria-labelledby="tab-paths-btn" style={{ overflowY: 'auto', padding: 8 }}>
            <PathBuilder
              currentEntity={selectedEntity || null}
              visibleEntities={Object.values(graph.entities)}
              onSelectEntity={(entity) => void inspectEntity(entity)}
              onHighlightPath={handleHighlightPath}
            />
          </div>
        )}

        {activeNavTab === 'compare' && (
          <div id="tab-compare-panel" role="tabpanel" aria-labelledby="tab-compare-btn" style={{ overflowY: 'auto', padding: 8 }}>
            <EntityComparison
              currentEntity={selectedEntity || null}
              pinnedEntities={pinnedForComparison}
              onPinEntity={handlePinForComparison}
              onUnpinEntity={handleUnpinFromComparison}
              onSelectEntity={(entity) => void inspectEntity(entity)}
            />
          </div>
        )}
      </div>
    </div>
  )

  // Center Canvas Panel Content
  const canvasContent = (
    <div className="canvas-wrapper">
      <div className="canvas-toolbar">
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <div>
            <p className="eyebrow">Explore</p>
            <h2>Relationship map</h2>
          </div>
          <div className="view-mode-selector" role="group" aria-label="Center view mode">
            <button
              type="button"
              className={`view-mode-btn ${centerViewMode === 'canvas' ? 'active' : ''}`}
              onClick={() => setCenterViewMode('canvas')}
              aria-pressed={centerViewMode === 'canvas'}
              title="Interactive Cytoscape Detail Canvas View (AC-110)"
            >
              <Network size={14} aria-hidden="true" />
              <span>Detail</span>
            </button>
            {webglSupported && (
              <button
                type="button"
                className={`view-mode-btn ${centerViewMode === 'overview' ? 'active' : ''}`}
                onClick={() => setCenterViewMode('overview')}
                aria-pressed={centerViewMode === 'overview'}
                title="GPU-Accelerated cosmos.gl Overview View (RC-003, AC-110)"
                data-testid="view-mode-overview-btn"
              >
                <Sparkles size={14} aria-hidden="true" />
                <span>Overview</span>
              </button>
            )}
            <button
              type="button"
              className={`view-mode-btn ${centerViewMode === 'table' ? 'active' : ''}`}
              onClick={() => setCenterViewMode('table')}
              aria-pressed={centerViewMode === 'table'}
              title={`Textual Whole-Graph Table (${edgeCount} relationships)`}
            >
              <Table size={14} aria-hidden="true" />
              <span>Table ({edgeCount})</span>
            </button>
          </div>
          {centerViewMode === 'canvas' && (
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <select
                id="layout-select"
                value={layoutName}
                onChange={(e) => {
                  const newLayout = e.target.value
                  setLayoutName(newLayout)
                  rendererRef.current?.runLayout(newLayout)
                }}
                className="layout-select"
                aria-label="Select layout algorithm"
                title="Choose layout algorithm (RC-007)"
              >
                <option value="breadthfirst">Breadthfirst (Tree)</option>
                <option value="cose">CoSE (Force-Directed)</option>
                <option value="dagre">Dagre (Hierarchical DAG)</option>
                <option value="circle">Circle</option>
                <option value="concentric">Concentric</option>
              </select>
              <button
                type="button"
                className="manual-layout-btn"
                onClick={() => rendererRef.current?.runLayout(layoutName)}
                title="Run layout manually without auto-animation (AX-006)"
                aria-label="Run layout calculation"
              >
                <Play size={12} aria-hidden="true" />
                <span>Relayout</span>
              </button>
            </div>
          )}
        </div>
        <div className="icon-actions">
          <button
            type="button"
            title="Undo last expansion (Ctrl+Z)"
            aria-label="Undo last expansion"
            onClick={handleUndo}
            disabled={undoRedoStack.undoStack.length === 0}
          >
            <Undo2 size={18} />
          </button>
          <button
            type="button"
            title="Redo expansion (Ctrl+Shift+Z)"
            aria-label="Redo expansion"
            onClick={handleRedo}
            disabled={undoRedoStack.redoStack.length === 0}
          >
            <Redo2 size={18} />
          </button>
          {selectedEntity && (
            <>
              <button
                type="button"
                title={`Focus on "${selectedEntity.label}"`}
                aria-label="Focus on selected node"
                onClick={focusSelected}
              >
                <Focus size={18} />
              </button>
              <button
                type="button"
                title={
                  pinnedNodeIds.includes(selectedEntity.id)
                    ? `Unpin "${selectedEntity.label}"`
                    : `Pin "${selectedEntity.label}" position in place`
                }
                aria-label="Toggle pin node"
                className={pinnedNodeIds.includes(selectedEntity.id) ? 'active-pin' : ''}
                onClick={togglePinSelectedNode}
              >
                {pinnedNodeIds.includes(selectedEntity.id) ? (
                  <PinOff size={18} />
                ) : (
                  <Pin size={18} />
                )}
              </button>
              <button
                type="button"
                title={
                  pinnedForComparison.some((p) => p.id === selectedEntity.id)
                    ? `Unpin "${selectedEntity.label}" from comparison`
                    : `Pin "${selectedEntity.label}" for comparison (UW-005)`
                }
                aria-label="Toggle pin for comparison"
                className={pinnedForComparison.some((p) => p.id === selectedEntity.id) ? 'active-pin' : ''}
                onClick={() => {
                  if (pinnedForComparison.some((p) => p.id === selectedEntity.id)) {
                    handleUnpinFromComparison(selectedEntity.id)
                  } else {
                    handlePinForComparison(selectedEntity)
                  }
                }}
              >
                <GitCompare size={18} />
              </button>
              <button
                type="button"
                title={`Collapse expansion for ${selectedEntity.label}`}
                aria-label="Collapse selected expansion"
                onClick={handleCollapseSelectedExpansion}
              >
                <Minimize2 size={18} />
              </button>
              <button
                type="button"
                title={`Remove ${selectedEntity.label} from canvas`}
                aria-label="Remove selected node"
                onClick={handleRemoveSelectedNode}
              >
                <Trash2 size={18} />
              </button>
            </>
          )}
          <button
            type="button"
            title="Fit graph"
            aria-label="Fit graph"
            onClick={fitGraph}
            disabled={nodeCount === 0}
          >
            <Crosshair size={18} />
          </button>
          <button
            type="button"
            title="Reset graph"
            aria-label="Reset graph"
            onClick={resetGraph}
            disabled={nodeCount === 0}
          >
            <RotateCcw size={18} />
          </button>
        </div>
      </div>

      {notice && (
        <div className="graph-notice" role="status">
          <CircleAlert size={17} />
          <span>{notice}</span>
        </div>
      )}

      <GraphSummary
        nodeCount={nodeCount}
        edgeCount={edgeCount}
        inferredCount={inferredCount}
        selectedEntity={selectedEntity}
        selectedRelationship={selectedRelationship}
        filters={{
          direction,
          selectedRelations,
          totalAvailableRelations: RELATION_OPTIONS.length,
          includeInferred,
          layoutName,
        }}
        limitReached={Boolean(notice?.includes('limit reached'))}
        isTruncated={Boolean(activeSelectedCursor)}
        viewMode={centerViewMode}
      />

      {centerViewMode === 'table' ? (
        <VisibleGraphTable
          graph={graph}
          selectedEntityId={selectedId}
          selectedRelationship={selectedRelationship}
          profile={profile}
          onSelectEntity={(id) => {
            dispatch({ type: 'SELECT_EXISTING_ENTITY', id })
          }}
          onSelectRelationship={(rel) => {
            dispatch({ type: 'SELECT_RELATIONSHIP', relationship: rel })
          }}
          onExpandEntity={(entity) => void inspectEntity(entity)}
          onRemoveEntity={(id) => {
            invalidateInFlightRequests()
            dispatch({ type: 'REMOVE_NODE', nodeId: id })
          }}
          onRemoveRelationship={(rel) => {
            invalidateInFlightRequests()
            dispatch({ type: 'REMOVE_RELATIONSHIP', relationship: rel })
          }}
        />
      ) : centerViewMode === 'overview' ? (
        overviewData ? (
          <LazyCosmosOverview
            overviewData={overviewData}
            selectedClusterIri={selectedClusterIri}
            categoryColors={categoryColors}
            onSelectCluster={(classIri) => {
              dispatch({ type: 'SELECT_CLUSTER', classIri: classIri || null })
              if (classIri) {
                const cl = overviewData.clusters.find((c) => c.class_iri === classIri)
                if (cl) {
                  const classEntity: GraphEntity = {
                    __typename: 'OntologyEntity',
                    id: classIri,
                    label: cl.label,
                    description: null,
                    kind: 'Class',
                  }
                  void inspectEntity(classEntity)
                }
              }
            }}
            onDrillDown={(classIri) => {
              void handleDrillDownToClass(classIri)
            }}
            onFallbackRequested={() => {
              setCenterViewMode('table')
              dispatch({
                type: 'SET_NOTICE',
                notice: 'GPU acceleration unavailable or initialization failed. Switched to table view.',
              })
            }}
          />
        ) : isOverviewLoading ? (
          <div className="cosmos-loading-overlay" role="status" aria-live="polite">
            <LoaderCircle size={36} className="spin-animation" aria-hidden="true" />
            <p>Loading ontology overview data...</p>
          </div>
        ) : (
          <div className="cosmos-error-overlay" role="alert">
            <h3>Overview Data Unavailable</h3>
            <p>Failed to retrieve ontology class overview data.</p>
            <button
              type="button"
              className="fallback-btn"
              onClick={() => setCenterViewMode('canvas')}
            >
              Return to Detail Canvas
            </button>
          </div>
        )
      ) : (
        <>
          {drillDownBreadcrumb && (
            <div className="overview-breadcrumb-bar" role="navigation" aria-label="Drill-down breadcrumb">
              <button
                type="button"
                className="back-to-overview-btn"
                onClick={() => setCenterViewMode('overview')}
                aria-label="Back to Overview"
                data-testid="back-to-overview-btn"
              >
                <ArrowLeft size={14} aria-hidden="true" />
                <span>Back to Overview</span>
              </button>
              <span className="breadcrumb-separator">/</span>
              <span className="breadcrumb-current">
                Class: <strong>{drillDownBreadcrumb.label}</strong> ({drillDownBreadcrumb.instanceCount} instances)
              </span>
              <button
                type="button"
                className="clear-breadcrumb-btn"
                onClick={() => dispatch({ type: 'CLEAR_BREADCRUMB' })}
                title="Clear drill-down context"
                aria-label="Clear drill-down context"
              >
                <X size={12} aria-hidden="true" />
              </button>
            </div>
          )}
          <div className="graph-canvas">
            {nodeCount === 0 && (
              <div className="empty-graph">
                <Network size={34} aria-hidden="true" />
                <h3>Start with an entity, class, or property</h3>
                <p>
                  Search or browse on the left, then select an item to reveal its connected graph.
                </p>
              </div>
            )}
            <CytoscapeGraph
              ref={rendererRef}
              graph={graph}
              selectedId={selectedId}
              categories={profile?.categories}
              categoryColors={categoryColors}
              layoutName={layoutName}
              pinnedNodeIds={pinnedNodeIds}
              onSelectEntity={(id) => dispatch({ type: 'SELECT_EXISTING_ENTITY', id })}
            />
          </div>

          {profile && (
            <SemanticLegend
              categories={profile.categories}
            />
          )}
        </>
      )}
    </div>
  )

  const traversalControlsBlock = selectedEntity ? (
    <div className="traversal-controls">
      <div className="traversal-mode-toggle" style={{ marginBottom: 10 }}>
        <p className="eyebrow">Exploration mode</p>
        <div className="direction-control" role="group" aria-label="Exploration hop mode">
          <button
            type="button"
            className={!isMultiHopMode ? 'active' : ''}
            aria-pressed={!isMultiHopMode}
            onClick={() => setIsMultiHopMode(false)}
          >
            1-Hop
          </button>
          <button
            type="button"
            className={isMultiHopMode ? 'active' : ''}
            aria-pressed={isMultiHopMode}
            onClick={() => setIsMultiHopMode(true)}
          >
            Multi-Hop
          </button>
        </div>
      </div>

      {isMultiHopMode && (
        <div className="depth-slider-control" style={{ marginBottom: 12 }}>
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              fontSize: '0.8125rem',
              marginBottom: 4,
            }}
          >
            <span style={{ fontWeight: 600, color: '#334155' }}>Depth:</span>
            <span style={{ color: '#0369a1', fontWeight: 700 }}>
              {traversalDepth} {traversalDepth === 1 ? 'hop' : 'hops'}
            </span>
          </div>
          <input
            type="range"
            min="1"
            max="3"
            step="1"
            value={traversalDepth}
            onChange={(e) => setTraversalDepth(Number(e.target.value))}
            style={{ width: '100%', accentColor: '#0284c7', cursor: 'pointer' }}
            aria-label="Multi-hop traversal depth (1 to 3 hops)"
          />
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              fontSize: '0.7rem',
              color: '#64748b',
            }}
          >
            <span>1 hop</span>
            <span>2 hops</span>
            <span>3 hops</span>
          </div>
        </div>
      )}

      <p className="eyebrow">Traversal filters</p>
      <div className="direction-control" role="group" aria-label="Relationship direction">
        {(['BOTH', 'OUTGOING', 'INCOMING'] as TraversalDirection[]).map((value) => (
          <button
            key={value}
            type="button"
            className={direction === value ? 'active' : ''}
            aria-pressed={direction === value}
            onClick={() => changeDirection(value)}
          >
            {value === 'BOTH' ? 'Both' : value === 'OUTGOING' ? 'Out' : 'In'}
          </button>
        ))}
      </div>
      <fieldset className="relation-filters">
        <legend>Relationships</legend>
        {RELATION_OPTIONS.map((relation) => (
          <label key={relation}>
            <input
              type="checkbox"
              checked={selectedRelations.includes(relation)}
              disabled={
                !selectedRelations.includes(relation) &&
                selectedRelations.length >= MAX_RELATIONS
              }
              onChange={() => toggleRelation(relation)}
            />
            {relation}
          </label>
        ))}
      </fieldset>
      <label className="inference-toggle">
        <input
          type="checkbox"
          checked={includeInferred}
          onChange={(event) => changeInferenceFilter(event.target.checked)}
        />
        Include inferred relationships
      </label>

      {isMultiHopExpanding && (
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            background: '#e0f2fe',
            border: '1px solid #7dd3fc',
            borderRadius: '8px',
            padding: '8px 12px',
            marginTop: 8,
            marginBottom: 8,
            fontSize: '0.8125rem',
            color: '#0369a1',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
            <LoaderCircle size={15} className="spin" />
            <span>
              Hop {multiHopProgress?.currentHop} of {multiHopProgress?.totalHops} ({multiHopProgress?.visitedCount} visited)
            </span>
          </div>
          <button
            type="button"
            onClick={cancelMultiHop}
            style={{
              background: '#fee2e2',
              color: '#b91c1c',
              border: '1px solid #fecaca',
              borderRadius: '6px',
              padding: '3px 8px',
              fontSize: '0.75rem',
              fontWeight: 600,
              cursor: 'pointer',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '4px',
            }}
          >
            <X size={13} />
            Cancel
          </button>
        </div>
      )}

      <div style={{ display: 'flex', gap: '8px', marginTop: 8 }}>
        <button
          type="button"
          className="primary-action"
          onClick={() => {
            if (isMultiHopMode && traversalDepth > 1) {
              void executeMultiHopExpansion(selectedEntity, traversalDepth)
            } else {
              void expandSelected(false)
            }
          }}
          disabled={isExpanding || isPreviewLoading || isMultiHopExpanding}
          style={{ flex: 1 }}
        >
          {isExpanding || isPreviewLoading || isMultiHopExpanding ? (
            <LoaderCircle size={17} className="spin" />
          ) : (
            <Network size={17} />
          )}
          {isMultiHopMode && traversalDepth > 1
            ? `Expand (${traversalDepth} hops)`
            : activeSelectedCursor
              ? 'Load more'
              : 'Expand'}
        </button>
        <button
          type="button"
          className="secondary-btn"
          onClick={() => void expandSelected(true)}
          disabled={isExpanding || isPreviewLoading || isMultiHopExpanding}
          title="Preview and select predicate groups before expanding"
          style={{
            padding: '0.6rem 0.8rem',
            borderRadius: '8px',
            border: '1px solid #cbd5e1',
            background: '#ffffff',
            cursor: 'pointer',
            display: 'inline-flex',
            alignItems: 'center',
            gap: '0.35rem',
            fontSize: '0.8125rem',
            fontWeight: 600,
            color: '#334155',
          }}
        >
          <Layers size={15} />
          Preview
        </button>
      </div>

      <div className="relation-summary" style={{ marginTop: 12 }}>
        <p className="eyebrow">Visible connections ({visibleRelationships.length})</p>
        {visibleRelationships.length > 0 && (
          <table className="relationship-table">
            <thead>
              <tr>
                <th>Dir</th>
                <th>Relation</th>
                <th>Entity</th>
              </tr>
            </thead>
            <tbody>
              {visibleRelationships.map((relationship) => {
                const outgoing = relationship.source.id === selectedEntity.id
                const neighbor = outgoing ? relationship.target : relationship.source
                return (
                  <tr
                    key={`${relationship.source.id}|${relationship.relation}|${relationship.target.id}`}
                  >
                    <td>
                      <span
                        className="direction-badge"
                        title={outgoing ? 'Outgoing' : 'Incoming'}
                      >
                        {outgoing ? '→' : '←'}
                      </span>
                    </td>
                    <td>
                      <button
                        type="button"
                        style={{
                          border: 'none',
                          background: 'transparent',
                          cursor: 'pointer',
                          textAlign: 'left',
                          font: 'inherit',
                          color: '#287b73',
                          textDecoration: 'underline',
                        }}
                        onClick={() => dispatch({ type: 'SELECT_RELATIONSHIP', relationship })}
                        title="Inspect fact provenance in Provenance panel"
                      >
                        {relationship.relation}
                      </button>
                    </td>
                    <td>
                      <button
                        type="button"
                        onClick={() =>
                          dispatch({ type: 'SELECT_EXISTING_ENTITY', id: neighbor.id })
                        }
                      >
                        {neighbor.label}
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
        {visibleRelationships.length === 0 && (
          <p className="empty-copy">No graph relationships are available for this entity.</p>
        )}
      </div>
    </div>
  ) : null

  // Right Inspector Panel Content (Batch 2B)
  const inspectorContent = (
    <InspectorPanel
      selectedId={selectedId}
      selectedRelationship={selectedRelationship}
      visibleRelationships={visibleRelationships}
      activeBuildId={profile?.build_id}
      reasonerName={profile?.reasoning_profile}
      onNavigate={(iri) => {
        if (graph.entities[iri]) {
          dispatch({ type: 'SELECT_EXISTING_ENTITY', id: iri })
        } else {
          const newEntity: GraphEntity = {
            __typename: 'OntologyEntity',
            id: iri,
            label: iri.includes('#') ? iri.split('#')[1] : iri.split('/').pop() || iri,
            description: null,
          }
          void inspectEntity(newEntity)
        }
      }}
      onExpand={() => void expandSelected()}
      onShowInstances={() => {
        setActiveNavTab('search')
      }}
      onShowSubclasses={() => {
        setActiveNavTab('classes')
      }}
      onFilterByProperty={(propIri) => {
        const propName = propIri.includes('#') ? propIri.split('#')[1] : propIri.split('/').pop() || propIri
        toggleRelation(propName)
      }}
      traversablePredicates={RELATION_OPTIONS}
      onWhyClick={(handle) => handleOpenExplanation(handle, selectedRelationship)}
      traversalControls={traversalControlsBlock}
    />
  )

  const headerActions = (
    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
      <button
        type="button"
        className="session-header-trigger"
        onClick={() => {
          setSessionManagerTab('save')
          setIsSessionManagerOpen(true)
        }}
        title="Session Manager (Ctrl+S to save, Ctrl+O to open)"
        aria-label="Open Session Manager"
      >
        <FolderSync size={14} aria-hidden="true" />
        <span>Sessions</span>
        {autoSaveEnabled && <span className="session-autosave-dot" title="Auto-save enabled" />}
      </button>
      <ReducedMotionToggle />
      <LanguageSelector
        preferredLanguages={profile?.languages?.preferred_languages}
        currentLanguage={currentLanguage}
        onLanguageChange={setCurrentLanguage}
      />
    </div>
  )

  return (
    <ReducedMotionProvider>
      <AppShell
        profile={profile}
        isLoading={isProfileLoading}
        error={profileError}
        nodeCount={nodeCount}
        edgeCount={edgeCount}
        navigationContent={navigationContent}
        canvasContent={canvasContent}
        inspectorContent={inspectorContent}
        onOpenCommandPalette={() => setIsCommandPaletteOpen(true)}
        headerActions={headerActions}
      />

      <CommandPalette
        isOpen={isCommandPaletteOpen}
        onClose={() => setIsCommandPaletteOpen(false)}
        onSelectEntity={(entity) => void inspectEntity(entity)}
        actions={commandActions}
      />

      <ExpansionPreviewDialog
        isOpen={isPreviewDialogOpen}
        entityLabel={previewTargetEntity?.label || ''}
        entityId={previewTargetEntity?.id || ''}
        preview={expansionPreview}
        isLoading={isPreviewLoading}
        onExpand={(groups) => void handleConfirmPreviewExpand(groups)}
        onCancel={() => {
          setIsPreviewDialogOpen(false)
          setPreviewTargetEntity(null)
          setExpansionPreview(null)
        }}
      />

      <ExplanationPanel
        isOpen={isExplanationOpen}
        handle={explanationHandle}
        relationship={explanationRelationship}
        onClose={() => setIsExplanationOpen(false)}
        onNavigate={(iri) => {
          setIsExplanationOpen(false)
          if (graph.entities[iri]) {
            dispatch({ type: 'SELECT_EXISTING_ENTITY', id: iri })
          } else {
            const newEntity: GraphEntity = {
              __typename: 'OntologyEntity',
              id: iri,
              label: iri.includes('#') ? iri.split('#')[1] : iri.split('/').pop() || iri,
              description: null,
            }
            void inspectEntity(newEntity)
          }
        }}
      />

      <SessionManager
        isOpen={isSessionManagerOpen}
        onClose={() => setIsSessionManagerOpen(false)}
        initialTab={sessionManagerTab}
        currentProfile={profile}
        currentBuildId={profile?.build_id}
        currentGraph={graph}
        selectedId={selectedId}
        layoutName={layoutName}
        direction={direction}
        includeInferred={includeInferred}
        pinnedNodeIds={pinnedNodeIds}
        camera={sessionCamera}
        nodePositions={sessionNodePositions}
        autoSaveEnabled={autoSaveEnabled}
        onToggleAutoSave={handleToggleAutoSave}
        onRestoreSession={handleRestoreSession}
        onClearSession={handleClearSession}
      />
    </ReducedMotionProvider>
  )
}

export default App
