# Next Steps

Started 2026-11-28 after the code audit; last updated 2027-01-02. This file tracks what has landed, the remediation still to do, the open decisions and the long-run objectives. Update it as work lands. Mark answered decisions in place, so that the numbers other documents cite stay stable.

Background: `docs/project-status-2026-11-21.md` (what is broken and why).

## 1. Milestones

| # | Work | Done when | Status |
|---|---|---|---|
| 1 | Bring `sprint-2/cytoscape` into `main` through a pull request and a merge commit | `origin/main` has the work, CI on `main` is green or explained | **Done** (`PR #2` merged into `main` at `a0de6d8`) |
| 2 | Spike: load the main FKG repository's recipe data into this explorer | Explorer runs on the real data; findings in `docs/spikes/` | **Done** (`PR #4` merged into `main` at `9f68df0`) |
| 3 | Remediation, first slice: a real-backend browser test project, stop inventing status (C5), one reducer for graph state (C1, C2) | New tests pass against the real backend; pull request open | **Done** (`PR #6` merged into `main` at `9d39051`) |
| 4 | Remediation, second slice: "Load more" (C3), the HermiT build call (C6), the fragment bypass and stable error codes (C8), rollback and XML entity bounds (C12), serious accessibility violations (C13), tests that could not fail | New tests fail before the fix and pass after it, including against the real backend; CI green | **Done** (`PR #8` merged into `main` at `6efdb38`) |
| 5 | Scope decisions: documentation only; can run alongside 6 | Decisions 1, 2, 5 and 6 are made and marked in section 4; the Ontodia superseding ADR and the ADR for reasoning and explanations are recorded; the spec revision for Definition of Done (§26) items 3, 7, 8 and 9 and the restated scale gates is merged; requirement text is marked, not deleted | In progress (the decisions are made; the ADRs and the spec revision remain) |
| 6 | Slice 3a: the gate (section 3, item 12) | Branch protection on `main` requires pytest, vitest, ESLint, the build and the real-backend browser project; the pull request's CI run shows both Playwright projects with their test counts, the schema snapshot check and the document and mock validation; the 3a follow-ups are merged | **Done** (`PR #14` merged into `main` at `af22d52`) |
| 7 | Slice 3b: bounded, correct backend; after 6 | On the recipe store: search "recipes" returns label matches only; search "Paneer" p95 under 300 ms; a 50-node hub page under 500 ms; `list_properties` under 500 ms; the overview served from a build-keyed cache after its first request; 8 concurrent common-word searches complete without `TIMEOUT`; limit, offset, deadline and budget tests pass against a real temporary store | **Done** (on the 241,805-triple recipe store, busy laptop, p95: "salt" 50-node page 125 ms vs 1,153 ms, `list_properties` 5 ms vs 2,627 ms, overview after its first request 6 ms vs 7,511 ms, 8 concurrent "recipes" searches with no timeouts vs 8 timeouts, "recipes" 99 matches vs 16,935; "Paneer" (342 matches) is faster than on `main` at p50 ~240 ms vs 300 ms, while p95 was 345–375 ms on the busy laptop and still needs to be confirmed against the 300 ms target on an idle machine) |
| 8 | Slice 3c: frontend controls; after 7 | Each control has a real-backend test that failed before the fix; a reload keeps the graph and its edges; opening a shared link does not overwrite the stored session; a subset preview confirmation followed by "Load more" reaches page two and leaves the filter panel as it was | **Done** (in slice 3c) |
| 9 | C4-lite; after slice 3 (6-8) | Semantic kind comes from `rdf:type`; asserted and inferred types are split by graph, checked on Wine; a recipe shows its times, servings and source URL in the inspector, in a real-backend test on the recipe store; the additive datatype field is in the schema snapshot | **Built** (`semantic_kind` derived from `rdf:type`, asserted/inferred types split by named graph preserving overlap, profile labels/descriptions and typed literal annotations with nullable `datatype`, lossless-only decimal float conversion (returns None when float loses precision) and bounded XSD normalization, hardened inspector links/images/kind checks, Wine and `recipe_sample.ttl` real-backend specs; explanations and full OWL 2 DL reasoning/validation wait on decisions 1 and 2; remaining C4 items in section 3 item 8) |
| 10 | First demo; after 9, if decisions 6, 11 and 12 point to the recipe data | The language selector is wired or hidden; the recipe build is reproducible from a pinned upstream commit with required converter arguments; a real-backend suite runs on the recipe store; the restated performance (NF-001) targets are met and recorded with the hardware | Not started |
| 11 | Structure; after slice 3 (6-8) | `App.tsx` is split in stages with a unit-tested expansion controller; the rest of C10 (per-profile sessions, compatibility checked on every restore path); the legacy fields are removed (C11); admission control is sized against current measurements; build, verify and opt-in promote; one active build resolved at startup | Not started |
| 12 | Paper track (section 5.4); depends on decisions 1, 2, 11 and 12 | For a system or demo paper: inferred facts with explanations, on Wine with HermiT or on an enriched recipe TBox, a user-study protocol and latency figures at a stated size and hardware. For a resource paper: data rights (decision 12) settled, a licence, ingredient normalisation and a citable dump. Build-time summaries follow when a Tier M dataset is agreed | Not started |

Milestones 5-12 are condensed from section 7 of `docs/architecture-audit-2026-12-19.md`.

## 2. Merge policy

Every change reaches `develop` through a pull request that is merged on GitHub with a merge commit once CI passes, and `develop` reaches `main` through a release pull request (see "Contributing" in `README.md`). CI on `main` is a required gate (see decision 7); whether an independent review of the diff is also required remains open.

## 3. Remediation that needs no decision

In priority order. Root-cause IDs refer to section 2 of the status report.

1. **[Done in slice 2] C3, "Load more":** keep a cursor per entity and filter set so page two is reachable. (Remaining: multi-hop waits on decision 4 below.)
2. **[Done in slice 2] C13, accessibility:** fix contrast, name the command-palette input, add focus traps to the explanation and session dialogs; fail the axe test on serious violations. (Remaining: moderate `region` landmarks and canvas node keyboard navigation.)
3. **[Done in slice 2] C6, the one-line build bug:** the `Store.load` call in `ingestion/reasoning.py`, with tests that build using the `hermit` profile. (Slice 3a: `hermit` builds now record `"consistent"` in the build manifest and the HermiT artefact triple is dropped. Remaining: validation reporting, mapping a failing worker to "inconsistent", and explanations, in scope since decisions 1 and 2 below.)
4. **[Done in slice 2] C12, lifecycle:** record the previous build in both pointer writers so rollback works; bound XML entity expansion. (Remaining: separating build from promote.)
5. **[Done in slice 2] C8, limits and errors:** fix the fragment bypass in `api/security.py`; map every exception to a stable error code. (Remaining: authentication waits on decision 3 below; rate and size limits and the telemetry operation name remain.)
6. **[Done in slice 3b] C7, bounds:** put limits in the search and list queries, validate limit arguments, pass deadlines through to path and comparison.
7. **[Done in slice 3c] C9 and C14, inert controls and value drift:** wire or remove each dead control; align the property-kind vocabulary between API and UI.
8. **[Partially done in C4-lite] C4, semantic placeholders:** `get_resource_metadata` derives `semantic_kind` from `rdf:type`, splits asserted versus inferred types by named graph (preserving overlap), extracts profile labels/descriptions and literal annotations with nullable `datatype` and safe normalized values, and the inspector enforces exact kind routing and hardened external URL/image rendering. Still open: class restrictions, transitive hierarchy/closure splitting, `aliases`, `get_class_instances` entity `kind`, `get_active_profile` predicate metadata, and `PropertyInfo.property_kind` for annotation, RDF, characteristic-only object, and functional-only properties. Explanations (`get_explanation`) and full OWL 2 DL reasoning/validation wait on decisions 1 and 2 below.
9. **[Done in slice 3a] CI:** add ESLint and the browser tests, widen the branch triggers.
10. **[Done in slice 2] Tests that cannot fail:** remove the `try/except: pass` patterns in `tests/test_serialization.py` and `tests/test_parser_security.py`.
11. **Follow-ups to slice 2,** all small:
    - [Done in slice 3a] Log the original cause when a resolver error becomes `INTERNAL_ERROR`. `_raise_graphql_error` (`api/graphql_schema.py:612-646`) raises `from None`, so the server log loses the traceback.
    - [Done in slice 3a] Choose `INVALID_CURSOR` from the exception type, not by finding "cursor" in the message (`services/graph_service.py:146`).
    - [Done in slice 3c] Record one undo step per preview confirmation. A confirmation that mixes directions pushes one history entry per direction (`frontend/src/App.tsx`, the bucket loop around line 744).
    - [Done in slice 3a] Report the HermiT worker's own error message. Its diagnostics preferred stderr, where owlready2's normal banner hid that message (`ingestion/reasoners/hermit_provider.py`). Reporting every worker failure as "inconsistent" is the larger C6 problem, in scope since decision 2.
12. **Slice 3 split (2026-12-19).** Slice 3 lands as three pull requests, after a docs pull request:
    - [Done in slice 3a] 3a, the gate: item 9 and item 11 bullets 1, 2 and 4, plus stripping the HermiT artefact triple, recording build consistency, and contract checks.
    - [Done in slice 3b] 3b, bounds: item 6, plus the first step of C11 (deprecate the five legacy fields without removing them) and a cap on `compare`.
    - [Done in slice 3c] 3c, inert controls: item 7, item 11 bullet 3, and the first step of C10 (stop mirroring the graph into the URL).
    - Held: C4-lite, the `App.tsx` split, the second step of C10 (including `knownIris`), the second step of C11, admission control, deleting the legacy GraphDB adapter, resolving one active build at startup and aligning the error model, pruning the mocked browser project, relevance ranking, design tokens, language selection, and the "Show instances", "Show subclasses", legend pills and GPU fallback notice controls pending a decision.
13. **Search interim (SD-004):** offset pagination now, cursors later; limits move into the query once a text index exists; relevance ranking is a follow-up.

## 4. Open decisions

Work that depends on one of these waits until it is decided.

**From the status report, section 9.5**

1. **Is the "Why?" explanation in scope?** **Decided 2027-01-02: yes.** Inferred facts get real justifications. A trial on Wine shows a route: the Pellet 2.3.1 command line bundled with `owlready2` explained a type, a subclass and a property-value inference in 2.5–4 s each with `--method black` (its default method fails with a null pointer error). Still to settle: Pellet's licence terms, cost on a larger ontology, and whether proofs are computed on demand or at build time.
2. **Is full OWL 2 DL reasoning required now?** **Decided 2027-01-02: yes.** A HermiT build of Wine takes about 19 s and infers 756 facts the parity profile misses. It also lacks 754 that parity has, mostly because HermiT's output names only the nearest classes, so a complete build needs HermiT followed by the hierarchy closure. Still to settle: which manifests use it by default, and time and memory limits for a larger ontology.
3. **What is the authentication model?** Public read-only explorer with protected operator commands, or authentication throughout.
4. **Where does multi-hop live?** Server-side bounded traversal, or a corrected client loop.
5. **Sprint 3 (Ontodia prototype):** run its feasibility batch alongside remediation, or wait. **Decided 2027-01-02: dropped for now.** The explorer stays on Cytoscape.js and cosmos.gl.
6. **What counts as the Food ontology for performance gates?** Extend the synthetic fixture, wait for a real ontology, or restate the gates for the small tier. The recipe spike (`docs/spikes/2026-12-07-fkg-recipes.md`) informs this. **Decided 2027-01-02: the real recipe data.** The richer food ontology joins it when it is available.
7. **What is the merge gate?** **Decided 2026-12-19 for CI:** branch protection on `main` requires the `backend (py3.11)`, `backend (py3.15)`, `frontend-unit`, `frontend-lint`, `frontend-build` and `e2e-real-backend` checks, and applies to administrators; `e2e-chromium` is advisory. Still open: whether an independent review of the diff is also a merge gate.

**Added 2026-11-28**

8. **Add a `develop` branch?** With one, work integrates there and reaches `main` in releases. Without it, every pull request merges straight into `main`. **Decided 2027-01-02: yes.** Work integrates on `develop` and reaches `main` in release pull requests.
9. **Decided 2026-12-19: old branches and worktrees deleted.** The merged sprint, batch and feature branches were deleted locally and on GitHub, along with four stale worktrees. Every commit they held is reachable from `main`.
10. **Adopt two git rules from a related project?** They are committing small changes directly to `main`, and merging locally with `git merge --no-ff`. Neither is used here; both conflict with the pull-request workflow in section 2.
11. **Which paper angle?** See section 5.4.
12. **Lab buy-in and data rights** for the recipe dataset, and authorship with the main repository's authors.
13. **How the two repositories relate:** linked through the API, or merged. Requirement PNG-001 currently puts Typesense search out of this project's scope.
14. **Decided 2026-12-19:** `requires-python >=3.11`, tested on 3.11 and the newest supported version in CI.

**Added 2026-12-19**

15. **Decided 2026-12-19: bounded comparison.** `compare` returns a bounded sample of `shared_neighbors`, sized by the profile `limits`, with additive fields for the total and a truncated flag (LS-003, GQ-102). Implemented in slice 3b.

## 5. Long-run objectives

Four long-run objectives and the current thinking on each. These are plans and opinions, not findings.

### 5.1 Polish the UI and UX

- Polish was blocked on C1, C2 and C5, because the canvas reset itself; slice 1 fixed them.
- Design tokens can start any time. Slice 2 fixed the serious contrast violations.
- Two things to settle early: a design-token file (colours, spacing, type) to replace the inline styles in `App.tsx`, and one component style for the three panels.

### 5.2 3D assets and 3D pages without paid tools

- Free route, to be checked against current terms: React Three Fiber with drei for the web side; Blender for modelling; Spline's free tier for quick scenes; open-weight image-to-3D models such as Hunyuan3D or TRELLIS, run locally; free asset libraries such as Poly Haven.
- Where it helps this project: a landing or project page.
- Where not to use it: the explorer itself. Three-dimensional node-link views usually read worse than two-dimensional ones, they work against the accessibility requirements (AX-001 to AX-006), and the bundle-isolation requirement (NF-008) means any 3D code must be split out of the main bundle.

### 5.3 The main FKG repository

Surveyed on 2026-11-28 from its README, layout, dependencies and git log; its code has not been reviewed.

- Repository: `fkg-india/Web-App-for-FKG.in`.
- What it is: a recipe search product. Next.js 14, FastAPI, Typesense with multilingual embeddings, an LLM query parser, Whisper voice search.
- Data: 9,668 recipes and 4,217 ingredients with aliases, as JSONL. No ontology or graph.
- History: 44 commits, the last on 2026-06-08, by other authors.
- What each could give the other: their data gives this explorer a real knowledge graph in place of the synthetic fixture; this graph could give their search an "explore this ingredient or dish" view and entity linking.
- Working assumption until decision 13 is made: link through the API rather than merge the codebases. The recipe spike (`docs/spikes/2026-12-07-fkg-recipes.md`) shows the data loads into this explorer.

### 5.4 Publication

The venues below are candidates; their tracks and deadlines still need checking.

| Angle | Possible venues | Needs |
|---|---|---|
| System or demo paper on the ontology-neutral explorer | ISWC or ESWC posters and demos; the VOILA workshop on visualising ontologies and linked data | A working system and a small user study |
| Resource paper on an Indian Food knowledge graph built from the lab's data | ISWC resources track; Semantic Web Journal | Data rights, a documented pipeline, a public release |

Preferred: both combined, a real food knowledge graph with the explorer over it. A claim of "semantic transparency" needs real inference and the "Why?" explanation to work, which ties this to decisions 1 and 2.

Experiments a paper would likely need, none started: a task-based user study comparing the explorer with a baseline; a comparison of how asserted and inferred facts are presented; real latency figures at a stated data size.

## 6. Where things are

| What | Where |
|---|---|
| Defects and their causes | `docs/project-status-2026-11-21.md` |
| File map | `docs/repo-map.md` |
| API schema | `docs/schema.graphql` |
| Commands, quick start, contribution and git rules | `README.md` |
