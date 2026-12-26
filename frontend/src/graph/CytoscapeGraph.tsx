import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
} from 'react'
import CytoscapeComponent from 'react-cytoscapejs'
import cytoscape, { type Core } from 'cytoscape'
import dagre from 'cytoscape-dagre'

import { buildCytoscapeElements, defaultCategoryColors } from './styling'
import { useReducedMotion } from '../accessibility/ReducedMotionContext'
import type { DetailGraphRenderer } from '../interfaces/renderers'
import type { SemanticCategory } from '../interfaces/models'

// Register cytoscape layout extensions safely
try {
  cytoscape.use(dagre)
} catch {
  // Extension already registered
}

export interface GraphRendererHandle {
  fit(): void
  focusNode(id: string): void
  runLayout(name?: string): void
  getCy(): Core | null
  getCamera(): { zoom: number; pan: { x: number; y: number } }
  setCamera(camera: { zoom: number; pan: { x: number; y: number } }): void
  getNodePositions(): Record<string, { x: number; y: number }>
  setNodePositions(positions: Record<string, { x: number; y: number }>): void
}

export interface CytoscapeGraphProps extends DetailGraphRenderer {
  categories?: SemanticCategory[]
  layoutName?: string
  pinnedNodeIds?: string[]
  onTogglePinNode?: (id: string) => void
}

export interface SelectableCyNode {
  length: number
  selected(): boolean
  select(): void
}

export interface SelectableCyInstance {
  batch(fn: () => void): void
  $(selector: string): { unselect(): void }
  getElementById(id: string): SelectableCyNode
}

export function syncCytoscapeSelection(
  cy: SelectableCyInstance,
  selectedId: string | null,
): void {
  cy.batch(() => {
    cy.$(':selected').unselect()
    if (!selectedId) return
    const node = cy.getElementById(selectedId)
    if (node && node.length > 0 && !node.selected()) {
      node.select()
    }
  })
}

const CytoscapeGraph = forwardRef<GraphRendererHandle, CytoscapeGraphProps>(
  function CytoscapeGraph(
    {
      graph,
      selectedId,
      categoryColors,
      categories,
      layoutName = 'breadthfirst',
      pinnedNodeIds = [],
      onSelectEntity,
    },
    ref,
  ) {
    const cyRef = useRef<Core | null>(null)
    const selectedIdRef = useRef(selectedId)
    const pinnedNodeIdsRef = useRef(pinnedNodeIds)
    const onSelectEntityRef = useRef(onSelectEntity)
    const nodeCount = Object.keys(graph.entities).length
    const edgeCount = Object.keys(graph.relationships).length
    const showEdgeLabels = edgeCount <= 200

    const { reducedMotion: prefersReducedMotion } = useReducedMotion()
    const prefersReducedMotionRef = useRef(prefersReducedMotion)

    useEffect(() => {
      selectedIdRef.current = selectedId
    }, [selectedId])

    useEffect(() => {
      pinnedNodeIdsRef.current = pinnedNodeIds
    }, [pinnedNodeIds])

    useEffect(() => {
      onSelectEntityRef.current = onSelectEntity
    }, [onSelectEntity])

    useEffect(() => {
      prefersReducedMotionRef.current = prefersReducedMotion
    }, [prefersReducedMotion])

    const elements = useMemo(
      () => buildCytoscapeElements(graph, categories, categoryColors, pinnedNodeIds),
      [graph, categories, categoryColors, pinnedNodeIds],
    )

    const runLayoutInternal = useCallback(
      (name: string = layoutName) => {
        const cy = cyRef.current
        if (!cy || nodeCount === 0) return

        const currentSelectedId = selectedIdRef.current
        const currentPinnedNodeIds = pinnedNodeIdsRef.current
        const reduceMotion = prefersReducedMotionRef.current
        const isLarge = nodeCount > 200
        const duration = reduceMotion ? 0 : isLarge ? 0 : 360
        const animate = !reduceMotion && !isLarge

        let layoutConfig: Record<string, unknown> = {
          name,
          animate,
          animationDuration: duration,
          fit: true,
          padding: 64,
        }

        if (name === 'breadthfirst') {
          layoutConfig = {
            ...layoutConfig,
            roots: currentSelectedId ? [currentSelectedId] : undefined,
            directed: false,
            spacingFactor: 1.6,
            avoidOverlap: true,
          }
        } else if (name === 'cose') {
          layoutConfig = {
            ...layoutConfig,
            randomize: false,
            nodeRepulsion: () => 2048,
            idealEdgeLength: () => 80,
            edgeElasticity: () => 100,
            gravity: 0.25,
            numIter: reduceMotion ? 200 : 500,
          }
        } else if (name === 'dagre') {
          layoutConfig = {
            ...layoutConfig,
            rankDir: 'TB',
            nodeSep: 50,
            rankSep: 80,
            edgeSep: 20,
          }
        } else if (name === 'circle') {
          layoutConfig = {
            ...layoutConfig,
            radius: Math.max(120, nodeCount * 18),
            spacingFactor: 1.2,
            avoidOverlap: true,
          }
        } else if (name === 'concentric') {
          layoutConfig = {
            ...layoutConfig,
            concentric: (node: { id: () => string }) => (node.id() === currentSelectedId ? 10 : 1),
            levelWidth: () => 2,
            spacingFactor: 1.4,
            avoidOverlap: true,
          }
        }

        // Respect pinned nodes: lock them during layout
        cy.nodes().forEach((node) => {
          if (currentPinnedNodeIds.includes(node.id())) {
            node.lock()
          } else {
            node.unlock()
          }
        })

        try {
          cy.layout(layoutConfig as never).run()
        } catch {
          // Fallback to breadthfirst if chosen algorithm fails (e.g. dagre)
          cy.layout({
            name: 'breadthfirst',
            animate: false,
            fit: true,
            padding: 64,
          } as never).run()
        }
      },
      [layoutName, nodeCount],
    )

    useImperativeHandle(ref, () => ({
      fit() {
        const cy = cyRef.current
        if (!cy) return
        if (prefersReducedMotion) {
          cy.fit(undefined, 48)
        } else {
          cy.animate({
            fit: { eles: cy.elements(), padding: 48 },
            duration: 300,
          })
        }
      },
      focusNode(id: string) {
        const cy = cyRef.current
        if (!cy) return
        const node = cy.getElementById(id)
        if (node && node.length > 0) {
          if (prefersReducedMotion) {
            cy.center(node)
            cy.zoom(1.4)
          } else {
            cy.animate({
              center: { eles: node },
              zoom: 1.4,
              duration: 350,
            })
          }
        }
      },
      runLayout(name?: string) {
        runLayoutInternal(name || layoutName)
      },
      getCy() {
        return cyRef.current
      },
      getCamera() {
        const cy = cyRef.current
        if (!cy) return { zoom: 1, pan: { x: 0, y: 0 } }
        return {
          zoom: cy.zoom(),
          pan: { ...cy.pan() },
        }
      },
      setCamera(camera: { zoom: number; pan: { x: number; y: number } }) {
        const cy = cyRef.current
        if (!cy || !camera) return
        if (typeof camera.zoom === 'number' && !isNaN(camera.zoom)) {
          cy.zoom(camera.zoom)
        }
        if (camera.pan && typeof camera.pan.x === 'number' && typeof camera.pan.y === 'number') {
          cy.pan(camera.pan)
        }
      },
      getNodePositions() {
        const cy = cyRef.current
        const positions: Record<string, { x: number; y: number }> = {}
        if (!cy) return positions
        cy.nodes().forEach((node) => {
          const pos = node.position()
          positions[node.id()] = { x: pos.x, y: pos.y }
        })
        return positions
      },
      setNodePositions(positions: Record<string, { x: number; y: number }>) {
        const cy = cyRef.current
        if (!cy || !positions) return
        cy.batch(() => {
          for (const [id, pos] of Object.entries(positions)) {
            const node = cy.getElementById(id)
            if (node && node.length > 0) {
              node.position(pos)
            }
          }
        })
      },
    }))

    // Re-run layout when node count, edge count, or layout name changes
    useEffect(() => {
      const cy = cyRef.current
      if (!cy || nodeCount === 0) return

      const timer = window.setTimeout(() => {
        runLayoutInternal(layoutName)
      }, 60)

      return () => window.clearTimeout(timer)
    }, [nodeCount, edgeCount, layoutName, runLayoutInternal])

    // Keep Cytoscape selection aligned with React selectedId without re-running layout
    useEffect(() => {
      const cy = cyRef.current
      if (!cy) return
      syncCytoscapeSelection(cy, selectedId ?? null)
    }, [selectedId, elements])

    // Clean up tap listener and dev hook on unmount
    useEffect(() => {
      return () => {
        const cy = cyRef.current
        if (cy) {
          cy.removeListener('tap', 'node')
        }
        if (import.meta.env.DEV) {
          const win = window as Window & { __fkgCy?: Core }
          if (win.__fkgCy === cy) {
            delete win.__fkgCy
          }
        }
      }
    }, [])

    const onReady = useCallback((cy: Core) => {
      const isNewInstance = cyRef.current !== cy
      cyRef.current = cy
      if (import.meta.env.DEV) {
        ;(window as Window & { __fkgCy?: Core }).__fkgCy = cy
      }

      if (isNewInstance) {
        // Apply initial pinned status
        cy.nodes().forEach((node) => {
          if (pinnedNodeIdsRef.current.includes(node.id())) {
            node.lock()
          } else {
            node.unlock()
          }
        })

        syncCytoscapeSelection(cy, selectedIdRef.current ?? null)
      }

      cy.removeListener('tap', 'node')
      cy.on('tap', 'node', (event) => onSelectEntityRef.current(event.target.id()))
    }, [])

    // Dynamic stylesheet supporting node shapes and inferred edges
    const stylesheet = useMemo<unknown[]>(
      () => [
        {
          selector: 'node',
          style: {
            label: 'data(label)',
            shape: 'data(shape)',
            'background-color': 'data(color)',
            color: '#173b37',
            'font-family': 'Manrope, sans-serif',
            'font-size': '10px',
            'font-weight': 700,
            'text-wrap': 'wrap',
            'text-max-width': '72px',
            'text-valign': 'bottom',
            'text-margin-y': '12px',
            'min-zoomed-font-size': '8px',
            width: '54px',
            height: '54px',
            'border-width': '3px',
            'border-color': '#ffffff',
            'overlay-opacity': 0,
          },
        },
        // Shape-specific styling
        {
          selector: 'node.shape-diamond, node[shape="diamond"]',
          style: {
            shape: 'diamond',
            width: '58px',
            height: '58px',
          },
        },
        {
          selector: 'node.shape-rectangle, node[shape="rectangle"]',
          style: {
            shape: 'rectangle',
            width: '60px',
            height: '40px',
          },
        },
        {
          selector: 'node.shape-ellipse, node[shape="ellipse"]',
          style: {
            shape: 'ellipse',
            width: '54px',
            height: '54px',
          },
        },
        {
          selector: 'node.shape-round-rectangle, node[shape="round-rectangle"]',
          style: {
            shape: 'round-rectangle',
            width: '56px',
            height: '44px',
          },
        },
        // Category colors mapping from props
        ...Object.entries(categoryColors || defaultCategoryColors).map(
          ([category, color]) => ({
            selector: `node.${category.toLowerCase()}`,
            style: { 'background-color': color },
          }),
        ),
        // Selection highlight with redundant non-color underlay halo (AX-003, AC-106)
        {
          selector: 'node:selected',
          style: {
            'border-color': '#0284c7',
            'border-width': '5px',
            'underlay-color': '#38bdf8',
            'underlay-padding': '5px',
            'underlay-opacity': 0.5,
            'underlay-shape': 'data(shape)',
          },
        },
        // Pinned node border indicator
        {
          selector: 'node.pinned',
          style: {
            'border-color': '#d7972f',
            'border-width': '4px',
          },
        },
        // Default edge styling
        {
          selector: 'edge',
          style: {
            width: '2px',
            'line-color': '#aebdb7',
            'target-arrow-color': '#aebdb7',
            'target-arrow-shape': 'triangle',
            'curve-style': 'bezier',
            label: showEdgeLabels ? 'data(label)' : '',
            color: '#49635e',
            'font-size': '10px',
            'font-family': 'Manrope, sans-serif',
            'text-background-color': '#fffdf8',
            'text-background-opacity': 1,
            'text-background-padding': '3px',
            'text-rotation': 'autorotate',
            'min-zoomed-font-size': '9px',
          },
        },
        // RC-001: Asserted edges solid line
        {
          selector: 'edge.asserted-edge, edge[lineStyle="solid"]',
          style: {
            'line-style': 'solid',
            'line-color': '#aebdb7',
            'target-arrow-color': '#aebdb7',
          },
        },
        // RC-001: Inferred edges dashed line
        {
          selector: 'edge.inferred-edge, edge[lineStyle="dashed"]',
          style: {
            'line-style': 'dashed',
            'line-dash-pattern': [6, 3],
            'line-color': '#7c8ba1',
            'target-arrow-color': '#7c8ba1',
          },
        },
      ],
      [categoryColors, showEdgeLabels],
    )

    return (
      <CytoscapeComponent
        elements={elements}
        cy={onReady}
        style={{ width: '100%', height: '100%' }}
        pixelRatio={1}
        hideEdgesOnViewport={edgeCount > 500}
        stylesheet={stylesheet as never}
        layout={{ name: 'preset' }}
      />
    )
  },
)

export default CytoscapeGraph
