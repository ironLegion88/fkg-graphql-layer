# Next Steps

Started 2026-11-28 after the code audit; last updated 2026-12-19. This file tracks what has landed, the remediation still to do, the open decisions and the long-run objectives. Update it as work lands. Mark answered decisions in place, so that the numbers other documents cite stay stable.

Background: `docs/project-status-2026-11-21.md` (what is broken and why).

## 1. Milestones

| # | Work | Done when | Status |
|---|---|---|---|
| 1 | Bring `sprint-2/cytoscape` into `main` through a pull request and a merge commit | `origin/main` has the work, CI on `main` is green or explained | **Done** (`PR #2` merged into `main` at `a0de6d8`) |
| 2 | Spike: load the main FKG repository's recipe data into this explorer | Explorer runs on the real data; findings in `docs/spikes/` | **Done** (`PR #4` merged into `main` at `9f68df0`) |
| 3 | Remediation, first slice: a real-backend browser test project, stop inventing status (C5), one reducer for graph state (C1, C2) | New tests pass against the real backend; pull request open | **Done** (`PR #6` merged into `main` at `9d39051`) |
| 4 | Remediation, second slice: "Load more" (C3), the HermiT build call (C6), the fragment bypass and stable error codes (C8), rollback and XML entity bounds (C12), serious accessibility violations (C13), tests that could not fail | New tests fail before the fix and pass after it, including against the real backend; CI green | **Done** (`PR #8` merged into `main` at `6efdb38`) |

## 2. Merge policy

Every change reaches `main` through a pull request that is merged on GitHub with a merge commit once CI passes (see "Contributing" in `README.md`). Decision 7 settles whether an independent review of the diff is also required.

## 3. Remediation that needs no decision

In priority order. Root-cause IDs refer to section 2 of the status report.

1. **[Done in slice 2] C3, "Load more":** keep a cursor per entity and filter set so page two is reachable. (Remaining: multi-hop waits on decision 4 below.)
2. **[Done in slice 2] C13, accessibility:** fix contrast, name the command-palette input, add focus traps to the explanation and session dialogs; fail the axe test on serious violations. (Remaining: moderate `region` landmarks and canvas node keyboard navigation.)
3. **[Done in slice 2] C6, the one-line build bug:** the `Store.load` call in `ingestion/reasoning.py`, with tests that build using the `hermit` profile. (Remaining: consistency and validation reporting and explanations wait on decisions 1 and 2 below.)
4. **[Done in slice 2] C12, lifecycle:** record the previous build in both pointer writers so rollback works; bound XML entity expansion. (Remaining: separating build from promote.)
5. **[Done in slice 2] C8, limits and errors:** fix the fragment bypass in `api/security.py`; map every exception to a stable error code. (Remaining: authentication waits on decision 3 below; rate and size limits and the telemetry operation name remain.)
6. **C7, bounds:** put limits in the search and list queries, validate limit arguments, pass deadlines through to path and comparison. (Slice 3b.)
7. **C9 and C14, inert controls and value drift:** wire or remove each dead control; align the property-kind vocabulary between API and UI. (Slice 3c.)
8. **C4, semantic placeholders:** real kinds, asserted versus inferred types by graph, restrictions, annotations, literal values. Large; plan it separately.
9. **CI:** add ESLint and the browser tests, widen the branch triggers. (Slice 3a.)
10. **[Done in slice 2] Tests that cannot fail:** remove the `try/except: pass` patterns in `tests/test_serialization.py` and `tests/test_parser_security.py`.
11. **Follow-ups to slice 2,** all small:
    - (3a) Log the original cause when a resolver error becomes `INTERNAL_ERROR`. `_raise_graphql_error` (`api/graphql_schema.py:612-646`) raises `from None`, so the server log loses the traceback.
    - (3a) Choose `INVALID_CURSOR` from the exception type, not by finding "cursor" in the message (`services/graph_service.py:146`).
    - (3c) Record one undo step per preview confirmation. A confirmation that mixes directions pushes one history entry per direction (`frontend/src/App.tsx`, the bucket loop around line 744).
    - (3a) Report the HermiT worker's own error message. Its diagnostics prefer stderr, where owlready2's normal banner hides that message (`ingestion/reasoners/hermit_provider.py:75`). Reporting every worker failure as "inconsistent" is the larger C6 problem and waits on decision 2.
12. **Slice 3 split (2026-12-19).** Slice 3 lands as three pull requests, after a docs pull request:
    - 3a, the gate: item 9 and item 11 bullets 1, 2 and 4, plus stripping the HermiT artefact triple, recording build consistency, and contract checks.
    - 3b, bounds: item 6, plus the first step of C11 (deprecate the five legacy fields without removing them) and a cap on `compare`.
    - 3c, inert controls: item 7, item 11 bullet 3, and the first step of C10 (stop mirroring the graph into the URL).
    - Held: C4-lite, the `App.tsx` split, the second step of C10 (including `knownIris`), the second step of C11, admission control, deleting the legacy GraphDB adapter, resolving one active build at startup and aligning the error model, pruning the mocked browser project, relevance ranking, design tokens, language selection, and the "Show instances", "Show subclasses", legend pills and GPU fallback notice controls pending a decision.

## 4. Open decisions

Work that depends on one of these waits until it is decided.

**From the status report, section 9.5**

1. **Is the "Why?" explanation in scope?** Implement real justifications (large, may need another reasoner), or defer formally and return the unavailable code.
2. **Is full OWL 2 DL reasoning required now?** Repair and default to HermiT, or accept the parity profile and label builds as non-DL.
3. **What is the authentication model?** Public read-only explorer with protected operator commands, or authentication throughout.
4. **Where does multi-hop live?** Server-side bounded traversal, or a corrected client loop.
5. **Sprint 3 (Ontodia prototype):** run its feasibility batch alongside remediation, or wait.
6. **What counts as the Food ontology for performance gates?** Extend the synthetic fixture, wait for a real ontology, or restate the gates for the small tier. The recipe spike (`docs/spikes/2026-12-07-fkg-recipes.md`) informs this.
7. **What is the merge gate?** Decide whether green CI on the branch and an independent review of the diff are both required before a merge into `main`.

**Added 2026-11-28**

8. **Add a `develop` branch?** With one, work integrates there and reaches `main` in releases. Without it, every pull request merges straight into `main`.
9. **Decided 2026-12-19: old branches and worktrees deleted.** The merged sprint, batch and feature branches were deleted locally and on GitHub, along with four stale worktrees. Every commit they held is reachable from `main`.
10. **Adopt two git rules from a related project?** They are committing small changes directly to `main`, and merging locally with `git merge --no-ff`. Neither is used here; both conflict with the pull-request workflow in section 2.
11. **Which paper angle?** See section 5.4.
12. **Lab buy-in and data rights** for the recipe dataset, and authorship with the main repository's authors.
13. **How the two repositories relate:** linked through the API, or merged. Requirement PNG-001 currently puts Typesense search out of this project's scope.
14. **Correct `requires-python`** in `pyproject.toml` to 3.11, or change the code to run on 3.10.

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
