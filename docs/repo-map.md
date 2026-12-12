# Repository Map

- **Verified against:** `fix/5-remediation-slice-1` (post-slice-1 synced with `main` at `9f68df0`, updating the 2026-11-28 `4fb5516` baseline).
- **Purpose:** let a reader find the right file without opening the wrong ones. Start at `AGENTS.md` in the repo root; come here for detail.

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
├── fixtures/               Generated Food ontology + profile (not built into any store by the repo)
├── scripts/                Fixture, label, and FKG recipe-spike converters (`convert_fkg_recipes.py`)
├── benchmarks/             GraphDB-vs-Oxigraph parity script (does not run at this commit); FKG spike API benchmark (`fkg_spike_benchmark.py`)
├── tests/                  pytest (154 tests)
├── frontend/               React 19 + TypeScript + Vite explorer (vitest 154, Playwright 32 mocked + 11 real-backend)
├── docs/                   Requirements, plans, spike reports, and historical reports (see section 9 for which to trust)
├── AGENTS.md, CLAUDE.md    Agent entry point (CLAUDE.md only imports AGENTS.md)
├── README.md               Human quick start and honest status
├── vendor/food.rdf         Vendored W3C food ontology imported by wine.rdf
├── wine.rdf, wine-labels.ttl, pizza.owl     Source ontologies
├── wine.yaml, wine-with-labels.yaml, GRAPHDB_SETUP.md   Legacy GraphDB endpoint setup
├── .github/workflows/ci.yml   The only CI workflow
└── .data/                  (gitignored) built stores: .data/oxigraph/builds/<id>/, current.json
```

Not in git and not to be committed: `.venv/`, `.data/`, `frontend/node_modules/`, `frontend/dist/`, `api.ps1` (contains a secret; do not read or print it).

---

## 2. Request path (backend)

```text
HTTP POST /graphql
  → main.py get_graphql_context            (injects graph_service, semantic_repository, active_build_id)
  → api/security.py GraphQLSafetyExtension (deadline, depth ≤ 7, fields ≤ 100, 15 s timeout)
  → api/graphql_schema.py Query.<field>    (resolver; maps domain objects to GraphQL types)
  → services/graph_service.py GraphService (validation, limits)      ┐ entity/graph fields
  → adapters/oxigraph/repository.py OxigraphGraphRepository          ┘
  or, for schema-browsing fields, straight to
  → adapters/oxigraph/semantic_repository.py OxigraphSemanticRepository
  → PyOxigraph Store opened read-only from .data/oxigraph/builds/<id>/store
```

The store keeps provenance in named graphs:

| Graph | Contents |
|---|---|
| `urn:fkg:graph:asserted` | Triples from the source ontology |
| `urn:fkg:graph:labels` | Generated labels (`wine-labels.ttl`) |
| `urn:fkg:graph:imports:<hash>` | Vendored `owl:imports` targets |
| `urn:fkg:graph:inferred` | Triples added by the reasoning profile |

`is_inferred` on a relationship means "the quad is in the inferred graph" (`adapters/oxigraph/repository.py:336`).

---

## 3. Backend files

| File | Lines | Role | Key symbols and anchors |
|---|---:|---|---|
| `main.py` | 148 | App entry | `lifespan` :26 (loads profile, opens store, builds repositories); `get_graphql_context` :57; `/health` :93; `/health/readiness` :99 |
| `api/graphql_schema.py` | 1130 | All GraphQL types, mappers and the 21 resolvers | Types :68-497; `GraphPathStep` :215; `GraphPath` :228; `_to_api_entity` :500 (still maps Wine/Winery/Region/Grape); `TraversalInput` :188; `SearchInput` :566; role helpers `_graph_service` :597, `_semantic_repository` :604; `class Query` :622; `schema = …` :1097 with `auto_camel_case=False` |
| `api/security.py` | 111 | Strawberry extension | `on_operation` :29 (deadline + default role), `on_validate` :38 (depth/field counting), `on_execute` :106 (timeout) |
| `services/graph_service.py` | 191 | Facade used by resolvers | `GraphServiceLimits` :27; `search` :79; `expand_graph` :110; `find_path` :130; `compare_entities` :143; `_normalize_traversal` :170 |
| `services/exceptions.py` | 49 | Error codes and exceptions | `GraphQLErrorCode` :6; `GraphServiceError` :25; `EntityNotFoundError` :33; `InvalidTraversalError` :39; `GraphBackendError` :45 |
| `services/repository_factory.py` | 28 | Chooses the adapter from `GRAPH_BACKEND` | `create_graph_repository` :13 |
| `services/graph_retrieval.py` | 433 | Legacy GraphDB adapter (Wine-specific, incomplete against the port) | `GraphRetrievalService` :70 |
| `domain/models.py` | 170 | Frozen dataclasses for the graph API | `GraphEntity` :21; `GraphRelationship` :32; `TraversalOptions` :48; `SearchOptions` :62; `PathOptions` :77; `GraphExpansion` :97; `ExpansionPreview` :112; `GraphPathStep` :118; `GraphPath` :133; `PathStatus` :141; `PathResult` :156; `ComparisonResult` :163 |
| `domain/semantic_models.py` | 111 | Dataclasses for schema browsing | `CompactIRI` :22; `ResourceMetadata` :68; `ClassInfo` :83; `PropertyInfo` :98 |
| `domain/ports.py` | 73 | Protocols the adapters implement | `GraphRepository` :22; `SemanticRepository` :67 |
| `domain/traversal.py` | 117 | Pagination and opaque cursors | `paginate_relationships` :20; `encode_cursor` :76; `decode_cursor_offset` :87 |
| `domain/ontology_profile.py` | 151 | Pydantic schema of the runtime profile | `OntologyPackage` :116; `load_ontology_profile` :141 (reads `ONTOLOGY_PROFILE`, default `config/wine-profile.yaml`) |
| `adapters/oxigraph/repository.py` | 704 | Entity, search, expansion, path, comparison | `OxigraphSettings` :45; `_search_entities` :186; `_search` :223; `_get_expansion_preview` :283; `_get_relationships` :317; `_expand_graph` :405; `_find_shortest_path` :423; `_build_graph_path` :549; `_compare_entities` :598; `_kind_for` :660; `_label_for` :669 |
| `adapters/oxigraph/semantic_repository.py` | 244 | Resource/class/property metadata, lists, overview edges | `_get_resource_metadata` :74; `_get_class_info` :107; `_get_property_info` :145; `_list_classes` :184; `_list_properties` :193; `_get_class_instances` :203; `_get_inter_class_edges` :219 |
| `core/telemetry.py` | 77 | Request logging | `TelemetryMiddleware` :21 |

### GraphQL queries → code

The full SDL is in `docs/schema.graphql`. There is no mutation or subscription type.

| Query | Resolver (`api/graphql_schema.py`) | Next hop |
|---|---:|---|
| `get_wine` | :626 | `GraphService.get_wine` (legacy) |
| `get_entity` | :637 | `GraphService.get_entity` → `repository._get_entity` |
| `search_entities` | :645 | `repository._search_entities` (legacy, SPARQL `LIMIT 250`) |
| `get_neighbors` | :658 | `repository._get_relationships` |
| `get_relationships` | :671 | `repository._get_relationships` |
| `expand_graph` | :684 | `GraphService.expand_graph` → `repository._expand_graph` → `domain/traversal.paginate_relationships` |
| `expand` | :709 | `repository.expand` (legacy) |
| `find_path` | :723 | `GraphService.find_path` → `repository._find_shortest_path` (returns `entities`, `relations`, `steps`) |
| `compare` | :763 | `GraphService.compare_entities` → `repository._compare_entities` |
| `get_explanation` | :786 | none (stub) |
| `get_active_profile` | :800 | in-memory profile + `active_build_id` |
| `get_resource_metadata` | :842 | `semantic_repository._get_resource_metadata` |
| `get_class_info` | :855 | `semantic_repository._get_class_info` |
| `list_classes` | :868 | `semantic_repository._list_classes` |
| `get_property_info` | :882 | `semantic_repository._get_property_info` |
| `list_properties` | :895 | `semantic_repository._list_properties` |
| `get_expansion_preview` | :909 | `repository._get_expansion_preview` |
| `search` | :924 | `GraphService.search` → `repository._search` |
| `get_build_status` | :938 | reads `store-manifest.json` inside the resolver (defaults missing fields to `"unknown"`) |
| `get_overview` | :995 | `semantic_repository.list_classes` + `_get_inter_class_edges` |
| `get_class_instances` | :1073 | `semantic_repository._get_class_instances` |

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
| `ingestion/build_store.py` | 290 | Build CLI and pipeline | `build_store` :54; `_load_store` :136; `_write_build_metadata` :188; `_promote` :252; `main` :273 (`--manifest`, `--output`, `--force`, `--dry-run`) |
| `ingestion/manifest.py` | 137 | Build manifest schema and build ID | `RDFSourceManifest` :49; `resolve_sources` :78; `calculate_build_id` :101 |
| `ingestion/imports.py` | 151 | `owl:imports` allowlist, local mapping, checksums | `ImportResolver` :29 |
| `ingestion/security.py` | 68 | Path containment, 50 MB size limit, parse wrapper | `validate_source_path` :19; `validate_file_size` :40; `safe_parse_rdf` :49 |
| `ingestion/reasoning.py` | 223 | Reasoning profiles `none`, `rdfs-wine-parity`, `hermit` | `materialize_semantics` :23; `_wine_parity_closure` :57; `_run_hermit_provider` :174 |
| `ingestion/reasoners/provider.py` | 55 | `ReasoningProvider` protocol and result types | :26 |
| `ingestion/reasoners/hermit_provider.py` | 111 | Runs the worker in a subprocess | `HermitProvider` :14; `_run_worker` :40 |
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
| `App.tsx` | 2001 | Application workspace wiring (`graphWorkspaceReducer` + request sequencing/abort) and UI panels (see section map below) |
| `api/graph.ts` | 574 | The GraphQL client, every query document, `AbortSignal` support on expansion/preview/instances, and one fetch function per query |
| `interfaces/models.ts` | 300 | TypeScript types mirroring the API (snake_case fields, including `GraphPathStep`) |
| `interfaces/renderers.ts` | 35 | Renderer prop contracts (`DetailGraphRenderer`, `OverviewGraphRenderer`) |
| `graph/state.ts` | 1069 | Pure workspace reducer (`graphWorkspaceReducer`), `capGraphToLimits`, `mergeExpansion`, `addStandaloneEntity`, undo/redo, `removeNode`, `collapseNodeExpansion`; `DEFAULT_VISIBLE_LIMITS` (500 / 1000) |
| `graph/CytoscapeGraph.tsx` | 397 | Detail canvas; imperative handle (`fit`, `focusNode`, `runLayout`, camera and positions) |
| `graph/styling.ts` | 140 | `getNodeStyling`, `buildCytoscapeElements` (profile categories → shapes and colours) |
| `graph/ExpansionPreviewDialog.tsx` | 274 | Dialog to pick predicate groups before expanding |
| `graph/CosmosOverview.tsx` | 556 | cosmos.gl class-cluster overview |
| `graph/LazyCosmosOverview.tsx` | 79 | `React.lazy` wrapper and error boundary (keeps cosmos.gl out of the main chunk) |
| `graph/webglDetect.ts` | 104 | WebGL 2 capability check |
| `graph/usePrefersReducedMotion.ts` | 42 | Operating-system reduced-motion hook |
| `shell/AppShell.tsx` | 346 | Three-panel layout, header, resizers, panel toggles, graph stats |
| `navigation/SearchPanel.tsx` | 328 | Search tab (`search` query, kind filter, paging) |
| `navigation/ClassTree.tsx` | 330 | Classes tab (`list_classes`) |
| `navigation/PropertyBrowser.tsx` | 276 | Properties tab (`list_properties`) |
| `navigation/CommandPalette.tsx` | 314 | Ctrl+K palette |
| `navigation/SemanticLegend.tsx` | 66 | Category legend |
| `navigation/LanguageSelector.tsx` | 50 | Language dropdown |
| `inspector/InspectorPanel.tsx` | 390 | Right panel: tabs and data fetching for the five inspectors |
| `inspector/ResourceInspector.tsx` | 355 | Resource tab; also hosts the traversal controls |
| `inspector/ClassInspector.tsx` | 391 | Class tab |
| `inspector/PropertyInspector.tsx` | 316 | Property tab |
| `inspector/ProvenancePanel.tsx` | 248 | Provenance tab and the "Why?" button |
| `inspector/ConsistencyPanel.tsx` | 338 | Consistency tab (`get_build_status`; displays honest `unknown` state when unchecked) |
| `exploration/PathBuilder.tsx` | 562 | Paths tab (`find_path` with `steps` direction and inferred markers) |
| `exploration/EntityComparison.tsx` | 666 | Compare tab (`compare`) |
| `exploration/ExplanationPanel.tsx` | 246 | "Why?" dialog (`get_explanation`) |
| `views/VisibleGraphTable.tsx` | 691 | Table of every visible relationship |
| `views/HierarchyTreeView.tsx` | 492 | Generic accessible tree |
| `views/treeBuilders.tsx` | 391 | Builders for path, comparison, proof and class trees |
| `session/SessionManager.tsx` | 664 | Save / restore / share dialog |
| `session/sessionSchema.ts` | 225 | `serializeSession`, `deserializeSession`, version constant |
| `session/sessionCompatibility.ts` | 201 | `checkCompatibility`, `filterSessionForPartialRestore` |
| `session/sessionStorage.ts` | 178 | localStorage keys and functions |
| `session/sessionFile.ts` | 65 | File download and upload |
| `session/deepLinks.ts` | 154 | URL-hash parse, format and update |
| `accessibility/GraphSummary.tsx` | 141 | Live-region summary of the graph |
| `accessibility/FocusManager.tsx` | 96 | Skip links; an unused `FocusTrap` component |
| `accessibility/useFocusTrap.ts` | 127 | Focus-trap hook (used by the preview dialog and the palette) |
| `accessibility/ReducedMotion.tsx`, `ReducedMotionContext.ts` | 120, 22 | Manual reduced-motion toggle and context |
| `benchmark/*` | — | Renderer benchmark from July (`runRendererBenchmark.ts`, `generateFixture.ts`) |

Each directory has a matching `.css` file per component. Barrel files: `exploration/index.ts`, `inspector/index.ts`, `session/index.ts`, `views/index.ts`, `interfaces/index.ts`.

### `App.tsx` section map

| Lines | What is there |
|---|---|
| 91-184 | Workspace `useReducer(graphWorkspaceReducer)` + UI filter/dialog `useState` and abort/sequence refs |
| 185-372 | Effects: profile and overview queries, WebGL fallback, startup deep-link and auto-restore (229-279), auto-save (282-317), URL-hash sync (320-345), global shortcuts (348-372) |
| 422-430 | `expansionRequest` helper |
| 432-588 | `inspectEntity`, `performExpansion`, `expandSelected`, `handleConfirmPreviewExpand` (abort + `requestId` guarded) |
| 590-722 | `cancelMultiHop`, `executeMultiHopExpansion` |
| 724-759 | `resetGraph`, `handleRestoreSession`, `handleClearSession` |
| 760-830 | `handleDrillDownToClass` |
| 832-869 | fit, focus, pin, `handleUndo`, `handleRedo`, collapse, remove |
| 870-910 | Undo/redo shortcuts; filter setters |
| 912-940 | `handleHighlightPath` (uses `path.steps`), comparison pins, `handleOpenExplanation` |
| 942-1114 | Command-palette actions |
| 1116-1255 | Left panel (tab bar and five tabs) |
| 1257-1594 | Centre panel (toolbar, notice, summary, table / overview / canvas) |
| 1596-1858 | Traversal controls (hop mode, depth, direction, predicates, expand buttons, connections table) |
| 1860-1919 | Inspector wiring and header actions |
| 1921-2001 | Render tree (shell, palette, preview dialog, explanation panel, session manager) |

---

## 6. Where to look for a feature

| Feature | Frontend | Backend |
|---|---|---|
| Search | `navigation/SearchPanel.tsx` → `advancedSearch` in `api/graph.ts` | `search` resolver → `repository._search` |
| Select and expand an entity | `App.tsx` `inspectEntity`, `expandSelected`; `graph/state.ts` `graphWorkspaceReducer`, `mergeExpansion` | `expand_graph` → `repository._expand_graph`, `domain/traversal.py` |
| Expansion preview | `graph/ExpansionPreviewDialog.tsx`; `App.tsx` `handleConfirmPreviewExpand` | `get_expansion_preview` → `repository._get_expansion_preview` |
| Multi-hop | `App.tsx` `executeMultiHopExpansion` (client loop of one-hop calls) | none beyond `expand_graph` |
| Undo, redo, collapse, remove | `graph/state.ts`; `App.tsx` 761-820 | — |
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
| Sessions | `session/*`; `App.tsx` 211-303 and 666-695 | none (browser only) |
| Deep links | `session/deepLinks.ts`; `App.tsx` 216-240 and 306-331 | none |
| Accessibility | `accessibility/*`, `views/VisibleGraphTable.tsx`, `views/HierarchyTreeView.tsx` | — |
| Query limits, timeout, role | — | `api/security.py`; `_graph_service` in `api/graphql_schema.py` |
| Error codes | — | `services/exceptions.py` |
| Ontology swap | — | `ONTOLOGY_PROFILE`, `RDF_STORE_PATH`; `domain/ontology_profile.py`; `ingestion/build_store.py` |

---

## 7. Tests

### Backend (`tests/`, pytest, `asyncio_mode = auto`)

Counts are collected test items (154 in total), so parametrised cases count separately.

| File | Tests | Runs against |
|---|---:|---|
| `test_c5_status_and_paths.py` | 4 | Real store `find_path.steps`, `/health/readiness`, and `get_build_status` |
| `test_traversal.py` | 7 | Pure pagination and cursor functions |
| `test_oxigraph_repository.py` | 6 | Real repository on an in-memory store |
| `test_oxigraph_semantic_repository.py` | 2 | Real semantic repository |
| `test_semantic_graphql.py` | 15 | Real repositories through GraphQL |
| `test_relationship_provenance.py` | 5 | Mostly real repository through GraphQL |
| `test_graphql_schema.py` | 8 | `FakeGraphRepository` (`tests/fakes.py`) |
| `test_graph_service.py` | 9 | `FakeGraphRepository` |
| `test_paths_comparisons.py` | 2 | `FakeGraphRepository` only |
| `test_graphql_safety.py` | 3 | Fake service; role injected into the context |
| `test_error_codes.py` | 9 | Mixed |
| `test_exceptions.py` | 4 | Exception classes |
| `test_main.py` | 4 | FastAPI app; one real end-to-end build |
| `test_telemetry.py` | 3 | A separate small FastAPI app |
| `test_ingestion.py` | 6 | Real `build_store` in temp directories |
| `test_import_resolution.py` | 6 | Real resolver |
| `test_parser_security.py` | 7 | `ingestion/security.py` |
| `test_serialization.py` | 12 | Parsing of `tests/fixtures/*` |
| `test_additional_fixtures.py` | 3 | Fixture well-formedness |
| `test_reasoning.py` | 3 | `rdfs-wine-parity`, `none` |
| `test_reasoning_providers.py` | 3 | Real HermiT; needs `java` on PATH |
| `test_store_lifecycle.py` | 2 | Lifecycle functions on fake build directories |
| `test_ontology_profile.py` | 5 | Profile and spike manifest loading |
| `test_convert_fkg_recipes.py` | 3 | Deterministic FKG recipe converter and `tmp_path` build |
| `test_repository_factory.py` | 6 | Backend selection |
| `test_backend_comparison.py` | 2 | Pure comparison helpers |
| `test_semantic_models.py` | 4 | Dataclasses |
| `test_generate_wine_labels.py` | 2 | Label script |
| `shared/test_conformance.py` | 9 | Response key shapes vs `shared/graphql_fixtures.py` |

`tests/fixtures/` holds small RDF files in each serialisation plus malformed, multilingual, blank-node and inconsistent cases.

### Frontend unit tests (vitest, 154 tests in 18 files, next to the code as `*.test.ts(x)`)

They run in Node with no DOM library: components are rendered to a string with `react-dom/server`, so nothing can be clicked or typed and effects do not run. Pure-function tests (`graph/state.test.ts`, most of `session/session.test.tsx`, `graph/webglDetect.test.ts`) are real unit tests.

### Browser tests (`frontend/e2e/`, Playwright, 43 tests across 2 projects)

- `chromium` project (`32` tests in 10 specs): every spec calls `setupMockGraphQL` from `e2e/fixtures/mockApi.ts`, which answers all `**/graphql` requests with canned Food-flavoured data (`playwright.config.ts` starts only the Vite dev server).
- `real-backend` project (`11` tests in 2 specs under `e2e/real-backend/`): `e2e/real-backend/fixtures/realServer.ts` builds the Wine ontology (`config/rdf-sources.yaml`) into an `os.tmpdir()` scratch directory and starts real Uvicorn + Vite servers with zero API mocking.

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

All of `docs/` together is about 13,000 lines. Open a document only for the reason given.

| Document | Lines | Open it for | Trust |
|---|---:|---|---|
| `docs/project-status-2026-11-21.md` | 918 | Known defects by root cause, requirement status, CI and branch facts | Code-verified on that date; each finding is labelled executed / read / not verified |
| `docs/ontology-graph-explorer-requirements.md` | 1510 | The normative requirement text behind an ID such as `GE-006` | Authoritative for intent |
| `docs/schema.graphql` | 329 | The API contract | Generated; regenerate if in doubt |
| `docs/sprint-2-implementation-plan.md` | 378 | Batch scope and exit gates | Plan, not status. Names a branch that never existed |
| `docs/sprint-3-implementation-plan.md` | 209 | Planned Ontodia prototype | Plan; several paths in it do not exist |
| `docs/ontology-graph-explorer-implementation-plan.md` | 1395 | Long-range phase plan | Plan |
| `docs/sprint2-gap-analysis.md` | 483 | An earlier Sprint 2 defect list, kept as a record | Superseded. Mostly right; its banner and the status report (section 4) list the corrections |
| `docs/sprint-2-agent-context.md` | 1124 | History of what each batch changed | Many claims are wrong; status table self-contradictory |
| `docs/sprint-2-completion-report.md`, `docs/sprint-1-completion-report.md` | 95, 449 | What was claimed | Do not treat as status |
| `docs/batch-reports/batch-*.md` (20 files) | 21–217 each | What a batch claimed to deliver | Claims; several list tests that do not exist |
| `docs/project-status-2026-09-10.md`, `-09-14.md` | 557, 720 | Earlier snapshots | Superseded |
| `docs/reasoner-adr.md`, `docs/adr/0001-dual-graph-renderer.md` | 39, 84 | Why HermiT; why Cytoscape plus cosmos.gl | Decisions |
| `docs/deployment-model.md` | 56 | Process model for the embedded store | Partly inaccurate on rollback |
| `docs/benchmarks/*.md` | 231, 117 | July parity and renderer measurements | Not reproducible at this commit |
| `docs/owl-store-migration-*.md` | 392–824 | The July move from GraphDB to PyOxigraph | Historical |
| `README.md` | 190 | Human quick start, honest status, API examples | Rewritten 2026-11-28 from the code |
| `AGENTS.md` | 182 | Commands, conventions, git rules, the five-role workflow, traps | Maintained; see its rules for removing fixed traps |
| `docs/next-steps.md` | 112 | Work under way, parked owner decisions, long-run objectives | Maintained by whoever lands work |
| `docs/next-agent-prompt.md` | 78 | The brief for the session after 2026-11-28 | One-off; delete when its three tasks are done |
| `docs/spikes/2026-12-07-fkg-recipes.md` | 144 | Recipe spike mapping, executed latencies, and live defect findings | Code- and run-verified on 2026-12-07 |
| `frontend/README.md` | 75 | — | The unmodified Vite template |

Requirement-ID prefixes: `PG` goals, `UW` user workflows, `AR` architecture, `OP` ontology package, `RS` reasoning, `SM` semantic model, `GQ` GraphQL API, `SD` search, `GE` exploration, `SE` save/share/export, `RC` Cytoscape/cosmos renderers, `RO` Ontodia, `LS` large scale, `SC` security, `OR` operations, `AX` accessibility, `NF` non-functional, `TC` testing, `AC` acceptance criteria.

---

## 10. Branches

| Branch | State |
|---|---|
| `main` | Integration branch; holds the Sprint 1 and Sprint 2 codebase (`sprint-2/cytoscape` merged into `main` and deleted) |
| `sprint-1/core-platform`, `sprint-2/gap-remediation` | Earlier Sprint 1 and Sprint 2 baselines; content fully contained in `main` |
| `batch-2a/…` to `batch-2h/…`, `feat/*` | Merged batch branches |
| `secure_imports_parsing`, `paths_comparison_error_codes`, `store_operations_observability`, `frontend_contracts_ci` | Empty leftovers from `git worktree add` |

Four `feat/*` branches are checked out in worktrees under `C:/Users/rathi/.gemini/antigravity/worktrees/graphql_layer/`. Inspect other branches with `git log`, `git diff` and `git show`; do not switch.
