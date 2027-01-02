# Repository Map

- **Verified against:** `main` at `6efdb38` (remediation slice 2 merged), 2026-12-19.
- **Purpose:** let a reader find the right file without opening the wrong ones. Start at `README.md` in the repo root; come here for detail.

Line counts and line anchors were read from the code at that commit. They drift. If an anchor is off, search for the symbol name. When the map and the code disagree, the code is right; please correct the map.

For what is broken, see `docs/project-status-2026-11-21.md` (section 2 groups defects by root cause C1–C14). This file says where things are, not whether they work. It does carry a few short status remarks ("stub", "legacy", "does not run at this commit", "incomplete"). Each was true at the commit above. If you fix what one describes, delete the remark in the same change; if one no longer matches the code, correct it.

---

## 1. Layout at a glance

```text
graphql_layer/
├── main.py                 FastAPI app: lifespan wiring, /graphql, /health, /health/readiness
├── api/                    Public GraphQL schema (Strawberry) and query-safety extension
├── services/               GraphService facade, error types, repository factory, legacy GraphDB adapter
├── domain/                 Plain models, ports (Protocols), cursor pagination, ontology profile schema
├── adapters/oxigraph/      PyOxigraph repositories (the only place SPARQL and store access live)
├── ingestion/              Offline store build: manifest, parsing, imports, reasoning, lifecycle CLI
├── core/telemetry.py       JSON request-log middleware
├── config/                 Wine and FKG-spike build manifests; Wine, Pizza, and FKG-spike runtime profiles
├── fixtures/               Generated Food ontology + profile (no committed build manifest; used by real-backend Food tests)
├── scripts/                Fixture, label, and FKG recipe-spike converters (`convert_fkg_recipes.py`)
├── benchmarks/             GraphDB-vs-Oxigraph parity script (does not run at this commit); FKG spike API benchmark (`fkg_spike_benchmark.py`)
├── tests/                  pytest (296 tests)
├── frontend/               React 19 + TypeScript + Vite explorer (vitest 239, Playwright 32 mocked + 38 real-backend)
├── docs/                   Requirements, plans, spike reports, and historical reports (see section 9 for which to trust)
├── README.md               Human quick start and honest status
├── constraints.txt         Exact dependency versions for CI and local installs (`pip install -c`); ranges stay in `pyproject.toml`
├── vendor/food.rdf         Vendored W3C food ontology imported by wine.rdf
├── wine.rdf, wine-labels.ttl, pizza.owl     Source ontologies
├── wine.yaml, wine-with-labels.yaml, GRAPHDB_SETUP.md   Legacy GraphDB endpoint setup
├── .gitattributes             LF line-ending rules for *.rdf, *.ttl, *.owl
├── .github/workflows/ci.yml   The only CI workflow: backend (Python 3.11 and newest), frontend unit, lint and build, and both Playwright projects as separate jobs
└── .data/                  (gitignored) built stores: .data/oxigraph/builds/<id>/, current.json
```

Not in git and not to be committed: `.venv/`, `.data/`, `frontend/node_modules/`, `frontend/dist/`, `api.ps1` (local secrets).

---

## 2. Request path (backend)

```text
HTTP POST /graphql
  → main.py get_graphql_context            (injects graph_service, ontology_service, active_build_id)
  → api/security.py GraphQLSafetyExtension (deadline, depth ≤ 7, fields ≤ 100, 15 s timeout)
  → api/graphql_schema.py Query.<field>    (resolver; maps domain objects to GraphQL types)
  → services/graph_service.py GraphService (validation, limits)      ┐ entity/graph fields
  → adapters/oxigraph/repository.py OxigraphGraphRepository          ┘
  or, for schema-browsing fields,
  → services/ontology_service.py OntologyService (validation, build-keyed caches) ┐
  → adapters/oxigraph/semantic_repository.py OxigraphSemanticRepository           ┘
  → PyOxigraph Store opened read-only from .data/oxigraph/builds/<id>/store
```

The store keeps provenance in named graphs:

| Graph | Contents |
|---|---|
| `urn:fkg:graph:asserted` | Triples from the source ontology |
| `urn:fkg:graph:labels` | Generated labels (`wine-labels.ttl`) |
| `urn:fkg:graph:imports:<hash>` | Vendored `owl:imports` targets |
| `urn:fkg:graph:inferred` | Triples added by the reasoning profile |

`is_inferred` on a relationship means "the quad is in the inferred graph" (`adapters/oxigraph/repository.py:536`).

---

## 3. Backend files

| File | Lines | Role | Key symbols and anchors |
|---|---:|---|---|
| `main.py` | 157 | App entry | `lifespan` :27 (loads profile, opens store, builds repositories and services); `get_graphql_context` :65; `/health` :101; `/health/readiness` :107 |
| `api/graphql_schema.py` | 1170 | All GraphQL types, mappers and the 21 resolvers | Types :68-501; `GraphPathStep` :222; `GraphPath` :235; `AnnotationType` :308 (nullable `datatype`); `_to_api_annotation` :335; `_to_api_entity` :513 (always emits `OntologyEntity` with `kind`); `TraversalInput` :195; `SearchInput` :566; role helpers `_graph_service` :597, `_ontology_service` :604; `_graphql_error_boundary` :664; `class Query` :680; `FKGSchema` :1117; `schema = …` :1137 with `auto_camel_case=False` |
| `api/security.py` | 124 | Strawberry extension | `on_operation` :29 (deadline + default role), `on_validate` :38 (depth/field counting, per-branch fragment cycle/DAG guard), `on_execute` :119 (timeout) |
| `services/graph_service.py` | 289 | Facade used by resolvers | `GraphServiceLimits` :40; `search` :104; `get_expansion_preview` :149; `expand_graph` :190; `expand` :206; `find_path` :217; `compare_entities` :230; `_normalize_traversal` :257 |
| `services/ontology_service.py` | 441 | Schema-browsing service with validation, per-build caches, and normalized `build_id` | `OntologyService` :56; `close` :82; `get_resource_metadata` :112 (normalizes `"unknown"`/empty `build_id` to `None`); `get_class_info` :131; `get_property_info` :142; `get_class_instances` :153; `list_classes` :172; `list_properties` :194; `get_overview` :268 |
| `services/validation.py` | 49 | Shared page, list and text length validators | `validate_page` :10; `validate_list_length` :26; `validate_text_length` :39 |
| `services/exceptions.py` | 87 | Error codes and exceptions | `GraphQLErrorCode` :6 (18 codes); `GraphServiceError` :27; `EntityNotFoundError` :35; `InvalidArgumentError` :41; `InvalidTraversalError` :47; `InvalidCursorError` :53; `InvalidPredicateError` :59; `TraversalLimitError` :65; `PathBudgetExhaustedError` :71; `GraphTimeoutError` :77; `GraphBackendError` :83 |
| `services/repository_factory.py` | 29 | Chooses the adapter from `GRAPH_BACKEND` | `create_graph_repository` :13 |
| `services/graph_retrieval.py` | 433 | Legacy GraphDB adapter (Wine-specific, incomplete against the port) | `GraphRetrievalService` :70 |
| `domain/models.py` | 172 | Frozen dataclasses for the graph API | `GraphEntity` :21; `GraphRelationship` :32; `TraversalOptions` :48; `SearchOptions` :62; `PathOptions` :77; `GraphExpansion` :97; `ExpansionPreview` :112; `GraphPathStep` :118; `GraphPath` :133; `PathStatus` :141; `PathResult` :156; `ComparisonResult` :163 |
| `domain/semantic_models.py` | 111 | Dataclasses for schema browsing | `CompactIRI` :22; `ResourceMetadata` :68; `ClassInfo` :83; `PropertyInfo` :98 |
| `domain/ports.py` | 128 | Protocols the adapters implement | `GraphRepository` :23; `SemanticRepository` :89 |
| `domain/traversal.py` | 122 | Pagination and opaque cursors | `InvalidCursorValue` :20; `paginate_relationships` :24; `encode_cursor` :80; `decode_cursor_offset` :91 |
| `domain/ontology_profile.py` | 156 | Pydantic schema of the runtime profile | `LimitsConfig` :97; `OntologyPackage` :121; `load_ontology_profile` :146 (reads `ONTOLOGY_PROFILE`, default `config/wine-profile.yaml`) |
| `adapters/oxigraph/repository.py` | 1114 | Entity, search, expansion, path, comparison | `OxigraphSettings` :66; `OxigraphGraphRepository` :96; `_search_entities` :366; `_search` :399; `_get_expansion_preview` :454; `_iter_relationship_keys` :509; `_collect_relationship_keys` :562; `_get_relationships` :618; `_expand_graph` :668; `_find_shortest_path` :786; `_build_graph_path` :931; `_compare_entities` :986; `_kind_for` :1056; `_label_for` :1065 (delegates to shared `_select_preferred_label` :1096) |
| `adapters/oxigraph/semantic_repository.py` | 700 | Resource/class/property metadata, lists, overview edges; derives `semantic_kind` (one kind for multi-kind resources; all asserted types kept), splits asserted vs inferred types by named graph preserving overlap, extracts profile labels/descriptions, typed literal annotations, and outgoing `source_graphs` | `_semantic_kind_for` :107; `_normalize_literal_value` :136; `_get_resource_metadata` :296; `_get_class_info` :469; `_get_property_info` :538; `_list_classes` :612; `_list_properties` :628; `_get_class_instances` :645; `_get_inter_class_edges` :668 |
| `core/telemetry.py` | 77 | Request logging | `TelemetryMiddleware` :21 |

### GraphQL queries → code

The full SDL is in `docs/schema.graphql`. There is no mutation or subscription type.

| Query | Resolver (`api/graphql_schema.py`) | Next hop |
|---|---:|---|
| `get_wine` | :680 | `GraphService.get_wine` (deprecated) |
| `get_entity` | :699 | `GraphService.get_entity` → `repository._get_entity` |
| `search_entities` | :708 | `repository._search_entities` (deprecated) |
| `get_neighbors` | :718 | `repository._get_relationships` (deprecated) |
| `get_relationships` | :728 | `repository._get_relationships` (deprecated) |
| `expand_graph` | :738 | `GraphService.expand_graph` → `repository._expand_graph` (lazy hydration & pagination) |
| `expand` | :753 | `repository.expand` (deprecated; validates predicate against `traversable_predicates`) |
| `find_path` | :764 | `GraphService.find_path` → `repository._find_shortest_path` (returns `entities`, `relations`, `steps`) |
| `compare` | :805 | `GraphService.compare_entities` → `repository._compare_entities` (bounded sample of shared neighbours) |
| `get_explanation` | :830 | none (stub) |
| `get_active_profile` | :846 | in-memory profile + `active_build_id` |
| `get_resource_metadata` | :893 | `OntologyService.get_resource_metadata` → `semantic_repository._get_resource_metadata` |
| `get_class_info` | :906 | `OntologyService.get_class_info` → `semantic_repository._get_class_info` |
| `list_classes` | :919 | `OntologyService.list_classes` → `semantic_repository._list_classes` (cached per build) |
| `get_property_info` | :934 | `OntologyService.get_property_info` → `semantic_repository._get_property_info` |
| `list_properties` | :947 | `OntologyService.list_properties` → `semantic_repository._list_properties` (cached per build) |
| `get_expansion_preview` | :958 | `GraphService.get_expansion_preview` → `repository._get_expansion_preview` (filtered by `direction`, `relations`, `include_inferred`) |
| `search` | :977 | `GraphService.search` → `repository._search` |
| `get_build_status` | :991 | reads `store-manifest.json` inside the resolver (defaults missing fields to `"unknown"`) |
| `get_overview` | :1053 | `OntologyService.get_overview` (cached per build) |
| `get_class_instances` | :1085 | `OntologyService.get_class_instances` → `semantic_repository._get_class_instances` |

---

## 4. Ingestion (offline build)

```text
python -m ingestion.build_store --manifest <yaml> --output <dir>
  manifest.load_source_manifest → resolve_sources → imports.ImportResolver.resolve_imports
  → calculate_build_id (content hash) → _load_store (security.safe_parse_rdf per source)
  → reasoning.materialize_semantics(profile) → _write_build_metadata (store-manifest.json)
  → _promote (writes current.json; a build always promotes itself)
```

| File | Lines | Role | Key symbols |
|---|---:|---|---|
| `ingestion/build_store.py` | 327 | Build CLI and pipeline | `build_store` :55; `_load_store` :146; `_write_build_metadata` :201; `_promote` :266 (preserves `previous_build_id`); `main` :311 (`--manifest`, `--output`, `--force`, `--dry-run`) |
| `ingestion/manifest.py` | 138 | Build manifest schema and build ID | `RDFSourceManifest` :49; `resolve_sources` :78; `calculate_build_id` :101 |
| `ingestion/imports.py` | 151 | `owl:imports` allowlist, local mapping, checksums | `ImportResolver` :29 |
| `ingestion/security.py` | 210 | Path containment, 50 MB limit, XML entity bounds, parse wrapper | `validate_source_path` :28; `validate_file_size` :49; `_validate_rdf_xml_entities` :58; `safe_parse_rdf` :191 |
| `ingestion/reasoning.py` | 255 | Reasoning profiles `none`, `rdfs-wine-parity`, `hermit` | `materialize_semantics` :30; `materialize_semantics_with_consistency` :42 (also returns the recorded consistency); `_wine_parity_closure` :85; `_run_hermit_provider` :202 |
| `ingestion/reasoners/provider.py` | 55 | `ReasoningProvider` protocol and result types | :26 |
| `ingestion/reasoners/hermit_provider.py` | 117 | Runs the worker in a subprocess | `HermitProvider` :14; `_run_worker` :40 |
| `ingestion/reasoners/_hermit_worker.py` | 77 | owlready2 + HermiT (needs Java) | `main` :7 |
| `ingestion/lifecycle.py` | 185 | `list / backup / restore / promote / rollback` CLI | `promote_build` :85; `rollback_build` :128; `main` :150 |

Two different config files exist and are not linked:

- **Build manifest** (input to `build_store`): `config/rdf-sources.yaml` (Wine), `config/fkg-spike-sources.yaml` (FKG recipes spike, reading `.data/fkg-spike/rdf/`). Sources, formats, target graphs, import policy, reasoning profile.
- **Runtime profile** (input to the API via `ONTOLOGY_PROFILE`): `config/wine-profile.yaml`, `config/pizza-profile.yaml`, `config/fkg-spike-profile.yaml`, `fixtures/food_profile.json`. Prefixes, label predicates, searchable classes, traversable predicates, categories and colours, limits.

Only Wine and the FKG recipes spike (against locally generated `.data/fkg-spike/rdf/`) have committed build manifests.

---

## 5. Frontend files (`frontend/src/`)

Stack: React 19, TypeScript 6 (strict, `noUnusedLocals`, `verbatimModuleSyntax`), Vite 8, `graphql-request`, `@tanstack/react-query`, Cytoscape.js (`react-cytoscapejs`, `cytoscape-dagre`), `@cosmos.gl/graph`, `lucide-react`. No external state library: `App.tsx` wires `useReducer(graphWorkspaceReducer)` from `graph/state.ts` for graph/selection/history/pin/cursor/notice state alongside UI filter/dialog `useState` hooks.

| File | Lines | Role |
|---|---:|---|
| `main.tsx` | 28 | Mounts `App` in a `QueryClientProvider`; `?benchmark=1` runs the renderer benchmark instead |
| `App.tsx` | 2244 | Application workspace wiring (`graphWorkspaceReducer` + request sequencing/abort) and UI panels (see section map below) |
| `api/graph.ts` | 608 | The GraphQL client, every query document (also exported together as `graphDocuments`, selecting `Annotation.datatype` on `GetResourceMetadata`), `AbortSignal` support on expansion/preview/instances, and one fetch function per query |
| `testing/mockGraphQL.ts` | 522 | The single source of mock API responses (`mockGraphQLResponse`, including a typed annotation on `GetResourceMetadata`), shared by `api/contract.test.ts` and `e2e/fixtures/mockApi.ts`; no Playwright import |
| `interfaces/models.ts` | 303 | TypeScript types mirroring the API (snake_case fields, including `GraphPathStep` and nullable `Annotation.datatype`) |
| `interfaces/renderers.ts` | 35 | Renderer prop contracts (`DetailGraphRenderer`, `OverviewGraphRenderer`) |
| `graph/state.ts` | 1598 | Pure workspace reducer (`graphWorkspaceReducer`), per-filter expansion cursors (`nextCursorByFilter`, `canonicalExpansionFilterKey`), panel-scoped confirmed subset state (`confirmedFiltersByEntity`), live-budget multi-bucket runner (`executeExpansionTargets`), `shouldClearPendingCompatibility`, `capGraphToLimits`, `mergeExpansion`, `addStandaloneEntity`, undo/redo, `removeNode`, `collapseNodeExpansion`; `DEFAULT_VISIBLE_LIMITS` (500 / 1000) |
| `graph/CytoscapeGraph.tsx` | 455 | Detail canvas; memoised stylesheet, selection sync, reduced-motion context, imperative handle (`fit`, `focusNode`, `runLayout`, camera and positions) |
| `graph/cytoscapeSelection.ts` | 25 | Pure helper syncing selected node state onto a Cytoscape instance |
| `graph/styling.ts` | 144 | `getNodeStyling`, `buildCytoscapeElements` (profile categories → shapes and colours, including `OWL_CLASS` and snake_case property kinds) |
| `graph/ExpansionPreviewDialog.tsx` | 274 | Dialog to pick predicate groups before expanding |
| `graph/CosmosOverview.tsx` | 556 | cosmos.gl class-cluster overview |
| `graph/LazyCosmosOverview.tsx` | 79 | `React.lazy` wrapper and error boundary (keeps cosmos.gl out of the main chunk) |
| `graph/webglDetect.ts` | 104 | WebGL 2 capability check |
| `graph/usePrefersReducedMotion.ts` | 42 | Operating-system reduced-motion hook |
| `shell/AppShell.tsx` | 346 | Three-panel layout, header, resizers, panel toggles, graph stats |
| `navigation/SearchPanel.tsx` | 338 | Search tab (`search` query, kind filter, namespace prefix filter, paging) |
| `navigation/searchFilters.ts` | 16 | Pure helper expanding `prefix:` namespace filters against profile prefixes |
| `navigation/ClassTree.tsx` | 330 | Classes tab (`list_classes`) |
| `navigation/PropertyBrowser.tsx` | 276 | Properties tab (`list_properties`) |
| `navigation/propertyKind.ts` | 9 | Display-label mapping for backend property-kind enum values |
| `navigation/CommandPalette.tsx` | 307 | Ctrl+K palette |
| `navigation/SemanticLegend.tsx` | 66 | Category legend |
| `navigation/LanguageSelector.tsx` | 50 | Language dropdown |
| `inspector/InspectorPanel.tsx` | 392 | Right panel: tabs and data fetching for the five inspectors; exact semantic-kind tab routing (`OBJECT_PROPERTY`/`DATATYPE_PROPERTY` only for Property auto-activation) |
| `inspector/ResourceInspector.tsx` | 368 | Resource tab: safe `http:`/`https:` links, compact datatype chips (hiding `rdf:langString` when `@lang` is shown), image-predicate-gated depictions, outgoing graph provenance, and traversal controls |
| `inspector/semanticKind.ts` | 126 | Pure helpers: `isClassKind`, `isPropertyKind`, `safeExternalUrl`, `isImagePredicate`, `findImageUri`, `formatDatatype` |
| `inspector/propertyUtils.ts` | 22 | Pure helper matching property IRIs against traversable predicate names |
| `inspector/ClassInspector.tsx` | 391 | Class tab |
| `inspector/PropertyInspector.tsx` | 316 | Property tab |
| `inspector/ProvenancePanel.tsx` | 248 | Provenance tab and the "Why?" button |
| `inspector/ConsistencyPanel.tsx` | 338 | Consistency tab (`get_build_status`; displays honest `unknown` state when unchecked) |
| `exploration/PathBuilder.tsx` | 562 | Paths tab (`find_path` with `steps` direction and inferred markers) |
| `exploration/EntityComparison.tsx` | 666 | Compare tab (`compare`) |
| `exploration/ExplanationPanel.tsx` | 239 | "Why?" dialog (`get_explanation`; uses `useFocusTrap`) |
| `views/VisibleGraphTable.tsx` | 714 | Table of every visible relationship |
| `views/edgeDirection.ts` | 13 | Pure helper deriving `In`/`Out` direction relative to the focal entity |
| `views/HierarchyTreeView.tsx` | 492 | Generic accessible tree |
| `views/treeBuilders.tsx` | 391 | Builders for path, comparison, proof and class trees |
| `session/SessionManager.tsx` | 657 | Save / restore / share dialog (uses `useFocusTrap`) |
| `session/sessionSchema.ts` | 225 | `serializeSession`, `deserializeSession`, version constant |
| `session/sessionCompatibility.ts` | 201 | `checkCompatibility`, `checkDeepLinkCompatibility`, `filterSessionForPartialRestore` |
| `session/sessionStorage.ts` | 189 | localStorage keys, functions, and `shouldAutoSave` profile/suspension gate |
| `session/sessionFile.ts` | 65 | File download and upload |
| `session/deepLinks.ts` | 154 | URL-hash parse, format and update |
| `accessibility/GraphSummary.tsx` | 141 | Live-region summary of the graph |
| `accessibility/FocusManager.tsx` | 96 | Skip links; an unused `FocusTrap` component |
| `accessibility/useFocusTrap.ts` | 132 | Focus-trap hook (used by preview dialog, command palette, explanation panel, session manager) |
| `accessibility/contrast.ts` | 96 | Pure WCAG contrast-ratio helpers |
| `accessibility/shortcuts.ts` | 61 | Pure `resolveGlobalShortcut` guard (single decision point for IME composition, modal/palette state, browser save/open suppression, and editable targets) |
| `accessibility/ReducedMotion.tsx`, `ReducedMotionContext.ts` | 120, 22 | Manual reduced-motion toggle and context |
| `benchmark/*` | — | Renderer benchmark from July (`runRendererBenchmark.ts`, `generateFixture.ts`) |

Each directory has a matching `.css` file per component. Barrel files: `exploration/index.ts`, `inspector/index.ts`, `session/index.ts`, `views/index.ts`, `interfaces/index.ts`.

### `App.tsx` section map

| Lines | What is there |
|---|---|
| 99-251 | Workspace `useReducer(graphWorkspaceReducer)` + UI filter/dialog `useState`, abort/sequence refs, profile & overview effects |
| 253-341 | Startup deep-link read-and-clear and auto-restore (253-306), deferred profile/build compatibility checks (308-340) |
| 342-386 | Auto-save debounce (`shouldAutoSave`: waits for loaded profile, suspended on deep links and auto-restore compatibility warnings until the next graph mutation) |
| 456-465 | `expansionRequest` helper |
| 466-791 | `inspectEntity`, `performExpansion`, `runExpansionTargets`, `expandSelected`, `handleConfirmPreviewExpand` (abort + `requestId` guarded; panel-scoped confirmed subset `"Load more"` continuation) |
| 792-931 | `cancelMultiHop`, `executeMultiHopExpansion` |
| 932-977 | `resetGraph` (clears hash and restores default filters), `handleRestoreSession`, `handleClearSession` |
| 978-1051 | `handleDrillDownToClass` |
| 1052-1127 | fit, focus, pin, `handleUndo`, `handleRedo`, collapse, remove, unified global shortcut listener (`resolveGlobalShortcut`) |
| 1128-1178 | filter setters, `handleHighlightPath` (uses `path.steps`), comparison pins, `handleOpenExplanation` |
| 1179-1353 | Command-palette actions |
| 1354-1494 | Left panel (tab bar and five tabs) |
| 1495-1833 | Centre panel (toolbar, notice, summary, table / overview / canvas) |
| 1834-2101 | Traversal controls (hop mode, depth, direction, predicates, Expand / Load more buttons, connections table) |
| 2102-2163 | Inspector wiring and header actions |
| 2164-2244 | Render tree (shell, palette, preview dialog, explanation panel, session manager) |

---

## 6. Where to look for a feature

| Feature | Frontend | Backend |
|---|---|---|
| Search | `navigation/SearchPanel.tsx` → `advancedSearch` in `api/graph.ts` | `search` resolver → `repository._search` |
| Select and expand an entity | `App.tsx` `inspectEntity`, `expandSelected`; `graph/state.ts` `graphWorkspaceReducer`, `mergeExpansion` | `expand_graph` → `repository._expand_graph`, `domain/traversal.py` |
| Expansion preview | `graph/ExpansionPreviewDialog.tsx`; `App.tsx` `handleConfirmPreviewExpand` | `get_expansion_preview` → `repository._get_expansion_preview` |
| Multi-hop | `App.tsx` `executeMultiHopExpansion` (client loop of one-hop calls) | none beyond `expand_graph` |
| Undo, redo, collapse, remove | `graph/state.ts`; `App.tsx` 1011-1069 | — |
| Visible budget (500 / 1000) | `graph/state.ts` `DEFAULT_VISIBLE_LIMITS`, `mergeExpansion` | server maxima come from the profile `limits` |
| Detail canvas and styling | `graph/CytoscapeGraph.tsx`, `graph/styling.ts` | profile categories via `get_active_profile` |
| Overview and drill-down | `graph/CosmosOverview.tsx`, `LazyCosmosOverview.tsx`; `App.tsx` `handleDrillDownToClass` | `get_overview`, `get_class_instances` |
| Class and property browsing | `navigation/ClassTree.tsx`, `PropertyBrowser.tsx`; `inspector/ClassInspector.tsx`, `PropertyInspector.tsx` | `list_classes`, `list_properties`, `get_class_info`, `get_property_info` |
| Resource inspector | `inspector/InspectorPanel.tsx`, `ResourceInspector.tsx` | `get_resource_metadata` |
| Asserted vs inferred | `inspector/ProvenancePanel.tsx`; `graph/styling.ts`; `views/VisibleGraphTable.tsx` | `repository._get_relationships` (`is_inferred`, `source_graph`) |
| Consistency panel | `inspector/ConsistencyPanel.tsx` | `get_build_status` (reads recorded manifest, defaults missing fields to `unknown`); `/health/readiness` in `main.py` |
| "Why?" explanation | `inspector/ProvenancePanel.tsx`, `exploration/ExplanationPanel.tsx` | `get_explanation` (stub); `ingestion/reasoners/*` |
| Paths | `exploration/PathBuilder.tsx`; `App.tsx` `handleHighlightPath` | `find_path` → `repository._find_shortest_path` (`GraphPath.steps` direction & provenance) |
| Comparison | `exploration/EntityComparison.tsx` | `compare` → `repository._compare_entities` |
| Sessions | `session/*`, `session/sessionCompatibility.ts`; `App.tsx` 253-386 and 932-977 (auto-save waits for profile load and stays suspended on deep links and auto-restore warnings until the next graph mutation) | none (browser only) |
| Deep links | `session/deepLinks.ts`; `App.tsx` 253-340 (read once and cleared from URL; address bar does not mirror the graph) | none |
| Accessibility | `accessibility/*`, `views/VisibleGraphTable.tsx`, `views/HierarchyTreeView.tsx` | — |
| Query limits, timeout, role | — | `api/security.py`; `_graph_service`, `_graphql_error_boundary`, and `FKGSchema.process_errors` in `api/graphql_schema.py` |
| Error codes | — | `services/exceptions.py` |
| Ontology swap | — | `ONTOLOGY_PROFILE`, `RDF_STORE_PATH`; `domain/ontology_profile.py`; `ingestion/build_store.py` |

---

## 7. Tests

### Backend (`tests/`, pytest, `asyncio_mode = auto`)

Counts are collected test items (296 in total, including 5 HermiT tests in `test_reasoning_providers.py` that require Java; 291 do not require Java), so parametrised cases count separately.

| File | Tests | Runs against |
|---|---:|---|
| `test_c5_status_and_paths.py` | 4 | Real store `find_path.steps`, `/health/readiness`, and `get_build_status` |
| `test_traversal.py` | 7 | Pure pagination and cursor functions |
| `test_oxigraph_repository.py` | 7 | Real repository on an in-memory store |
| `test_oxigraph_semantic_repository.py` | 2 | Real semantic repository |
| `test_semantic_graphql.py` | 16 | Real repositories through GraphQL |
| `test_relationship_provenance.py` | 5 | Mostly real repository through GraphQL |
| `test_graphql_schema.py` | 11 | `FakeGraphRepository` (`tests/fakes.py`) |
| `test_graph_service.py` | 11 | `FakeGraphRepository` |
| `test_paths_comparisons.py` | 2 | `FakeGraphRepository` only |
| `test_graphql_safety.py` | 6 | Fake service; role injected into the context; DAG/cycle fragment guards |
| `test_error_codes.py` | 15 | Mixed (boundary & schema error code classification) |
| `test_exceptions.py` | 4 | Exception classes |
| `test_main.py` | 5 | FastAPI app; one real end-to-end build |
| `test_telemetry.py` | 3 | A separate small FastAPI app |
| `test_ingestion.py` | 7 | Real `build_store` in temp directories (including `previous_build_id` preservation) |
| `test_import_resolution.py` | 6 | Real resolver |
| `test_parser_security.py` | 11 | `ingestion/security.py` (including XML entity bounds) |
| `test_serialization.py` | 12 | Parsing of `tests/fixtures/*` |
| `test_additional_fixtures.py` | 3 | Fixture well-formedness |
| `test_reasoning.py` | 3 | `rdfs-wine-parity`, `none` |
| `test_reasoning_providers.py` | 5 | Real HermiT; needs `java` on PATH |
| `test_hermit_diagnostics.py` | 5 | HermiT worker message, artefact triple and recorded consistency, with the worker faked (no Java) |
| `test_schema_snapshot.py` | 1 | `docs/schema.graphql` equals `schema.as_str()` |
| `test_store_lifecycle.py` | 2 | Lifecycle functions on fake build directories |
| `test_ontology_profile.py` | 5 | Profile and spike manifest loading |
| `test_convert_fkg_recipes.py` | 5 | Deterministic FKG recipe converter and `tmp_path` build |
| `test_repository_factory.py` | 6 | Backend selection |
| `test_backend_comparison.py` | 2 | Pure comparison helpers |
| `test_semantic_models.py` | 4 | Dataclasses |
| `test_generate_wine_labels.py` | 2 | Label script |
| `shared/test_conformance.py` | 9 | Response key shapes vs `shared/graphql_fixtures.py` |
| `test_search_bounds.py` | 15 | Search label/IRI matching, split alternate-label queries, urn/scheme rules, deadlines, and paging on a real temporary store |
| `test_traversal_bounds.py` | 22 | Lazy hub paging, edge limits, path budget, deadlines and bounded comparison on a real temporary store |
| `test_argument_validation.py` | 19 | Limit, offset, list-length, query-length validation and sorted class/property listings |
| `test_ontology_service.py` | 4 | Sorted class lists, SPARQL aggregate counts and mid-method deadlines |
| `test_ontology_service_cache.py` | 14 | Build-keyed overview/list caching, shielded cancellation, per-loop locks, shutdown drain and category resolution |
| `test_semantic_metadata.py` | 36 | Semantic kinds, Wine asserted/inferred type split, overlap preservation, literal normalization and bounds, undeclared vocab guard, `recipe_sample.ttl` TBox parity and GraphQL `datatype`/`descriptions`, duplicate literal dedup, labels/imports-only types, deadline/usage probe, and `build_id` normalization |

`tests/fixtures/` holds small RDF files in each serialisation plus malformed, multilingual, blank-node, inconsistent, and invented recipe-shaped (`recipe_sample.ttl`) cases.

### Frontend unit tests (vitest, 239 tests in 21 files, next to the code as `*.test.ts(x)`)

They run in Node with no DOM library: components are rendered to a string with `react-dom/server`, so nothing can be clicked or typed and effects do not run. Pure-function tests (`graph/state.test.ts`, `accessibility/shortcuts.test.ts`, `accessibility/contrast.test.ts`, most of `session/session.test.tsx`, `graph/webglDetect.test.ts`) are real unit tests.

`src/api/contract.test.ts` checks every document exported as `graphDocuments` from `src/api/graph.ts` against `docs/schema.graphql` and executes it against the mock responses in `src/testing/mockGraphQL.ts`, which `e2e/fixtures/mockApi.ts` also serves to the `chromium` project. A passing run says the mocks match the SDL; it says nothing about the backend.

### Browser tests (`frontend/e2e/`, Playwright, 70 tests across 2 projects)

- `chromium` project (`32` tests in 10 specs): every spec calls `setupMockGraphQL` from `e2e/fixtures/mockApi.ts`, which answers all `**/graphql` requests with canned Food-flavoured data (`playwright.config.ts` starts only the Vite dev server).
- `real-backend` project (`38` tests in 9 specs under `e2e/real-backend/`): `e2e/real-backend/fixtures/realServer.ts` (Wine via `config/rdf-sources.yaml`, tested in `accessibility.spec.ts`, `controls.spec.ts`, `semantic-metadata-wine.spec.ts`, `session-links.spec.ts`, `status-and-paths.spec.ts`, `workflow-state.spec.ts`), `e2e/real-backend/fixtures/foodServer.ts` (Food via `fixtures/food_ontology.owl` and `fixtures/food_preview_fixture.ttl`, tested in `load-more-food.spec.ts`, `preview-subset-food.spec.ts`), and `e2e/real-backend/fixtures/recipeServer.ts` (`tests/fixtures/recipe_sample.ttl` with `config/fkg-spike-profile.yaml`, tested in `recipe-inspector.spec.ts`) build stores in `os.tmpdir()` scratch directories and start real Uvicorn + Vite servers with zero API mocking.

---

## 8. Configuration and environment

| Variable | Default | Read in | Meaning |
|---|---|---|---|
| `GRAPH_BACKEND` | `oxigraph` | `services/repository_factory.py` | `oxigraph` or `graphdb` |
| `RDF_STORE_PATH` | `.data/oxigraph` | `adapters/oxigraph/repository.py`, `main.py`, `api/graphql_schema.py` | Store root containing `current.json` and `builds/` |
| `ONTOLOGY_PROFILE` | `config/wine-profile.yaml` | `domain/ontology_profile.py` | Runtime profile (YAML; JSON also parses) |
| `RDF_LABEL_LANGUAGES` | `en,ANY` | `adapters/oxigraph/repository.py` | Label language preference order |
| `FRONTEND_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | `main.py` | CORS allowlist |
| `GRAPH_HTTP_TIMEOUT_SECONDS` | `15` | `main.py` | httpx client timeout (GraphDB mode) |
| `GRAPHDB_BASE_URL`, `GRAPHDB_REPOSITORY`, `GRAPHDB_ENDPOINT_ID` | see `.env.example` | `services/graph_retrieval.py` | Legacy backend |
| `VITE_GRAPHQL_URL` | `http://localhost:8000/graphql` | `frontend/src/api/graph.ts` | API URL baked into the frontend at dev/build time |

Store layout on disk:

```text
.data/oxigraph/
├── current.json                      {"build_id", "path", "triple_count"[, "previous_build_id"]}
└── builds/<build_id>/
    ├── store/                        PyOxigraph (RocksDB) directory
    └── store-manifest.json           created_at, manifest, reasoning_profile, triple_count,
                                      inferred_triple_count, sources, resolved_imports
```

Data files:

| File | What it is |
|---|---|
| `wine.rdf` | W3C Wine ontology (source of the default store) |
| `wine-labels.ttl` | Labels generated by `scripts/generate_wine_labels.py` |
| `vendor/food.rdf` | W3C food ontology that `wine.rdf` imports (not the project's Food ontology) |
| `pizza.owl` | Pizza ontology; has a profile, no build manifest |
| `fixtures/food_ontology.owl` | Synthetic Indian Food ontology, 16,263 triples, from `scripts/generate_food_ontology.py` |
| `fixtures/food_profile.json` | Runtime profile for it |

---

## 9. Documents: what to open and how far to trust it

All of `docs/` together is about 10,000 lines. Open a document only for the reason given.

| Document | Lines | Open it for | Trust |
|---|---:|---|---|
| `docs/project-status-2026-11-21.md` | 918 | Known defects by root cause, requirement status, CI and branch facts | Code-verified on that date; each finding is labelled executed / read / not verified |
| `docs/architecture-audit-2026-12-19.md` | 572 | Whether the design and the plan are right: scope, measured latencies, recommendations, proposed roadmap | Dated record; each finding carries an evidence label. Raw measurement outputs are not in the repository |
| `docs/ontology-graph-explorer-requirements.md` | 1510 | The normative requirement text behind an ID such as `GE-006` | Authoritative for intent |
| `docs/schema.graphql` | 344 | The API contract | Generated; regenerate if in doubt |
| `docs/sprint-2-implementation-plan.md` | 378 | Batch scope and exit gates | Plan, not status. Names a branch that never existed |
| `docs/sprint-3-implementation-plan.md` | 209 | Planned Ontodia prototype | Plan; several paths in it do not exist |
| `docs/ontology-graph-explorer-implementation-plan.md` | 1395 | Long-range phase plan | Plan |
| `docs/sprint2-gap-analysis.md` | 483 | An earlier Sprint 2 defect list, kept as a record | Superseded. Mostly right; its banner and the status report (section 4) list the corrections |
| `docs/sprint-2-completion-report.md`, `docs/sprint-1-completion-report.md` | 95, 449 | What was claimed | Do not treat as status |
| `docs/project-status-2026-09-10.md`, `-09-14.md` | 557, 720 | Earlier snapshots | Superseded |
| `docs/reasoner-adr.md`, `docs/adr/0001-dual-graph-renderer.md` | 39, 84 | Why HermiT; why Cytoscape plus cosmos.gl | Decisions |
| `docs/deployment-model.md` | 56 | Process model for the embedded store | Corrected 2026-12-19 (store path, restart cost, multi-worker builds) |
| `docs/benchmarks/*.md` | 231, 117 | July parity and renderer measurements | Not reproducible at this commit |
| `docs/owl-store-migration-*.md` | 392–824 | The July move from GraphDB to PyOxigraph | Historical |
| `README.md` | 194 | Human quick start, honest status, API examples | Updated for slice 2 status and test counts |
| `docs/next-steps.md` | 131 | Milestones, merge policy, remediation still to do, open decisions, long-run objectives | Updated as work lands |
| `docs/spikes/2026-12-07-fkg-recipes.md` | 144 | Recipe spike mapping, executed latencies, and live defect findings | Code- and run-verified on 2026-12-07 |
| `frontend/README.md` | 75 | — | The unmodified Vite template |

Requirement-ID prefixes: `PG` goals, `UW` user workflows, `AR` architecture, `OP` ontology package, `RS` reasoning, `SM` semantic model, `GQ` GraphQL API, `SD` search, `GE` exploration, `SE` save/share/export, `RC` Cytoscape/cosmos renderers, `RO` Ontodia, `LS` large scale, `SC` security, `OR` operations, `AX` accessibility, `NF` non-functional, `TC` testing, `AC` acceptance criteria.

---

## 10. Branches

`main` and `develop` are the long-lived branches. Work lands on `develop` through pull requests from short-lived `feat/…`, `fix/…`, `docs/…` and `chore/…` branches, which are deleted after they merge. Releases go from `develop` to `main` through a pull request. CI runs for both branches.

The Sprint 1 and Sprint 2 sprint, batch and feature branches were deleted on 2026-12-19. All of their commits are reachable from `main`; the merge commits in its history name each one.
