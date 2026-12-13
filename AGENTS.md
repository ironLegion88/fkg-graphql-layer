# Agent Guide — FKG GraphQL Layer

Read this first. Last verified 2026-12-13 on branch `fix/7-remediation-slice-2` (remediation slice 2, branched from `main` at `9d39051`).

## What this is

A FastAPI + Strawberry GraphQL facade over RDF/OWL data in an embedded PyOxigraph store, plus a React + TypeScript ontology explorer (Cytoscape detail view, cosmos.gl overview) in `frontend/`. Stores are built offline by `ingestion/`; the API opens them read-only.

## Where to look, in order

1. **This file** — commands, conventions, traps.
2. **`docs/repo-map.md`** — every source file with its role and line anchors, a feature-to-file table, the `App.tsx` section map, test and document indexes.
3. **`docs/schema.graphql`** — the API contract (generated; 21 queries, no mutations). Read this instead of the 1,158-line `api/graphql_schema.py` when you only need field names and shapes.
4. **`docs/project-status-2026-11-21.md`** — what is broken, grouped by root cause (C1–C14). Read section 2 before touching the area you are working in.
5. **`docs/ontology-graph-explorer-requirements.md`** — only to look up the text of a requirement ID.
6. **`docs/next-steps.md`** — work in progress, parked owner decisions and long-run objectives.

`README.md` is the human quick start and repeats less than this file. Do not start from the completion reports or the batch reports. See "Trust" below.

## Trust

**The code is the only source of truth.** `docs/sprint-2-completion-report.md` says Sprint 2 is complete with all exit gates met. An audit on 2026-11-21 found it is not: several core workflows are broken or stubbed, and the tests that "prove" them cannot fail. Treat every report, batch summary, commit message, code comment and test name as a claim. A claim is verified only when you have read the implementing code or run it. If you did not open something, say so.

## Commands

The shell is Windows PowerShell. Run backend commands from the repo root and frontend commands from `frontend/`.

```powershell
# Backend
.venv\Scripts\python.exe -m pytest                         # 169 tests, about 15 s
.venv\Scripts\python.exe -m pytest tests\test_traversal.py -q
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m uvicorn main:app --port 8000   # needs a built store (see below)

# Build the default (Wine) store into .data\oxigraph
.venv\Scripts\python.exe -m ingestion.build_store --manifest config\rdf-sources.yaml --output .data\oxigraph
.venv\Scripts\python.exe -m ingestion.lifecycle --output .data\oxigraph list

# Frontend (cd frontend)
npm test                                  # vitest, 157 tests
npx vitest run src/graph/state.test.ts
npx eslint .                              # 0 errors, 3 warnings expected
npm run build                             # tsc -b && vite build
npx playwright test --project=chromium    # 32 tests, mocked API, starts Vite itself
npx playwright test --project=real-backend # 16 tests, temp Wine/Food stores + real API + Vite
npx playwright test                       # 48 tests across both projects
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
- Two unrelated config files: the **build manifest** (`config/rdf-sources.yaml`, `config/fkg-spike-sources.yaml`) and the **runtime profile** (`config/*-profile.yaml`, `fixtures/food_profile.json`).
- The frontend has no external state library. Graph workspace state lives in `useReducer(graphWorkspaceReducer)` (`frontend/src/graph/state.ts`), wired from `frontend/src/App.tsx` (2,177 lines) alongside UI filter/dialog `useState` hooks.

## Conventions

- **GraphQL field names are snake_case** end to end (`auto_camel_case=False`). TypeScript models mirror them.
- **Python:** `from __future__ import annotations`, type hints, frozen `slots=True` dataclasses for domain objects, Pydantic v2 for config, async repository methods that wrap blocking store calls in `asyncio.to_thread`, Protocols for ports.
- **TypeScript:** strict, `noUnusedLocals`, `noUnusedParameters`, `verbatimModuleSyntax` (use `import type`).
- **Tests:** backend prefers fakes (`tests/fakes.py`) over mocks. Frontend unit tests sit beside the code as `*.test.ts(x)`.
- **Git and GitHub:** see the section below. It replaces the older per-batch branch rules in the sprint documents.
- **Per batch:** a report in `docs/batch-reports/` and an update to the sprint's agent-context document.
- **Per change:** update the guide files it makes stale (see "Keeping these files useful"). In particular, remove any trap you fixed.

## Git and GitHub

**Follow the owner's global git and GitHub preferences** (the user-level `CLAUDE.md`, or the equivalent file for the tool in use). They govern commit messages, issues, branches, pull requests and merges. If anything here differs from them, the global file wins; if something is covered by neither, ask.

How they apply to this repository:

- **Integration branch:** `main`. There is no `develop` branch. Never commit to `main` directly and never merge into it locally; land work through a pull request merged on GitHub with a merge commit, never a fast-forward, squash or rebase.
- **Issues and branches:** open a GitHub issue before non-trivial work, then branch as `feat/<issue#>-<topic>`, `fix/…`, `docs/…` or `chore/…`, lowercase and hyphenated. Prefer one branch per work stream or milestone over one per small task, and keep at most one or two branches open.
- **Commits:** small, scoped Conventional Commits. Keep the subject at 50 characters or fewer. Add a body only when it says something the subject does not; write it as bullets, one line each, not hard-wrapped. No co-author or AI-attribution trailers.
- **Before each commit:** check the staged paths and the staged diff. Keep the commit to its reviewed task and leave unrelated changes alone.
- **Merge commits:** a Conventional Commit subject of 50 characters or fewer with a bullet-list body summarising the branch. Delete the branch after it merges.
- **Ask first:** merging into `main`, force-pushing, deleting remote branches, or anything else hard to undo.
- **`gh` must be logged in** for issues and pull requests. If `gh auth status` fails, push the branch, write the issue and pull-request text to a file, and ask the owner to log in. Do not fall back to a local merge.

The older rules in `docs/sprint-2-agent-context.md` §5.4 (a branch per batch off the sprint baseline, local `--no-ff` merges, 72-character subjects, a fixed scope list) no longer apply.

## Independent development workflow

Use five separate agent instances for planned work. Each reads `docs/repo-map.md` before exploring; give delegates that path instead of describing the layout again. Stagger agents if concurrency is limited. Ask the owner before substituting a requested model or reasoning level. Use the column for the tool in use.

| Role | Claude Code | Codex | Responsibility |
| --- | --- | --- | --- |
| Orchestrator | Sonnet 5.5 Medium | GPT-6.1 Terra Medium | Owns owner decisions, task assignment, integration, milestone handoffs, and the record of who produced, reviewed and verified each deliverable. |
| Planner | Opus 5.5 Medium | GPT-6.2 Sol Medium | Reads the sources independently. Specifies reviewed tasks and exit criteria, designs tests and benchmarks, and owns analysis. |
| Reviewer | Opus 5.5 Medium | GPT-6.2 Sol Medium | Independently checks the plan, the exact implementation changes and the evidence against the code, the requirements and the approvals. Reports findings to the Orchestrator. |
| Implementer | Sonnet 5.5 Medium | GPT-6.1 Terra Medium | Applies reviewed changes, owns environment setup (store builds, servers, fixtures), and provides the exact diff or commit and the commands to reproduce. |
| QA | Sonnet 5.5 Medium | GPT-6.1 Terra Medium | Derives its own checks and verifies the exact revision and the milestone evidence against the real stack. Reports reproducible findings. |

Terra corresponds to Sonnet 5.5 and Sol to Opus 5.5, at the same effort.

Keep authorship, review and QA separate: the agent that wrote something does not review or verify it. This repository's history is the reason. Implementation, tests, report and merge once came from one hand within minutes, and the report did not match the code.

### Handoffs

- Do not rewrite one agent's output into a new brief. When an agent finishes, ask that same agent for its handoff in the form the next role needs: relevant source paths, approved decisions, the exact revision or artifacts, findings with evidence, and what is expected next. Pass it on unchanged.
- The Orchestrator adds only what the producing agent cannot know, such as a new owner decision, as a short addendum.
- Point to files, commits and run directories instead of pasting their contents.
- Every finding carries its basis: executed, read in code, or not verified. Name what it ran against: the real API on a named store, or the mocked API. A result from the mocked API is not evidence about the backend.

### Context and usage

- Keep each agent's context small. Give a delegate one bounded task, have it read only what it needs, and have it return a summary with file paths, not long logs or whole files. Cap command output with filters or tails and save the full output under `.data/runs/<date>-<task>/` (gitignored).
- Reuse an agent across related steps, such as the Reviewer on a plan and its revisions, or QA across rounds of one milestone, by messaging the same instance. Send follow-ups close together so the prompt cache stays warm. Do not keep one alive across unrelated tasks.
- Retire an agent and start a fresh one when its context nears half the window, when the task changes, or when stale material would mislead it. Have it write a handoff for its successor first.
- Do not poll. Wait for task notifications; schedule checks only for external state such as CI.
- Keep the Orchestrator thin. It routes decisions and summaries and delegates reading, analysis and implementation.
- Batch questions for the owner (approvals, a `gh` login, data-rights questions) so their attention is used once.

### Findings and milestones

- **Major QA finding:** QA reports reproduction steps, expected behaviour and the affected requirement or contract. The Planner writes a short remediation plan with regression checks. The Reviewer checks that plan independently before the Implementer applies it. QA verifies the resulting revision.
- **Undocumented decisions** go to the owner before they are adopted.
- **Milestone handoff:** report the exact revision, what ran against which backend and store, where the evidence is stored, the independent review and QA results, and the remaining approvals or blockers.
- **The owner approves** every merge into `main` and any release, tag or submission.

## Traps that cost time

**This list reflects 2026-12-13 on `fix/7-remediation-slice-2` (remediation slice 2). A stale trap misleads the next reader, so:**

- **If you fix a trap, delete its line in the same commit.** If you cannot delete it yet (for example the fix is partial), mark it `FIXED in <commit>:` or `PARTLY FIXED in <commit>:` at the start of the line and say what remains.
- **If a trap does not reproduce for you, do not just work around it.** Check the code it cites, then delete or correct the line.
- **If you find a new trap, add it** with the file and line that shows it.

The tag in brackets is the root-cause ID in `docs/project-status-2026-11-21.md`, section 2, where the evidence is.

*Defects in the code (these should disappear as they are fixed):*

1. **PARTLY FIXED in slice 1 (`9d39051`): [C4, C5, C6] Do not believe unverified resource metadata or explanation stubs.** C5 is fixed (`get_build_status` and `/health/readiness` return recorded manifest fields defaulting to `"unknown"`, UI removes invented `"HermiT"` / `"Passed"` copy, and `find_path.steps` returns hop direction and provenance). Remaining: `[C4]` resource metadata hard-codes `semantic_kind`, `inferred_types`, `restrictions` and more; `[C6]` `get_explanation` is still a stub.
2. **[C12] `ingestion.build_store` promotes every build it makes.** Never point `--output` at `.data\oxigraph` for an experiment; use a scratch directory. (Builds now record `previous_build_id`, so `lifecycle rollback` works after both builds and `promote`.)
3. **PARTLY FIXED in slices 1–2 (`9d39051`, `fix/7-remediation-slice-2`): [C14] The `chromium` Playwright project never touches the backend.** `frontend/e2e/fixtures/mockApi.ts` still answers every request in `--project=chromium` (32 tests) with canned Food-flavoured values. Use `npx playwright test --project=real-backend` (16 Wine and Food tests) to exercise temp PyOxigraph stores, FastAPI, and Vite.
4. **[C14] Vitest runs in Node with no DOM library.** Components are rendered to a string; nothing can be clicked and effects do not run. Do not write a test that needs interaction without adding a DOM environment first.
5. **A requirement ID in a test title or comment is often wrong** (for example `AX-007` used for responsive layout; it means language selection). Check the requirements document.
6. **`pyproject.toml` says Python 3.10; the code needs 3.11** (`typing.NotRequired`, `datetime.UTC`, `asyncio.timeout`).
7. **CI** (`.github/workflows/ci.yml`) runs ruff, pytest, vitest and the build only, and only for `main`, `sprint-1/*`, `sprint-2/*`. It does not run ESLint or Playwright, and it has no Java step.

*Facts about this machine and checkout (these change when the environment does):*

8. **The local store is the Wine ontology** (3,648 quads), not Food. No committed manifest builds Food into `.data\oxigraph` (`foodServer.ts` builds only a temporary Food store for Playwright).
9. **Tests in `tests/test_reasoning_providers.py` need Java** on PATH.
10. **Other branches are checked out in worktrees** under `C:/Users/rathi/.gemini/antigravity/worktrees/graphql_layer/`. Use `git log` / `git show` / `git diff`, not checkout.
11. **`api.ps1` holds a secret.** It is gitignored. Do not read, print or commit it.

## Keeping these files useful

A change is not finished until the guide files agree with it.

- **Traps:** follow the three rules at the top of that section.
- **`docs/repo-map.md`:** when you add, move or delete a source file, update its row. The map also carries a few status remarks ("stub", "legacy", "does not run"); remove each one when it stops being true.
- **`docs/schema.graphql`:** when you change `api/graphql_schema.py`, regenerate it with the command in its header.
- **`README.md`:** its "Status" list and "What the tests do and do not cover" list mirror the traps above. Update them together.
- **`docs/project-status-2026-11-21.md`:** leave it as a dated record. Write a new status report when the picture changes; do not edit the old one to match.
- **`docs/next-steps.md`:** tick off or remove work as it lands, and move answered decisions out of the parked list.
- Keep this file under about 220 lines. Detail belongs in `docs/repo-map.md`.
