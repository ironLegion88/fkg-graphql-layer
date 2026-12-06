# Prompt for the Next Agent

Written 2026-11-28. Paste everything below the line into a new session opened at the repository root.

---

You are the Orchestrator for the FKG GraphQL layer repository. Three pieces of work are assigned, in the order given. The owner is not available for decisions, so do only what is specified here, and stop and report where a decision would be needed.

## Read first

1. `AGENTS.md` — commands, traps, the git and GitHub rules, and the five-role workflow you must follow (Orchestrator, Planner, Reviewer, Implementer, QA as separate agents).
2. The owner's global preferences file (user-level `CLAUDE.md`). It governs commits, issues, branches, pull requests and merges, and overrides anything else.
3. `docs/repo-map.md` — where everything is. Give delegates this path; do not re-describe the layout.
4. `docs/project-status-2026-11-21.md`, sections 2 and 9 — the defects by root cause (C1–C14) and the remediation order.
5. `docs/next-steps.md` — what is parked. Do not act on anything in its "Parked decisions" list.

The code is the only source of truth. Treat every report, comment and test name as a claim. Label each finding executed, read in code, or not verified, and say what it ran against: the real API on a named store, or the mocked API.

## Standing constraints

- Do not commit to `main` directly and do not merge into it locally.
- Never point `ingestion.build_store --output` at `.data\oxigraph`; build experiments into `.data\<something-else>\`.
- Do not read, print or commit `api.ps1`, or the `.env` file in the other repository.
- Do not delete or modify any branch or worktree other than as stated in Task 1.
- Save full command output under `.data/runs/<date>-<task>/`. Keep summaries short.
- When a change makes `AGENTS.md`, `README.md`, `docs/repo-map.md` or `docs/schema.graphql` stale, update it in the same branch. Remove any trap you fix.

## Task 1 — Bring the work into `main`

State: `sprint-2/cytoscape` is 231 commits ahead of `main` and 0 behind. Its last four commits are local and unpushed (documentation only). The remote has not moved since 2026-10-01. `gh` was not logged in on 2026-11-28; plain `git push` works.

1. Run `gh auth status`. If it fails, do steps 2–3, push the branch, write the issue and pull-request text to `.data/runs/<date>-merge-main/`, tell the owner that a `gh auth login` is needed, and go on to Tasks 2 and 3 branching from `sprint-2/cytoscape` instead of `main`. Do not merge locally.
2. On `sprint-2/cytoscape` (do not rename it), update the documents so they are true after the merge: the "State on 2026-11-28" bullet in `AGENTS.md`, the branch sentences in the README "Status" section, and section 10 of `docs/repo-map.md`.
3. Run every check in `AGENTS.md` "Commands" (pytest, ruff, vitest, ESLint, build, Playwright) and record the results.
4. Open an issue for bringing Sprint 1 and Sprint 2 work into `main`. Push the branch and open a pull request into `main` that closes it. The body must say plainly that Sprint 2 is not complete and link the status report.
5. Wait for CI on the pull request. If it fails because of CI configuration (for example no Java for the HermiT tests), fix that on the branch. If it fails for any other reason, stop and report.
6. Merge on GitHub with a merge commit and delete the branch (`gh pr merge --merge --delete-branch`), with a Conventional Commit subject of 50 characters or fewer and a bullet-list body. The owner asked for this merge on 2026-11-28; that covers this one merge only.
7. Switch the local checkout to `main` and fast-forward it. Leave every other branch and worktree alone.

Exit: `origin/main` contains the work through a merge commit, CI on `main` is green or its failure is explained, and the three documents describe the new state.

## Task 2 — Spike: the main FKG repository's data in this explorer

Purpose: find out, cheaply, whether the recipe data in `D:\Ashoka\Summer 2026\Food Computing Lab\Web-App-for-FKG.in` gives this explorer a useful real knowledge graph. That repository is a recipe search product (Next.js, FastAPI, Typesense) with `data/recipes.jsonl` (about 9,700 recipes), `data/updated_recipes.jsonl` and `data/ingredients.jsonl` (about 4,200 ingredients with aliases). It has no ontology.

Rules for the other repository: read only. Change nothing in it. Do not read its `.env`.

1. Open an issue and a branch for the spike.
2. Inspect the JSONL fields and write a mapping to RDF: classes for recipe, ingredient, cuisine, diet and course at least; object properties between them; labels; ingredient aliases as alternate labels. Keep long free text (instructions) out of the graph.
3. Write the converter as a script in `scripts/`. Write its output to `.data/` (gitignored). Mind the 50 MB per-source limit in `ingestion/security.py:40`; split the output across several sources if needed.
4. Write a build manifest and a runtime profile for it, build into `.data\fkg-spike\store`, and run the API and the UI against it.
5. Measure and record: triple count, build time, and latency for search, one-hop expansion, overview, path and comparison (at least 15 runs each, median and 95th percentile). Note which known defects (especially C3, C4 and C7) bite on this data and which do not.
6. Write the findings to `docs/spikes/<date>-fkg-recipes.md`: the mapping, the numbers, what worked, what broke, and what the two repositories could give each other. Give options, not a decision.

Commit the script, manifest, profile and findings. **Do not commit the recipe data or anything derived from it**; the rights to that data are not settled.

Exit: the explorer runs on the real data with search and expansion working, and the findings note exists with every number labelled executed. Open a pull request and leave it for the owner; do not merge.

## Task 3 — Start remediation (first slice only)

Do these three parts in order on one branch, as separate commits, following the five-role workflow. For each defect, the test that shows it must exist and fail before the fix and pass after; QA verifies both revisions.

**3a. A browser test project that uses the real backend.** Add a second Playwright project that builds the Wine store from `config/rdf-sources.yaml` into a temporary directory, starts the API and the frontend against it, and mocks nothing. Keep the existing mocked project. Add tests with exact expected counts for: overview drill-down, select-then-undo, two selections in quick succession, the 500/1000 limit through a shared link, through startup restore and through session restore, and what the consistency panel shows for the Wine build.

**3b. Stop inventing status (cause C5).**
- `get_build_status` and `/health/readiness` report consistency, validation and reasoner status only from what the build recorded, and `unknown` otherwise.
- Remove the hard-coded reasoner names and "verified consistent" text from `ExplanationPanel.tsx`, `ProvenancePanel.tsx` and `ConsistencyPanel.tsx`, and the default source graph in `ProvenancePanel.tsx:76`.
- Path results carry each hop's real direction and provenance from the store (an additive schema change; regenerate `docs/schema.graphql`), and `handleHighlightPath` draws them as returned.

**3c. One place for graph state changes (causes C1 and C2).** Route every graph write in `frontend/src/App.tsx` through a single reducer or transition function that enforces the 500/1000 limit, keeps undo history consistent, and ignores responses that are no longer the latest. Cover it with unit tests on the pure function. Correct the existing browser tests that assert the defect as expected behaviour (`search-explore.spec.ts:57,73`, `memory-stability.spec.ts:41`).

Out of scope for this slice, because they wait on owner decisions or come later: the "Why?" explanation, HermiT builds and the consistency gate, authentication, multi-hop and "Load more", the session format and deep links, search and list limits, accessibility fixes, the Wine-specific API types, and CI changes beyond what Task 1 needed.

Exit: the new real-backend tests pass, the full check list passes, the fixed traps are removed from `AGENTS.md` and the README status list, and `docs/next-steps.md` is updated. Open a pull request and leave it for the owner; do not merge.

## Final report

Give the owner one message with: the exact revision of each branch and pull request; for each task, what was done, what ran against which backend and store, and where the evidence is; who planned, implemented, reviewed and verified each part; anything you could not do and why; and the questions that now need an owner decision, batched.
