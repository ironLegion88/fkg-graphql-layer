# Architecture and Master-Plan Audit — 2026-12-19

- **Branch:** `main`
- **Head commit:** `0d424d695a80efd6ff813dd49308ddc205aadfdb` (`0d424d6`, PR #10 merged), level with `origin/main`, clean working tree
- **Previous status document:** `docs/project-status-2026-11-21.md`
- **Type of document:** Analysis only. Nothing was fixed and no tracked file was changed.
- **Questions answered:** Is the master plan still the right plan? Where can the architecture be improved?

The status report lists the defects (C1–C14). This audit does not repeat them; it cites their IDs and asks whether the design they sit in, and the plan for fixing them, is right.

---

## 0. Verdict

**The architecture's boundaries are sound and worth keeping. The plan around them needs re-scoping and re-ordering.** GraphQL as the only public boundary, SPARQL confined to adapters, offline content-addressed builds, a read-only embedded store and a single graph reducer in the frontend all hold up under real data. Three things do not:

- **The requirement set is sized for a team and a production deployment the project does not have.** It holds 191 requirement IDs, 154 of them MUST; an estimated 23 of those work today. History shows one contributor working in bursts: 285 commits on 16 active days in five months.
- **The remediation order closes defect IDs rather than fixing what any real use exposes first.** On the 241,805-triple recipe data, search for "recipes" returns every one of the 16,935 entities, because search matches the shared IRI namespace; a label search finds 99. Hub pages and the property list miss NF-001. A reload replaces the graph with edge-less stubs. None of this waits for Tier M.
- **Per-request work is unbounded in ways the drafted slice only partly addresses.** Counts are computed by walking quads in Python, row-heavy queries serialise on the GIL (eight concurrent common-word searches all time out), and work abandoned at the 15 s timeout keeps running for up to about 73 s. Cheap, measured fixes exist and fit the next slice; build-time summaries can wait for an agreed Tier M dataset.

**Top recommendations, in order** (details in the sections named):

1. **Propose a research-prototype scope for decisions 1, 5, 6, 12 and 13** (§2.3, A1): one ADR superseding the Ontodia requirements, a formal deferral of "Why?" justifications, a spec revision for the production-only Definition-of-Done items, and scale gates restated at measured sizes.
2. **Fix search, hub pages and schema counts as bugs that affect any dataset, then make "C4-lite" the next slice** (§2.5, P1). A demo on the recipe data is the natural first target if decisions 6, 11 and 12 point that way.
3. **Make the real-backend browser tests a required check and protect `main`** (§3.6, T1). `main` has no branch protection today.
4. **Stop mirroring the graph into the URL** (§3.5, F2): the minimal C10 step, so a reload no longer destroys the session.
5. **Decisions 1 and 2** (§3.4, R1): no full OWL 2 DL as the default for the recipe builds, which have no axioms to reason over; keep HermiT for axiom-rich ontologies such as Wine; label parity builds non-DL; defer DL justifications, with rule-provenance explanations as the cheap route.
6. **Replace Python-side counting with SPARQL aggregates and cache the overview per build** (§3.1, S2). Measured: property usage counts fall from 1,553 ms to about 110 ms.
7. **Check the deadline in every result loop now; design admission control once the bounds land** (§3.1, S1).
8. **Make "Load more" find continuations from preview confirmations and stop leaving a narrowed filter behind** (§3.5, F1).
9. **Make the build pipeline Tier M-ready when a Tier M dataset is agreed** (§3.3, B1): bulk loading, a verify step, opt-in promotion, one active build resolved at startup.
10. **Split `App.tsx` after slice 3 and before UI polish** (§3.5, F3).

**Decisions needed first:** decision 5 (Ontodia), decisions 1 and 2 (reasoning and "Why?" scope), decision 6 (which data gates performance), and the scope proposal in recommendation 1. Decisions 11 and 13 (paper angle, link with the main FKG repository) shape the roadmap after slice 3. One small new decision: whether `compare` may gain an additive field to report truncated shared neighbours.

**Slice 3:** go ahead, split into three pull requests: CI first, then backend bounds, then frontend controls. Change seven of its items and add five (§6).

---

## 1. Baseline

### 1.1 What was run

All runs on 2026-12-19 on a Windows 11 laptop: Intel i5-1235U (12 logical CPUs, 2 performance and 8 efficiency cores), 15.7 GB RAM with 0.5–2.7 GB free during the runs, Python 3.14.6 with the GIL enabled, Node 26.15.0, Java 21.0.6, pyoxigraph 0.5.9. CI uses Python 3.12 and Node 20, so this is not the CI environment. The raw outputs of these runs (logs and measurement files) are not in the repository.

| Check | Result | Basis |
|---|---|---|
| `pytest` | 170 passed, 9 warnings, 14.7 s | [E] |
| `ruff check .` | All checks passed | [E] |
| `vitest` | 157 passed in 18 files | [E] |
| `eslint .` | 0 errors, 3 warnings, all `react-hooks/set-state-in-effect` in `App.tsx` | [E] |
| `npm run build` | Passes. Main chunk 1,011 kB (298 kB gzip); cosmos.gl in lazy chunks | [E] |
| Playwright `chromium` (mocked API) | 32 passed, 44 s | [E] |
| Playwright `real-backend` (temporary Wine and Food stores) | 16 passed, 53 s | [E] |
| FKG recipe store, built into a scratch directory with `config/fkg-spike-sources.yaml` | 241,805 triples, about 7 s, build ID `2ea6a3eea90a8724000c`, identical to the 2026-12-07 spike build | [S] |
| API latency on that store, sequential, warm, plus two load checks | Tables in §3.1 | [E] |
| Concurrency, timeouts, GIL, scaled stores (×5 = 1.14M, ×10 = 2.27M triples) | Tables in §3.1 | [S] |
| Cheaper alternatives for counts and search totals | §3.1 | [S] |
| Axioms present in the FKG, Wine and Food data | Table in §3.4 | [E] FKG, [S] Wine and Food |
| HermiT on the FKG TBox and on a 500-recipe sample | Consistent, 0 entailments | [S] |
| Requirement IDs | 191 IDs; 190 lines contain MUST | [E] |
| Git history | 285 commits, 2026-07-22 to 2026-12-19, 16 active days | [E] |
| CI history and repository settings | `gh run list`, the failed slice-2 run, branch protection on `main` (none) | [S] |

### 1.2 Evidence labels

| Label | Meaning |
|---|---|
| **[E]** | Executed for this audit; the behaviour was observed directly. |
| **[R]** | Read in the implementing code for this audit. |
| **[S]** | From a supporting check made for this audit, or from a secondary source such as a dated report; the saved output was reviewed but the check was not repeated. |
| **[N]** | Not verified. |

### 1.3 Caveats on the measurements

- Other processes competed for CPU and memory. Repeat runs at ×5 differed by up to 2.2×, and one supporting run was about 2× slower throughout [S]. Absolute latencies are indicative; ratios within one run and growth rates are the evidence.
- Every operation measured today is 2.3–2.6× faster than the same operation measured on 2026-12-07, with the same shape (for example search "Paneer" 516 ms then, 195–219 ms now). The cause was not found [S, E].
- The 10M-triple figures are extrapolations from three measured sizes. No 10M store was built, for lack of disk space.
- The scaled stores replicate the recipe files with rewritten recipe IRIs and share the ingredient, cuisine, diet and course nodes, so hub degree grows linearly with size. This is a stress test of scan- and hub-bound operations, not a representative Tier M ontology: it has the same structure and no more axioms.

### 1.4 What was read, and what was not opened

Read: the documents in scope (requirements, implementation plan, Sprint 3 plan, `docs/next-steps.md`, both ADRs, `docs/deployment-model.md`, the recipe spike report, the status report §0, §2, §3 and §9) and the spec's source document `FKG.in_User_Interface_Platform_Expansion_Updated.md`; every backend module under `api/`, `services/`, `domain/`, `adapters/`, `ingestion/` and `main.py`; `frontend/src/App.tsx`, `graph/state.ts`, `api/graph.ts`, `interfaces/models.ts`, `session/*`, `graph/CytoscapeGraph.tsx`, `graph/ExpansionPreviewDialog.tsx`; the test suites, the Playwright configuration and fixtures, and `.github/workflows/ci.yml`.

Not opened, or only skimmed: `navigation/SearchPanel.tsx`, the inspector components and `views/VisibleGraphTable.tsx` in full (the C9 and C14 entries in the status report were relied on); `docs/project-status-2026-09-*.md`, `docs/owl-store-migration-*.md` and `docs/benchmarks/*.md`; the main FKG repository's code. Each section names its evidence.

---

## 2. The Master Plan

### 2.1 What still holds

- **The architectural principles** (requirements §6 and implementation plan §12): GraphQL as the only public boundary (AR-101), storage behind ports (AR-103), offline builds with a read-only runtime (AR-107, LS-001, LS-002), content-addressed builds (OP-005), provenance by named graph (RS-009), and bounded views independent of store size (LS-003, LS-010, RC-002). The code honours them [R].
- **ADR 0001's renderer roles:** Cytoscape for bounded detail, an overview kept out of the main bundle (NF-008 met [E]), and the relationship table as the accessible equivalent.
- **The non-goals PNG-002 to PNG-006** (no LLM chat, no public SPARQL, no browser-side reasoning, no authoring, no unbounded rendering).
- **`docs/next-steps.md` as the living plan,** and the rule that a test may cite a requirement ID only if it fails when that requirement is broken.
- **The real-backend Playwright project** as the evidence standard for "done".

### 2.2 The size problem

- **Scope.** 191 requirement IDs: 154 MUST outside the non-goals and acceptance scenarios, 15 SHOULD, 1 MAY [S]. Definition of Done §26 requires every MUST to be implemented or superseded by an approved ADR (item 1, `docs/ontology-graph-explorer-requirements.md:1469`), and separately requires reasoner explanation gates (item 3), corruption recovery (item 7), production-ready authentication and telemetry (item 8) and security and documentation gates in CI (item 9) [R].
- **Status, estimated.** Of the 154 MUST requirements, about 23 work, 96 are partial, 5 are broken (SD-004, GE-006, LS-005, SC-005, AX-007), 25 are absent and 5 are unproven [S]. About 60 of these rows are judgement, carried forward from the 2026-11-21 table and updated for slices 1 and 2.
- **Capacity.** One contributor; 16 active days between 2026-07-22 and 2026-12-19; no commits between 2 October and 27 November [E]. Slices 1 and 2 each changed about 3,000 lines and together moved about 10 MUST or acceptance IDs to Works [S].
- **Judgement call.** At that rate the remaining MUST set is a multi-year programme. The requirement set does not distinguish what a research prototype needs from what a production service needs.
- **Drift from the source document.** The spec's source, `FKG.in_User_Interface_Platform_Expansion_Updated.md`, asks for search, expansion, incoming and outgoing links, relation filters, comparison and multi-hop traversal behind a Graph Service API, together with entity linking and augmenting the existing Typesense search; its Phase 3 introduces an RDF/OWL ontology, evaluates moving to an RDF store "if required", and adds "ontology validation and reasoning" [R]. The spec added OWL 2 DL justifications, an Ontodia prototype, production operations and Tier L, and excluded (PNG-001) the entity linking and search integration the source asked for. Re-scoping towards the source therefore removes some scope and brings some back.

### 2.3 Cut, defer, restate, add

**A1 (High). Propose a research-prototype scope for decisions 1, 5, 6, 12 and 13.**

- **Change:** put a scope proposal to those decisions, then record the outcome as ADRs and one spec revision, marking the affected requirement text rather than deleting it.
- **Current state:** 154 MUST, about 23 working [S]; §26 unreachable for this team [S, judgement].
- **Why it matters:** an unreachable bar hides what matters for a demo and the papers. Removing the out-of-reach requirements does not make the project look done (about 23 of the remaining 120 or so MUST would work); it makes the remaining gap the one worth closing. PG-001 to PG-005 remain the goals.
- **Proposed scope:**

| Action | Requirement IDs | Mechanism | Reason |
|---|---|---|---|
| Supersede | RO-001 to RO-010, AX-008, AC-112, TC-009, the Ontodia clause of AR-106 | One ADR under §26 items 1 and 5 (a "documented rejection ADR"); the RO-009 path would first need a spike and a provider mapping | No code; the plan's dependencies (`frontend/src/styles/tokens`, `frontend/src/tests/shared`) do not exist; the upstream is archived; the supported app is React 19 [R, S] |
| Defer formally | GQ-112, GE-011, UW-006, RS-010, TC-004, AC-107 (DL justifications) | ADR under §26 item 1 | No reasoner path produces justifications [R]; rule-provenance explanations remain possible (R1). Return `EXPLANATION_UNAVAILABLE` meanwhile (RS-011). |
| Defer to a production profile | SC-008, SC-009, OR-005 corruption detection, OR-007 security scans and documentation validation | ADR under §26 item 1 | No deployment, no users, no server-side state |
| Revise the spec | §26 items 3 (explanation gate), 7 (corruption recovery), 8 (production-ready authentication and telemetry), 9 (security and documentation gates) | Spec revision; ADRs do not reach these items | They are conditions in their own right, not MUST requirements |
| No action needed | GQ-114, SE-004, GE-014, GE-015 (SHOULD); SE-005 (MUST only for its disclosure sentence); NF-010 (targets apply "before production"; only its rollback test is MUST) | — | Already optional or already scoped |
| Restate at measured sizes | LS-009, NF-001, NF-007, TC-011, AC-109 | LS-009 already allows revising tier boundaries "with measurements" | Gate on the recipe dataset (241,805 triples) and on the synthetic Food fixture in CI, which can reproduce it. Replicated data is a stress test, labelled as such, not a Tier M ontology. NF-001's "custom Food ontology" does not exist yet. |
| Restate | RS-004 to RS-006 | ADR | Apply to whatever profile a build declares (RS-014), not only to OWL 2 DL builds |
| Restate | PNG-001 | Spec revision | Keep Typesense and LLM search out; allow inbound entity links from the main FKG application, as the source document intended (decision 13) |
| Restate | SE-001 | Spec revision | Notes and expansion history become SHOULD |
| Add | SD-007 search ranking | Spec revision | Exact label above prefix above substring; match alternate labels; match IRIs by local name, compact form or exact full IRI, never by substring of the shared namespace; measure against a sample of real search queries |
| Add | AC-115 literal values | Spec revision | A recipe shows its times, servings and source URL |
| Add | SE-006 inbound links | Spec revision | A link by IRI or `fkg:externalId` opens the entity |
| Add | OP-010 derived-source provenance | Spec revision | The build records the converter version, the upstream commit and the source licence |

- **Options considered:** the status quo (every audit reports most of the spec as not done); deleting requirements (loses their intent); a scope proposal recorded through ADRs and one spec revision (picked: honest, keeps the text, uses the spec's own mechanisms).
- **Size:** S, documentation only. Fully reversible.
- **Effect on slice 3:** none on scope. **Decisions:** this is a proposal for 1, 5, 6, 12 and 13, not a substitute for them.
- **Confidence:** medium-high. A second contributor or a funded deployment would change it. **Judgement call** on every row.

### 2.4 The plan documents

- **`docs/ontology-graph-explorer-implementation-plan.md` (2026-09-10).** Recommendation: mark it superseded for sequencing by `docs/next-steps.md` and keep it as a catalogue of story descriptions. Its separately versioned shared packages (S1-EP8-ST1) and per-epic branch strategy (§14) never happened [S]. Size S.
- **`docs/sprint-3-implementation-plan.md`.** Close it with the superseding ADR in A1; its dependencies do not exist (`docs/sprint-3-implementation-plan.md:195-196`) [R]. A maintained fork of the upstream (Reactodia, LGPL) may exist [N]; note it in the ADR as the starting point if the question reopens, for example as a baseline in a user study.
- **ADR 0001.** Its own revisit trigger ("after testing with representative FKG clusters") has been met: the overview contract is class clusters plus aggregate edges (`docs/schema.graphql:172-191`), so cosmos.gl draws at most about 100 points, and 5 on the recipe data [S]. Recommendation: keep the lazy cosmos.gl chunk, which costs nothing in the main bundle [E], and revisit when the overview serves instance-level samples (RC-003, RC-004). See F5.
- **`docs/reasoner-adr.md`.** It says owlready2 exposes HermiT justifications (`docs/reasoner-adr.md:27`); `explain_inference` returns `None` (`ingestion/reasoners/hermit_provider.py:35-38`) [S]. It does not compare alternatives such as Openllet, which supports explanations, on licence and performance as RS-002 asks [S]. Replace it with a reasoning-profiles ADR (R1).
- **`docs/deployment-model.md`.** Inaccurate in three places [S]: the store path (line 7 gives `.data/oxigraph/store`; builds live under `builds/<id>/store`); "sub-second recovery" (line 35; serving another build needs a restart of 1.6–2.8 s per process); and multi-worker support (line 28) without noting that workers can serve different builds while readiness reports the pointer file. Its rollback section is now accurate, so the "partly inaccurate on rollback" remark in `docs/repo-map.md` §9 is stale.
- **`docs/next-steps.md` §4 decision 12** still lists data rights as open; the spike report records them as settled for use in this project, and also records that the upstream repository declares no licence and that recipe URLs point to third-party sites [S]. Split it (§4).
- **`scripts/convert_fkg_recipes.py:35-40`** defaults to a path on one machine, and the spike report §1 repeats it [S]. Make the input paths required arguments.

### 2.5 Is the order in `docs/next-steps.md` §3 right?

Not quite. The order (C7, then C9/C14, then C4, then CI) treats the defects as equal and C4 as a large item for later. Three changes follow from the evidence: CI should come first, because every later slice benefits from it; part of C7 is a correctness bug, not a scale problem; and a reduced C4 is worth more than the remaining C9 controls on any ontology.

**P1 (High). Fix search, hub pages and schema counts as bugs that affect any dataset, then make "C4-lite" the next slice.**

- **Change:** order the remaining work as: CI and contract checks; C7 widened to search semantics, hub paging and aggregate counts; the frontend controls plus the minimal C10 step; then "C4-lite" (semantic kind from `rdf:type`, asserted and inferred types by named graph, literal data-property values with datatype and language); then the rest of C9, the full C10 redesign, C11 and multi-hop. A demo on the recipe data is the natural first target for this sequence if decisions 6, 11 and 12 point that way.
- **Current state:**
  - Search matches the full IRI string: `CONTAINS(LCASE(STR(?entity)), …)` (`adapters/oxigraph/repository.py:299`), so "recipes" matches every entity in the `https://fkg-india.org/ontology/recipes#` namespace: 16,935 results, where a label and alternate-label search finds 99 [R, E, S]. Every match is hydrated in Python and then sliced (`:305-318`). Results are ordered by IRI (`:303`), not relevance: an exact "salt" ingredient is not in the first 25 results for "salt" [R, E].
  - On the recipe store: search "recipes" p50 2.0 s; search "Paneer" 219 ms; a search with no match 287 ms; a 50-node page of the hub "salt" 792 ms; `get_overview` 3.0 s; `list_properties` 1.2 s for 13 properties; an ordinary entity 5–7 ms [E, measured].
  - C4 placeholders remain: `semantic_kind` hard-coded (`adapters/oxigraph/semantic_repository.py:114`), `inferred_types=()` (`:116`), ancestors equal parents (`:154`), `restrictions=()` (`:161`) [R]. The 57,541 data-property triples in the recipe data (times, servings, source URLs) are shown nowhere [S].
  - A reload replaces the graph with edge-less stubs (C10, F2) [R].
- **Why it matters:** SD-001, SD-003, SD-004, LS-003, NF-001, SM-001, SM-004, GE-009, AC-104, AC-106, SE-002. The search collision is a correctness bug on any ontology whose entities share a namespace containing a common word. Asserted versus inferred types pay off on Wine (791 inferred triples), not on the recipe data (none); literal values pay off on the recipe data.
- **Options considered:** the current order (search stays wrong, C4 waits behind every control); C4 first (search and hub pages stay slow); the order above (picked).
- **Size:** S–M for the widened C7, M for C4-lite. Most of C4-lite fits the existing schema (`semantic_kind`, `inferred_types`, `aliases`, `annotations` exist); literal values need one additive change, because `AnnotationType` has no datatype field [S], which GQ-102 allows. Reversible.
- **Effect on slice 3:** §6. **Effect on decisions:** the demo framing depends on 6, 11 and 12; an additive `compare` field needs a small decision (§6).
- **Confidence:** medium-high on the bug fixes and on C4-lite's value; medium on the demo as the first target, which is a strategic call.

### 2.6 Critical paths

| Target | Path | Decisions on it |
|---|---|---|
| (a) Demo on the recipe data | 1. CI gate. 2. Correct, bounded search; hub paging; aggregate counts and an overview cache. 3. Frontend controls and minimal C10. 4. C4-lite. 5. Language selector wired or hidden (AX-007). 6. Reproducible recipe build: converter with required input arguments and a pinned upstream commit. 7. Real-backend browser tests on the recipe store. | 6, 11; 3 if hosted; 13 if linked from the main application; 12c if shown outside the lab |
| (b) System or demo paper | Everything in (a), then: C11; working language selection; inferred facts, either on Wine with HermiT or on an enriched recipe TBox (R2); explanations for what the build infers (R1's rule provenance); latency at a stated size and hardware; a small task-based user study | 1, 2, 6, 11, 12c |
| (c) Resource paper | Mostly data work: a licence for the derived RDF; ingredient normalisation (3,283 of 6,990 ingredient nodes are quantity strings); cross-lingual alignment; reuse of established vocabularies [N]; persistent IRIs [N]; a dump with a DOI | 12b, 12c, 13, 11 |
| (d) Combined | (b) plus (c), with real inference on the recipe data | All of the above |

Path (a) is about three slices; (b) adds about two slices and the study; (c) is gated by data rights and data quality, not code. **Judgement call.**

---

## 3. The Architecture, Area by Area

Each recommendation states the change, the current state, why it matters, the options considered, size and reversibility, the effect on slice 3 and the open decisions, and confidence. Priorities are High, Medium or Low; §9 records which priorities changed on verification.

### 3.1 Store and scale

**Can an embedded, read-only PyOxigraph behind `asyncio.to_thread` meet the requirements up to Tier M?** For point operations, yes. For anything that scans, counts in Python or materialises a hub, not as written; the limit is reached at the recipe store's size, not at Tier M. The cheap fixes are measured below.

**Sequential latency on the recipe store (241,805 triples), warm, p50** [E, measured]:

| Operation | p50 | NF-001 target |
|---|---:|---|
| `get_entity` | 5.2 ms | entity summary p95 < 150 ms: met |
| One-hop expansion, low-degree entity | 6.6 ms | < 500 ms up to 200 nodes: met |
| One-hop expansion, hub "salt", 50 nodes | 792 ms | < 500 ms: missed |
| `list_classes` (5 classes) | 132 ms | schema page p95 < 500 ms: met |
| `list_properties` (13 properties) | 1,211 ms | schema page p95 < 500 ms: missed |
| `get_overview` | 2,957 ms | none stated; RC-004 bounds it |
| search "Paneer" (339 matches) | 219 ms | none stated |
| search "recipes" (16,935 matches; 99 by label) | 2,035 ms | none stated |
| search with no match | 287 ms | none stated |
| API startup to `/health` | 2.2–3.0 s | NF-002 < 5 s: met |

**Growth with size, p50** [S, measured; the 10M column is extrapolated; replicated data, see §1.3]:

| Operation | 0.24M | 1.14M | 2.27M | Grows with | 10M, extrapolated |
|---|---:|---:|---:|---|---:|
| `get_entity` | 4.3 ms | 6–8 ms | 5.1 ms | flat | about 5 ms |
| Expand an ordinary recipe | 9.5 ms | 21–23 ms | 15.7 ms | flat | about 20 ms |
| search "Paneer" | 191 ms | 1.1–2.5 s | 1.9 s | triples and matches | about 8 s |
| search, no match | 171 ms | 0.75–1.95 s | 1.6 s | triples | about 7 s |
| `list_properties` | 1.4 s | 6.1 s or timeout | 22.7 s in-process | triples | about 100 s |
| `get_overview` | 2.4 s | timeout | server busy until about 89 s | superlinear | minutes |
| Expand "salt", 200 nodes | 822 ms | 4.2–5.5 s | 9.9 s | hub degree | about 44 s |
| `find_path`, hub miss | 75 ms | 0.4–0.6 s | 0.9 s | hub degree | about 4 s |
| Compare "salt" with "oil" | 349 ms | 2.8–2.9 s | 5.1 s | hub degree | about 22 s |

**Concurrency** [S, measured, except rows marked E]:

| Load | Result |
|---|---|
| Expand an ordinary recipe at concurrency 1 / 4 / 16 / 64 | 88 / 125 / 108 / 81 requests per second; p95 17 ms / 45 ms / 257 ms / 2.4 s |
| search "Paneer" at concurrency 1 / 16 / 64 | 4.8 / 11.2 / 11.8 requests per second; p50 200 ms / 1.5 s / 5.3 s |
| 8 concurrent search "recipes" (one alone takes 2.0 s) | all 8 returned `TIMEOUT` at 15 s, while cheap probes alongside stayed under 64 ms [E]: the searches serialise among themselves |
| Cheap expansions while 16 `get_overview` requests are in flight | median 15.5 ms, but one waited 11.2 s while all 16 executor threads were busy [E]; in a supporting run only 4 finished in 12 s [S] |
| Same, with a probe that touches no store | p50 11.7 ms: the event loop stays healthy [S] |

**Mechanism** [R unless marked]:

- Every store call runs through `asyncio.to_thread` on the default executor (`adapters/oxigraph/repository.py:119-121`; `semantic_repository.py:62-70`): 16 threads on this machine [S].
- The 15 s timeout is `asyncio.timeout` around execution (`api/security.py:119-124`). It cancels the awaiting coroutine; it cannot stop the worker thread. At 2.27M triples one `get_overview` kept the server busy until about 89 s, some 73 s after its 15.8 s `TIMEOUT`; after 40 aliased overviews on the recipe store, the next cheap request took 4.9 s [S].
- `find_shortest_path` and `compare_entities` accept a deadline and drop it (`repository.py:206-210`); `expand` drops it too (`:188-198`). Search hydration, the schema lists, class instances and the overview never check one (C7).
- SPARQL evaluation releases the GIL: one overview query took 2.19 s on one thread and 4.28 s for four in parallel, against 8.75 s serial. Python iteration over quads does not parallelise: 1.21 s on one thread, 5.08 s for four [S]. A single SPARQL aggregate yields nothing until it finishes, so deadline checks in Python loops cannot interrupt it.
- Schema counts iterate quads in Python: instance counts (`semantic_repository.py:141`) and property usage counts (`:179`) walk every matching quad on every request. The same counts by SPARQL take 103 ms (one `COUNT` per property) or 116 ms (one grouped query), against 1,553 ms by iteration, with identical results [S, measured].
- Expansion looks up a predicate label for every relationship without caching (`repository.py:415`): 6,181 lookups for "salt" [S].
- `max_fields = 100` (`api/security.py:26`) allows 40 aliased overviews in one request [S].

**S2 (Medium). Replace Python-side counting with SPARQL aggregates and cache build-wide results by build ID; write build-time summaries when a Tier M dataset is agreed.**

- **Change:** now, compute instance and usage counts with SPARQL aggregates and cache the overview (a pure function of the build) and the class and property lists by build ID (LS-007); later, write those aggregates, hub degrees and overview edges into the build directory during ingestion (LS-006); add a text index for search only when search misses a stated target.
- **Current state:** `list_properties` 1.2 s and `get_overview` 3.0 s at 241k triples [E]; the SPARQL alternative for property counts is about 15× faster [S]; at 2.27M triples `list_properties` takes 22.7 s and the overview keeps the server busy for about 89 s [S]. A search with no match costs 287 ms at 241k [E], about 1.6 s at 2.27M [S]; NF-001 sets no search target.
- **Why it matters:** the NF-001 schema-page target, LS-003, LS-006, LS-007, RC-004.
- **Options considered:** status quo; SPARQL aggregates plus a build-keyed cache (picked for now: a few lines each, no API change, fits the read-only one-build-per-process model); build-time summary tables (picked for later, when a real Tier M dataset is agreed; a few SPARQL aggregates while ingestion has the store open); a local full-text index such as SQLite FTS5 (deferred until search exceeds a target); an external search service such as the main repository's Typesense (excluded by PNG-001; keep an adapter seam for decision 13); a different engine (QLever, the Oxigraph server; not measured; revisit at Tier L).
- **Size:** S now, M later. Reversible. **Slice 3:** add the aggregates and the cache to the backend pull request (§6). **Decisions:** 6, 13.
- **Confidence:** high on the aggregates (measured); medium on when build-time summaries become necessary.

**S1 (Medium). Check the deadline in every result loop now; design admission control once the bounds land.**

- **Change:** now, pass deadlines to path, compare and expand (already drafted) and check them in search hydration, the list functions, class instances and every other Python loop over results. Later, after the slice-3 bounds and S2's cache, measure what is still slow and put store calls behind two lanes (cheap point and expansion calls; heavy list, overview and search calls) with a queue-wait budget and a stable rejection code.
- **Current state:** see the concurrency table and mechanism above [E, R, S].
- **Why it matters:** LS-004, LS-008, NF-001, GQ-116, SC-006. Abandoned work keeps running after the timeout and slows the requests behind it.
- **Options considered:** status quo; a single bounded pool (moves the queue: four heavy calls still block cheap ones); more uvicorn worker processes (multiplies memory, cancels nothing, lets workers serve different builds, see A5); a killable subprocess pool for aggregates (real cancellation, L-sized); cooperative deadlines now and two-lane admission control later (picked). Only precomputation or caching fixes a single long aggregate; LS-004 allows this ("where the backend permits").
- **Size:** S now, S–M later. Reversible. No API shape change. **Slice 3:** extends its deadline item. **Decisions:** none.
- **Confidence:** high on the deadline checks; medium on the lane design, which should be sized against the post-slice-3 numbers.

**S3 (keep). Stay on embedded Oxigraph through Tier M.** Point operations stay flat to 2.27M triples, startup is 2–3 s at every size, and several processes can open one build read-only at the same time [S]. With S1, S2 and B1 the store is not the bottleneck up to Tier M. Revisit at Tier L or if concurrent load becomes a requirement. **Judgement call.**

### 3.2 API shape

**Is a hand-written GraphQL facade of 21 queries over SPARQL the right contract?** Yes, with a smaller core. The alternatives are worse for this project: a public SPARQL endpoint is excluded by PNG-003 and bypasses the budgets in AR-102; REST gains nothing; a schema generated from the ontology changes per ontology and breaks PG-002 and OP-003 [S]. The problems are overlap, unbounded legacy fields, mixed pagination and leaking layers.

Findings [S unless marked]:

- **Overlap.** Four neighbourhood fields (`get_neighbors`, `get_relationships`, `expand`, `expand_graph`), two search fields (`search_entities`, `search`), three lookups (`get_wine`, `get_entity`, `get_resource_metadata`) with different not-found rules, and three build-metadata surfaces (`get_active_profile.build_id`, `get_build_status`, `/health/readiness`). The frontend never calls `get_wine`, `get_entity`, `get_neighbors`, `get_relationships` or `expand`; it still calls `search_entities` from the path and comparison panels.
- **Unbounded legacy fields.** `get_neighbors`, `get_relationships` and `expand` load every quad of a predicate before slicing to 400 edges and pass no deadline (`repository.py:169-178`, `:188-204`) [R].
- **Pagination.** An opaque cursor on `expand_graph` only; offset on `search`, `list_classes`, `list_properties`; a resolver clamp to 100 on `get_class_instances` with nothing reachable beyond; hidden caps with no truncation flag elsewhere; none on `compare`. The cursor fingerprint covers entity, direction, relations, depth and inferred, but not the build ID: a cursor from one build used against another silently repeats and skips edges.
- **SD-004** requires search to be "bounded and cursor-paginated" with limits "applied in the query/index" [R]. Slice 3 keeps offset pagination: a reasonable interim choice that needs recording.
- **Errors.** Every error leaves with `extensions.code` and internals are masked. Depth and field limits use `BUDGET_EXHAUSTED` where GQ-115 names `QUERY_TOO_COMPLEX`; any `ValueError` becomes `INVALID_ARGUMENT`, so a server bug can be reported as a client error; the frontend reads no `extensions.code`. Every root field is non-null, so one missing entity among aliases nulls the whole response.
- **Layering.** Seven resolvers bypass `GraphService` and call the semantic repository directly; `get_build_status` reads `RDF_STORE_PATH` and the manifest itself, with synchronous file I/O on the event loop; `RDF_STORE_PATH` is read in four places; `current.json` is read separately for the build ID and the store path. The legacy GraphDB adapter implements 7 of the 10 port methods, would raise a `TypeError` through `GraphService.expand`, and cannot run without Oxigraph because the semantic repository always opens a store.

**A2 (Medium). Validate arguments in one place, at the service layer.**

- **Change:** one shared page-validation helper raising `InvalidArgumentError`, called from `GraphService` and a thin ontology service through which the seven semantic resolvers are routed; cap the lengths of `relations`, `kinds` and the search string.
- **Current state:** clamping in `GraphService.search` and in the `get_class_instances` resolver; nothing on the lists [S].
- **Why it matters:** AR-102, LS-003, SC-006. Per-resolver checks are duplicated and new fields miss them.
- **Maxima:** no requirement fixes a page maximum (RC-002's 500/1,000 is the client's visible budget). Take them from the profile `limits`, with a default of at least 250: the property browser asks for 250 and the class tree for 200, so a lower maximum breaks the UI on merge [S].
- **Options:** per-resolver checks; a custom scalar (changes the SDL, which slice 3 forbids); the service layer (picked).
- **Size:** S–M. Reversible. **Slice 3:** changes where its validation item lives (§6). **Decisions:** record the SD-004 interim. **Confidence:** high.

**A3 (Medium). Shrink the contract in two steps; this is C11's first step.**

- **Change:** step 1, mark `get_wine`, `search_entities`, `get_neighbors`, `get_relationships` and `expand` deprecated; make `_to_api_entity` always return `OntologyEntity` while keeping the old types registered; move the path and comparison panels to `search`. Step 2, after a stated window (GQ-102), delete them, the Wine types and service methods, and the frontend's Wine-kind fallback, and map an old `__typename` to `kind` when loading a session.
- **Current state:** C11; any profile category named Wine, Winery, Region or Grape loses its `kind`, and the Food fixture has a "Region" category [S].
- **Why it matters:** OP-003, PG-002, AC-101, GQ-102; removes three unbounded fields.
- **Options:** status quo; a SPARQL endpoint, REST or a generated schema (rejected above); a smaller generic core of 16 queries (picked).
- **Size:** S per step. Step 1 is reversible. **Slice 3:** held there; step 1 is about 20 lines and could join the backend pull request if the slice has room. **Decisions:** define GQ-102's migration period. **Confidence:** high.

**A4 (Medium). Delete the legacy GraphDB adapter.** `services/graph_retrieval.py`, the factory branch, the lifespan `httpx` client, the `GRAPHDB_*` settings, `GRAPHDB_SETUP.md`, `wine*.yaml`, `benchmarks/compare_backends.py` and their tests. PG-006 is met by the port, not by an adapter that cannot run [S]. Options: keep it; repair it to parity (L, no user); delete (picked). Size S; reversible through git; independent of slice 3.

**A5 (Medium). Resolve one active build at startup.**

- **Change:** read `current.json` once into an immutable active-build record (build ID, store path, manifest); inject it into both repositories, readiness, `get_build_status` and telemetry; add the build ID to the cursor fingerprint.
- **Current state:** after a promotion with the API running, `/health/readiness` reported the new build while GraphQL served the old one, and `get_active_profile.reasoning_profile` reported the runtime profile's value, not the build's [S].
- **Why it matters:** OR-002, OR-006, the honesty that C5 restored, and the cache key S2 and LS-007 need.
- **Options:** re-read per request (describes the disk, not the open store); hot reload on promote (M, later); startup record (picked). Size S–M. Reversible. Pairs with B1 and S2.

**A6 (Low). Align the error model with GQ-115.** `QUERY_TOO_COMPLEX` for depth and field limits; `BACKEND_UNAVAILABLE` for backend failures; `INVALID_ARGUMENT` only for known validation errors; `PathResult.status` as an enum. S each; after slice 3. Nullable lookups that allow partial results are an SDL change: hold.

**A7 (Low; waits for decisions 3 and 13). An integration surface for the main FKG application.** Linking needs lookup by external ID (the converter already writes `fkg:externalId`, and the profile has an unused `identifier_predicates` field), batch lookups with a null per missing item, exact label match, a deep-link contract (F2) and, if hosted, authentication and rate limits for server-to-server calls. CORS is already configurable. Additive, M. A batch lookup would also let deep links and session restore check entity existence (F2 step 2).

### 3.3 Build pipeline

**Offline build and promote, the named graphs and the content-addressed build ID are right** [R]. The four named graphs give provenance by graph, build IDs are deterministic (the recipe build reproduced the spike's ID [S]), the pointer write is atomic, and rollback now works [S].

What does not scale or is not bound [S]:

- The build adds quads one at a time (`ingestion/security.py:204-206`) and leaves a write-ahead log behind: 71–72% of the as-built size. Against `Store.bulk_load` the current path takes 2.7× the time, 6.5× the peak memory and 3.6× the disk; at 10M that is about 10 GB of disk and several GB of memory, extrapolated.
- Every build promotes itself (C12). Nothing verifies a build before it serves, and nothing makes a promoted build immutable.
- The build ID omits the reasoner identity and version and the library versions (`ingestion/manifest.py:107-128`), so OP-005 and NF-009 are partly unmet.
- The build manifest and the runtime profile are unrelated files (C11). Once build-time summaries exist (S2, later), the profile's label, search and category fields become build inputs.

**B1 (Medium). Bulk-load, verify, then promote on request.**

- **Change:** load with `Store.bulk_load`, keeping the RDF/XML entity check on the raw bytes, and drop the stale log; make promotion opt-in; add `lifecycle verify` (open read-only, compare the triple count, run profile checks and a smoke query, record checksums and `verified`); make `promote` refuse unverified builds; add reasoner and library versions to the build ID.
- **Why it matters:** OP-005, OP-006, LS-002, NF-006, NF-009, AC-114. Needed before any Tier M dataset is built; not needed for a demo at the recipe size.
- **Options:** status quo; reopening the store read-write after the build (cuts disk, not time or memory); bulk loading (cuts all three, picked).
- **Size:** S for loading, S–M for verify. Reversible. **Slice 3:** held there, correctly. **Confidence:** high.

**M4 (Low until S2's build-time summaries). Bind the runtime profile to the build.** Split the profile into fields that affect indexing (label predicates, searchable classes, traversable predicates, categories) and presentation-only fields; hash the indexing fields into the build ID; record both IDs; check at startup that every IRI the profile names exists in the build. Options: keep them unrelated (status quo); merge the two files (colour changes would force a rebuild); split as above (picked). Size S–M. **Judgement call.**

### 3.4 Reasoning

**What the data contains** [E for FKG; S for Wine and Food; measured]:

| Axiom | FKG recipes (242k) | Food fixture (16k) | Wine (3.6k) |
|---|---:|---:|---:|
| `owl:Class` | 5 | 11 | 166 |
| `rdfs:subClassOf` | 0 | 0 | 569 (391 named, 178 restriction) |
| `owl:Restriction` | 0 | 0 | 326 (117 `allValuesFrom`, 174 `hasValue`, 34 cardinality) |
| `equivalentClass` / `disjointWith` | 0 / 0 | 0 / 0 | 1 / 39 |
| `rdfs:domain` / `rdfs:range` | 13 / 13 | 20 / 20 | 11 / 14 |
| `owl:inverseOf` | 0 | 0 | 2 |
| `skos:altLabel` | 1,209 | 0 | 0 |
| Subjects with more than one type | 0 | 0 | 114 |

**What reasoning adds to the recipe data** [S]: the `rdfs-wine-parity` profile adds 0 triples; RDFS domain and range add 0 new types, because every instance is already typed; HermiT on the TBox (83 triples) and on a 500-recipe sample is consistent, takes 2–3 s, and finds 0 entailments. HermiT on the full data was not run (memory).

Other findings [S]:

- `_wine_parity_closure` (`ingestion/reasoning.py:57-141`) contains only W3C vocabulary IRIs. It is a partial generic closure: subclass closure, named intersection conjuncts, inverse and symmetric properties. It has no domain/range, sub-property, transitive (Wine's `locatedIn` is transitive), equivalence or `sameAs` rules, and none for `hasValue`, `allValuesFrom`, cardinality or disjointness, so on Wine it is materially incomplete and cannot detect inconsistency. It holds every asserted triple in a Python set: +118 MB at 241k, about +5 GB at 10M, extrapolated.
- The HermiT path writes an artefact triple, `<http://inferrences> a owl:Ontology`, into the inferred graph (`ingestion/reasoners/_hermit_worker.py:52-53`), so a build with nothing entailed reports one inferred triple; and the store manifest records consistency as `"unknown"` even after HermiT passes (`ingestion/build_store.py:214`).
- Readiness for the recipe build reports reasoner `rdfs-wine-parity` with 0 inferred triples when a parity build is promoted [S].
- `get_explanation` is a stub (`api/graphql_schema.py:811-816`) [R].

**R1 (High). Decisions 1 and 2: no full OWL 2 DL as the default for the recipe builds; keep HermiT for axiom-rich ontologies; defer DL justifications, with rule provenance as the cheap route.**

- **Change:** a reasoning-profiles ADR that:
  - (a) keeps HermiT selectable per build manifest and uses it where axioms exist (Wine; any enriched recipe TBox), records its consistency result in the build manifest, strips the artefact triple, and puts the reasoner version into the build ID;
  - (b) labels parity builds non-DL, as RS-014 asks; RS-014 names `rdfs-wine-parity` explicitly, and renaming it would touch about 16 test files, the consistency panel, an end-to-end spec and existing build manifests, so label rather than rename;
  - (c) defers DL justifications formally and returns `EXPLANATION_UNAVAILABLE` with capability metadata per build (RS-011), with the "Why?" button disabled accordingly;
  - (d) lists rule-provenance explanations as the low-cost route to real RS-010 explanations: the parity closure is in-house, so it can record the rule and premise triples for each inferred triple;
  - (e) compares HermiT with Openllet, which supports explanations, as RS-002 requires.
- **Current state:** see the tables above.
- **Why it matters:** RS-002, RS-004, RS-010, RS-011, RS-014, GQ-112, GE-011, AC-107, PG-004. Full OWL 2 DL on the recipe data buys nothing until the data carries axioms, and claiming more would be the kind of invented assurance C5 removed. A "semantic transparency" paper claim (`docs/next-steps.md` §5.4) does need real inference and explanations, which (a) and (d) keep within reach.
- **Options considered:** repair HermiT and make it the default everywhere (no gain on the recipe data; cost at full size unmeasured; SC-005 still broken); the parity profile as the only path (incomplete on Wine, memory-bound); the profile-per-build approach above (picked). For explanations: DL justifications (owlready2 does not provide them [S]); rule provenance (cheaper, picked as the route when needed); formal deferral meanwhile (picked).
- **Size:** S–M. Reversible. **Slice 3:** the HermiT error-message follow-up stays; the artefact triple and recorded consistency (R3) can join it. **Decisions:** answers 1 and 2.
- **Confidence:** medium-high. Plans to give the recipe data DL axioms soon would move HermiT into the default path for it (R2).

**R2 (Medium, conditional on the paper angle). Give the recipe data something to infer.** The converter could emit an ingredient taxonomy (paneer under dairy), a cuisine hierarchy (North Indian under Indian), defined classes such as a non-vegetarian recipe as one with a meat ingredient, and disjointness between diets. Classification and consistency checking would then find recipes whose diet label contradicts their ingredients: concrete inferences worth explaining. Size M (data modelling); depends on decision 11.

**R3 (Low). Strip the HermiT artefact triple and record HermiT's consistency result.** S. Can join slice 3's HermiT follow-up.

### 3.5 Frontend

**Is the structure right?** The reducer (`graph/state.ts`) is the right core: pure, a single writer, budget-enforcing, with stale responses dropped by request ID, and it already stores each continuation cursor under the filter of the request that produced it (`state.ts:651`) [R]. `App.tsx` around it is not: 26 `useState`, 10 `useEffect`, 45 dispatch sites, about 29 named handlers, 22 command-palette actions, two separate keyboard listeners with different input checks, and 20 inline style objects [S]. The filters live in `App.tsx` state, outside the reducer; the cursor lookup reads them, and that split is what produces F1.

**F2 (High). Split C10: stop mirroring the graph into the URL now; redesign restore with the `App.tsx` split.**

- **Change, step 1 (into slice 3):**
  - remove the effect that writes every visible IRI into the hash (`App.tsx:316-342`);
  - clear the hash on Reset (today only "clear session" does);
  - read a deep link once and then clear it;
  - check the link's `profile` and `build` parameters against the loaded profile and warn on a mismatch;
  - suspend auto-save after a deep-link load until the next deliberate change to the graph, so opening a shared link does not overwrite the stored working session;
  - leave server resolution of linked entities until a batch lookup is approved (A7), or resolve only the selected entity.

  Share links keep working: the session dialog builds them from props (`session/SessionManager.tsx:233-242`), and no other code reads the hash [S]. The address bar stops being a live bookmark; note that in `README.md`.
- **Change, step 2 (with F3):** key the working session by `package_id`; run `checkCompatibility` on every restore path, with a per-entity check through a batch lookup when the build differs; add relations, expansion history and notes to the session format (a minor version); snapshot positions before the canvas unmounts; replace links that list every visible IRI with compact state (SE-003).
- **Current state** [R]:
  - The hash is rewritten with every entity IRI 500 ms after any change (`App.tsx:316-342`).
  - On load the deep-link branch runs first (`:235-256`), builds edge-less stub entities labelled with IRI fragments, and returns before the saved session is read; auto-save (`:278-314`) then overwrites the stored session with the stubs. An ordinary reload therefore loses every edge and label, as the status report observed for C10; `frontend/e2e/session.spec.ts:39-40` clears the hash before reloading to work around it.
  - `App.tsx` never calls `checkCompatibility`; only the manual restore dialog does (`session/SessionManager.tsx:162`).
  - One storage key serves every profile (`session/sessionStorage.ts:4`), so a session from one ontology auto-restores into another on the same origin.
- **Why it matters:** SE-002, SE-003 (no sensitive graph data in the URL), OP-009 (MUST: compatibility on every build change), UW-008. A reload during any demo destroys the graph.
- **Options considered:** small fixes only (clear the hash on Reset, prefer storage): two sources of truth and an unchecked restore remain; a server-side session store (needs mutations and decision 3, L); two steps (picked).
- **Size:** step 1 S–M, step 2 M. Reversible. **Slice 3:** step 1 moves in; update the real-backend deep-link scenario that loads 600 synthetic IRIs (`frontend/e2e/real-backend/workflow-state.spec.ts:268-292`) and drop the workaround in `session.spec.ts`; the drafted `knownIris` item becomes part of step 2 (§6). **Decisions:** 13 (inbound links use step 1's reader).
- **Confidence:** high.

**F1 (Medium). Make "Load more" find continuations from preview confirmations, and stop leaving a narrowed filter behind.**

- **Change:** record, per entity, the groups last confirmed in the preview dialog; when the panel-keyed lookup finds no cursor, "Load more" continues the cursors stored under those confirmed filters (one undo record); after a subset confirmation, restore the global filter panel (or reset it when the selection changes) instead of leaving it narrowed. Cheapest interim fix: stop showing "More relationships are available" next to an "Expand" button.
- **Current state** [R unless marked]:
  - `handleConfirmPreviewExpand` (`App.tsx:616-761`) takes one of three paths: all groups selected, expand with the global filter (`:635-652`); a subset that does not leak into unselected groups, rewrite the global direction and relations (`:670-672`), then expand; a subset that leaks, one request per direction bucket with the panel untouched (`:691-761`).
  - Cursors are stored under each request's own filter (`state.ts:651`; the bucket path passes its filter, `App.tsx:749-753`), but "Load more" and `expandSelected` look only under the panel's filter (`:391-393`, `:540-541`). After a bucket confirmation the notice says more is available (`state.ts:667-668`) while the button reads "Expand"; re-picking the same groups in the dialog does continue [R, S].
  - After the subset rewrite, the narrowed filter silently applies to the next entity's preview and expansion and to multi-hop (`App.tsx:533-566`), replaces any relation filter set earlier, and is not restored by Undo [R, S].
  - No test confirms a subset; both real-backend specs accept the default all-groups selection [S].
- **Why it matters:** GE-004 (user-controlled filters), GE-006, GQ-107. The server cursor binds entity, direction, relations, depth and inferred (`domain/traversal.py:109-117`), so storing cursors by filter is right; the flaw is the lookup and the filter left behind.
- **Options considered:** status quo (the rewrite is deliberate: it keeps "Load more" working on the common subset path); announce the rewrite in a notice (carry-over remains); per-entity confirmed groups for lookup plus restoring the panel (picked); several "Load more" buttons for bucket continuations (confusing).
- **Size:** S–M. Absorbs the slice-2 follow-up "one undo step per preview confirmation". Reversible. **Slice 3:** do it with the "Filter by predicate and Reset" item, which defines the same filter semantics; add a real-backend test that confirms a subset and then loads more, which needs a fixture entity with a suitable group structure.
- **Confidence:** medium-high. The bucket path is rare (it needs a preview, a leaking subset and truncation); the carry-over to the next entity is the more common harm.

**F3 (Medium). Split `App.tsx` in stages, after slice 3 and before UI polish.**

- **Change:** (1) mechanical extraction of the traversal controls, centre panel and navigation tabs, and the command list as a pure function; (2) move request sequencing and the six asynchronous flows into a plain TypeScript expansion controller behind a thin hook, unit-tested in Node with fake APIs and deferred promises (no DOM needed); (3) move the filters into the reducer with F1; (4) a session-persistence hook (F2 step 2); (5) one keyboard hook.
- **Why it matters:** every remaining frontend fix and all of `docs/next-steps.md` §5.1 lands in this file, and only the 16 real-backend tests exercise its flows today.
- **Options:** polish first (double work: polish, then move it); a single big-bang split (high risk with little interactive coverage); staged split after slice 3, whose real-backend tests become its safety net (picked).
- **Size:** M–L. Reversible per stage. **Judgement call** on the order. **Confidence:** medium-high.

**F4 (Medium). Canvas hygiene in `graph/CytoscapeGraph.tsx`.** Memoise the stylesheet (it is rebuilt on every render, and `react-cytoscapejs` then restyles every element and re-runs `onReady` [S]); read `selectedId` through a ref in the layout callback (`:149`) so selection stops re-running the layout (C9); add a selection-sync effect; use the reduced-motion context rather than only the operating-system hook (`:61`). Size S. This makes slice 3's "possibly" items feasible without restructuring `App.tsx`.

**F5 (Low). Renderers.** Keep cosmos.gl lazy (456 kB chunk, nothing in the main chunk [S]). Do not invest further until the overview carries instance-level samples with the RC-003 sampling fields, a server budget and the aggregate-table fallback (RC-006). The 1,011 kB main chunk is 42% Cytoscape [S]; no requirement sets a size budget, and a CI size check (for example 350 kB gzip) is cheap insurance. Multi-hop stays a client loop of sequential one-hop requests built from newly added nodes only (C3 remainder) [S]; see decision 4.

### 3.6 Tests and CI

Findings [S unless marked]:

- **Mocked `chromium` project (32 tests).** 10 duplicate real-backend coverage; 6 are not evidence (wall-clock limits against mocked responses, one of which flaked at 2,187 ms against a 1,000 ms limit; a memory spec that falls back to a constant); 15 cover things nothing else does (keyboard, responsive layout, WebGL fallback, session file export, path outcomes the real data cannot easily produce, the comparison UI, the class and property inspectors, multi-hop); 1 overlaps partly.
- **The mock still drifts from the schema (C14).** `frontend/e2e/fixtures/mockApi.ts:507-529` returns explanation fields the schema does not have; `frontend/e2e/inspector.spec.ts` lines 23, 84, 103 and 106 assert `'NamedIndividual'`, `'ObjectProperty'`, `'Consistent'` and `'16,263'`, which the backend never sends; production code accepts a path status `'FOUND'` that the backend never emits (`frontend/src/interfaces/models.ts:209`). The query documents themselves match the schema; the drift is in mock responses and assertions, and every enum-like field is a `String!`, so schema validation of documents alone does not catch it.
- **Vitest.** 70 of 157 tests exercise pure functions; 87 render static markup, and five files create callbacks they never assert. `docs/schema.graphql` matches the generated SDL today; nothing checks it.
- **Backend tests.** `_compare_entities` never runs in a test (the fake returns an empty result); the path timeout and budget branches are not covered.
- **CI** (`.github/workflows/ci.yml`) [R]: triggers on pushes and pull requests for `main`, `sprint-1/*` and `sprint-2/*`, so a pull request into `main` already runs CI, but pushes to a `fix/*` branch run nothing until a pull request exists; Python 3.12, while the supported floor is 3.11; Node 20, which is end-of-life; no ESLint, no Playwright, no schema check. The HermiT tests already pass on `ubuntu-latest` [S], so `setup-java` would pin a version, not enable the tests. `playwright.config.ts:23` sets two retries on CI, which would let flaky tests pass silently. `main` has no branch protection; the repository is public, so hosted runners cost nothing [S].
- **Platform defects.** Both CI-only failures in the history came from environment drift: a lint rule after a tool upgrade (fixed by pinning) and, in slice 2, a checksum of `vendor/food.rdf` computed on a CRLF checkout (fixed in `5c4086a` with `.gitattributes`). A real-backend run on Linux would have caught the second in slice 1 [S].

**T1 (High). Make the real-backend browser tests a required check, and protect `main`.**

- **Change:** slice 3 already plans ESLint, both Playwright projects, `setup-java` and the trigger changes. In addition: run the two Playwright projects as separate steps and make `real-backend` (and pytest, vitest, ESLint, the build) required status checks on `main` through branch protection; keep `chromium` running but treat it as advisory until T2's mock validation and T3's pruning land; delete the mocked performance and memory specs or relabel them as smoke tests outside the gate; reduce CI retries to one and report retried tests; test Python 3.11 as well as the current version; move Node to a supported release; open a draft pull request when a branch is created so CI runs from the first push.
- **Current state:** above. Locally the two Playwright projects take 44 s and 53 s [E]; a CI run with installs, browser download and store builds is estimated at about 5 minutes per push [N].
- **Why it matters:** OR-007, TC-008, decision 7. Suites re-run on Windows alone still missed a Linux-only defect; CI on Linux caught it. Gating on a mocked project gates on values the backend never sends.
- **Options:** status quo plus the drafted CI item (runs the tests but requires nothing; `main` stays unprotected); nightly end-to-end only (cheaper; defects land first); required real-backend check with branch protection (picked).
- **Size:** M. Reversible. **Slice 3:** amends its CI item (§6). **Decisions:** 7, 8, 14.
- **Confidence:** medium-high. If the real-backend specs prove flaky on hosted runners, require pytest, vitest and the build, and run real-backend as a required nightly job until they are stable.

**T2 (Medium). Add contract checks between the schema, the frontend and the mocks.**

- **Change:** (1) a pytest that fails when `docs/schema.graphql` differs from the generated SDL; (2) a vitest that validates every document in `frontend/src/api/graph.ts` against `docs/schema.graphql` with the `graphql` package (already installed as a dependency of `graphql-request`; declare it explicitly) and executes each document against the corresponding mock response, so mock fields that the schema lacks fail; (3) with C4, promote `property_kind`, `semantic_kind`, `PathResult.status` and `consistency` to GraphQL enums so the same check rejects drifted values; (4) only then consider generated TypeScript types or mocks recorded from the real API.
- **Why it matters:** C14, TC-006, TC-007, GQ-102. Three mock layers (Playwright, Vitest, Python conformance fixtures) drift independently.
- **Options:** generated types now (catches little while the vocabulary is `String!`); recorded responses from the real API (M); the checks above (picked; S for 1 and 2).
- **Size:** S + S, then M with C4. Steps 1–2 reversible; enum promotion changes the public schema but not the wire values. **Slice 3:** add steps 1–2. **Confidence:** high that the checks are cheap; medium on how much drift they catch before step 3.

**T3 (Medium). Shrink the mocked project.** Delete the 10 duplicates, remove the 6 timing and memory specs from the gate, port the class inspector, property inspector and comparison tests to the real backend, and keep about 15 UI-only specs checked by T2. Size M. Reversible.

**T4 (Medium). Test the repository contract on the real store.** Run one contract suite against the fake and the Oxigraph repository; add real-store tests for compare, an expired path deadline and an exhausted budget (TC-005). Size S–M. Fits slice 3's backend pull request.

**T5 (Low; judgement call). No blanket DOM test environment.** Keep pure-function tests; stop writing static-markup tests with unasserted callbacks; leave behaviour to Playwright. A DOM test of `App.tsx` would need a fourth mock layer. Revisit when F3 extracts hooks.

### 3.7 Delivery process

- **Draft pull request from the first push** (T1). Reviews cite CI results instead of re-running suites locally, and platform defects surface hours earlier.
- **Merge gate (decision 7):** required checks plus one independent review of the final diff against a short checklist (CI green including the real-backend project; each new failing-first test failed on its intended assertion; schema snapshot regenerated; `docs/repo-map.md` and `README.md` updated; commit format).
- **Smaller pull requests.** Slice 2 bundled five root causes into one pull request. At most two root causes per pull request keeps review effective.
- **"Fails for the right reason" as a mechanical check:** each failing-first test names the assertion expected to fail, and the pull request records the actual failure line.

---

## 4. Open Decisions

These are recommendations, not decisions.

| # | Decision | Recommendation | Justification |
|---|---|---|---|
| 1 | Is "Why?" in scope? | **Defer DL justifications formally** in an ADR; return `EXPLANATION_UNAVAILABLE` with capability metadata and disable the button per build. When explanations are needed (for example for the demo paper), implement rule-provenance explanations for the in-house closure first. | No reasoner path produces justifications [R]; the recipe data has nothing to explain (§3.4); rule provenance gives real RS-010 explanations for what a build actually infers, at low cost. |
| 2 | Full OWL 2 DL now? | **Not as the default for the recipe builds.** Keep HermiT selectable per manifest for axiom-rich ontologies (Wine) and any enriched recipe TBox; record its consistency result; label parity builds non-DL (RS-014) without renaming them. | 0 entailments on the recipe data under every profile; the parity closure is incomplete on Wine and cannot detect inconsistency (§3.4). |
| 3 | Authentication model | **(a) Public read-only API;** operator actions stay in the command-line tools on the host. Change the default role from `operator` to `reader`; add rate limits at the proxy when hosted. | The schema has no mutations [R] and the lifecycle tools are local command-line tools, so there is no operator surface to protect over HTTP. |
| 4 | Where multi-hop lives | **Server-side bounded traversal with a batched frontier,** after the slice-3 bounds. | LS-005 and GQ-107; a corrected client loop still issues one request per frontier node, in sequence, at about 0.8 s per hub page. Multi-hop is core in the source document. |
| 5 | Sprint 3 (Ontodia) | **Supersede now** with one ADR under §26 items 1 and 5; note the maintained fork for later [N]. | No code; unmet entry criteria; archived upstream; React 19; off every critical path (A1). |
| 6 | Data for performance gates | **Restate the gates at measured sizes** (the recipe dataset; the synthetic fixture in CI); use replicated recipe data only as a labelled stress test. | The recipe data is real, has real hubs and is above Tier S; the synthetic fixture is flat and small; replication adds size, not structure (§1.3, §3.4). LS-009 already permits revising tiers with measurements. |
| 7 | Merge gate | **Both:** required checks (including the real-backend project) through branch protection on `main`, and one independent review of the final diff. | CI caught the only defect that got past review in slice 2; plan review caught the most defects overall [S]. `main` is unprotected today [S]. |
| 8 | Add a `develop` branch? | **No.** Tag releases on `main`. | One contributor, no downstream consumers; `develop` would double the release pull requests. |
| 10 | Adopt the related project's two git rules? | **Reject both.** | They conflict with the pull-request merge policy in `docs/next-steps.md` §2. |
| 11 | Which paper angle? | **System or demo paper first,** then the resource paper once the licence question (12b) clears; the combined paper as a later journal extension. | Path (b) is mostly engineering already planned; path (c) is gated by rights and data quality (§2.6). Venue deadlines [N]. |
| 12 | Lab buy-in, data rights, authorship | **Split** into 12a (use in this project: decided), 12b (licence for a public release of the derived RDF: open) and 12c (lab buy-in and authorship: open; agree before writing). | The spike report records 12a as settled and also that the upstream declares no licence and links to third-party recipe sites [S]. Committing a sample of converted recipe RDF for CI also depends on 12b. |
| 13 | How the two repositories relate | **Link through the API;** no merge. Restate PNG-001 to allow inbound entity links; keep the converter here, pinned to an upstream commit. | Matches the source document's Graph Service API, which keeps that API unchanged when reasoning is added; F2 step 1 and A7 provide the link surface. |
| 14 | `requires-python` | **Set `>=3.11`;** test 3.11 and the current release in CI. | The code uses 3.11 features; CI runs 3.12 and local development 3.14. |
| New | May `compare` gain an additive field to report truncated shared neighbours? | **Yes,** a count plus a bounded sample (GQ-102 allows additive changes). | Compare returns every shared neighbour (3,067 for "salt" and "oil"); LS-003 forbids silent truncation, and the drafted slice allows no API change. |

---

## 5. What to Keep As It Is

- **Boundaries:** GraphQL as the only public boundary; Strawberry with snake_case field names and a generated SDL snapshot; storage-neutral domain dataclasses and Protocol ports, with SPARQL and pyoxigraph only in adapters and ingestion [S].
- **Store:** embedded Oxigraph opened read-only, one directory per content-addressed build, atomic pointer writes, rollback through `previous_build_id`, named-graph provenance, offline reasoning (AR-107) with HermiT isolated in a subprocess. Point operations stay flat to 2.27M triples; startup is 2–3 s at every size [S].
- **Request path:** the error boundary and `process_errors` that mask internals; the fragment-safe depth and field guard; opaque cursors that reject a changed filter; path outcomes returned as data with a status; the expansion preview; honest `"unknown"` build status.
- **Frontend:** the pure `graphWorkspaceReducer` with budget enforcement, request-ID sequencing and per-filter continuation storage; `AbortController` support in `api/graph.ts`; the lazy cosmos.gl chunk and its error boundary; the session schema, compatibility and file modules, and on-demand share links; strict TypeScript with `verbatimModuleSyntax`.
- **Tests:** the real-backend Playwright project with temporary stores and no mocks; `graph/state.test.ts`; the LF regression test for vendored RDF; the pinned linter; CI's current speed.
- **Process:** pull requests merged on GitHub with merge commits; dated status reports kept as records.

---

## 6. The Next Remediation Slice

**Verdict: go ahead, in three pull requests, in this order:** (3a) CI and contract checks, with the four follow-ups; (3b) backend bounds; (3c) frontend controls. Each is smaller than slice 2, and 3a puts the gate in place before the other two land.

### 6.1 Drafted items

| Drafted item | Verdict | How or until when |
|---|---|---|
| Follow-up: log the original cause behind `INTERNAL_ERROR` | **Go** | As drafted (3a). |
| Follow-up: choose `INVALID_CURSOR` by exception type | **Go** | As drafted (3a). |
| Follow-up: one undo step per preview confirmation | **Go** | In 3c, together with F1 (same handler). |
| Follow-up: report the HermiT worker's own error message | **Go** | As drafted (3a); add R3 (artefact triple, recorded consistency). |
| C7: limits inside the search and list SPARQL, stable `ORDER BY` | **Change** | (a) Match labels and alternate labels by substring, and IRIs by local name, compact form or exact full IRI (SD-001), never by substring of the full IRI. (b) Avoid hydrating every match: have SPARQL return IRIs only, count them, and hydrate only the page. This is one pass with an exact total; a separate `COUNT` query would cost a second scan of about the same length. Record that SD-004's "limits in the query or index" waits for an index. (c) Page hub expansions before hydrating entities, allowing for neighbours that hydrate to nothing, and cache predicate labels in the expansion loop (`repository.py:415`). (d) Check the path's visited budget when neighbours are queued. (e) Replace Python-side counting in the class and property lists with SPARQL aggregates, and cache the overview and lists by build ID (S2). API shape unchanged (3b). |
| C7: validate `limit` and `offset` at the API | **Change** | Validate once in the service layer (A2), not per resolver; maxima from the profile `limits` with a default of at least 250 (no requirement sets one); record the SD-004 interim (offset now, cursor later) in `docs/next-steps.md`. |
| C7: pass deadlines to path, compare and expand | **Change** | Also check the deadline in search hydration, the list functions, class instances and every other Python result loop (S1). Leave admission control until after 3b, sized against the new numbers. |
| C7 exit: latency before and after on the recipe store | **Go** | Add: search "recipes" returns label matches only; 8 concurrent common-word searches complete without `TIMEOUT`. |
| C9: search namespace filter | **Go** | As drafted (3c). |
| C9: "Filter by predicate" only for traversable predicates, cleared by Reset | **Change** | Define its semantics together with F1; Reset restores the default filters. |
| C9: reduced-motion toggle affects the canvas | **Go** | Use the reduced-motion context in `CytoscapeGraph.tsx` (F4). |
| C9: pass `knownIris` on session restore | **Change** | A real `knownIris` needs a server existence check: a batch query or many lookups, an API change the slice excludes. In 3c, call `checkCompatibility` on the auto-restore path (build and profile mismatch warning, no per-entity check); move `knownIris` to F2 step 2. |
| C9: table direction column | **Go** | As drafted. |
| C9: Ctrl+K inside inputs | **Go** | As drafted; merge the two keyboard listeners if it is no extra work. |
| C14: property-kind vocabulary | **Change** | Also remove `'FOUND'` from the path status type and handlers, and correct the Playwright mock, the `inspector.spec.ts` assertions, the Vitest fixtures and `tests/shared/graphql_fixtures.py` that encode the old values; T2's checks guard the result. |
| C9: canvas selection sync and dragged positions | **Go** | Feasible inside `CytoscapeGraph.tsx` without restructuring `App.tsx` (F4). |
| CI: ESLint | **Go** | As drafted (3a). |
| CI: both Playwright projects | **Change** | Separate steps; `real-backend` required, `chromium` advisory until T2 and T3; mocked timing and memory specs out of the gate; one retry, with retried tests reported; trace upload on failure. |
| CI: `setup-java` | **Go** | As a version pin; the HermiT tests already pass on hosted runners. |
| CI: triggers | **Change** | Pull requests into `main` already trigger CI. Drop the `sprint-*` patterns; add `workflow_dispatch`; open a draft pull request at branch creation; test Python 3.11; move Node to a supported release; enable branch protection on `main` with the required checks. |
| Held: C4, C10, C11, `App.tsx` split, multi-hop, design tokens, API changes beyond validation, build/promote separation | **Hold, with one exception** | Move F2 step 1 (minimal C10) into 3c. C4-lite is the next slice (P1); the `App.tsx` split follows slice 3 (F3); C11 step 1 (A3) may join 3b if there is room; multi-hop waits for decision 4; build/promote waits for B1; design tokens wait for F3. The compare cap waits for the new decision in §4. |

### 6.2 What the slice is missing, in priority order

1. **Minimal C10 (F2 step 1):** stop mirroring the graph into the URL, read and clear deep links once, clear the hash on Reset, suspend auto-save after a deep-link load (3c). S–M.
2. **Search correctness and aggregate counts:** the namespace-safe matching and SPARQL aggregates with a build-keyed cache in the C7 change above (3b). S.
3. **Branch protection and contract checks (T1, T2 steps 1–2):** required checks on `main`; schema snapshot test; document and mock-response validation (3a). S.
4. **"Load more" after a preview confirmation (F1):** lookup by confirmed groups; restore the panel after a subset confirmation; a real-backend test (3c). S–M.
5. **Real-store tests (T4):** compare, path deadline and budget branches (3b). S.
6. **Documentation:** split decision 12; correct `docs/deployment-model.md`; make the converter's input paths required arguments (any pull request). S.

---

## 7. Proposed Roadmap

| # | Milestone | Exit criteria |
|---|---|---|
| 5 | **Scope decisions** (documentation only; can run alongside 6) | Decisions 1, 2, 5 and 6 made and marked in `docs/next-steps.md` §4; the Ontodia superseding ADR, the explanation deferral and the reasoning-profiles ADR (R1) recorded; the spec revision for §26 items 3, 7, 8 and 9 and the restated scale gates (A1) merged; requirement text marked, not deleted. |
| 6 | **Slice 3a: the gate** | Branch protection on `main` requires pytest, vitest, ESLint, the build and the real-backend project; the pull request's own CI run shows both Playwright projects with their test counts, the schema snapshot check and the document and mock validation; the four follow-ups merged. |
| 7 | **Slice 3b: bounded, correct backend** | On the recipe store: search "recipes" returns label matches only; search "Paneer" p95 under 300 ms; a 50-node hub page under 500 ms; `list_properties` under 500 ms; the overview served from a build-keyed cache after its first request; 8 concurrent common-word searches complete without `TIMEOUT`; limit, offset, deadline and budget tests pass against a real temporary store. |
| 8 | **Slice 3c: frontend controls** | Each control has a real-backend test that failed before the fix; a reload keeps the graph and its edges; opening a shared link does not overwrite the stored session; a subset preview confirmation followed by "Load more" reaches page two and leaves the filter panel as it was. |
| 9 | **C4-lite** | Semantic kind from `rdf:type`; asserted and inferred types split by graph, checked on Wine; a recipe shows its times, servings and source URL in the inspector, in a real-backend test on the recipe store; the additive datatype field in the schema snapshot. |
| 10 | **First demo** (if decisions 6, 11 and 12 point to the recipe data) | Language selector wired or hidden; the recipe build reproducible from a pinned upstream commit with required converter arguments; a real-backend suite on the recipe store; the restated NF-001 targets met and recorded with hardware. |
| 11 | **Structure** | `App.tsx` split in stages (F3) with the expansion controller unit-tested; F2 step 2 (per-profile session, compatibility on every restore path); C11 removal (A3); admission control sized against current numbers (S1); build, verify and opt-in promote (B1); one active build at startup (A5). |
| 12 | **Paper track** | For the demo paper: inferred facts with explanations, on Wine with HermiT or on an enriched recipe TBox (R1, R2), a user-study protocol and latency at a stated size and hardware. For the resource paper: decision 12b settled, a licence, ingredient normalisation and a citable dump. Build-time summaries (S2) when a Tier M dataset is agreed. |

---

## 8. What Could Not Be Verified, and Why

- **Tier M itself.** No 10M-triple store was built, for lack of disk space; the 10M column is an extrapolation from 0.24M, 1.14M and 2.27M of replicated data, and the ×10 store was bulk-loaded rather than built through the project pipeline, which exceeded the memory limit set for the runs at that size [S].
- **HermiT on the full recipe data, and HermiT on Wine with its imports.** Not run: free memory was below a safe level for a JVM of that size.
- **Why today's latencies are 2.3–2.6× faster than on 2026-12-07.** Not found.
- **Absolute CPU figures.** Windows CPU accounting was unreliable, so CPU was used only as a trend.
- **The mechanism behind concurrent row-heavy searches running slower than serial ones.** GIL hand-over per result row is likely [N].
- **End-to-end CI runtime and flakiness on hosted runners.** Playwright was run locally only.
- **Reactodia's state and React 19 compatibility, owlready2's and Openllet's explanation features, and venue deadlines** [N].
- **The per-requirement status estimate.** About 60 of the 154 MUST rows are judgement carried forward from the 2026-11-21 table [S].
- **The main FKG repository's code.** Not reviewed.
- **Runtime effects of the restored-position race and of the canvas restyle cost** (F2, F4) [N].

---

## 9. Verification Results

Each high-priority recommendation and its evidence were checked a second time: every citation against the code and every measurement, and the case against the recommendation was argued. The backend recommendations and the scope, CI and frontend recommendations were checked separately, and the cheaper alternatives for counts and search totals were re-measured.

| Recommendation (initial form) | Verdict | What changed in this report |
|---|---|---|
| A1 Re-scope through ADRs | **Upheld with changes** | Framed as a proposal for decisions 1, 5, 6, 12 and 13. Ontodia superseded by one ADR under §26 items 1 and 5 instead of the RO-009 spike path. A spec revision added for §26 items 3, 7, 8 and 9, which ADRs do not reach. SHOULD requirements dropped from the ADR list. Scale gates restated at measured sizes under LS-009, with replication only as a stress test. The paraphrase of the source document corrected: "if required" qualifies moving to an RDF store, reasoning is a Phase 3 item, and the source also asks for entity linking. |
| P1 Recipe demo first, widened C7, then C4-lite | **Upheld with changes** | The widened C7 items justified as bugs on any dataset; the search collision measured as a correctness bug (99 label matches against 16,935). IRI matching kept by local name, compact form or exact IRI, as SD-001 requires. A one-pass IRI count replaces the separate `COUNT`, which costs a second scan; the earlier "28 ms" comparison was against a plain label scan and was removed. Compare's count-plus-sample moved to a new decision, since it needs an additive field. C4-lite justified on any ontology. The demo framing made conditional on decisions 6, 11 and 12. |
| S1 Bound the request path | **Downgraded to Medium** | The 11.2 s wait is one stall in 55 probes (median 15.5 ms), not sustained blocking. The eight timeouts reflect serialisation among the searches, not executor queueing. Work continues about 73 s after the timeout (not 89 s). Deadline checks now; a two-lane admission design after the bounds land, because a single pool only moves the queue and loop checks cannot interrupt one long aggregate. |
| S2 Precompute summaries and a label index | **Downgraded to Medium** | A cheaper option was measured: SPARQL aggregates cut property counts from 1,553 ms to about 110 ms, and the overview can be cached by build ID. Build-time summaries wait for an agreed Tier M dataset; a text index waits for a search target. |
| R1 Decisions 1 and 2 | **Upheld with changes** | "No full OWL 2 DL" limited to the recipe builds. HermiT kept for axiom-rich ontologies such as Wine, whose parity closure is materially incomplete. Builds labelled non-DL rather than renamed. Rule-provenance explanations added as the low-cost route. An Openllet comparison added (RS-002). |
| T1 and T2 CI as the gate, with contract checks | **Upheld with changes** | Slice 3 is credited for what it already plans. The net-new items made explicit: branch protection (`main` is unprotected), the real-backend project as the required browser check, retries surfaced, and mocked timing specs removed from the gate. Mock-response validation added, because the query documents already match the schema and the drift is in mock responses. T2 set to Medium. |
| F1 Preview-filter semantics | **Downgraded to Medium** | The reducer already stores cursors per request filter (`state.ts:651`); the defect is the panel-keyed lookup and the narrowed filter left behind for the next entity. The change now fixes the lookup and restores the panel, with a notice-text fix as the interim. |
| F2 Split C10 | **Upheld with changes** | Share links confirmed to survive removing the hash mirror. Auto-save suspended after a deep-link load. Server resolution of linked entities deferred until a batch lookup exists. The 600-IRI real-backend deep-link scenario and the session-test workaround named as tests to update. The live-bookmark behaviour change noted for `README.md`. |

Two citation ranges were also corrected (`docs/ontology-graph-explorer-requirements.md:1469` and `:1476-1477` for §26 items 1 and 5; `semantic_repository.py:114-123` for the placeholders). Every other cited line and every measurement was confirmed.
