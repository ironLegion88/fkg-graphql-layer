# Next Steps

Written 2026-11-28, at the end of the audit session. This is the owner's parking place: what is under way, what is waiting on a decision, and the long-run objectives. Update it as work lands; move answered decisions out of the parked list.

Background: `docs/project-status-2026-11-21.md` (what is broken and why). Agents start from `AGENTS.md`.

## 1. Under way

Handed to the next agent in `docs/next-agent-prompt.md`. All three are needed whatever is decided later.

| # | Work | Done when | Status |
|---|---|---|---|
| 1 | Bring `sprint-2/cytoscape` into `main` through a pull request and a merge commit | `origin/main` has the work, CI on `main` is green or explained | **Done** (`PR #2` merged into `main` at `a0de6d8`) |
| 2 | Spike: load the main FKG repository's recipe data into this explorer | Explorer runs on the real data; findings in `docs/spikes/` | **Done** (`PR #4` merged into `main` at `9f68df0`) |
| 3 | Remediation, first slice: a real-backend browser test project, stop inventing status (C5), one reducer for graph state (C1, C2) | New tests pass against the real backend; pull request open | **Done** (`PR #6` merged into `main` at `9d39051`) |

## 2. Only the owner can do these

- **Rotate the key in `api.ps1`.** It was never committed, but it is in plain text on disk.
- **Approve merges into `main`.** The spike and remediation pull requests will wait for this.

## 3. Remediation that needs no decision, after the first slice

In the order I would take them. Root-cause IDs refer to the status report, section 2.

1. **[Done in slice 2] C3, "Load more":** keep a cursor per entity and filter set so page two is reachable. (Remaining: multi-hop waits on decision 4 below.)
2. **[Done in slice 2] C13, accessibility:** fix contrast, name the command-palette input, add focus traps to the explanation and session dialogs; fail the axe test on serious violations. (Remaining: moderate `region` landmarks and canvas node keyboard navigation.)
3. **[Done in slice 2] C6, the one-line build bug:** the `Store.load` call in `ingestion/reasoning.py`, with tests that build using the `hermit` profile. (Remaining: consistency/validation reporting and explanations wait on decisions 1–2 below.)
4. **[Done in slice 2] C12, lifecycle:** record the previous build in both pointer writers so rollback works; bound XML entity expansion. (Remaining: separating build from promote.)
5. **[Done in slice 2] C8, limits and errors:** fix the fragment bypass in `api/security.py`; map every exception to a stable error code. (Remaining: auth waits on decision 3 below; rate/size limits and telemetry operation name remain.)
6. **C7, bounds:** put limits in the search and list queries, validate limit arguments, pass deadlines through to path and comparison.
7. **C9 and C14, inert controls and value drift:** wire or remove each dead control; align the property-kind vocabulary between API and UI.
8. **C4, semantic placeholders:** real kinds, asserted versus inferred types by graph, restrictions, annotations, literal values. Large; plan it separately.
9. **CI:** add ESLint and the browser tests, widen the branch triggers.
10. **[Done in slice 2] Tests that cannot fail:** remove the `try/except: pass` patterns in `tests/test_serialization.py` and `tests/test_parser_security.py`.

## 4. Parked decisions

Nothing below should be acted on until the owner answers.

**From the status report, section 9.5**

1. **Is the "Why?" explanation in scope?** Implement real justifications (large, may need another reasoner), or defer formally and return the unavailable code.
2. **Is full OWL 2 DL reasoning required now?** Repair and default to HermiT, or accept the parity profile and label builds as non-DL.
3. **What is the authentication model?** Public read-only explorer with protected operator commands, or authentication throughout.
4. **Where does multi-hop live?** Server-side bounded traversal, or a corrected client loop.
5. **Sprint 3 (Ontodia prototype):** run its feasibility batch alongside remediation, or wait.
6. **What counts as the Food ontology for performance gates?** Extend the synthetic fixture, wait for a real ontology, or restate the gates for the small tier. The spike in Task 2 informs this.
7. **Who verifies "done"?** The five-role workflow in `AGENTS.md` is now the default; confirm it, and whether green CI on the branch is also required before a merge.

**New on 2026-11-28**

8. **Add a `develop` branch?** The global preferences use one where it exists. Without it, every merge needs the owner's approval because it goes into `main`.
9. **Old branches and worktrees.** About twenty merged `batch-*` and `feat/*` branches, four empty underscore-named branches, and four Antigravity worktrees remain. Delete, tag, or keep.
10. **Two git rules from the other project were not adopted** because they contradict the global preferences: committing small changes directly to `main`, and merging locally with `git merge --no-ff`. Say so if you want them here after all.
11. **Paper angle** (see section 5).
12. **Lab buy-in and data rights** for the recipe dataset, and authorship with the main repository's authors.
13. **How the two repositories relate:** linked through the API, or merged. Requirement PNG-001 currently puts Typesense search out of this project's scope.
14. **Correct `requires-python`** in `pyproject.toml` to 3.11, or change the code to run on 3.10.

## 5. Long-run objectives

The owner's four objectives, with my view at the time. These are opinions, not findings.

### 5.1 Polish the UI and UX

- Start after remediation items C1, C2 and C5; polishing a canvas that wipes itself is wasted.
- Contrast and design tokens can start any time and also close an accessibility gate.
- Connect a browser-driving MCP server (Playwright or Chrome DevTools) so an agent can see what it changes. None was connected in the audit session; I drove the browser with scripts.
- Two things to settle early: a design-token file (colours, spacing, type) to replace the inline styles in `App.tsx`, and one component style for the three panels.

### 5.2 3D assets and 3D pages without paid tools

- Free route, from memory and to be checked against current terms: React Three Fiber with drei for the web side; Blender for modelling; Spline's free tier for quick scenes; open-weight image-to-3D models such as Hunyuan3D or TRELLIS, run locally; free asset libraries such as Poly Haven.
- Where it helps this project: a landing or project page.
- Where I would not use it: the explorer itself. Three-dimensional node-link views usually read worse than two-dimensional ones, they work against the accessibility requirements (AX-001 to AX-006), and the bundle-isolation requirement (NF-008) means any 3D code must be split out of the main bundle.

### 5.3 The main FKG repository

First look only, on 2026-11-28: its README top, layout, dependencies and git log. Its code was not read.

- Location: `D:\Ashoka\Summer 2026\Food Computing Lab\Web-App-for-FKG.in` (remote `fkg-india/Web-App-for-FKG.in`).
- What it is: a recipe search product. Next.js 14, FastAPI, Typesense with multilingual embeddings, an LLM query parser, Whisper voice search.
- Data: 9,668 recipes and 4,217 ingredients with aliases, as JSONL. No ontology or graph.
- History: 44 commits, the last on 2026-06-08, by other authors.
- What each could give the other: their data gives this explorer a real knowledge graph in place of the synthetic fixture; this graph could give their search an "explore this ingredient or dish" view and entity linking.
- My view: link through the API, do not merge the codebases. Task 2 tests whether the data is worth it.

### 5.4 Publication

Venue names are from memory. Tracks and deadlines were not checked.

| Angle | Possible venues | Needs |
|---|---|---|
| System or demo paper on the ontology-neutral explorer | ISWC or ESWC posters and demos; the VOILA workshop on visualising ontologies and linked data | A working system and a small user study |
| Resource paper on an Indian Food knowledge graph built from the lab's data | ISWC resources track; Semantic Web Journal | Data rights, a documented pipeline, a public release |
| Case study on agent-built software whose completion reports did not match the code | Software-engineering workshops on AI-assisted development | More than one project to be convincing |

My pick: the first two combined, a real food knowledge graph with the explorer over it. A claim of "semantic transparency" needs real inference and the "Why?" explanation to work, which ties this to parked decisions 1 and 2.

Experiments a paper would likely need, none started: a task-based user study comparing the explorer with a baseline; a comparison of how asserted and inferred facts are presented; real latency figures at a stated data size.

## 6. Where things are

| What | Where |
|---|---|
| Prompt for the next agent | `docs/next-agent-prompt.md` |
| Defects and their causes | `docs/project-status-2026-11-21.md` |
| File map | `docs/repo-map.md` |
| API schema | `docs/schema.graphql` |
| Rules for agents | `AGENTS.md` |
| Global git preferences | The owner's user-level `CLAUDE.md` (outside this repository) |
