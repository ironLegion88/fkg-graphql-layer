# Food Knowledge Graph — GraphQL Layer and Ontology Explorer

A GraphQL API over RDF/OWL knowledge graphs, and a browser application for exploring them.

- **Backend:** FastAPI and Strawberry GraphQL over an embedded PyOxigraph store. Stores are built offline from ontology files and opened read-only by the API.
- **Frontend:** a React and TypeScript explorer in `frontend/`, with a Cytoscape.js detail canvas, a cosmos.gl class overview, a semantic inspector, path finding, entity comparison and saved sessions.

The ontology is swappable. The repository ships the W3C Wine ontology as the default dataset, a Pizza ontology, and a synthetic Indian Food ontology fixture.

## Status

**In development. Not ready for use beyond local evaluation.**

An audit on 2026-11-21 found that Sprint 2 is not complete, although `docs/sprint-2-completion-report.md` says it is. Remediation slice 1 fixed overview drill-down, stale-closure/race graph overwrites, the 500-node / 1,000-edge cap on deep links, restored sessions, and highlighted paths, fake consistency/reasoner UI fallbacks, path hop direction/provenance, and added a real-backend Wine browser test project. Remediation slice 2 fixed `"Load more"` cursor pagination (`C3`), the HermiT build `Store.load` call (`C6`), `previous_build_id` rollback pointers and XML entity expansion bounds (`C12`), GraphQL fragment-complexity bypass and `GQ-115` error codes/sanitization (`C8`), and `C13` contrast and modal focus traps (with real-backend Food and accessibility tests). The main open problems:

- Multi-hop traversal (`C3`) is not yet fixed.
- `get_resource_metadata` now derives `semantic_kind` from `rdf:type` quads (showing one kind for multi-kind resources while `asserted_types` retains all non-inferred types), splits `asserted_types` and `inferred_types` by named graph (`urn:fkg:graph:inferred` vs non-inferred graphs, preserving overlap), resolves labels and descriptions from profile predicates with `label_languages` preference, returns literal annotations with `language` and nullable `datatype` (plus safe normalized values internally), and reports outgoing `source_graphs` and normalized `build_id`. Remaining `C4` items include class restrictions, transitive hierarchy/closure splitting, `aliases`, `get_class_instances` entity `kind`, `get_active_profile` predicate metadata, `PropertyInfo.property_kind` for annotation, RDF, characteristic-only object (`owl:SymmetricProperty`, `owl:TransitiveProperty`, etc.), and `owl:FunctionalProperty` properties, and the "Why?" explanation endpoint (`get_explanation` is a stub returning unavailable). Non-DL profiles (`none`, `rdfs-wine-parity`) report `"unknown"` consistency and validation status; `hermit` builds record `"consistent"` when HermiT completes.
- There is no authentication (`C8`).
- Default `chromium` browser tests run against a mocked API (`frontend/e2e/fixtures/mockApi.ts`), while the `real-backend` Playwright project (`38` tests) tests against real temporary Wine, Food, and recipe-fixture stores and API.
- Search matches labels, alternate labels, local names, and exact compact or full IRIs (no substring matching on full IRIs). Page sizes, list lengths, and query lengths are validated against profile limits, deadlines are enforced across traversal, comparison, search, and schema-browsing calls (a single store query cannot be interrupted, so the deadline takes effect when it returns), `compare` returns a bounded sample of shared neighbours with total/truncated metadata, and the five legacy Wine-era query fields (`get_wine`, `search_entities`, `get_neighbors`, `get_relationships`, `expand`) are deprecated.
- The address bar no longer mirrors the graph; share links are generated from the Sessions dialog. Opening a shared link or auto-restoring a session with compatibility warnings or errors suspends auto-save until the next graph mutation, and auto-save waits until the active profile has loaded. Subset preview confirmations scope `"Load more"` to the active panel filter, record one undo step per confirmation (including cursor-only buckets, while skipping no-op entries), keep newer subsets when collapsing older ones, and check live node/edge budgets between buckets. The predicate filter offers only traversable predicates, the search namespace filter expands `prefix:` IRIs on the current page, the canvas syncs selection without resetting dragged positions and honours the reduced-motion toggle, the table shows real `In`/`Out` directions, one handler governs global shortcuts (IME composition disables all shortcuts; behind another modal dialog, shortcuts do nothing except `Ctrl+S`/`Ctrl+O` still suppress the browser dialog; while the command palette is open only `Ctrl+K` toggles it; save, restore, undo, and redo ignore editable targets including `contentEditable`), and the UI matches backend `OWL_CLASS` / property-kind values and full-IRI characteristics.

Details, with file and line references, are in [docs/project-status-2026-11-21.md](docs/project-status-2026-11-21.md).

## Requirements

- Python 3.11 or newer. (CI tests 3.11 and the newest supported version.)
- Node.js 20.19 or newer, or 22.12 or newer. (CI uses Node 26.)
- Java on `PATH`, only for the five HermiT tests in `tests/test_reasoning_providers.py`.

Commands below are for Windows PowerShell, run from the repository root unless stated.

## Quick start

Install the backend and build the default store:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]" ruff -c constraints.txt
.\.venv\Scripts\python.exe -m ingestion.build_store `
  --manifest config\rdf-sources.yaml `
  --output .data\oxigraph
```

`constraints.txt` pins every runtime and development dependency to the version CI installs. To refresh it, install into a new virtual environment without `-c`, run `python -m pip freeze --exclude-editable`, and replace the pins below the header with the output. A freeze on Windows omits `uvloop`, so keep its line. Then check that each pin has a wheel for Linux on Python 3.11 and the newest version CI tests (`owlready2` is built from source), and regenerate `docs/schema.graphql` if the schema snapshot test fails under a new Strawberry version.

The build is content-addressed: it writes `.data\oxigraph\builds\<build-id>\` and points `.data\oxigraph\current.json` at it. Building always makes the new build the active one.

Start the API:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --port 8000
```

- GraphQL endpoint: `POST http://127.0.0.1:8000/graphql`
- Liveness: `GET /health`
- Readiness, with build metadata: `GET /health/readiness`

Start the explorer in a second terminal:

```powershell
Set-Location frontend
npm install
npm run dev
```

Open `http://localhost:5173`. The frontend calls `http://localhost:8000/graphql` unless `VITE_GRAPHQL_URL` is set (see `frontend/.env.example`). The API accepts browser requests only from the origins listed in `FRONTEND_ORIGINS`.

## Using the API

The full schema is in [docs/schema.graphql](docs/schema.graphql). Field names are snake_case. There are 21 queries and no mutations.

Search, then expand one page of an entity's neighbourhood:

```graphql
query Search {
  search(options: { query: "chardonnay", limit: 5 }) {
    total_matches
    entities { id label }
  }
}

query Explore($id: ID!, $cursor: String) {
  expand_graph(
    id: $id
    options: { node_limit: 50, edge_limit: 100, cursor: $cursor, include_inferred: true }
  ) {
    nodes { id label }
    relationships {
      relation
      source { id }
      target { id }
      is_inferred
      source_graph
    }
    page_info { truncated next_cursor }
  }
}
```

A relationship keeps its RDF direction and predicate. `is_inferred` is true when the triple came from the reasoning step and not from the source ontology.

## Using a different ontology

Two files describe an ontology, and they are separate:

| File | Used by | Describes |
|---|---|---|
| Build manifest, for example `config/rdf-sources.yaml` | `ingestion.build_store` | Source files, formats, target graphs, allowed imports, reasoning profile |
| Runtime profile, for example `config/wine-profile.yaml` | The API, through `ONTOLOGY_PROFILE` | Prefixes, label predicates, searchable classes, traversable predicates, categories and colours, limits |

Profiles exist for Wine (`config/wine-profile.yaml`), Pizza (`config/pizza-profile.yaml`), the Food fixture (`fixtures/food_profile.json`), and the FKG recipes spike (`config/fkg-spike-profile.yaml`). Wine (`config/rdf-sources.yaml`) and the FKG recipes spike (`config/fkg-spike-sources.yaml`, reading local `.data/fkg-spike/rdf/`) have committed build manifests; for the others you write one. Build into a separate directory and point the API at it:

```powershell
$env:RDF_STORE_PATH = "C:\path\to\other-store"
$env:ONTOLOGY_PROFILE = "fixtures/food_profile.json"
.\.venv\Scripts\python.exe -m uvicorn main:app --port 8000
```

Reasoning profiles are `none`, `rdfs-wine-parity` (subclass and type closure, plus inverse and symmetric properties) and `hermit` (requires Java on `PATH`).

Other operator commands:

```powershell
.\.venv\Scripts\python.exe -m ingestion.lifecycle --output .data\oxigraph list
.\.venv\Scripts\python.exe -m ingestion.lifecycle --output .data\oxigraph promote <build-id>
```

`backup`, `restore` and `rollback` also exist. `rollback` works after both builds and `promote` (`current.json` records `previous_build_id`).

## Tests

```powershell
# Backend
.\.venv\Scripts\python.exe -m pytest          # 296 tests (5 require Java/HermiT)
.\.venv\Scripts\python.exe -m ruff check .

# Frontend, from frontend\
npm test                                      # 239 unit tests (vitest, 21 files)
npx eslint .
npm run build
npx playwright test --project=chromium        # 32 mocked browser tests
npx playwright test --project=real-backend    # 38 real-backend Wine, Food, and recipe browser tests
npx playwright test                           # 70 browser tests across both projects
```

What the tests do and do not cover:

- The `chromium` browser project (`32` tests) replaces the API with canned responses (`frontend/e2e/fixtures/mockApi.ts`). It does not start or call the backend.
- The `real-backend` browser project (`38` tests under `frontend/e2e/real-backend/`) builds the Wine, Food, and recipe-fixture ontologies into OS temp directories and runs the real FastAPI + Vite servers without mocking API responses.
- The frontend unit tests render components to static markup. They do not click, type or run effects (except pure state/session/helper unit tests).
- CI (`.github/workflows/ci.yml`) runs ruff and pytest on two Python versions (including the schema snapshot test and the HermiT tests), the unit tests (including `frontend/src/api/contract.test.ts`, which validates every GraphQL document against `docs/schema.graphql`), ESLint, the build, and both browser projects. The checks other than `e2e-chromium` are required on `main`; `e2e-chromium` is advisory.
- Recipe metadata tests in CI use the invented `tests/fixtures/recipe_sample.ttl` fixture (verified for TBox parity against `scripts/convert_fkg_recipes.py`); checking against a local `.data/fkg-spike/` build remains manual.

## Layout

```text
main.py              FastAPI app and health endpoints
api/                 GraphQL schema and query-safety limits
services/            Service facade, error types, backend selection
domain/              Models, ports, pagination, profile schema
adapters/oxigraph/   PyOxigraph repositories (all SPARQL lives here)
ingestion/           Offline store build, reasoning, lifecycle commands
config/              Wine and FKG-spike build manifests; Wine, Pizza, and FKG-spike profiles
fixtures/            Synthetic Food ontology and its profile
tests/               Backend tests
frontend/            Explorer application, unit tests and browser tests
docs/                Requirements, plans, status and reports
```

[docs/repo-map.md](docs/repo-map.md) lists every source file with its role and traces each feature through the layers.

## Documentation

| Document | What it is |
|---|---|
| [docs/project-status-2026-11-21.md](docs/project-status-2026-11-21.md) | Current, code-verified status and known defects |
| [docs/repo-map.md](docs/repo-map.md) | Where everything is |
| [docs/schema.graphql](docs/schema.graphql) | The API schema, generated from the code |
| [docs/ontology-graph-explorer-requirements.md](docs/ontology-graph-explorer-requirements.md) | Product requirements (IDs such as `GE-006` refer to this) |
| [docs/next-steps.md](docs/next-steps.md) | Work landed, remediation still to do, open decisions |

The completion reports under `docs/` record what was claimed at the time. Several of those claims do not hold; read them with the status report beside them.

## Contributing

- Open a GitHub issue for anything non-trivial, then branch from `develop` as `feat/<issue#>-<topic>`, `fix/…`, `docs/…` or `chore/…`.
- Land every change through a pull request into `develop`, merged on GitHub with a merge commit. Releases go from `develop` to `main` through their own pull request. Do not commit to `develop` or `main` directly, and do not squash or rebase-merge.
- Use small Conventional Commits: `type(scope): subject`, with the subject at 50 characters or fewer and any body as one-line bullets.
- Run pytest, ruff, the frontend unit tests, ESLint, the build and the real-backend browser tests before merging; CI runs all of them.
- When a change fixes something listed as broken here or in `docs/repo-map.md`, update that text in the same change.

## Legacy GraphDB backend

Setting `GRAPH_BACKEND=graphdb` selects an older adapter for a GraphDB server (`services/graph_retrieval.py`, set up as described in [GRAPHDB_SETUP.md](GRAPHDB_SETUP.md)). It has not kept up with the API: it lacks search, expansion preview, path finding and comparison. Treat it as historical.
