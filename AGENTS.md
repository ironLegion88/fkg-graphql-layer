# Agent Guide — FKG GraphQL Layer

Read this first. It is deliberately short. Last verified 2026-11-28 at commit `4fb5516` on `sprint-2/cytoscape`.

## What this is

A FastAPI + Strawberry GraphQL facade over RDF/OWL data in an embedded PyOxigraph store, plus a React + TypeScript ontology explorer (Cytoscape detail view, cosmos.gl overview) in `frontend/`. Stores are built offline by `ingestion/`; the API opens them read-only.

## Where to look, in order

1. **This file** — commands, conventions, traps.
2. **`docs/repo-map.md`** — every source file with its role and line anchors, a feature-to-file table, the `App.tsx` section map, test and document indexes.
3. **`docs/schema.graphql`** — the API contract (generated; 21 queries, no mutations). Read this instead of the 1,097-line `api/graphql_schema.py` when you only need field names and shapes.
4. **`docs/project-status-2026-11-21.md`** — what is broken, grouped by root cause (C1–C14). Read section 2 before touching the area you are working in.
5. **`docs/ontology-graph-explorer-requirements.md`** — only to look up the text of a requirement ID.

`README.md` is the human quick start and repeats less than this file. Do not start from the completion reports or the batch reports. See "Trust" below.

## Trust

**The code is the only source of truth.** `docs/sprint-2-completion-report.md` says Sprint 2 is complete with all exit gates met. An audit on 2026-11-21 found it is not: several core workflows are broken or stubbed, and the tests that "prove" them cannot fail. Treat every report, batch summary, commit message, code comment and test name as a claim. A claim is verified only when you have read the implementing code or run it. If you did not open something, say so.

## Commands

The shell is Windows PowerShell. Run backend commands from the repo root and frontend commands from `frontend/`.

```powershell
# Backend
.venv\Scripts\python.exe -m pytest                         # 146 tests, about 10 s
.venv\Scripts\python.exe -m pytest tests\test_traversal.py -q
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m uvicorn main:app --port 8000   # needs a built store (see below)

# Build the default (Wine) store into .data\oxigraph
.venv\Scripts\python.exe -m ingestion.build_store --manifest config\rdf-sources.yaml --output .data\oxigraph
.venv\Scripts\python.exe -m ingestion.lifecycle --output .data\oxigraph list

# Frontend (cd frontend)
npm test                                  # vitest, 142 tests
npx vitest run src/graph/state.test.ts
npx eslint .                              # 0 errors, 3 warnings expected
npm run build                             # tsc -b && vite build
npx playwright test                       # 32 tests, mocked API, starts Vite itself
npx vite --port 5173                      # dev server; expects the API at http://localhost:8000/graphql
```

To serve a different ontology, set `RDF_STORE_PATH` and `ONTOLOGY_PROFILE` before starting uvicorn. The Food fixture has no committed build manifest; write one like this outside the repo and build into a scratch directory:

```yaml
version: 1
sources:
  - path: food_ontology.owl      # a copy of fixtures/food_ontology.owl beside the manifest
    format: rdf-xml
    graph: urn:fkg:graph:asserted
imports:
  mode: disabled
reasoning_profile: none
```

Then run with `ONTOLOGY_PROFILE=fixtures/food_profile.json`. A second frontend needs `VITE_GRAPHQL_URL` and its origin in `FRONTEND_ORIGINS`.

## Architecture in brief

```text
frontend (App.tsx state → api/graph.ts) ──GraphQL──▶ api/graphql_schema.py
    → services/graph_service.py → adapters/oxigraph/repository.py           (entities, expansion, search, paths)
    → adapters/oxigraph/semantic_repository.py                              (classes, properties, metadata, overview)
    → PyOxigraph store, read-only, named graphs: asserted / labels / imports:<hash> / inferred
```

- `domain/` holds plain dataclasses and Protocol ports; no storage imports.
- SPARQL and `pyoxigraph` appear only under `adapters/oxigraph/` and `ingestion/`.
- Two unrelated config files: the **build manifest** (`config/rdf-sources.yaml`) and the **runtime profile** (`config/*-profile.yaml`, `fixtures/food_profile.json`).
- The frontend has no state library. All state is `useState` in `frontend/src/App.tsx` (1,974 lines); pure graph logic is in `frontend/src/graph/state.ts`.

## Conventions

- **GraphQL field names are snake_case** end to end (`auto_camel_case=False`). TypeScript models mirror them.
- **Python:** `from __future__ import annotations`, type hints, frozen `slots=True` dataclasses for domain objects, Pydantic v2 for config, async repository methods that wrap blocking store calls in `asyncio.to_thread`, Protocols for ports.
- **TypeScript:** strict, `noUnusedLocals`, `noUnusedParameters`, `verbatimModuleSyntax` (use `import type`).
- **Tests:** backend prefers fakes (`tests/fakes.py`) over mocks. Frontend unit tests sit beside the code as `*.test.ts(x)`.
- **Commits:** Conventional Commits, `type(scope): subject`, with a body. Do not commit, push or switch branches unless asked.
- **Branches:** one branch per batch off `sprint-2/cytoscape`, merged back with `--no-ff`. `main` is four months behind and holds none of this work.
- **Per batch:** a report in `docs/batch-reports/` and an update to the sprint's agent-context document.
- **Per change:** update the guide files it makes stale (see "Keeping these files useful"). In particular, remove any trap you fixed.

## Traps that cost time

**This list was true on 2026-11-28 at code commit `4fb5516`. A stale trap misleads the next reader, so:**

- **If you fix a trap, delete its line in the same commit.** If you cannot delete it yet (for example the fix is partial), mark it `FIXED in <commit>:` or `PARTLY FIXED in <commit>:` at the start of the line and say what remains.
- **If a trap does not reproduce for you, do not just work around it.** Check the code it cites, then delete or correct the line.
- **If you find a new trap, add it** with the file and line that shows it.

The tag in brackets is the root-cause ID in `docs/project-status-2026-11-21.md`, section 2, where the evidence is.

*Defects in the code (these should disappear as they are fixed):*

1. **[C1, C2] `App.tsx` graph writes.** `applyExpansion` (line 389) reads `graph` from a stale closure. When changing graph state, use a functional updater or route through `graph/state.ts`, and keep the 500 / 1000 limit in mind. Deep links, session restore and path highlight currently bypass that limit.
2. **[C4, C5, C6] Do not believe status text in the UI or API.** `get_build_status` reports "consistent" from a default; resource metadata hard-codes `semantic_kind`, `inferred_types`, `restrictions` and more; `get_explanation` is a stub.
3. **[C6] `reasoning_profile: hermit` builds always fail** (`ingestion/reasoning.py:218`). Use `none` or `rdfs-wine-parity`.
4. **[C12] `ingestion.build_store` promotes every build it makes.** Never point `--output` at `.data\oxigraph` for an experiment; use a scratch directory.
5. **[C14] Playwright never touches the backend.** `frontend/e2e/fixtures/mockApi.ts` answers every request, and its values differ from what the backend returns. A green E2E run says nothing about the API.
6. **[C14] Vitest runs in Node with no DOM library.** Components are rendered to a string; nothing can be clicked and effects do not run. Do not write a test that needs interaction without adding a DOM environment first.
7. **A requirement ID in a test title or comment is often wrong** (for example `AX-007` used for responsive layout; it means language selection). Check the requirements document.
8. **`pyproject.toml` says Python 3.10; the code needs 3.11** (`typing.NotRequired`, `datetime.UTC`, `asyncio.timeout`).
9. **CI** (`.github/workflows/ci.yml`) runs ruff, pytest, vitest and the build only, and only for `main`, `sprint-1/*`, `sprint-2/*`. It does not run ESLint or Playwright, and it has no Java step.

*Facts about this machine and checkout (these change when the environment does):*

10. **The local store is the Wine ontology** (3,648 quads), not Food. Nothing in the repo builds the Food fixture.
11. **Tests in `tests/test_reasoning_providers.py` need Java** on PATH.
12. **Other branches are checked out in worktrees** under `C:/Users/rathi/.gemini/antigravity/worktrees/graphql_layer/`. Use `git log` / `git show` / `git diff`, not checkout.
13. **`api.ps1` holds a secret.** It is gitignored. Do not read, print or commit it.
14. **`gh` is not authenticated** here; pull-request and remote CI state cannot be read.

## Keeping these files useful

A change is not finished until the guide files agree with it.

- **Traps:** follow the three rules at the top of that section.
- **`docs/repo-map.md`:** when you add, move or delete a source file, update its row. The map also carries a few status remarks ("stub", "legacy", "does not run"); remove each one when it stops being true.
- **`docs/schema.graphql`:** when you change `api/graphql_schema.py`, regenerate it with the command in its header.
- **`README.md`:** its "Status" list and "What the tests do and do not cover" list mirror the traps above. Update them together.
- **`docs/project-status-2026-11-21.md`:** leave it as a dated record. Write a new status report when the picture changes; do not edit the old one to match.
- Keep this file under about 150 lines. Detail belongs in `docs/repo-map.md`.
