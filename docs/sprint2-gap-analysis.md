# Sprint 2 Exhaustive Gap Analysis Report

> **Superseded on 2026-11-21 by [project-status-2026-11-21.md](project-status-2026-11-21.md). Kept as a record; do not use it as the current defect list.**
>
> That report checked every item below against the code (its section 4). Of the 46 items, 37 are confirmed, 7 are partly true and 2 are wrong:
>
> - **Wrong:** P2-01 (the unconsumed queries are kept on purpose for compatibility) and P2-08 (the schema serves every type listed).
> - **Partly true:** P0-03, P0-06, P0-07, P1-08, P2-02, P2-04, P2-12. The facts hold but the stated impact or scope does not.
> - **Appendix:** the "0% test coverage" and "zero tests" tables are partly wrong, and the "Fully Implemented (24)" list is too generous.
> - **Missed:** 22 further gaps, including Sprint 1 defects, are listed in section 4.6 of that report.

- **Date:** 2026-10-04
- **Branch:** `sprint-2/cytoscape` (HEAD: `4fb5516`)
- **Auditor:** Orchestrator with 3 parallel deep-dive subagents

---

## Test Baseline (All Green)

| Suite | Count | Status |
|---|---|---|
| Backend (pytest) | **146 passed** | ✅ |
| Frontend (vitest) | **142 passed** (18 test files) | ✅ |
| Frontend build (tsc + vite) | Clean (11.18s) | ✅ |
| Ruff lint (backend) | All checks passed | ✅ |
| Main bundle | 998KB (warning) | ⚠️ |
| Cosmos chunk | 9.7KB (separate) | ✅ |

> [!CAUTION]
> All tests pass, but the tests themselves have critical gaps documented below. Passing tests ≠ working software.

---

## Summary

| Severity | Count | Category |
|---|---|---|
| **P0 — Critical** | 8 | Functional bugs, data corruption, fabricated evidence |
| **P1 — Major** | 12 | Missing features, broken contracts, CI gaps |
| **P2 — Moderate** | 15 | Partial implementations, inconsistencies |
| **P3 — Minor** | 11 | Code quality, dead code, cosmetic |
| **TOTAL** | **46** | |

### Requirement Coverage (Sprint 2)

| Status | Count | Percentage |
|---|---|---|
| Fully Implemented | 24 | 32.9% |
| Partially Implemented | 34 | 46.6% |
| Incorrect / Broken | 11 | 15.1% |
| Missing Entirely | 4 | 5.5% |
| **Total Requirements** | **73** | |

---

## P0 — Critical (Must Fix Before Any Sign-off)

### P0-01: App.tsx Stale-State Race Conditions
**Files:** `frontend/src/App.tsx` (1975 lines, 36+ useState hooks)
**Impact:** Data corruption on concurrent async operations

`applyExpansion()` reads `graph` from the outer closure instead of using a functional updater (`setGraph(prev => ...)`). Only 1 out of ~15 `setGraph` calls uses the functional pattern. This causes:
- **Overview drill-down annihilation** (line 716): `setGraph(...)` sets new instances, then `inspectEntity()` calls `applyExpansion()` which reads the *stale* pre-drill-down graph from the closure, wiping out all 49 other instances.
- **Multi-hop race**: Sequential async hops can clobber each other's state.
- **Double-click expansion race**: Two rapid clicks can produce inconsistent graphs.

---

### P0-02: E2E Tests Are Network-Mocked — Not True End-to-End
**Files:** `frontend/e2e/fixtures/mockApi.ts` (569 lines), all 10 `*.spec.ts` files
**Impact:** Backend is completely bypassed — if the backend crashes, all E2E tests still pass

Every Playwright spec calls `setupMockGraphQL(page)` which intercepts all `**/graphql` network requests with hardcoded mock responses. The real FastAPI/Strawberry/Oxigraph backend is never started, connected to, or tested. The `playwright.config.ts` `webServer` only starts Vite (`npm run dev`), not the backend.

These are **mocked UI browser tests**, not E2E integration tests.

---

### P0-03: Performance Benchmarks Are Fabricated
**Files:** `frontend/e2e/performance.spec.ts`, `docs/batch-reports/batch-2h-report.md`
**Impact:** Exit gate evidence for AC-109, NF-001, NF-003, NF-004 is invalid

The batch report claims benchmarks were "gathered against the Indian Food Knowledge Graph dataset." In reality:
- The Food ontology (`fixtures/food_ontology.owl`, 16,263 triples) was **never loaded** by any test.
- The triple count `16263` in mock data is literally hardcoded in `mockApi.ts` line 430.
- All measured latencies (93ms search, 252ms expansion, 451ms overview) are measuring in-memory JavaScript object filtering on 6 mock entities.

---

### P0-04: Memory Stability Test Is Invalid
**Files:** `frontend/e2e/memory-stability.spec.ts`
**Impact:** NF-005 exit gate evidence is meaningless

- Uses `performance.memory` without `--enable-precise-memory-info` Chrome flag (bucketed/quantized by default)
- Fallback: if `performance.memory` is undefined, both initial and final return `10 * 1024 * 1024` → 0% growth
- No GC triggered (requires `--js-flags="--expose-gc"`)
- Tests only 4 mock nodes in 20 cycles — not representative

---

### P0-05: Language Selector Is Dead Code
**Files:** `frontend/src/navigation/LanguageSelector.tsx`, `frontend/src/App.tsx:102`
**Impact:** Violates SM-003, AX-007

`currentLanguage` state variable is set by `LanguageSelector` but is **never passed to any component or query**. Only 3 references exist: declaration, setter, and LanguageSelector prop. Changing language does not alter a single label, description, or annotation anywhere in the app.

---

### P0-06: `__typename` Missing from Class Instances Query
**Files:** `frontend/src/api/graph.ts:515-523`
**Impact:** Corrupted `GraphEntity` objects from drill-down

`getClassInstancesQuery` requests `id label description kind` but NOT `__typename`. Since `GraphEntity.__typename: string` is a required field, all instances returned by `fetchClassInstances()` have `__typename === undefined`, breaking `entityKind()` resolution and Cytoscape node shape mapping.

---

### P0-07: CURIE Resolution Never Called in SemanticRepository
**Files:** `adapters/oxigraph/semantic_repository.py`
**Impact:** Prefixed IRIs return zero results

`_resolve_iri()` is defined (line 41) but **never called** inside `_get_class_info()`, `_get_property_info()`, `_get_class_instances()`, or `_get_resource_metadata()`. These methods pass the raw IRI directly to `NamedNode()`. If a client passes `"food:Recipe"`, it creates `NamedNode("food:Recipe")` which matches zero quads (should be `NamedNode("http://foodkg.org/ontology/food#Recipe")`).

---

### P0-08: Path Highlight Bypasses Budget Limits
**Files:** `frontend/src/App.tsx:865-898`
**Impact:** Violates AC-105, RC-002 (500/1000 hard budget)

`handleHighlightPath()` adds arbitrary path nodes and edges directly into `graph` without checking `DEFAULT_VISIBLE_LIMITS`. Also:
- Does not push to undo stack (user cannot undo path highlighting)
- Uses stale `graph` closure instead of functional updater

---

## P1 — Major Functional Gaps

### P1-01: Session Serialization Is Incomplete
**Files:** `frontend/src/session/sessionSchema.ts:35-62`
**Requirements violated:** SE-001

Missing from serialized session:
- `undoRedoStack` / expansion history
- `pinnedForComparison` (comparison pins)
- `selectedRelations` (active predicate filters)
- `centerViewMode` ('canvas' | 'overview' | 'table')
- `currentLanguage`
- Session notes

Restoring a session does NOT reset `undoRedoStack`, causing undo operations to apply previous-session operations to the restored session.

---

### P1-02: Data and Image Exports Missing
**Requirements:** SE-004, SE-005
**Impact:** 100% unimplemented

- CSV export: not implemented
- GraphML export: not implemented
- PNG export (`cy.png()`): not implemented
- SVG export (`cy.svg()`): not implemented

Only `.fkg-session.json` file download exists.

---

### P1-03: Raw Error Code Strings in Resolvers
**Files:** `api/graphql_schema.py` lines 619, 683, 687, 889
**Impact:** Inconsistent error handling after Gap 3 remediation

| Line | Code | Should Be |
|---|---|---|
| 619 | `"NOT_FOUND"` | `GraphQLErrorCode.NOT_FOUND.value` |
| 683 | `"NOT_FOUND"` | `GraphQLErrorCode.NOT_FOUND.value` |
| 687 | `"INVALID_ARGUMENT"` | `GraphQLErrorCode.INVALID_ARGUMENT.value` |
| 889 | `"NOT_FOUND"` | `GraphQLErrorCode.NOT_FOUND.value` |

---

### P1-04: PathStatus Mismatch — Frontend vs Backend
**Files:** `frontend/src/interfaces/models.ts:209`, `domain/models.py`

Frontend defines: `'FOUND' | 'SUCCESS' | 'NO_PATH' | 'TIMEOUT' | 'BUDGET_EXHAUSTED'`
Backend enum has: `SUCCESS`, `NO_PATH`, `TIMEOUT`, `BUDGET_EXHAUSTED`

- `FOUND` does not exist on the backend
- `CANCELLED` and `UNSUPPORTED_SEMANTIC_CONSTRUCT` are required by GQ-110 but missing on both sides
- PathBuilder UI does not handle `CANCELLED` or `UNSUPPORTED` outcomes

---

### P1-05: E2E Tests Omitted from CI
**Files:** `.github/workflows/ci.yml`

- `npm run test:e2e` / `npx playwright test` never runs in CI
- Playwright browser binaries never installed in CI
- No Playwright report artifacts collected

---

### P1-06: ESLint Omitted from CI
**Files:** `.github/workflows/ci.yml`

Frontend CI only runs `npm test` and `npm run build`. `npm run lint` is completely absent.

---

### P1-07: TypeScript Does Not Type-Check E2E Tests
**Files:** `frontend/tsconfig.json`, `frontend/tsconfig.app.json`

Neither `playwright.config.ts` nor `frontend/e2e/**/*.ts` are included in any tsconfig. `tsc -b` completely ignores them. No `tsconfig.e2e.json` exists.

---

### P1-08: Non-Deterministic Pagination in SemanticRepository
**Files:** `adapters/oxigraph/semantic_repository.py` lines 184-201

`_list_classes` and `_list_properties` collect nodes into a Python `set`, then slice with `list(nodes)[offset:offset+limit]`. Sets have non-deterministic iteration order, producing random orders and duplicate/skipped items across paginated calls.

---

### P1-09: Incomplete Class and Property Discovery
**Files:** `adapters/oxigraph/semantic_repository.py`

- `_list_classes` only queries `owl:Class`, missing `rdfs:Class`
- `_list_properties` only queries `owl:ObjectProperty` and `owl:DatatypeProperty`, missing `rdf:Property` and `owl:AnnotationProperty`

---

### P1-10: `get_build_status` Returns Mostly Hardcoded Values
**Files:** `api/graphql_schema.py:910-960`

The store manifest (`store-manifest.json`) never writes `consistency`, `validation_summary`, `unsatisfiable_classes`, `unsupported_constructs`, or `validation_findings`. The resolver fabricates these:
- `status`: always `"ready"`
- `consistency`: `"consistent"` if inferred > 0, else `"unknown"`
- `validation_summary`: `"Passed"` if consistent
- `unsatisfiable_classes`, `findings`: always `[]`

---

### P1-11: Unbounded SPARQL in `_search`
**Files:** `adapters/oxigraph/repository.py:252-280`

SPARQL query has **no LIMIT or OFFSET**. Fetches every matching quad across the entire database, builds entities in memory, then slices with Python `[offset:offset+limit]`. Critical memory/performance issue on large ontologies.

---

### P1-12: `get_overview` SPARQL Cartesian Explosion
**Files:** `api/graphql_schema.py:963-1038`, `adapters/oxigraph/semantic_repository.py:219-244`

`get_inter_class_edges` runs unconstrained 3-way SPARQL join `?s ?p ?o . ?s a ?sc . ?o a ?tc . LIMIT 1000` without passing `class_iris` as VALUES into the query. Filters in Python after fetching. On large ontologies, this produces a Cartesian explosion, and if the top 1000 triples aren't between the target classes, returns zero edges.

---

## P2 — Moderate

### P2-01: Unconsumed Backend Queries
**Files:** `api/graphql_schema.py`, `frontend/src/api/graph.ts`

| Backend Query | Line | Frontend Function |
|---|---|---|
| `get_entity(id)` | 623 | ❌ No frontend consumer |
| `get_neighbors(id)` | 644 | ❌ No frontend consumer |
| `get_relationships(id)` | 657 | ❌ No frontend consumer |

---

### P2-02: CommandPalette Missing Actions
**Files:** `frontend/src/navigation/CommandPalette.tsx`
**Requirements:** SD-006

Missing: filter toggles (direction, inference), view mode switching (canvas/overview/table), "Why?" explanation command, data export commands.

---

### P2-03: Deep Link Incomplete Hydration
**Files:** `frontend/src/session/deepLinks.ts`

- Only reads URL hash (`#entities=...`), ignores standard query params (`?entities=...`)
- Creates dummy entities with label from IRI splitting and empty relationships, without triggering server retrieval
- Parsed `build` and `profile` are completely ignored (no compatibility check)

---

### P2-04: CSS Accessibility Failures
**Files:** Multiple CSS files

| Issue | File | Details |
|---|---|---|
| Missing `:focus-visible` | `App.css` | `.icon-actions button`, `.nav-tab-btn`, `.layout-select` (explicitly `outline: none`) |
| Missing `:focus-visible` | `InspectorPanel.css` | `.inspector-tab-btn` |
| Sub-44px touch targets | `App.css:146` | `.icon-actions button` is 34x34px |
| Sub-44px touch targets | `App.css:347` | `.direction-control button` is 30px |
| Low contrast | `App.css:273` | `.empty-copy` #728780 on #fafcf8 (~4.1:1, fails 4.5:1 AA) |
| Color-only indicator | `InspectorPanel.css:46` | `.tab-smart-dot` is 6px color-only dot |

---

### P2-05: 10 of 16 Error Codes Are Dead
**Files:** `services/exceptions.py`

| Dead Code | Never Referenced |
|---|---|
| `INVALID_CURSOR` | Traversal uses `INVALID_ARGUMENT` |
| `CANCELLED` | Nowhere |
| `STORE_NOT_READY` | Uses `INTERNAL_ERROR` |
| `ONTOLOGY_INCONSISTENT` | Nowhere |
| `REASONER_UNAVAILABLE` | Nowhere |
| `EXPLANATION_UNAVAILABLE` | `get_explanation` returns object instead |
| `UNSUPPORTED_SEMANTIC_CONSTRUCT` | Nowhere |
| `BACKEND_UNAVAILABLE` | Uses `INTERNAL_ERROR` |
| `INVALID_PREDICATE` | Uses `INVALID_ARGUMENT` |
| `QUERY_TOO_COMPLEX` | Security uses `BUDGET_EXHAUSTED` |

---

### P2-06: Expansion Query Hardcoded Limits
**Files:** `frontend/src/api/graph.ts:141-142`

`expansionQuery` hardcodes `node_limit: 50, edge_limit: 100` in the GraphQL document instead of using `profile.limits.max_nodes` / `max_edges`.

---

### P2-07: Entity Comparison Limited to 2 Entities
**Files:** `frontend/src/exploration/EntityComparison.tsx`
**Requirements:** UW-005

UI only supports binary 2-entity diff. Requirement states "pin at least two resources." Also missing annotation comparison.

---

### P2-08: Schema Registration Incomplete
**Files:** `api/graphql_schema.py:1065-1093`

Missing from `strawberry.Schema(types=[...])`: `Entity`, `ActiveProfile`, `OntologyProfileMetadata`, `PrefixEntry`, `SemanticCategory`, `PredicateInfo`, `ProfileLimits`, `LanguageInfo`, `GraphPageInfo`, `ExplanationResult`, `TraversalDirectionValue`.

While Strawberry may auto-discover some via return types, explicit registration is required for interface types.

---

### P2-09: Hierarchy All-Ancestors/Descendants Stubs
**Files:** `adapters/oxigraph/semantic_repository.py:135-137`

```python
all_ancestors=tuple(parents),  # simplified for now
all_descendants=tuple(children),  # simplified for now
```

Transitive closure of class hierarchy is completely unimplemented. `all_ancestors` only returns direct parents, `all_descendants` only returns direct children.

---

### P2-10: Empty Resource Metadata
**Files:** `adapters/oxigraph/semantic_repository.py`

`_get_resource_metadata` hardcodes `descriptions=(), aliases=(), annotations=(), source_graphs=(), build_id=None`. The Resource Inspector shows empty panels for these fields.

---

### P2-11: Security Extension Uses Wrong Error Code
**Files:** `api/security.py:103`

Field complexity limit uses `GraphQLErrorCode.BUDGET_EXHAUSTED.value` instead of `GraphQLErrorCode.QUERY_TOO_COMPLEX.value`.

---

### P2-12: Unprotected Resolvers
**Files:** `api/graphql_schema.py`

| Resolver | Issue |
|---|---|
| `get_active_profile` (line 772) | No try/except — exceptions bubble unhandled |
| `get_build_status` (line 910) | No GraphServiceError handling, file I/O errors leak |
| `get_explanation` (line 758) | No authentication check |
| `get_overview`, `get_class_instances` | Call `_semantic_repository()` directly — Oxigraph exceptions not wrapped |

---

### P2-13: axe-core Only Checks Critical Violations
**Files:** `frontend/e2e/accessibility.spec.ts`

Test only asserts `violations.filter(v => v.impact === 'critical')`, ignoring serious/moderate/minor. Report claims "0 serious and moderate violations" without evidence.

---

### P2-14: Search Pagination Uses OFFSET (Not Cursor)
**Files:** `api/graphql_schema.py:551`, `frontend/src/api/graph.ts`
**Requirements:** SD-004

Uses `limit/offset` pagination, violating the explicit cursor pagination mandate in the requirements.

---

### P2-15: `get_class_instances` Returns Hardcoded Kind
**Files:** `api/graphql_schema.py:1057`

All instances returned with `kind="NAMED_INDIVIDUAL"`, losing the actual domain class name (e.g. `Recipe`, `Wine`).

---

## P3 — Minor

### P3-01: Deprecated Methods Without Resolvers
`get_wines_by_region()` and `get_wines_by_grape()` in `GraphService` have no GraphQL exposure.

### P3-02: Tests Test Deprecated Functionality
`test_graph_service.py` tests deprecated `get_wine()`, `get_wines_by_region()`, `get_wines_by_grape()`.

### P3-03: `readiness` Endpoint Missing UTF-8 Encoding
`main.py` lines 37, 112, 123: `.read_text()` without `encoding="utf-8"` fails on Windows CP1252 locale.

### P3-04: Missing `window.onbeforeunload` Handler
Auto-save is debounced at 2000ms. Closing tab within 2s silently loses state.

### P3-05: No Root `package.json`
No workspace-level package.json to orchestrate backend + frontend + E2E scripts.

### P3-06: TODO/FIXME Comments Remaining
- `semantic_repository.py:135`: `# simplified for now`
- `semantic_repository.py:137`: `# simplified for now`
- `graphql_schema.py:763`: `"""Stub: explanation service not yet implemented."""`

### P3-07: `search_entities` Hardcodes Label Predicate
`repository.py:200`: SPARQL hardcodes `rdfs:label`, ignoring `skos:prefLabel` and other profile-configured label predicates.

### P3-08: `search_entities` Premature Truncation
SPARQL uses `LIMIT N`, but Python discards `UNKNOWN_KIND` entities. Returns fewer than requested.

### P3-09: Main Bundle Size Growing (998KB)
Main chunk exceeds 500KB warning. Needs code-splitting beyond cosmos.gl.

### P3-10: Traversal Limit Break Scope
`repository.py:399`: `break` is outside the inner quads loop, allowing over-fetching before breaking.

### P3-11: `GraphRetrievalService` (GraphDB) Missing 4 Methods
GraphDB adapter does not implement `search`, `get_expansion_preview`, `find_shortest_path`, `compare_entities` — making it incompatible with current resolver set.

---

## Requirement Traceability Matrix (Condensed)

### Fully Implemented (24)
UW-007, SD-005, GE-001, GE-002, GE-005, GE-007, GE-008, GE-009, GE-010, GE-012, RC-001, RC-006, RC-007, RC-008, RC-009, RC-010, AX-002, AX-004, AX-005, NF-001, NF-003, NF-004, NF-008, AC-106

### Partially Implemented (34)
UW-001, UW-002, UW-003, UW-004 (missing constraints), UW-005, UW-006, UW-008 (missing exports), SD-001, SD-002, SD-003, SD-006, GE-003, GE-004, GE-006, GE-011, GE-013, SE-001, SE-003, RC-002, RC-003, RC-004, AX-001, AX-003, AX-006, GQ-109, GQ-111, GQ-112, GQ-113, GQ-114, NF-005, TC-010, AC-105, AC-107, AC-113

### Incorrect / Broken (11)
SD-004 (offset not cursor), AX-007 (dead language), RC-005 (drill-down annihilation), GQ-110 (missing statuses), AC-108 (missing statuses), AC-110 (drill-down broken), UW-004 (path missing params), P0-02 evidence, P0-03 evidence, P0-04 evidence, P0-06 (__typename)

### Missing Entirely (4)
SE-004 (CSV/GraphML export), SE-005 (PNG/SVG export), TC-008 (real E2E workflows), TC-011 (scale/perf tests in CI)

---

## Backend Test Coverage Gaps

### SemanticRepository — 0% Test Coverage

| Method | Tests |
|---|---|
| `get_resource_metadata` | ❌ Zero tests |
| `get_class_info` | ❌ Zero tests |
| `get_property_info` | ❌ Zero tests |
| `list_classes` | ❌ Zero tests |
| `list_properties` | ❌ Zero tests |
| `get_class_instances` | ❌ Zero tests |
| `get_inter_class_edges` | ❌ Zero tests |

### GraphQL Resolvers — Critical Gaps

| Resolver | Integration Test |
|---|---|
| `search` | ❌ Zero tests |
| `get_neighbors` | ❌ Zero tests |
| `get_expansion_preview` | ❌ Zero tests |
| `compare` | ❌ Zero tests |
| `get_overview` | ⚠️ Minimal (only asserts it runs) |
| `get_class_instances` | ⚠️ Minimal |

---

> [!IMPORTANT]
> This document is the baseline for the gap-remediation sprint. No implementation plan, agent context updates, or fixes have been applied yet — only analysis.
