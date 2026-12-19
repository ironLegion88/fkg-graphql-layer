# Project Status — 2026-11-21

- **Branch:** `sprint-2/cytoscape`
- **Head Commit:** `4fb5516` — `test: merge Batch 2H E2E testing, accessibility audits, and performance evidence` (2026-10-01)
- **Previous Status Document:** `project-status-2026-09-14.md`
- **Type of document:** Code-grounded audit. Nothing was fixed. The only change to the repository is this file.
- **Question answered:** Is Sprint 2 done (as `docs/sprint-2-completion-report.md` says) or not (as the untracked `docs/sprint2-gap-analysis.md` says)?

---

## 0. Verdict

**Sprint 2 is not done, and the gap analysis is much closer to the truth than the completion report.** Of the 11 Sprint 2 exit gates, none is proven by the evidence the completion report cites, because every browser test runs against a mocked network. Tested against the real backend, four gates fail outright (bounded exploration, the "Why?" explanation, overview drill-down, and the 500/1000 visible budget), four are partial, two are unproven, and one holds in a minimal sense.

**The gap analysis is itself incomplete and partly wrong.** This audit confirms 37 of its 46 findings and finds 7 partly true and 2 wrong. It also rates as "fully implemented" several things that are broken (for example the consistency panel and multi-hop traversal), and it does not look at Sprint 1 at all.

**Sprint 1's exit is also not sound.** No build using the OWL 2 DL reasoner (HermiT) can complete, the consistency gate does not exist on the reasoning profiles that do build, and there is no authentication. These were all reported as passed on 2026-09-14.

The next step is therefore a remediation pass, not Sprint 3. Section 9 recommends what to fix first and lists what needs deciding.

### How to read the evidence labels

Every finding carries one of these labels.

| Label | Meaning |
|---|---|
| **[E]** | Executed during this audit; the behaviour was observed directly. |
| **[R]** | Read in the implementing code, end to end, but not run. |
| **[S]** | Executed in a secondary check. The code that produces the behaviour was re-read but not re-run. |
| **[N]** | Not verified. |

Requirement IDs such as `GE-006` come from `docs/ontology-graph-explorer-requirements.md`. A "batch" is a unit of sprint work: Sprint 1 had batches 1A–1H, Sprint 2 had Phase 0 (batches 0A–0D, backend gap remediation) and Phase 1 (batches 2A–2H, the application). "AC" requirements are acceptance criteria and double as exit gates.

---

## 1. Measured Baseline

All commands were run on 2026-11-21 on this machine (Windows 11, Python 3.14.6, Node 22.14.0, Java 21.0.6). CI uses Python 3.12 and Node 20, so this is not the CI environment.

| Check | Command | Result | Basis |
|---|---|---|---|
| Backend tests | `.venv\Scripts\python.exe -m pytest` | **146 passed**, 9 warnings, 9.3 s | [E] |
| Backend lint | `ruff check .` | All checks passed | [E] |
| Backend format | `ruff format --check .` | 62 of 110 files would be reformatted. Not a project gate; recorded for information. | [E] |
| Frontend unit tests | `npx vitest run` | **142 passed** in 18 files, 5.8 s | [E] |
| Frontend lint | `npx eslint .` | 0 errors, **3 warnings** (`frontend/src/App.tsx:197,205,218`, rule `react-hooks/set-state-in-effect`). The rule was downgraded from error to warning in `frontend/eslint.config.js:22` by commit `b0794c2`. | [E] |
| Frontend build | `npm run build` | Passes in 13.8 s. Main chunk 997.72 kB (over the 500 kB warning). cosmos.gl is in separate chunks. | [E] |
| Playwright | `npx playwright test` | **32 passed** in 57.9 s. Every spec mocks the GraphQL endpoint; no backend is started. | [E] |
| Backend, live | `uvicorn main:app` on the local store | Starts and serves. The local store is the **Wine** ontology: build `ca3f45ba12d4e1892790`, 3,648 quads (1,839 asserted, 870 imported, 791 inferred, 148 labels). | [E] |
| Food fixture, live | `ingestion.build_store` into a scratch directory, then `uvicorn` | `fixtures/food_ontology.owl` builds to 16,263 triples with 0 inferred, and the API and UI run against it. No test or script in the repo does this. | [E] |
| Remote CI and pull requests | `gh` | Not checked: the CLI returns 401. | [N] |

Notes on the baseline:

- The completion report's "320 automated tests" is 146 + 142 + 32. Its table lists "axe-core audits (3)" and "memory benchmarks (1)" as separate rows, but those four tests are already inside the 32 Playwright tests.
- The passing counts match the completion report. The problem is not that tests fail; it is what the tests check (section 5).
- The working tree contains an untracked, gitignored `api.ps1` that holds a credential in plain text. It has never been committed on any branch [E: `git log --all -- api.ps1` is empty]. Whether the credential is live was not tested.

---

## 2. Gaps Grouped by Root Cause

Each cause below is one underlying defect in the code. The symptoms listed under it are the same defect seen from different places, and should be counted once. Severity is a judgement: **Critical** means a primary workflow gives wrong results or a claimed gate is false; **High** means a required capability is missing or misleading; **Medium** and **Low** follow from there.

### C1. Graph state is written from stale render-time snapshots, with no request sequencing — Critical

**Mechanism.** `applyExpansion` in `frontend/src/App.tsx:389-407` computes the new graph from the `graph` variable captured when the handler was created, then calls `setGraph(result.graph)`. It is reached after an `await` from `inspectEntity` (`App.tsx:438`) and `performExpansion` (`App.tsx:461`). Multi-hop traversal does the same with a local accumulator seeded from `graph` at `App.tsx:556` and written at `App.tsx:619`. No request carries an abort signal (`frontend/src/api/graph.ts` never passes one) and there is no latest-request guard. Of the 16 `setGraph` calls in `App.tsx`, 3 use a functional updater (`:433`, `:1454`, `:1458`); 7 derive from the captured `graph` (`:392`, `:619`, `:766`, `:788`, `:801`, `:816`, `:889`), two of them after an await.

**What it produces.**

| Symptom | Observed | Basis |
|---|---|---|
| Overview drill-down is overwritten every time. `handleDrillDownToClass` (`App.tsx:697-739`) loads up to 50 instances, then calls `inspectEntity`, whose merge uses the graph from before the drill-down. | Drilling into `Winery` showed 43 nodes for about 250 ms, then collapsed to 3 nodes and 1 edge while the breadcrumb still read "Class: Winery (43 instances)". With an existing graph, the old graph came back with one instance added. | [E] |
| Two selections in quick succession lose one. | With the first response delayed, the final graph held only the first entity's neighbourhood; the entity shown as selected in the inspector was not on the canvas. | [E] |
| Selecting an entity and pressing Undo removes the selected entity itself. The stale snapshot does not contain the entity, so the expansion record counts it as "added". | 3 nodes after select, 0 nodes after one Undo. | [E] |
| A late response re-installs a graph the user has since reset, undone or edited. | Not run; follows from the same lines. | [R] |

**Affected requirements.** GE-005 (expand and collapse), RC-005 (drill-down), AC-110 (supported renderers and drill-down), AC-105 (bounded exploration), GE-002.

**Shared with.** C2 (the same call sites), C10 (session restore writes the graph directly).

### C2. The visible-graph budget and the undo history are enforced in one function that several write paths skip — Critical

**Mechanism.** The 500-node / 1,000-edge limit (requirement RC-002) lives only in `mergeExpansion` and `addStandaloneEntity` (`frontend/src/graph/state.ts:57-139`). Four paths write the graph without calling either: the deep-link loader (`App.tsx:232`), startup auto-restore (`App.tsx:245`), session restore (`App.tsx:667`) and path highlighting (`App.tsx:889`). The same paths, plus drill-down (`App.tsx:716,728`) and node removal (`App.tsx:816,1454`), do not record or clear undo history.

**What it produces.**

| Symptom | Observed | Basis |
|---|---|---|
| A link with 600 entity IRIs puts 600 nodes on the canvas. | "600 nodes", notice "Loaded 600 entities from shared link." The IRIs did not exist; nothing checked them. | [E] |
| A saved session with 703 entities and a different build ID is restored silently at startup. | "Restored active session (703 nodes)." | [E] |
| Undo after a restore, drill-down or path highlight applies old records to an unrelated graph. | Not run. `handleRestoreSession` (`App.tsx:666-687`) never touches `undoRedoStack`. | [R] |
| Removing a node cannot be undone and leaves its ID in the pinned list. | Not run. | [R] |

**Affected requirements.** RC-002, AC-105, NF-005 (browser memory), the "500/1000 budget" exit gate, GE-005.

### C3. Expansion never reaches page two or hop two — Critical

**Mechanism.** Three separate pieces of control flow each stop at the first page.

1. **"Load more" is dead.** `expandSelected` (`App.tsx:470-511`) sends the stored cursor only when the preview count is under 10. A node that has a cursor has more than 50 neighbours, so it always opens the preview dialog, and the dialog's confirm handler passes `null` as the cursor (`App.tsx:524-530`).
2. **Multi-hop builds its next frontier from newly added nodes only** (`App.tsx:612-617`). Selecting an entity already loads its first page (`App.tsx:429-443`), so hop 1 adds nothing and the traversal ends.
3. **The server has no multi-hop.** `max_depth` is range-checked in `services/graph_service.py:171` and never used by `adapters/oxigraph/repository.py:404-419`. The Wine profile caps it at 1.

**What it produces.**

| Symptom | Observed | Basis |
|---|---|---|
| Only the first 50 neighbours of any node are reachable. | On the Food fixture, "Festival Meal" has 67 recipes. The button read "Load more" and the notice said more were available; two attempts each sent `ExpandGraph(cursor=null)` and the graph stayed at 68 nodes. | [E] |
| Multi-hop with depth 2 does nothing in the normal flow. | From "Napa Region": one request, graph unchanged at 10 nodes / 9 edges, no notice. | [E] |
| `max_depth: 2` is rejected on Wine ("max_depth must be between 1 and 1"). | | [E] |
| Where a profile allows depth 2, depth 2 returns the same result as depth 1. | | [S] |

**Also in this group [R].** The preview dialog collapses the chosen groups to a set of relations plus one direction (`App.tsx:518-522`), and the preview query ignores the active direction, predicate and inferred filters (`frontend/src/api/graph.ts:263-275`).

**Affected requirements.** GE-006 (multi-hop), RC-008 (high-degree resources), GQ-107 (bounded expansion with depth and continuation), UW-002, AC-105.

### C4. The backend returns placeholders where the semantic model promises data — High

**Mechanism.** `adapters/oxigraph/semantic_repository.py` hard-codes most of what the inspector is meant to show.

| Field | Code | Effect | Basis |
|---|---|---|---|
| `semantic_kind` | `:95` always `"NAMED_INDIVIDUAL"` | The class `Wine` and the property `locatedIn` are reported as individuals. | [E] |
| `asserted_types`, `inferred_types` | `:88-97` read types from all graphs into `asserted_types`; `inferred_types=()` | For `BancroftChardonnay` the store holds `Chardonnay` in the asserted graph and `Wine`, `ConsumableThing`, `PotableLiquid` in the inferred graph. The API returns all four as asserted and the inspector labels all four "Asserted Type". | [E] |
| `descriptions`, `aliases`, `annotations`, `source_graphs`, `build_id` | `:98-104` empty or `None` | Never shown. | [E] |
| Class `restrictions`, `annotations` | `:141-142` empty | The store holds 326 `owl:Restriction` nodes; the API returns none for all 137 classes. | [E] |
| `all_ancestors`, `all_descendants` | `:135,137` ("simplified for now") equal the direct lists | | [E] |
| "Direct" parents and children | `:116-117` read `rdfs:subClassOf` from all graphs, including the materialised closure | The class tree nests each class under every ancestor. A sub-audit rebuilt the tree from live data: 137 classes produce 677 tree nodes. | [S] |
| `explanation_handle` | `adapters/oxigraph/repository.py:363` always `None` | No "Why?" handle can ever be issued. | [E] |
| Class instance `kind` | `api/graphql_schema.py:1056` always `"NAMED_INDIVIDUAL"` | Drill-down instances lose their category styling. | [E] |
| Profile predicates | `api/graphql_schema.py:792-799`: `iri=None, label=None, hidden=False` | | [E] |
| Literal (data-property) values | No API field returns them; `TypedValue` is constructed only in a test. | A recipe's calories or preparation time is visible nowhere. | [R] |

**Related.** Selecting a class or property puts a single unconnected node on the canvas, because only the profile's traversable predicates are expanded (`repository.py:325`) [E]. The contextual actions "show parents, children, instances, types, domain/range" (GE-003) do not exist.

**Affected requirements.** SM-001, SM-004 to SM-007 (semantic model), GE-003, GE-009 (inspector), GE-010 and AC-106 (inference distinction) for types, AC-104 (ontology-aware inspection), RS-007, UW-003.

### C5. Status and provenance shown to the user are invented from defaults — High

**Mechanism.** Several places produce reassuring text without any data behind it.

| Where | Code | Observed | Basis |
|---|---|---|---|
| Build consistency | `api/graphql_schema.py:929-930` derives `"consistent"` and `"Passed"` from `inferred_count > 0`; `:949` hard-codes `"ready"`. The build writer (`ingestion/build_store.py:197-220`) never records consistency. | For the Wine build, `get_build_status` says `consistent` / `Passed` while `/health/readiness` says `unknown` / `unknown` for the same build. The panel reads "Ontology is Consistent … No contradictions found … All classes are satisfiable … All OWL 2 constructs in profile are supported." The build used `rdfs-wine-parity`, which checks nothing. | [E] |
| Reasoner identity | `frontend/src/exploration/ExplanationPanel.tsx:229,233,237-240`; `frontend/src/inspector/ProvenancePanel.tsx:133,205,234` | On the only inferred edge reachable in the Wine store, the UI said "Derived by rdfs-wine-parity during ontology classification. Verified consistent." and "Reasoning Engine: Offline HermiT Reasoner (Build Materialized)". HermiT did not run. | [E] |
| Path edges | `find_path` returns no hop direction (`domain/models.py:118-122`). `handleHighlightPath` (`App.tsx:871-887`) draws every hop left to right as `is_inferred: false`. | The API returned `USRegion → CaliforniaRegion → NapaRegion → BancroftChardonnay` with relation `locatedIn` three times. The real triples point the other way. A sub-audit found 368 of 736 hops reversed across all Wine paths. | [E] API, [R] canvas, [S] count |
| Source graph | `ProvenancePanel.tsx:76` defaults a missing source graph to `urn:fkg:graph:asserted`. | | [R] |
| Overview totals | `api/graphql_schema.py:1027-1028` sum over overlapping classes. | `total_instances: 589` and `total_relationships: 2456` on Wine, where each individual is counted once per class it belongs to. | [E] |

**Affected requirements.** UW-007 and GE-012 (consistency), GQ-113, RS-011 (never invent explanation detail), RS-012, RS-014 (distinguish parity builds from OWL 2 DL builds), PG-004 (semantic transparency), SM-008 (canonical direction), AC-106, AC-107.

### C6. The OWL 2 DL reasoning path cannot complete, and nothing downstream of it exists — High

**Mechanism.** `ingestion/reasoning.py:218-223` calls `store.load(..., mime_type="application/n-triples", ...)`. The pinned PyOxigraph (0.5.9) has no such keyword.

| Symptom | Observed | Basis |
|---|---|---|
| A build with `reasoning_profile: hermit` always fails. | A three-class consistent ontology failed with `Build failed: TypeError`; no store was promoted. | [E] |
| The consistency gate exists only on that path (`reasoning.py:203-209`). | `tests/fixtures/inconsistent.rdf` built and was promoted with both `none` and `rdfs-wine-parity`. | [E] |
| No explanation is ever produced. | `explain_inference` (`ingestion/reasoners/hermit_provider.py:35-38`) returns `None` and has no caller. `get_explanation` (`api/graphql_schema.py:757-769`) is a stub with the docstring "Stub: explanation service not yet implemented"; any handle returns the same payload. | [E] |
| A reasoner timeout kills the Python worker but leaves the JVM running (`hermit_provider.py:58-64`). | Two `java.exe` processes survived a 4-second timeout. | [S] |
| The HermiT worker tries to download `owl:imports` targets. | | [S] |
| Any worker failure is reported as "inconsistent" (`hermit_provider.py:67-89`). | | [R] |

No committed manifest uses `hermit`, and no test builds with it. HermiT itself does run: `tests/test_reasoning_providers.py` passes with Java installed [E].

**Affected requirements.** RS-003 to RS-006, RS-010, RS-011, GQ-112, SC-005 (reasoner isolation), NF-007, UW-006, GE-011, and acceptance criteria AC-102 (full reasoning build), AC-103 (inconsistent ontology blocked), AC-107 (Why explanation). These include Sprint 1 exit gates 2, 3 and 4.

### C7. Limits are applied after loading everything, or not at all; deadlines are dropped — High at scale

**Mechanism and locations.**

| Operation | Code | Behaviour | Basis |
|---|---|---|---|
| `search` | `adapters/oxigraph/repository.py:252-280` | The SPARQL has no `LIMIT`. Every match is loaded, then sliced in Python. Pagination is by offset, not cursor. | [R] |
| `list_classes`, `list_properties` | `semantic_repository.py:184-201` | All subjects go into a Python `set`, then `list(nodes)[offset:offset+limit]`. `limit: 1000000` is accepted; `limit: -5` returns 132 of 137 classes. Order is stable within one process and differs between processes. | [E], cross-process [S] |
| `expand_graph` | `repository.py:413-418` | The whole neighbourhood is loaded for every page. | [R] |
| `compare` | `repository.py:493-553` | No bounds at all. | [R] |
| `get_overview` | `semantic_repository.py:219-244`; `graphql_schema.py:971-972` | A store-wide join with `LIMIT 1000` applied after aggregation. Classes are taken from an arbitrary 200, then the top 100. No truncation is reported. | [R] |
| Path deadline | `repository.py:167-168` | `find_shortest_path` accepts `deadline` and does not pass it on. The `TIMEOUT` status is therefore unreachable through the API. Commit `b0e0520` ("enforce timeout budgets during path traversal") added the check inside the function but not the argument. | [R], expired-deadline run [S] |
| Compare and `expand` deadlines | `repository.py:170-171`, `:156-159` | Dropped the same way. | [R] |
| Path search | `repository.py:443-489` | Two index scans per visited node. LS-005 requires batched frontier retrieval. | [R] |

**Measured.** On the 16,263-triple Food fixture the API is fast: search 20–90 ms, one-hop expansion about 20 ms, overview about 140 ms, path 14 ms [E]. The defect does not bite at this size. It will at the sizes the requirements call Tier M (up to 10 million triples).

**Affected requirements.** SD-004, LS-001, LS-003, LS-004, LS-005, GQ-105, GQ-110, RC-004, AC-105, AC-108, AC-109.

### C8. Request-path controls exist as declarations only — High for security, Medium otherwise

| Control | Code | Observed | Basis |
|---|---|---|---|
| Authentication | `api/security.py:34-35` sets `role = "operator"` when none is present; `main.py:57-63` never sets one. | A request with a nonsense `Authorization` header returned data. | [E] |
| Field and depth limits | `api/security.py:81-83` skips a fragment it has already visited. | 40 aliases × 9 inline fields were rejected; the same 400 fields through one fragment were accepted and returned 5.8 MB. | [E] |
| Rate and response-size limits | None. | 200 rapid requests all succeeded. | [E] |
| Stable error codes | `services/exceptions.py:6-22` | Ten of the 16 enum members are never raised. Two codes the requirement names (`TRAVERSAL_LIMIT`, `PATH_BUDGET_EXHAUSTED`) are not in the enum. | [R] |
| Error text | Resolvers catch only `GraphServiceError`. | A malformed IRI returns the raw parser text "Invalid IRI code point ' '" with no code. | [E] |
| Telemetry | Logs `"POST /graphql"`, not the operation name, and derives the error code from HTTP status. | Log lines seen in the server output. | [E] partial, [S] |

**Affected requirements.** SC-001, SC-006, SC-007, GQ-101, GQ-115, GQ-116, OR-004.

### C9. Controls that are rendered but not wired — Medium

| Control | Code | Observed | Basis |
|---|---|---|---|
| Language selector | `App.tsx:102`: `currentLanguage` is read by nothing but the selector itself. Labels come from the environment variable `RDF_LABEL_LANGUAGES` (`repository.py:52-58`). | Changing the language sent no request and changed no label. | [E] |
| Search namespace filter | `frontend/src/navigation/SearchPanel.tsx:87-88,206` compares full IRIs with a prefix such as `vin:`. | Selecting any namespace empties the list. | [R] |
| "Filter by predicate" in the inspector | `App.tsx:1860-1863` adds a property name to the traversal filter. The server rejects names that are not traversable (`graph_service.py:179-183`). | The name has no checkbox and Reset does not clear it, so every later expansion fails with a generic message. Server rejection confirmed. | [R], rejection [E] |
| Canvas selection | No `.select()` call exists in `frontend/src/graph/`; only node taps are handled (`CytoscapeGraph.tsx:254-255`). | Selecting from search or the table does not highlight on the canvas. Edges cannot be selected from the canvas. | [R] |
| Layout re-run | `CytoscapeGraph.tsx:149,240`: the layout effect depends on `selectedId`. | Every selection re-runs the layout and discards dragged positions. | [R] |
| Reduced-motion toggle | `frontend/src/accessibility/ReducedMotion.tsx:35-42` sets a body class; `CytoscapeGraph.tsx:61` reads only the operating-system preference. | The toggle does not affect canvas animation. | [R] |
| "Show instances", "Show subclasses" | `App.tsx:1854-1859` only switch tabs. | | [R] |
| Legend pills | `SemanticLegend.tsx:39`; no handler is passed at `App.tsx:1565-1567`. | | [R] |
| Missing-entity check on restore | `SessionManager.tsx:169` never passes `knownIris`; the check at `sessionCompatibility.ts:90` needs it. | "Partial restore" is unreachable; missing entities are restored as ordinary nodes. | [R] |
| GPU fallback notice | `App.tsx:195-200` can never fire, because the Overview button is hidden when WebGL 2 is absent (`App.tsx:1252`). | | [R] |
| Table "Dir" column | `frontend/src/views/VisibleGraphTable.tsx:473-478` | Always "Out". | [R] |
| Ctrl+K | `App.tsx:343` returns before the `k` branch when focus is in an input. | | [R] |

**Affected requirements.** AX-007 (language), AX-004 (reduced motion), GE-004 (filters), GE-007 (selection synchronisation), SD-002, OP-009, RC-006.

### C10. The URL hash doubles as a state store and overrides the saved session — High

**Mechanism.** The app writes every visible entity IRI into the URL hash 500 ms after any change (`App.tsx:306-331`). On load, the deep-link branch runs first and returns before the localStorage branch (`App.tsx:216-240`). It creates stub nodes from the IRI text with no server request and no edges, and ignores the `build` and `profile` parameters.

| Symptom | Observed | Basis |
|---|---|---|
| An ordinary reload loses the session. | 10 nodes / 9 edges before reload; "10 nodes 0 edges" after, with the notice "Loaded 10 entities from shared link." Auto-save then overwrote the stored session with the edge-less stubs. | [E] |
| "Reset graph" does not clear the hash. | After Reset and reload, the 10 stub nodes came back. | [E] |
| The existing E2E test works around this. | `frontend/e2e/session.spec.ts:39-40` clears the hash before reloading. | [R] |
| The session format lacks predicate filters, expansion history and notes. | Keys actually saved: `version, profile_id, build_id, created_at, updated_at, entities, relationships, selected_id, camera, pinned_nodes, layout_name, direction, include_inferred, node_positions`. | [E] |
| There is no data or image export and no server-side session API. | No export code in `frontend/src`; the schema has no mutation type. | [R], [E] |
| Restored node positions are probably overwritten by the layout that runs 60 ms after any graph change. | | [N] |

**Affected requirements.** SE-001, SE-002, SE-003, SE-004, SE-005, OP-009, UW-008, GQ-114.

### C11. Ontology neutrality is incomplete — Medium

- The GraphQL schema still has `Wine`, `Winery`, `Region` and `Grape` types and maps entity kinds onto them (`api/graphql_schema.py:77-99,494-506`). Food regions come back with `__typename: "Region"`, a deprecated Wine type with no `kind` field [E].
- `get_wine`, and Wine-specific service methods, remain (`graphql_schema.py:611-620`; `services/graph_service.py:65-71,153-168`) [R].
- The default profile is `config/wine-profile.yaml` (`domain/ontology_profile.py:144`) and the only committed build manifest is Wine [R].
- The frontend falls back to `Wine/Winery/Region/Grape` kinds (`SearchPanel.tsx:42-47`) [R].
- Build manifest and runtime profile are two unrelated files, and several profile fields have no consumer (`hidden_predicates`, `sensitive_predicates`, `alternate_label_predicates`, reasoning budgets) [R grep].

**What works.** Swapping ontology by environment variable does work: the Food fixture ran with `ONTOLOGY_PROFILE=fixtures/food_profile.json` and no code change [E], and a secondary check did the same for Pizza [S].

**Affected requirements.** OP-001, OP-003, OP-004, PG-002, AC-101.

### C12. Build and promotion are one step, and rollback breaks after it — Medium

- `build_store` always promotes (`ingestion/build_store.py:113-114`). There is no build-without-promote and no verify step [R].
- The builder's pointer write omits `previous_build_id` (`build_store.py:247-256`), which `lifecycle rollback` needs (`ingestion/lifecycle.py:128-147`). Two builds followed by `rollback` gave "Error: No previous build recorded in current.json." [E]
- `/health/readiness` reads the pointer file, not the open store, and `store_open` is a flag set unconditionally (`main.py:49,98-144`) [R].
- XML entity expansion is not bounded: a 567-byte RDF/XML file produced a 3,000,000-character literal through `safe_parse_rdf` (`ingestion/security.py:53-68`) [E]. External-entity (XXE) attacks are rejected by the parser [S].

**Affected requirements.** OP-006, OR-001, OR-002, OR-005, SC-003, NF-010, AC-114.

### C13. Accessibility was checked only at the "critical" level — Medium

Running axe-core against the real application, at every impact level [E]:

| State | Serious violations | Moderate |
|---|---|---|
| Initial page, 1400 px | `color-contrast` (5 nodes) | `region` (2) |
| Entity expanded | `color-contrast` (16) | `region` (2) |
| Table view | `color-contrast` (24) | `region` (2) |
| Command palette open | `color-contrast` (28), `aria-input-field-name`, `scrollable-region-focusable` | `region` (2) |
| Session manager open | `color-contrast` (21) | `region` (2) |
| Initial page, 375 px | `color-contrast` (2) | — |

Also: two of four modal dialogs have no focus trap (`ExplanationPanel.tsx:70`, `SessionManager.tsx:263`; only `ExpansionPreviewDialog` and `CommandPalette` use `useFocusTrap`) [R]. Canvas nodes are not keyboard reachable [R].

**Affected requirements.** AX-001, AX-003, AX-006, AC-113, TC-010.

### C14. The frontend was built and tested against hand-written mocks, not the schema — Medium

All 16 GraphQL documents in `frontend/src/api/graph.ts` are valid against the real schema [S, and E for those that were run]. The mismatches are in values:

- The backend emits `property_kind: "OBJECT_PROPERTY"`; the UI tests for `'ObjectProperty'` (`frontend/src/navigation/PropertyBrowser.tsx:219`) and the CSS expects `.kind-objectproperty` [R].
- Characteristics arrive as full IRIs and include the kind itself [E].
- Class/property detection in the inspector is a substring test on type IRIs (`frontend/src/inspector/InspectorPanel.tsx:88-97`) because `semantic_kind` is useless (C4) [R].
- The Playwright mock (`frontend/e2e/fixtures/mockApi.ts`) returns fields the schema does not have (`rule_name`, `explanation_text`, `execution_time_ms`) and values the backend never emits (`status: 'FOUND'`, `semantic_kind: 'Class'`, `consistency: 'CONSISTENT'`) [R].

This cause is why C4, C5 and C9 were invisible to the tests.

---

## 3. Requirement-by-Requirement Table

Status values: **Works**, **Partial**, **Broken** (present but gives wrong results or violates a MUST), **Absent**, **Unproven** (no valid measurement exists). "Cause" refers to section 2.

### 3.1 Sprint 2 scope (80 requirement IDs named in `docs/sprint-2-implementation-plan.md`)

**Tally (a judgement-based classification): 7 work, 54 partial, 9 broken, 5 absent, 5 unproven.** The gap analysis counted 24 / 34 / 11 / 4 over 73.

| ID | Requirement in brief | Status | Evidence | Basis | Cause |
|---|---|---|---|---|---|
| UW-001 | Discover an entity by label, alias, IRI, kind, class, namespace | Partial | Label, IRI and kind search work. No alias or class filter; classes and properties are not searchable (`repository.py:234-236`). | [E] | C7, C9 |
| UW-002 | Expand with predicate, provenance and depth filters | Partial | Direction, predicate and include-inferred reach the server. Depth does nothing. | [E] | C3 |
| UW-003 | Browse schema; add schema entities to a diagram | Partial | Tabs work. A selected class lands as one unconnected node. Restrictions are never returned. | [E] | C4 |
| UW-004 | Bounded path with direction, predicate, depth, visited-node constraints | Partial | `find_path` takes only two IDs (`graphql_schema.py:709-714`). Paths are found; hop direction is lost. | [E] | C5, C7 |
| UW-005 | Compare shared and unique features, bounded | Partial | Types, predicates and shared neighbours only; two entities; unbounded. | [E] | C7 |
| UW-006 | Explain an inference | Absent | Stub resolver. | [E] | C6 |
| UW-007 | Investigate consistency | Broken | Status is fabricated. | [E] | C5 |
| UW-008 | Save, restore, deep-link, export | Partial | Manual save, export and import work through the dialog. Reload destroys the session. No data or image export. | [E] | C10 |
| GQ-104 | Generic resource lookup | Partial | `get_resource_metadata` returns IRI, labels, types; the rest is placeholder. | [E] | C4 |
| GQ-105 | Paginated schema browsing | Partial | Lists work; unbounded and unvalidated limits; no class or property search. | [E] | C7 |
| GQ-106 | Predicates and counts from the ontology | Partial | Preview counts are real; only profile-named predicates are traversable. | [E] | C4 |
| GQ-108 | Expansion preview by predicate, direction, kind, provenance | Partial | Groups by predicate and direction only (`repository.py:282-314`). | [E] | — |
| GQ-109 | Path discovery with options | Partial | No client options. | [E] | C7 |
| GQ-110 | Distinguish success, no path, timeout, cancellation, budget, unsupported | Partial | `SUCCESS` and `NO_PATH` observed. `TIMEOUT` unreachable. No `CANCELLED` or unsupported value (`domain/models.py:125-129`). | [E], [R] | C7 |
| GQ-111 | Bounded comparison | Partial | No bound, no annotations. | [E] | C7 |
| GQ-112 | Reasoner explanations by handle | Absent | | [E] | C6 |
| GQ-114 | Session persistence API (SHOULD) | Absent | No mutation type. | [E] | C10 |
| GQ-115 | Stable error codes | Partial | Six codes are ever raised. | [R] | C8 |
| SM-003 | Multilingual labels with a preferred label by policy | Partial | Labels keep language tags. Preferred label is `labels[0]` (`semantic_repository.py:85`). | [R] | C9 |
| SM-005 | Resource metadata | Partial | | [E] | C4 |
| SM-006 | Class model | Partial | Equivalent, disjoint and instance count are real; restrictions, annotations and paged instances are not. | [E] | C4 |
| SM-007 | Property model | Partial | Domain, range and usage are real; kind vocabulary and characteristics are wrong for the UI. | [E] | C4, C14 |
| RS-009 | Asserted/inferred provenance per fact | Partial | Correct on relationships: an asserted and an inferred `adjacentRegion` edge were returned with the right flags and graphs, and `include_inferred: false` removed the inferred one. Not on types. | [E] | C4 |
| SD-001 | Search fields | Partial | `rdfs:label` and full IRI only (`repository.py:258-262`). | [R] | C7 |
| SD-002 | Search filters | Partial | One of seven (semantic kind). Namespace filter broken. | [E], [R] | C9 |
| SD-003 | Result metadata | Partial | ID, label, description, kind. | [E] | — |
| SD-004 | Cursor pagination; limit applied in the query | Broken | Offset pagination; limit applied after loading. | [R] | C7 |
| SD-005 | Separate navigation for classes, properties, individuals | Partial | Tabs exist. Individuals only by search. Tree structure polluted by inferred closure. | [E], [S] | C4 |
| SD-006 | Command palette (SHOULD) | Works | Opens on Ctrl+K and runs commands (Playwright). Ignored when focus is in an input. | [E], [R] | C9 |
| GE-001 | Three-panel workspace | Works | | [E] | — |
| GE-002 | Deliberate, bounded expansion | Partial | Pages are bounded at 50/100. Selecting an entity expands it automatically. | [E] | C3 |
| GE-003 | Contextual expansion actions | Partial | Incoming and outgoing only. Seven of nine listed actions do not exist. | [E] | C4 |
| GE-004 | Filters | Partial | Predicate, direction, inferred. No kind, namespace or source-graph filter. | [R] | C9 |
| GE-005 | Undo, collapse, remove, reset, fit | Partial | All exist. Undo removes the selected entity; remove is not undoable; collapse reaches only the latest record. | [E], [R] | C1, C2 |
| GE-006 | Multi-hop vs one-hop, with truncation state | Broken | | [E] | C3 |
| GE-007 | One canonical selection | Partial | One `selectedId`; the canvas never applies it; relationship selection goes stale. | [R] | C9 |
| GE-008 | Whole-visible-graph table | Works | Lists every relationship with filter, sort and paging. Direction column is constant. | [E], [R] | C9 |
| GE-009 | Semantic inspector | Partial | | [E] | C4 |
| GE-010 | Inference styling with provenance | Partial | Relationships: text and dashed style. Types: inferred shown as asserted. | [E] | C4 |
| GE-011 | "Why?" panel | Partial | The button appears on inferred edges. The panel can only say "unavailable", with an invented reasoner. | [E] | C5, C6 |
| GE-012 | Consistency indicators | Broken | | [E] | C5 |
| GE-013 | Comparison mode | Works | Pin any number, compare two. | [R] | — |
| SE-001 | Renderer-neutral session format | Partial | | [E] | C10 |
| SE-002 | Save and restore (SHOULD) | Partial | | [E] | C10 |
| SE-003 | Deep links (SHOULD) | Partial | Build and profile parsed and ignored; every IRI embedded in the URL. | [E] | C10 |
| OP-009 | Compatibility check on swap; report missing entities | Partial | Version, profile and build warnings in the dialog only. | [R], [E] | C9, C10 |
| RC-001 | Cytoscape for detail, cosmos.gl for overview only | Works | | [R] | — |
| RC-002 | Hard 500/1000 visible budget | Broken | | [E] | C2 |
| RC-003 | Server-produced overview model | Partial | Clusters and aggregate edges, yes. No provenance summary or method field; totals double-count. | [E] | C5, C7 |
| RC-004 | Overview budgets and truncation reporting | Partial | Count caps only; nothing reported. | [R] | C7 |
| RC-005 | Drill-down to a fresh bounded detail query | Broken | The request is issued; its result is overwritten. | [E] | C1 |
| RC-006 | WebGL detection and fallback | Partial | Detection works. No aggregate table; no notice. | [E], [R] | C9 |
| RC-007 | Level of detail | Partial | Edge labels off above 200 edges; nothing for the overview. | [R] | — |
| RC-008 | High-degree resources | Partial | Counts shown; continuation dead. | [E] | C3 |
| RC-009 | Layout must stay cancellable | Partial | No cancel control. | [R] | — |
| RC-010 | Retain the renderer benchmark | Works | The document and benchmark code are present. Numbers not re-run. | [R], [N] | — |
| AX-001 | Keyboard operation | Partial | | [E], [R] | C13 |
| AX-002 | Textual equivalents | Partial | Table and trees; nothing for overview edges. | [R] | — |
| AX-003 | Non-colour semantics | Partial | Good for asserted/inferred; categories differ by colour only. | [R] | C13 |
| AX-004 | Reduced motion | Partial | | [R] | C9 |
| AX-005 | Screen-reader summaries | Partial | A summary component is mounted (`App.tsx:1420`); the component itself was not read. | [S] | — |
| AX-006 | Responsive workflows | Partial | Three-width test passes on mocks; contrast failures at 375 px. | [E] | C13 |
| AX-007 | Language selection | Broken | | [E] | C9 |
| NF-001 | API latency on the Food ontology, Tier M | Unproven | The project's "NF-001" test times a page render against a mock. Indicative figures are in C7. | [E] | — |
| NF-003 | 500-node/1,000-edge detail view in 1 s | Unproven | No test loads more than a handful of nodes. | [R] | — |
| NF-004 | Overview initialises in 1 s | Unproven | Tested with 5 mocked clusters and a 2 s threshold. | [R] | — |
| NF-005 | No unbounded memory growth | Unproven | The test cannot detect growth (section 5). | [E] | C2 |
| NF-008 | Bundle isolation for cosmos.gl | Works | Separate chunks in the build output. | [E] | — |
| TC-008 | Browser tests for the listed workflows | Partial | All mocked. No test for filters, continuation, export or explanation. | [E] | C14 |
| TC-010 | Accessibility testing | Partial | Critical-level axe only. | [E] | C13 |
| TC-011 | Scale and performance tests | Absent | | [R] | — |
| AC-104 | Ontology-aware inspection | Partial | | [E] | C4 |
| AC-105 | Bounded exploration | Broken | Budget bypassed; continuation dead. | [E] | C2, C3 |
| AC-106 | Inference distinction | Partial | | [E] | C4 |
| AC-107 | Why explanation | Absent | | [E] | C6 |
| AC-108 | Path outcomes | Partial | | [E], [R] | C7 |
| AC-109 | Large backend | Unproven | Never tested by the project. Holds at 16,263 triples in this audit's run, which is Tier S. | [E] | C7 |
| AC-110 | Supported renderers and drill-down | Broken | | [E] | C1 |
| AC-111 | GPU fallback | Partial | The app stays usable without WebGL 2. | [E] | C9 |
| AC-113 | Accessibility | Partial | | [E] | C13 |

### 3.2 Sprint 2 exit gates (from `docs/sprint-2-implementation-plan.md` §5)

| Gate | Completion report | Finding | Basis |
|---|---|---|---|
| AC-104 Ontology-aware inspection | MET | Partial. The cited test asserts mock values the backend never returns. | [E] |
| AC-105 Bounded exploration | MET | **Not met.** | [E] |
| AC-106 Inference distinction | MET | Partial: relationships yes, types no. | [E] |
| AC-107 Why explanation | MET | **Not met.** The cited spec contains no explanation test. | [E] |
| AC-108 Path outcomes | MET | Partial: timeout unreachable, no cancellation. | [R] |
| AC-109 Large backend | MET | Unproven. Nothing loaded the Food ontology. | [E] |
| AC-110 Supported renderers | MET | **Not met**: drill-down is broken. | [E] |
| AC-111 GPU fallback | MET | Met in the minimal sense that the app remains usable. | [E] |
| AC-113 Accessibility | MET | Partial: serious axe violations in every state. | [E] |
| 500/1000 budget | MET | **Not met.** | [E] |
| No unbounded memory | MET | Unproven: the measurement is invalid. | [E] |

### 3.3 Sprint 1 scope (requirements marked in `docs/sprint-1-completion-report.md` §3.1)

Rows marked [S] come from secondary checks; the ones marked [E] were re-run.

| ID | Requirement in brief | Status | Evidence | Basis | Cause |
|---|---|---|---|---|---|
| PG-001 | Ontology-aware exploration | Partial | | [E] | C4 |
| PG-002 | Ontology replacement | Works | Food and Pizza served without code changes. Wine types leak into the API. | [E], [S] | C11 |
| PG-003 | Progressive navigation | Partial | | [E] | C3 |
| PG-004 | Semantic transparency | Partial | | [E] | C4, C5 |
| PG-005 | Accessible exploration | Partial | | [E] | C13 |
| PG-006 | Storage independence | Partial | Raw PyOxigraph error text reaches clients. | [E] | C8 |
| AR-101 | GraphQL-only boundary | Works | Only `/graphql`, `/health`, `/health/readiness` are routed (`main.py:86-144`). | [R] | — |
| AR-102 | Service owns validation and budgets | Partial | Resolvers call the semantic repository directly; `get_build_status` reads files (`graphql_schema.py:914-923`). | [R] | — |
| AR-103 | Repository owns SPARQL | Works | Two leaks: `main.py:44`, `graphql_schema.py:979`. | [R] | — |
| AR-104 | Reasoning behind a port | Partial | The port exists; only one method has a production caller. | [S] | C6 |
| AR-105 | Renderer-neutral state | Works | `frontend/src/graph/state.ts:7-10` holds plain records. | [R] | — |
| AR-107 | No request-time reasoning | Works | | [R] | — |
| OP-001 | One versioned source manifest | Partial | Two unrelated files. | [S] | C11 |
| OP-002 | Serialisations | Partial | RDF/XML, Turtle, JSON-LD, N-Triples, N-Quads, TriG parse. No OWL/XML. | [E] pytest | — |
| OP-003 | No hard-coded Wine | Partial | | [E] | C11 |
| OP-005 | Content-addressed builds | Partial | IDs are reproducible. The hash omits reasoner and parser version (`ingestion/manifest.py:107-128`). | [E], [R] | — |
| OP-006 | Candidate build, verify, atomic promote, rollback | Partial | | [E] | C12 |
| OP-007 | Import allowlist | Partial | Enforced on the parser path; checksum optional (`ingestion/imports.py:85`). | [S] | C6 |
| OP-008 | Profile discovery API | Partial | | [E] | C4 |
| RS-001 | Reasoning provider port | Partial | | [S] | C6 |
| RS-002 | Provider selection decision record | Partial | Exists; compares fewer reasoners than required. Not read in full. | [S] | — |
| RS-003 | Bounded offline reasoning job | Partial | Memory flag and wall-clock timeout only. | [R] | C6 |
| RS-004 | Consistency gate before promotion | Broken | | [E] | C6 |
| RS-005 | Classification captured | Broken (HermiT); Works (parity) | 791 inferred triples from the parity profile. | [E] | C6 |
| RS-006 | Property inference captured | Broken (HermiT); Partial (parity) | Parity covers inverse and symmetric. | [E] | C6 |
| RS-009 | Provenance per fact | Partial | | [E] | C4 |
| RS-010 | Explanation artifact | Absent | | [E] | C6 |
| RS-011 | `EXPLANATION_UNAVAILABLE` with capability metadata | Partial | No proof is invented by the server. No code is returned; the UI invents the reasoner. | [E] | C5 |
| SM-001 | Semantic resource kinds | Partial | | [E] | C4 |
| SM-002 | Canonical identity | Partial | Full IRIs work. Blank nodes are filtered out everywhere. | [E], [S] | — |
| SM-003 | Multilingual labels | Partial | | [R] | C9 |
| SM-004 | Typed values | Absent | | [R] | C4 |
| SM-005 to SM-007 | Resource, class, property models | Partial | | [E] | C4 |
| SM-008 | Relationship model | Partial | Predicate IRI, label, inferred flag and source graph are real. No explanation handle; path edges lose direction. | [E] | C4, C5 |
| GQ-101 | Backend neutrality | Partial | | [E] | C8 |
| GQ-103 | Ontology metadata | Partial | | [E] | C4 |
| GQ-107 | Bounded expansion | Partial | Direction, predicate, inferred, limits and cursors work. Cursors are bound to the entity and filters. No depth. | [E] | C3 |
| GQ-108 to GQ-111 | Preview, path, outcomes, comparison | Partial | See 3.1. | [E] | C7 |
| GQ-115 | Stable errors | Partial | | [R] | C8 |
| GQ-116 | Abuse protection | Partial | | [E] | C8 |
| SD-001 | Search fields | Partial | | [R] | C7 |
| SD-004 | Pagination | Broken | | [R] | C7 |
| SC-002 | Path containment | Partial | Traversal is rejected. | [S] | — |
| SC-003 | Parser hardening | Partial | XXE rejected; entity expansion not bounded. | [E], [S] | C12 |
| SC-004 | Import allowlist and logging | Partial | | [S] | — |
| SC-005 | Reasoner isolation | Broken | | [S] | C6 |
| SC-007 | Error disclosure | Partial | | [E] | C8 |
| OR-001 | Lifecycle commands | Partial | | [E] | C12 |
| OR-002 | Readiness | Partial | | [E] | C12 |
| OR-004 | Structured telemetry | Partial | | [E] | C8 |

### 3.4 Sprint 1 exit gates (from `docs/sprint-1-completion-report.md` §3.2)

| Gate | Reported | Finding | Basis |
|---|---|---|---|
| Wine and Pizza build without code changes (AC-101) | PASS | Works in practice. No Pizza or Food build manifest is committed and no test builds either. | [E] Food, [S] Pizza |
| Reasoner passes OWL 2 DL baseline (AC-102) | PASS | **Broken.** A HermiT build cannot complete. | [E] |
| Consistency gate blocks inconsistent builds (AC-103) | PASS | **Broken.** The inconsistent fixture builds and is promoted under both usable profiles. | [E] |
| Explanation fixtures return bounded justifications (AC-107) | PARTIAL | Absent. | [E] |
| All operations bounded, cancellable, authorized | PASS | Partial: no authentication, limits bypassable, deadlines dropped. | [E] |
| Failed builds cannot replace active stores (AC-114) | PASS | Partial: a failed build leaves the pointer alone; rollback fails. | [S], [E] |
| Metadata sufficient for Sprint 2/3 | PASS | Partial. | [E] |
| CI passes all conformance checks | PASS | Locally the configured checks pass. Remote results unknown. | [E], [N] |

---

## 4. Verdicts on the Existing Gap Analysis

`docs/sprint2-gap-analysis.md` is untracked. It is dated 2026-10-04 inside; its file modification time is 2026-11-21 18:04, shortly before this audit began. This audit's findings were formed before reading it.

**Summary: 37 confirmed, 7 partly true, 2 wrong, 0 undetermined.** Several confirmed items are rated more severely there than the code supports; the comments say where. Its two appendix tables are assessed separately below.

### 4.1 P0 items

| Item | Claim | Verdict | Code relied on / comment | Basis |
|---|---|---|---|---|
| P0-01 | Stale-state races in `App.tsx` | **Confirmed** | Cause C1. Correction: 3 of 16 `setGraph` calls are functional, not "1 of ~15". | [E] |
| P0-02 | E2E tests mock the network | **Confirmed** | All 10 specs call `setupMockGraphQL`; `playwright.config.ts:25-30` starts only Vite. | [E] |
| P0-03 | Performance benchmarks are fabricated | **Partly true** | The numbers are real and reproducible: this audit's run gave 467, 78, 258, 460 and 66 ms against the reported 548, 93, 252, 451 and 65. They measure a mocked UI with six entities. Nothing touched the Food ontology, and `16263` is a literal at `mockApi.ts:430`. "Fabricated" overstates it; "mislabelled and irrelevant to the requirement" is accurate. | [E] |
| P0-04 | Memory test is invalid | **Confirmed** | After retaining roughly 150–300 MB of arrays in the page, `performance.memory.usedJSHeapSize` read 35,100,000 before and after. The assertion cannot fail. | [E] |
| P0-05 | Language selector is dead | **Confirmed** | `App.tsx:102,1886-1890`. | [E] |
| P0-06 | `__typename` missing from the class-instances query | **Partly true** | The field is missing (`frontend/src/api/graph.ts:515-523`). The stated impact is overstated: `kind` is selected and styling reads `entity.kind || entity.__typename` (`frontend/src/graph/styling.ts:39,71`). The real effects are the constant `NAMED_INDIVIDUAL` kind and C1. | [R] |
| P0-07 | CURIE resolution never called | **Partly true** | True in code, and `get_class_info("vin:Wine")` returns null [E]. No requirement asks the API to accept compact IRIs and the frontend always sends full IRIs. Not a P0. | [E] |
| P0-08 | Path highlight bypasses the budget | **Confirmed** | `App.tsx:865-898`. A path adds at most five nodes, so this is the mildest of the four bypasses. It misses the three worse ones (C2) and the reversed edges (C5). | [R] |

### 4.2 P1 items

| Item | Claim | Verdict | Comment | Basis |
|---|---|---|---|---|
| P1-01 | Session serialisation incomplete | **Confirmed** | C10. | [E] |
| P1-02 | Data and image exports missing | **Confirmed** | No export code in `frontend/src`. | [R] |
| P1-03 | Raw error-code strings in resolvers | **Confirmed** | `graphql_schema.py:619,683,687,889`. Cosmetic: the strings equal the enum values. P1 overstates it. | [R] |
| P1-04 | PathStatus mismatch | **Confirmed** | The UI handles both `SUCCESS` and `FOUND` (`PathBuilder.tsx:152-153`), so real paths render. | [R] |
| P1-05 | E2E omitted from CI | **Confirmed** | `.github/workflows/ci.yml`. | [R] |
| P1-06 | ESLint omitted from CI | **Confirmed** | | [R] |
| P1-07 | E2E code is not type-checked | **Confirmed** | `tsconfig.app.json:25` includes `src` only. | [R] |
| P1-08 | Non-deterministic pagination | **Partly true** | Order is stable within one process: the same page twice was identical and two pages did not overlap [E]. It differs between processes [S]. | [E], [S] |
| P1-09 | Incomplete class and property discovery | **Confirmed** | `semantic_repository.py:186,195-196`. | [R] |
| P1-10 | `get_build_status` mostly hard-coded | **Confirmed** | C5. | [E] |
| P1-11 | Unbounded SPARQL in `_search` | **Confirmed** | | [R] |
| P1-12 | Overview SPARQL explosion | **Confirmed** | The mechanism is right. It took about 140 ms at 16,263 triples, so it is latent, not current. | [R], [E] |

### 4.3 P2 items

| Item | Claim | Verdict | Comment | Basis |
|---|---|---|---|---|
| P2-01 | Backend queries with no frontend consumer | **Wrong as a gap** | True as a fact. GQ-102 asks for these legacy fields to be kept. | [R] |
| P2-02 | Command palette missing actions | **Partly true** | SD-006 does not enumerate actions. The real defects are the Ctrl+K guard and unbound shortcut hints (C9). | [R] |
| P2-03 | Deep link incomplete hydration | **Confirmed** | C10. | [E] |
| P2-04 | CSS accessibility failures | **Partly true** | Confirmed: 34 px and 30 px targets (`App.css:145-147,346-347`), `outline: none` (`App.css:191`), a colour-only 6 px dot (`InspectorPanel.css:46-52`), and contrast failures in general by axe [E]. Each listed selector's ratio was not checked. | [R], [E] |
| P2-05 | Ten of 16 error codes are dead | **Confirmed** | | [R] |
| P2-06 | Expansion limits hard-coded | **Confirmed** | `graph.ts:141-142`. Whether a fixed page size is a defect is a judgement. | [R] |
| P2-07 | Comparison limited to two entities | **Confirmed** | | [R] |
| P2-08 | Schema registration incomplete | **Wrong** | Every listed type is served; Strawberry discovers types reachable from the query root. | [E] |
| P2-09 | Ancestor/descendant stubs | **Confirmed** | | [E] |
| P2-10 | Empty resource metadata | **Confirmed** | | [E] |
| P2-11 | Wrong error code for field complexity | **Confirmed** | `api/security.py:103`. | [R] |
| P2-12 | Unprotected resolvers | **Partly true** | `get_explanation` has no role check [R], which is moot because no role check is real (C8). Raw error text does leak [E]. | [R], [E] |
| P2-13 | axe checks critical only | **Confirmed** | `accessibility.spec.ts:14,26,40,48`; serious violations exist [E]. | [E] |
| P2-14 | Search uses offset pagination | **Confirmed** | | [R] |
| P2-15 | Hard-coded instance kind | **Confirmed** | | [E] |

### 4.4 P3 items

| Item | Verdict | Comment | Basis |
|---|---|---|---|
| P3-01 Deprecated methods without resolvers | **Confirmed** | `graph_service.py:153-168`; dead code. | [R] |
| P3-02 Tests of deprecated functionality | **Confirmed** | `tests/test_graph_service.py:36,44,101,104`. | [R] |
| P3-03 `read_text()` without encoding | **Confirmed** | `main.py:37,112,123`. Harmless for ASCII JSON. | [R] |
| P3-04 No `beforeunload` handler | **Confirmed** | | [R] |
| P3-05 No root `package.json` | **Confirmed** | A fact, not a defect. | [R] |
| P3-06 Leftover stub comments | **Confirmed** | | [R] |
| P3-07 Search hard-codes `rdfs:label` | **Confirmed** | `repository.py:200,258`. | [R] |
| P3-08 Premature truncation in `search_entities` | **Confirmed** | `repository.py:207,218`. | [R] |
| P3-09 Main bundle 998 kB | **Confirmed** | 997.72 kB. | [E] |
| P3-10 Limit break outside the inner loop | **Confirmed** | `repository.py:399-400`. | [R] |
| P3-11 GraphDB adapter missing four methods | **Confirmed** | `services/graph_retrieval.py` lacks `search`, `get_expansion_preview`, `find_shortest_path`, `compare_entities`. It also misses that two existing methods reject the `deadline` argument. | [R] |

### 4.5 Its appendix tables

- **"SemanticRepository — 0% test coverage … zero tests": wrong.** `tests/test_oxigraph_semantic_repository.py` has two tests on the real repository, and `tests/test_semantic_graphql.py` runs 15 tests through real repositories on an in-memory store [R]. Coverage is thin, not zero.
- **"`search`, `get_expansion_preview` — zero tests": wrong.** Both have tests in `tests/test_semantic_graphql.py` [E, in the pytest output]. `compare` and `get_neighbors` do have none.
- **Its "Fully implemented (24)" list is too generous.** At least these do not hold: UW-007 and GE-012 (contradicted by its own P1-10), NF-001, NF-003 and NF-004 (contradicted by its own P0-03), GE-005, GE-007, GE-009, GE-010, RC-006 to RC-009, AX-002, AX-004, AX-005, SD-005 and AC-106.

### 4.6 Gaps it missed

| # | Gap | Cause | Basis |
|---|---|---|---|
| M1 | Multi-hop traversal is a no-op in the normal flow. | C3 | [E] |
| M2 | "Load more" never loads more. | C3 | [E] |
| M3 | Inferred types are presented as asserted. | C4 | [E] |
| M4 | The consistency panel asserts a result nobody computed (it lists GE-012 as fully implemented). | C5 | [E] |
| M5 | Reasoner identity ("HermiT") is invented in the UI. | C5 | [E] |
| M6 | Path hops are drawn in the wrong direction as asserted facts. | C5 | [E], [R] |
| M7 | A plain reload destroys the saved session; Reset does not clear the URL. | C10 | [E] |
| M8 | Deep links and startup restore bypass the budget and run no compatibility check. | C2, C10 | [E] |
| M9 | Selecting then undoing removes the entity, and the E2E tests assert that as correct (`search-explore.spec.ts:57,73`; `memory-stability.spec.ts:41`). | C1 | [E] |
| M10 | Classes and properties land on the canvas as isolated nodes; most GE-003 actions do not exist. | C4 | [E] |
| M11 | HermiT builds cannot complete; the consistency gate is absent on usable profiles. | C6 | [E] |
| M12 | Path, compare and `expand` deadlines are dropped; `TIMEOUT` is unreachable. | C7 | [R], [S] |
| M13 | No authentication; field limit bypass by fragment; no rate or size limit. | C8 | [E] |
| M14 | Negative and unbounded limits on schema lists. | C7 | [E] |
| M15 | Wine types remain in the public schema and are returned for Food data. | C11 | [E] |
| M16 | Rollback fails after a normal build; builds auto-promote. | C12 | [E] |
| M17 | XML entity expansion is not bounded. | C12 | [E] |
| M18 | Serious axe violations exist in every state; two dialogs lack focus traps. | C13 | [E], [R] |
| M19 | Value-vocabulary drift between backend and UI. | C14 | [R] |
| M20 | Search namespace filter empties results; "filter by predicate" can break all later expansions. | C9 | [R] |
| M21 | Conditional and tautological E2E assertions (section 5). | — | [R] |
| M22 | The backend benchmark script `benchmarks/compare_backends.py` no longer runs (`:62,88` call `GraphService(repository)` without the required profile). | — | [R], [S] |

---

## 5. Evidence Audit

A requirement backed only by a mocked or tautological test is unproven, not met.

### 5.1 Frontend unit tests (vitest, 142 tests)

- `frontend/package.json` has no jsdom, happy-dom or testing-library, and `frontend/vite.config.ts:17-19` sets no test environment. Tests run in Node [R].
- Component tests render to a static string. No effect runs, no query fetches, nothing is clicked, typed or key-pressed. Every `vi.fn()` callback is created and never asserted [S, 13 of 18 files import `react-dom/server`].
- Results are injected through props that production never passes (`initialPathResult`, `initialComparisonResult`) or by seeding the query cache [S].
- Mock data uses the vocabulary the UI expects, not what the backend emits, and includes data the backend never supplies (inferred types, restrictions, a non-null explanation handle) [S].
- **What they do prove:** `frontend/src/graph/state.test.ts` and the session pure-function tests are real unit tests and would fail if those functions broke. The only budget test uses limits of 2 nodes and 1 edge [S].
- **What they cannot prove:** any interaction, any wiring between a control and a query, any `App.tsx` handler.

### 5.2 Playwright (32 tests)

All run against `frontend/e2e/fixtures/mockApi.ts`. Specific defects in the assertions [R]:

| Spec | Problem |
|---|---|
| `overview.spec.ts:44` | Asserts the stats contain the word "nodes", which is true of "0 nodes". This is the drill-down check. |
| `search-explore.spec.ts:97` | Same assertion for multi-hop. |
| `search-explore.spec.ts:57,73`, `memory-stability.spec.ts:41` | Expect "0 nodes" after undo or collapse, which is the C1 defect. |
| `keyboard.spec.ts:51-65` | Looks for a button labelled "Preview..." inside an `if`. The button says "Preview", so the body never runs. |
| `responsive.spec.ts:47-52` | Body inside `if (await drawerCloseBtn.isVisible())`. |
| `path-compare.spec.ts` | Titled for AC-107 (explanation) but never opens the explanation panel. |
| `inspector.spec.ts:103-111` | Asserts "Consistent" and "16,263", both literals from the mock. |
| `accessibility.spec.ts` | Filters to `impact === 'critical'`. |
| `performance.spec.ts` | Labels a page-render timing "NF-001" (an API latency requirement) and a search timing "NF-003" (a 500-node render requirement). |
| `memory-stability.spec.ts` | Cycles undo/redo on four nodes, not expand/collapse. Reads `performance.memory` without `--enable-precise-memory-info`; no forced garbage collection. |

Several specs also cite the wrong requirement ID: "AX-008" for skip links (AX-008 is the Ontodia disclosure) and "AX-007" for mobile layout (AX-007 is language selection).

### 5.3 Backend tests (pytest, 146 tests)

| Area | What the tests prove | What they do not | Basis |
|---|---|---|---|
| Traversal and cursors (`tests/test_traversal.py`) | Real, strong unit tests. | | [S] |
| Oxigraph repository (`tests/test_oxigraph_repository.py`) | Real: direction, relation, limits, inferred edges, cursors. | `search`, preview, path, compare. | [S] |
| Relationship provenance | Four real tests through GraphQL. | One asserts the hard-coded `explanation_handle is None`. | [S] |
| Paths and comparison (`tests/test_paths_comparisons.py`) | Nothing about production code. Both tests run the fake repository's own search (`tests/fakes.py:117-149`); one asserts the type of a constant. | The real `_find_shortest_path` and `_compare_entities` are never executed by any test. | [S], [R] |
| Build status (`tests/test_graphql_schema.py:153-187`) | That a made-up build ID is echoed and status is "ready". | Manifest reading. | [S] |
| Explanation (`test_get_explanation_stub`) | That the stub returns its constants. | | [S] |
| Parser security | Path and size checks are real. | `test_safe_parse_rdf_xxe` (`tests/test_parser_security.py:70-93`) accepts success or failure; the billion-laughs test likewise. `tests/fixtures/billion_laughs.rdf` and `xxe_attack.rdf` are used by no test. | [R] |
| JSON-LD (`tests/test_serialization.py:30-42`) | Nothing: the assertion is inside `except Exception: pass`. | | [R] |
| HermiT (`tests/test_reasoning_providers.py`) | That HermiT runs with Java present. | A build. The inconsistency test asserts only `is_consistent is False`, which any worker crash also produces. | [E], [R] |
| Authorisation (`tests/test_graphql_safety.py:36-51`) | The role check, with the role injected into the context. | No HTTP client can set that value. | [R] |
| Error codes (`tests/test_error_codes.py`) | That the enum has 16 members. | That any of them is emitted. | [S] |
| Lifecycle (`tests/test_store_lifecycle.py`) | Pointer handling on fake build directories. | The builder-then-rollback sequence that fails. | [S] |
| Shared conformance (`tests/shared/`) | That responses contain the keys the query selected. | Fixture values, which disagree with the API (`"ObjectProperty"` vs `"OBJECT_PROPERTY"`). | [S] |

One history item bears on trust: Batch 0A's tests replaced the broken production `_search` method with a test-local copy (fixture `patch_oxigraph_search_projection`, added in `77362b9`, with the docstring "Work around defect in OxigraphGraphRepository._search"). The one-line production fix arrived in Batch 0B (`d9e2356`). Sprint 1 had been declared complete with that method raising an error [E: `git show`].

### 5.4 Benchmarks and reported numbers

| Claim | Assessment | Basis |
|---|---|---|
| Latency figures "against the Indian Food Knowledge Graph dataset" | Measured against mocks. Reproducible, irrelevant. | [E] |
| "Tier M Food ontology" | 16,263 triples is Tier S (up to 100,000) by requirement LS-009. Tier M is up to 10 million. | [R] |
| "Heap growth 0.0%" | An artefact of a quantised counter. | [E] |
| "0 serious, 0 moderate" axe violations (`batch-2h-report.md:82-91`) | False. | [E] |
| `docs/benchmarks/owl-store-parity.md` (July) | Cannot be regenerated; the script is broken. | [R], [S] |
| `docs/benchmarks/renderer-benchmark.md` | Not re-run. | [N] |

---

## 6. Workflow, CI and Branch Findings

### 6.1 What CI enforces

`.github/workflows/ci.yml` is the only workflow [R]. It runs on push and pull request to `main`, `sprint-1/*` and `sprint-2/*`.

- **Runs:** `ruff check .`, `pytest`, `npm ci`, `npm test`, `npm run build`.
- **Does not run:** ESLint, Playwright, any format check, coverage, type checking beyond `tsc -b`, security or dependency scans, schema-compatibility checks, documentation checks, `git diff --check`.
- **Does not trigger** on `batch-*/…` or `feat/…` branches, where all batch work was done, or on a future `sprint-3/…`.
- **The workflow file is not on `main`** [E: `git ls-tree main` has no `.github`]. Nothing runs on `main` today.
- There is no `setup-java` step. The three HermiT tests have no skip marker and need `java` on the runner [R].
- Ruff is unpinned and has no configuration in `pyproject.toml`, so CI uses whatever version and default rules are current [R].
- Requirement OR-007 says CI MUST enforce schema compatibility, security scans and documentation validation. None is configured.

### 6.2 Branches

All figures verified with `git rev-list`, `git merge-base` and `git rev-parse` [E].

- `sprint-2/cytoscape` is 227 commits ahead of `main` and 0 behind (212 commits plus 15 merges). A merge to `main` would be a fast-forward. `main` is at `cec98af` (2026-07-22) and contains no `docs/`, `tests/`, `adapters/`, `ingestion/` or `.github/`.
- **No branch carries work missing from `sprint-2/cytoscape`.** The one commit not reachable from it, `d12a080` on `sprint-1/core-platform`, is a merge whose tree is byte-identical to `fc85613`, which is an ancestor.
- All `batch-2a` … `batch-2h` and `feat/*` branches are fully merged.
- The four underscore-named branches (`secure_imports_parsing`, `paths_comparison_error_codes`, `store_operations_observability`, `frontend_contracts_ci`) are leftovers from `git worktree add`. Each is a strict ancestor of its `feat/*` twin with no commits of its own and no upstream [S].
- Four local worktrees are clean and in sync with their upstreams [S].
- The branch the plan names, `sprint-2/supported-app`, never existed [E].

### 6.3 Workflow as practised

- **One author.** All 227 commits are by `ironLegion88` [E]. Commits fall on ten calendar days between 2026-07-24 and 2026-10-01; none since.
- **Branch per batch off the sprint baseline.** Followed for Sprint 2 Phase 1: each `batch-2x/<slug>` forked from the tip of `sprint-2/cytoscape` and was merged back with `git merge --no-ff`. Phase 0 had no batch branches (27 linear commits on `sprint-2/gap-remediation`). Sprint 1 used `feat/<slug>` branches, partly in parallel [S].
- **Merges are local and immediate.** Every merge was made locally, within seconds to minutes of the batch branch being pushed; batches 2A and 2B were merged before their branch reached the remote. That leaves no room for CI or review on the batch branch [S].
- **Six commits went straight onto the baseline** outside any batch branch [S].
- **Conventional Commits.** 226 of 227 subjects match `type(scope): subject` [E]. Types used: feat 114, docs 35, test 34, fix 15, refactor 11, chore 7, perf 4, ci 2, and one each of merge, build, style, data.
- **One report per batch.** All 20 exist; each Sprint 2 report was added in the tip commit of its batch branch, together with an update to the sprint's context document [S].
- **Sign-off speed.** The Batch 2H report and the Sprint 2 completion report were committed 11 minutes after the last test file (`078c93b` at 14:08:36, `248a7a1` at 14:19:57) and merged three minutes later [E].

### 6.4 Where practice differs from `docs/sprint-2-agent-context.md` §5

| Rule (§5.4, §5.5) | Practice | Basis |
|---|---|---|
| Types limited to `feat, fix, refactor, docs, test, ci, chore` | `perf`, `merge`, `build`, `style`, `data` also used. | [E] |
| Scopes limited to nine names | 38 distinct scopes; in Sprint 2, 27 of 122 commits use an unlisted scope and 14 have none. | [S] |
| Subject ≤ 72 characters | 29 exceed it. | [S] |
| "ONE logical change per commit" | Seven Sprint 2 commits typed `test(...)` also change production code. `2811333` ("add axe-core accessibility audit") changed `ClassTree` from `role="tree"` to `role="region"`; `b0794c2` relaxed the ESLint rule. Batch 1A is one 25-file commit. | [E] for the two named, [S] |
| "`git diff --check` must pass" | 541 whitespace errors in `main...sprint-2/cytoscape`. | [E] |
| "Update agent context after each batch" | Done, but the file contradicts itself: its §7 table lists 2F, 2G and 2H as "Pending" while its header says all are complete. | [E] |
| Branch `sprint-2/supported-app`, merge to `main` on exit (implementation plan §1) | Neither happened. | [E] |

### 6.5 What a new contributor would get wrong

- They would look for `sprint-2/supported-app`; the baseline is `sprint-2/cytoscape`.
- They would expect `main` to hold released work and to run CI. It does neither.
- They would expect a push to a batch branch to run CI.
- They would treat the scope list, the 72-character limit and `git diff --check` as enforced. Nothing enforces them.
- They would assume pull-request review. Practice is a local merge and a direct push.
- They would trust a test's name, or a requirement ID in a test title, as a statement of what it checks.
- They would read "Python 3.12+" (`pyproject.toml` says `>=3.10`) and assume `ruff` comes with `pip install -e .[dev]` (it does not).

---

## 7. Documentation Inaccuracies

Listed so they can be corrected later. "Reality" cites the code or the section above.

### `docs/sprint-2-completion-report.md`

| Line | Claim | Reality | Basis |
|---|---|---|---|
| 5-7 | Sprint 2 complete; all 11 exit-gate criteria passed | Section 3.2. | [E] |
| 7 | "Full accessibility (WCAG 2.1 AA / Section 508)" | Serious violations in every state. | [E] |
| 14 | Phase 0 closed "reasoning materialization (HermiT …)" and "cursor-based pagination" | HermiT builds fail; only `expand_graph` has cursors. | [E] |
| 21 | Batch 2A delivered a "status bar" | None exists. | [S] |
| 25, 60 | Path outcomes `FOUND, NO_PATH, BUDGET_EXHAUSTED, TIMEOUT` | Backend emits `SUCCESS`; `TIMEOUT` unreachable. | [E], [R] |
| 26 | "Partial restore compatibility" | Unreachable. | [R] |
| 34-41 | Rows for axe (3) and memory (1) added to 320 | Already inside the 32. | [E] |
| 57 | AC-105: "multi-hop traversal is strictly capped" | Multi-hop does nothing. | [E] |
| 59 | AC-107 met by `e2e/path-compare.spec.ts` | No such test; backend stub. | [E] |
| 61, 70 | Food ontology "loads and serves"; "Tier M" | Never loaded; Tier S. | [E] |
| 63 | Fallback "with user notification" | Notice unreachable. | [R] |
| 65 | "Hard caps … protect browser" | Bypassed. | [E] |
| 66, 79 | Heap growth 0.0% | Invalid measurement. | [E] |
| 85 | Restrictions "summarized textually in the Property Inspector" | Never returned. | [E] |
| 86 | `scripts/load_ontology.py` | Does not exist. | [E] |
| 87, 93 | Recommends a raw SPARQL editor | Requirement PNG-003 forbids one. | [R] |
| 91-95 | Sprint 3 recommendations | Unrelated to `docs/sprint-3-implementation-plan.md` (Ontodia prototype). | [R] |

### `docs/batch-reports/batch-2h-report.md`

| Line | Claim | Reality | Basis |
|---|---|---|---|
| 5 | "Tier M, 16,263 triples" | Tier S. | [R] |
| 22, 52 | Explanation panel verified | Not tested. | [R] |
| 58 | Budget "verified warning alerts when bounds are approached" in two specs | Neither spec contains such an assertion. | [R] |
| 65 | Benchmarks "against the Indian Food Knowledge Graph dataset" | Mocked. | [E] |
| 82-91 | 0 serious and 0 moderate violations | False. | [E] |
| 111 | Recommends a raw SPARQL console | Forbidden by PNG-003. | [R] |

### Other Sprint 2 batch reports [S unless marked]

| Document | Claim | Reality |
|---|---|---|
| `batch-2a-report.md:13` | Search has namespace filtering | Broken (C9) [R]. |
| `batch-2a-report.md:15,96-97` | Language selector notifies the app | Dead (C9) [E]. |
| `batch-2a-report.md:169-175` | Maps SD-003, SD-005, SD-006 and AX-007 to features | Each ID is assigned to the wrong feature. |
| `batch-2b-report.md:8,27-33` | `get_build_status` returns `is_consistent`, `total_triples`, … "sourced from the manifest" | Those field names do not exist; the values are defaults [E]. |
| `batch-2b-report.md:141-144` | Tests for loading, error and tab switching | Do not exist. |
| `batch-2c-report.md:14` | Icons rendered in node labels | Never drawn. |
| `batch-2c-report.md:40,115` | Mid-flight cancellation by `AbortController` | The signal is never passed to a request [R]. |
| `batch-2d-report.md:15` | Two-way synchronisation with the canvas | C9 [R]. |
| `batch-2d-report.md:147-153,173-177` | Lists table and summary tests | Those tests do not exist. |
| `batch-2e-report.md:13,80` | All four path outcomes | See above. |
| `batch-2e-report.md:70,131` | Test `test_get_explanation_stub_returns_unavailable` | Named `test_get_explanation_stub`. |
| `batch-2f-report.md:5,30,43` | Detects missing IRIs; partial restore | Never checked; unreachable [R]. |
| `batch-2f-report.md:51` | Auto-restores on reload | The URL hash pre-empts it [E]. |
| `batch-2f-report.md:177` | Recording `session_flow_demo_….webp` | No such file. |
| `batch-2g-report.md:44` | Drill-down loads instances into the canvas | Overwritten [E]. |
| `batch-2g-report.md:63-75` | RC-003, RC-004, RC-007, RC-009, NF-004 met | The report redefines each requirement, then marks it met. |

### `docs/sprint-2-agent-context.md`

| Line | Claim | Reality | Basis |
|---|---|---|---|
| 4 vs 9 | "Phase 1 in progress" and "Phase 1 COMPLETE" | Self-contradictory. | [E] |
| 10 | Baseline "created from `sprint-1/core-platform`, with `sprint-2/gap-remediation` merged" | It is a linear continuation of gap-remediation with no merge. | [S] |
| 335 | "Python 3.12+" | `pyproject.toml`: `>=3.10`. | [E] |
| 420-422 | 2F, 2G, 2H "Pending" | Contradicts line 9. | [E] |
| 943 | The stub should return `EXPLANATION_UNAVAILABLE` | It returns data with `available=false`. | [E] |

### `docs/sprint-2-implementation-plan.md`

| Line | Claim | Reality | Basis |
|---|---|---|---|
| 21-22, 194 | Branch `sprint-2/supported-app`; merge to `main` | Never existed; not merged. | [E] |
| 51 | "Session API: GQ-114" | No server session code. | [E] |
| 238 | Consistency data from `store-manifest.json` | Never written there. | [R] |
| 336 | "Tier M scale (~10K–50K triples)" | That range is Tier S. | [R] |

### `docs/sprint-3-implementation-plan.md`

| Line | Claim | Reality | Basis |
|---|---|---|---|
| 20 | "session APIs from Sprint 2 will be finalized" | None exist. | [E] |
| 192-196 | Reuse `frontend/src/session/SessionSchema.ts`, `frontend/src/tests/shared/`, `frontend/src/styles/tokens/` | The first is `sessionSchema.ts`; the other two directories do not exist. | [E] |

### Sprint 1 documents

| Document and line | Claim | Reality | Basis |
|---|---|---|---|
| `sprint-1-completion-report.md:150` | "Zero Wine hardcoding in core" | C11. | [E] |
| `:157,186` | Reasoner subprocess with resource limits | Memory flag and a timeout that leaves the JVM running. | [R], [S] |
| `:158,198` | Consistency gate; AC-103 PASS | C6. | [E] |
| `:159-160,197` | HermiT classification; AC-102 PASS | C6. | [E] |
| `:162,238` | Clients receive `EXPLANATION_UNAVAILABLE` | Code never raised. | [R] |
| `:180` vs `:265-269` | GQ-116 implemented, then alias, rate and size limits listed as missing | Self-contradictory. | [R] |
| `:182` | Search is cursor-paginated | Offset. | [R] |
| `:184` | XXE and billion-laughs defended and tested | Expansion unbounded; the tests cannot fail. | [E], [R] |
| `:290,294,300` | Test counts of 5, 12 and 7 for three files | The files hold 3, 6 and 6. | [S] |
| `sprint-1-agent-context.md:388` | `python -m ingestion.build_store config/rdf-sources.yaml` | The CLI needs `--manifest`. | [S] |
| `project-status-2026-09-14.md` test table | Same counts as above | | [S] |
| `docs/deployment-model.md:34-35` | Sub-second rollback | Rollback fails after a normal build. | [E] |
| `docs/batch-reports/batch-0c-report.md`, `batch-0d-report.md` | All 16 required error codes present | Two required codes are missing. | [R] |

### Top-level files and code comments

| Location | Problem | Basis |
|---|---|---|
| `README.md` | Describes the store migration; says the frontend lets you "search entities, inspect labelled graph edges, and expand relationships"; nothing on Sprint 1 or 2 features, profiles, Food, tests or CI. Says GraphDB remains available for rollback; the adapter lacks four methods the API calls. | [R] |
| `frontend/README.md` | The unmodified Vite template. | [E] |
| `pyproject.toml:8` | "facade for the GraphDB Sample Wines knowledge graph" | [E] |
| `api/graphql_schema.py:1-5` | "Resolvers depend only on `GraphService`" | [R] |
| `frontend/src/App.tsx:132,140` | Cite AX-007 for responsive behaviour (AX-007 is language) | [R] |
| `frontend/src/App.tsx:517` | "never add nodes for rejected predicates" — directions are merged | [R] |
| `frontend/src/session/sessionSchema.ts:33`, `deepLinks.ts:15` | "Satisfies requirements SE-001 and GQ-114", "OP-009 and SE-003" | [R] |
| `ingestion/security.py:58-60` | Says parsing is streamed; the whole file is read first (`:62`) | [R] |

---

## 8. What Could Not Be Verified, and Why

| Item | Why |
|---|---|
| Pull requests, reviews, branch protection, every remote CI run | `gh` returns 401. |
| Whether the remote has moved since 2026-10-01 | The remote was not fetched. |
| Whether CI passes on Ubuntu with Python 3.12 and Node 20 | Not run there. The HermiT tests depend on Java being on the runner. |
| JVM left running after a reasoner timeout; HermiT attempting to download imports | Executed by a secondary check only [S]. The code was read but not re-run, to avoid stray processes and network calls. |
| Expired deadline still returning `SUCCESS` | [S]. The dropped argument at `repository.py:168` was read. |
| Depth-limit bypass by fragment | [S]. The field-count bypass was run directly. |
| Cross-process ordering of `list_classes` | [S]. |
| Class tree showing 677 nodes for 137 classes | [S], from a re-implementation of the tree logic, not the component. |
| Session restore: positions and camera overwritten by the layout; pinned nodes stacking at the origin | Read in a secondary check, including Cytoscape's source. Not observed in a browser. |
| Reversed path edges on the canvas | The API result is executed; the canvas drawing is read only. The browser check failed on an autocomplete timeout and was not retried. |
| NF-001, NF-003, NF-004 on reference hardware at Tier M | No such environment or dataset exists. The timings are single-user, on a 16,263-triple store, on a laptop. |
| Behaviour at millions of triples | Not attempted. The C7 mechanisms are from reading. |
| The GraphDB backend | Read only; no GraphDB server available. |
| `docs/benchmarks/renderer-benchmark.md` numbers | Not re-run. |
| Files not opened in this audit | `frontend/src/accessibility/GraphSummary.tsx`, `frontend/src/views/HierarchyTreeView.tsx`, `frontend/src/exploration/EntityComparison.tsx` (beyond call sites), `core/telemetry.py`, `ingestion/imports.py`, `docs/reasoner-adr.md`, `docs/adr/0001-dual-graph-renderer.md`, the `owl-store-migration-*` documents, most CSS. Statements about them are marked [S]. |
| Documentation inaccuracies marked [S] | Reported by secondary checks against lines that were not all re-read. |
| "Live server" and in-browser verification claimed in batch reports | No artefact exists to check. |
| Whether the key in `api.ps1` is live | Not tested. |
| LGPL review owner and Sprint 3 timebox | Not recorded in the repository. |
| Why owlready2/HermiT reports `tests/fixtures/inconsistent.nt` as consistent | Reported by a secondary check; root cause not investigated. |

---

## 9. Recommended Next Steps

Everything in this section is a recommendation resting on sections 1–8. Judgement calls are marked as such.

### 9.1 Are Sprint 3's entry criteria met?

No. Taking the five criteria in `docs/sprint-3-implementation-plan.md` §4 in turn:

| Criterion | Met? | Why |
|---|---|---|
| Sprint 2 merged and all exit gates passed | No | Not merged to `main`; four gates fail (3.2). |
| Shared packages (selection, session, conformance, GraphQL client) stable | No | They are not packages, the session format is incomplete (C10), selection is not synchronised (C9), and the frontend "conformance" directory does not exist. |
| LGPL review owner identified | Unknown | Not in the repository. |
| Fixed timebox and rejection criteria approved | Unknown | Not in the repository. |
| Wine, Pizza and Food fixtures available | Partly | The files exist. Only Wine has a committed build manifest. |

**Judgement call.** Sprint 3's first batch (3A: upstream audit, build spike, go/no-go decision record) does not depend on Sprint 2's code. It could run alongside remediation without risk. Batches 3B onward build on the GraphQL API and session format, and should wait for C4, C7 and C10.

### 9.2 What to fix first, by root cause

Sizes are rough: **S** is under a day, **M** is a few days, **L** is a week or more. Order reflects dependency and how misleading the current state is.

| Order | Cause | Fix in outline | Size | Depends on | Unblocks |
|---|---|---|---|---|---|
| 0 | — | Rotate the key in `api.ps1`. Not code; do it today. | S | — | — |
| 1 | C5 | Stop inventing status. Return `unknown` unless the build recorded a result; remove the hard-coded reasoner strings; return path hops with direction. | S | — | Truthful UI while the rest is fixed |
| 2 | C1 + C2 | One state-transition function (a reducer) through which every graph write goes. It enforces the budget, maintains history, and ignores responses that are no longer the latest. | M–L | — | Drill-down, undo, budget gate, C3, C10 |
| 3 | C3 | Keep a cursor per entity and filter set; build the multi-hop frontier from neighbours, not from newly added nodes. Decide whether multi-hop belongs on the server (open question 4). | M | 2 | GE-006, RC-008, AC-105 |
| 4 | C4 | Make the semantic repository provenance-aware: real kinds, asserted vs inferred types by graph, restrictions, annotations, descriptions, literal values, true direct vs transitive hierarchy. | M–L | — | AC-104, AC-106, GE-003, GE-009 |
| 5 | C6 | Fix the `Store.load` call (S). Record consistency and unsatisfiable classes in the build manifest and gate promotion on them (M). Then either implement explanations or formally defer them (open question 1). | S–L | — | AC-102, AC-103, AC-107, C5 properly |
| 6 | C7 | Put limits in the queries; cursor pagination for search and lists; pass deadlines through; validate limits. | M | — | SD-004, AC-108, AC-109 |
| 7 | C10 | Stop using the hash as a second state store; load deep links through the server; run the compatibility check on every restore path; complete the session format. | M | 2 | SE-001 to SE-003, OP-009 |
| 8 | C8 | Decide the authentication model (open question 3). Fix the fragment bypass (S). Map all exceptions to stable codes (S). | S–M | — | SC-001, GQ-115, GQ-116 |
| 9 | C9, C14 | Wire or remove each inert control. Language selection needs a backend parameter (M); the rest are small. Align value vocabularies. | M | 4 | AX-007, GE-007, SD-002 |
| 10 | C13 | Fix contrast, name the palette input, add focus traps. | S–M | — | AC-113 |
| 11 | C12 | Separate build from promote; record the previous build in both writers; bound entity expansion. | S | — | OP-006, AC-114 |
| 12 | C11 | Remove the Wine types and `get_wine` after a deprecation note; commit Pizza and Food build manifests. | S–M | — | OP-003, AC-101 |

**Judgement call on ordering.** C5 comes first although it is small, because the application currently tells users an ontology is consistent when nobody checked. That is worse than a missing feature. C1/C2 comes second because five other items depend on it and because it makes the main canvas unreliable.

### 9.3 Tests and benchmarks needed so that "done" can be trusted

| Replaces | With |
|---|---|
| Mock-only Playwright | A second Playwright project that starts the real backend on a store built from a committed fixture, and runs the primary workflows against it. Keep the mocked project for speed, but generate or validate the mock against the schema. |
| Static-markup component tests | A DOM test environment (jsdom with testing-library, or Playwright component tests) so that clicks, typing and effects are exercised. |
| The 2-node budget test | A test per write path (expand, redo, restore, deep link, path, drill-down) that tries to exceed 500/1000. |
| The undo assertions that encode C1 | Assertions on the intended behaviour: selecting then undoing leaves the selected entity. |
| The drill-down and multi-hop "contains 'nodes'" checks | Exact node and edge counts. |
| `performance.memory` | Chrome DevTools Protocol heap metrics with forced garbage collection, over real expand/collapse cycles on a graph near the budget. |
| The mocked "benchmarks" | API latency against a built Food store at a stated tier, with percentiles; and a 500-node / 1,000-edge render timing. Record hardware. |
| Critical-only axe | Fail on serious as well, or record an explicit, reviewed exception list. |
| Fake-repository path and compare tests | Tests on the real repository, including an expired deadline and an exhausted budget. |
| No build-level reasoning test | A HermiT build of a small ontology; an inconsistent ontology that must not be promoted. |
| Role-injection auth tests | Tests through HTTP, once the model is decided. |
| No contract test | A check that every document in `frontend/src/api/graph.ts` and every mock response validates against the schema, including enum-like values. |
| Tests that cannot fail | Remove the `try/except: pass` and "success or error" patterns in `tests/test_serialization.py` and `tests/test_parser_security.py`. |

A rule worth adopting: a requirement ID may appear in a test title only if the test would fail when that requirement is broken.

### 9.4 CI, documents, branches and `main`

- **CI.** Add ESLint and both Playwright projects. Add `setup-java`. Pin ruff and add a `[tool.ruff]` section. Trigger on pull requests to any branch, or widen the branch patterns to `batch-*/**`, `feat/**` and `sprint-*/**`. Decide whether `ruff format` and `git diff --check` are rules; enforce them or delete them from the conventions.
- **Stale documents.** Do not edit history. Add a short banner at the top of `docs/sprint-2-completion-report.md`, `docs/batch-reports/batch-2h-report.md` and `docs/sprint-1-completion-report.md` pointing to this report, and correct the Sprint 3 plan's paths. Rewrite `README.md` and replace `frontend/README.md`. Fix the status table in `docs/sprint-2-agent-context.md`.
- **The untracked gap analysis.** Track it, with a note at the top listing the corrections in section 4 (two wrong items, seven partly true, the coverage appendix). It is a useful record and should not live only on one disk. **Judgement call:** keep it as written plus the note, not rewritten, so that the two audits stay independently readable.
- **Leftover branches.** Delete the four underscore branches and remove their worktrees once you confirm nothing else uses them. Delete or tag the merged `feat/*` and `batch-*` branches. `sprint-1/core-platform` can be left or deleted: its one extra commit has no content of its own.
- **Getting to `main`.** **Judgement call:** merge `sprint-2/cytoscape` into `main` through a pull request *before* remediation, after adding the banners above. Reasons: `main` is four months and 227 commits behind and has no CI file, so nothing protects it; the merge is a fast-forward and ships nothing to users; and remediation then starts from a protected default branch with review history. The alternative, remediating first, keeps the divergence growing. The cost of merging now is that `main` will contain documents that claim completion, which the banners address.

### 9.5 Decisions needed before work starts

1. **Is explanation in scope?** Options: (a) implement real justifications, which may need a different reasoner and a new decision record — large; (b) defer formally with a decision record, return the `EXPLANATION_UNAVAILABLE` code with capability metadata, and remove AC-107 from the Sprint 2 gate — small. The current state is neither.
2. **Is full OWL 2 DL reasoning required now?** Options: (a) repair the HermiT path and make it the default for at least one fixture; (b) accept the parity profile for now, label builds clearly as non-DL (RS-014), and report consistency as unknown.
3. **What is the authentication model?** Options: (a) a public read-only explorer with authenticated operator commands only; (b) authenticated access throughout. The code currently pretends to (b) and implements neither.
4. **Where does multi-hop live?** Options: (a) server-side bounded traversal, which satisfies LS-005 and GQ-107; (b) a corrected client loop, which is quicker but issues one request per node.
5. **Merge to `main` now or after remediation?** See 9.4.
6. **Run Sprint 3 batch 3A in parallel?** See 9.1.
7. **What counts as the Food ontology for performance gates?** The fixture is synthetic, flat (no subclass axioms, no restrictions, no inferred triples) and Tier S. Options: (a) extend the generator to exercise hierarchy and inference and to reach a real Tier M size; (b) wait for the real ontology; (c) restate the gates for Tier S explicitly.
8. **Who verifies "done"?** The history shows implementation, tests, report and merge by one identity within minutes. Options: (a) require green CI on the batch branch plus a second reviewer before merge; (b) require an independent verification pass against the real stack for each exit gate, with its output committed.
