# Spike Report: Loading `Web-App-for-FKG.in` Recipe Data into the Explorer

- **Date:** 2026-12-07
- **Branch / Baseline:** `feat/3-fkg-recipes-spike` off `main` (`a0de6d8`)
- **Active Build Tested:** `2ea6a3eea90a8724000c` (`241,805` triples, `0` inferred, `reasoning_profile: none`)
- **Evidence Basis Tags:** `[E]` executed against the live dataset, build, API, or UI; `[R]` read in code or repository docs; `[N]` not verified.

---

## 1. Purpose and Scope

Evaluate whether the Indian recipe and ingredient JSONL data from `D:\Ashoka\Summer 2026\Food Computing Lab\Web-App-for-FKG.in` forms a useful knowledge graph for this explorer, measure ingestion and query performance at `241,805` triples (`[E]`; `~66x` the `3,648`-quad default Wine store `[R]` and `~14.9x` the `16,263`-triple synthetic Food fixture `[R]`), observe known defects (`C1`, `C3`, `C4`, `C5`, `C7`, `C9`, `C11`, `C14`) under real scale, and outline integration options without committing raw recipe data or making cross-repo architectural decisions.

---

## 2. Source Inventory and Provenance

### 2.1 Public Source Provenance and Data-Rights Status

- **Upstream GitHub repository (`[E]` `gh repo view`):** `fkg-india/Web-App-for-FKG.in` (`https://github.com/fkg-india/Web-App-for-FKG.in`), visibility `PUBLIC`, `licenseInfo: null` (no license declared in GitHub repo metadata).
- **Upstream recipe sources (`[E]` inspected JSONL `url` fields):** Recipe records retain external `url` values pointing to third-party recipe sites (for example `archanaskitchen.com` and `vegrecipesofindia.com`), alongside internal IDs (`HFO:IND-[...]`).
- **Data-rights and git-hygiene posture (`[R]` `docs/next-steps.md` §4 #12):** Data rights for using the recipe dataset in this project are settled, and the JSONL sources are publicly tracked in `fkg-india/Web-App-for-FKG.in`. Lab collaboration and joint authorship remain parked (`docs/next-steps.md` §4 #12). During this spike, `Web-App-for-FKG.in` remained read-only and derived Turtle/store files stay untracked under gitignored `.data/fkg-spike/` to keep git clean.

### 2.2 Dataset Files (`[E]` measured on disk)

| File (`Web-App-for-FKG.in/data/`) | Bytes | Lines | Role in Spike |
|---|---:|---:|---|
| `recipes.jsonl` | 42,667,795 | 9,669 | Primary recipe input (`9,669` unique `uri`s; README states `9,668`) |
| `updated_recipes.jsonl` | 55,621,824 | 9,669 | Same structured fields + generated `description` prose; exceeds 50 MB ingestion cap as a raw file |
| `ingredients.jsonl` | 331,484 | 4,217 | Canonical ingredients, `synonym` lists, and `replacements` lists |
| `queries.jsonl` | 78,623 | 1,000 | Search autocomplete templates; out of scope for RDF graph |
| `comprehensive_queries.jsonl` | 724,355 | 10,000 | Expanded search templates; out of scope for RDF graph |

---

## 3. RDF/OWL Mapping Summary (`scripts/convert_fkg_recipes.py`)

- **Ontology & Prefix:** Ontology IRI `https://fkg-india.org/ontology/recipes`, prefix `fkg:` = `https://fkg-india.org/ontology/recipes#`, plus `owl:`, `rdfs:`, `rdf:`, `xsd:`, `skos:`.
- **TBox (`01-schema.ttl`, `83` triples `[E]`):**
  - **5 `owl:Class` definitions (`[R]` `scripts/convert_fkg_recipes.py`):** `fkg:Recipe`, `fkg:Ingredient`, `fkg:Cuisine`, `fkg:Diet`, `fkg:Course` (`Difficulty` was kept as a datatype property rather than an empty-heavy class because `8,684 / 9,669` recipes contain `"NA"` in raw `difficulty` — `8,683` scalar `"NA"` plus merged record `#6451` `["NA", "Moderate"]`, leaving `8,683` without a non-NA difficulty and `986` emitting `fkg:difficulty` `[E]`).
  - **5 `owl:ObjectProperty` definitions (`[R]`):** `fkg:hasIngredient` (`Recipe -> Ingredient`), `fkg:hasCuisine` (`Recipe -> Cuisine`), `fkg:belongsToDiet` (`Recipe -> Diet`), `fkg:hasCourse` (`Recipe -> Course`), `fkg:hasReplacement` (`Ingredient -> Ingredient`).
  - **8 `owl:DatatypeProperty` definitions (domain `fkg:Recipe` `[R]`):** `prepTimeMinutes`, `cookTimeMinutes`, `fermentTimeMinutes`, `totalTimeMinutes` (`xsd:integer`), plus `difficulty`, `servings`, `sourceUrl`, `externalId` (`xsd:string`).
- **Key Conversion & Hygiene Rules (`[R]` `scripts/convert_fkg_recipes.py`, `[E]` full-dataset run):**
  - Line-by-line JSONL streaming (`rstrip("\r\n")`, never `str.splitlines()`, avoiding splits on embedded `\u2028`/`\u2029`) (`[R]`).
  - Uniform `_as_list()` handling for scalar-or-list fields (required for merged record `#6451` `[E]`) and filtering of `"NA"` / empty strings (`[R]`).
  - Deterministic IRIs via `mint_iri(kind_prefix, unique_key, display_hint)` using lowercase ASCII slug (`<= 48` chars) + 10-hex SHA-256 suffix (`[R]`).
  - Single `rdfs:label` per resource (`@hi` for Devanagari without ASCII letters, `@en` for non-Devanagari, untagged `xsd:string` for mixed Hindi/English titles such as `"दूध दूधी रेसिपी - Doodh Dudhi (Recipe In Hindi)"`) (`[R]`, `[E]`).
  - Canonical `ingredients.jsonl` rows merged case-insensitively (`3,707` canonical keys after dropping `66` punctuation/noise rows `[E]`); all cleaned synonyms emitted as `skos:altLabel` (`1,209` `[E]`), while auto-linking (`hasIngredient` and `hasReplacement`) uses ONLY direct canonical keys or the `767` unambiguous synonyms (`171` post-cleaning ambiguous synonyms out of `938` cleaned unique synonyms excluded from auto-linking `[E]`).
  - Dangling-target guard on `fkg:hasReplacement`: `978` resolved edges emitted; `258` unresolved/self-loop targets dropped (`[E]`); mojibake such as `"â0. vanilla essence"` filtered while preserving valid UTF-8 (`"French Gâteaux"`) (`[R]`, `[E]`).
  - Prose fields (`instructions`, `ingredient_description`, `hasNotes`, `updated_recipes.jsonl.description`, `*_str`) excluded; `rdfs:comment` on `Recipe` composed solely from structured metadata and capped at 120 characters (`[R]`).
  - Split across 4 Turtle files in `.data/fkg-spike/rdf/` with a `< 45 MB` converter assertion (`[R]`) to satisfy the `50 MB` per-source cap in `ingestion/security.py:40` (`[R]`).

---

## 4. Build and Storage Measurements (`[E]`)

Logs saved under `.data/runs/2026-12-07-fkg-spike/convert.json`, `build_store.json`, and `timing.log`.

| Metric | Value | Notes |
|---|---:|---|
| Converter wall-clock time | 3,256 ms | `scripts.convert_fkg_recipes` (`[E]` `timing.log`) |
| Store build wall-clock time | 11,223 ms | `ingestion.build_store --manifest config\fkg-spike-sources.yaml --output .data\fkg-spike\store --force` (`[E]` `timing.log`) |
| Active build ID | `2ea6a3eea90a8724000c` | `reasoning_profile: none` (`[E]`) |
| Total triples / inferred triples | 241,805 / 0 | `83` schema + `16,719` taxonomy/ingredients + `112,702` part-01 + `112,301` part-02 (`[E]`) |
| Typed entity counts | 16,935 | `9,669` Recipe, `6,990` Ingredient (`3,707` catalog + `3,283` recipe-only), `135` Course, `127` Cuisine, `14` Diet (`[E]`) |
| Total Turtle RDF size | 10,327,917 bytes | `01-schema`: 3,577 B; `02-taxonomy`: 777,586 B; `03-part-01`: 4,780,114 B; `04-part-02`: 4,766,640 B (`[E]`) |
| Built RocksDB store dir size | 263,535,130 bytes | `~251.3 MiB` under `.data\fkg-spike\store` (`[E]`) |
| Default Wine store isolation | Untouched | `.data\oxigraph\current.json` remained `ca3f45ba12d4e1892790` (`3,648` triples, `2026-09-12T01:37:12Z`) (`[E]`) |

Hub node degrees observed directly in the store (`[E]`): `salt` (`in_deg=6,178`, `out_deg=8`), `Vegetarian` (`in_deg=5,528`, `out_deg=2`), `oil` (`in_deg=3,400`, `out_deg=6`).

---

## 5. Executed GraphQL Latency Benchmarks (`[E]`)

Measured sequentially via `benchmarks/fkg_spike_benchmark.py` (`httpx.Client(timeout=30.0)`, 3 warmup + 15 measured runs per operation) against live `uvicorn main:app --port 8000` serving `.data\fkg-spike\store` with `config\fkg-spike-profile.yaml`. Raw timings in `.data/runs/2026-12-07-fkg-spike/benchmark.json`.

| Operation | `min` (ms) | `p50` (ms) | `p95` (ms) | `max` (ms) | Observed Payload / Behavior (`[E]`) |
|---|---:|---:|---:|---:|---|
| `search` specific (`"Paneer"`, limit 25) | 324.6 | 516.0 | 618.7 | 618.7 | `total_matches: 339`, returned 25 (`C7`: hydrates all 339 entities before slice) |
| `search` broad (`"Masala"`, limit 25) | 316.4 | 533.1 | 633.2 | 633.2 | `total_matches: 549`, returned 25 |
| `search` broad (`"Curry"`, limit 25) | 446.8 | 633.7 | 755.7 | 755.7 | `total_matches: 806`, returned 25 |
| `search` prefix collision (`"recipes"`, limit 25) | 4,021.8 | 4,212.4 | 4,657.2 | 4,657.2 | `total_matches: 16,935` (`CONTAINS(LCASE(STR(?entity)), "recipes")` hits every IRI) |
| `search` kind-filtered (`"Indian"`, `["Cuisine"]`) | 14.5 | 20.3 | 27.1 | 27.1 | `total_matches: 25`, returned 25 |
| `search` Devanagari (`"दूध"`, limit 25) | 262.9 | 419.4 | 577.7 | 577.7 | `total_matches: 13`, returned 13 |
| `search` alias-only miss (`"butter (to toast pav)"`) | 407.2 | 539.2 | 654.8 | 654.8 | `total_matches: 0` (`_search` ignores `skos:altLabel`; still scans all labels) |
| `expand_graph` 1-hop normal recipe | 12.6 | 21.8 | 34.2 | 34.2 | `19` nodes, `19` edges, `truncated: false` |
| `expand_graph` 1-hop hub `salt` (page 1) | 1,062.9 | 1,256.4 | 1,479.6 | 1,479.6 | `50` nodes, `50` edges, `truncated: true`, `next_cursor` returned |
| `expand_graph` 1-hop hub `salt` (page 2, same filters) | 1,101.5 | 1,245.2 | 1,513.2 | 1,513.2 | `50` nodes, `50` edges, `truncated: true`; page-2 sample disjoint from page 1 |
| `expand_graph` 1-hop hub `Vegetarian` (page 1) | 988.7 | 1,220.8 | 1,482.0 | 1,482.0 | `50` nodes, `50` edges, `truncated: true`, `next_cursor` returned |
| `get_overview` (5 classes + inter-class joins) | 4,164.8 | 4,491.1 | 5,243.6 | 5,243.6 | `16,935` instances, `138,566` cross-class edges across 4 edge groups |
| `find_path` 2-hop recipe pair (`SUCCESS`) | 16.5 | 27.7 | 39.8 | 39.8 | `visited_nodes: 727`, path via `onions` (`hasIngredient`, `hasIngredient`) |
| `find_path` 2-hop English/Hindi recipe pair (miss) | 27.9 | 46.4 | 82.6 | 82.6 | `BUDGET_EXHAUSTED` at `2,059` visited despite sharing `North Indian Recipes`/`Lunch`/`High Protein Vegetarian` |
| `find_path` hub miss (`Vegetarian` -> `vanilla extract`) | 51.8 | 93.7 | 137.9 | 137.9 | `BUDGET_EXHAUSTED` at `5,529` visited (`visited_node_limit: 2000`) |
| `compare` recipe vs recipe | 9.4 | 15.2 | 19.1 | 19.1 | `13` common properties, `4` shared neighbors |
| `compare` hub vs hub (`salt` vs `oil`) | 510.1 | 641.3 | 722.6 | 722.6 | `3,067` shared neighbors (`_get_entity` hydrated 3,067 times) |

- **Schema & metadata batch check (`[E]`):** `get_active_profile` + `get_build_status` + `list_classes` + `list_properties` + `get_class_instances(Recipe, 50)` + `get_resource_metadata` completed in `2,480.6 ms` total.

---

## 6. Live UI Verification and Empirical Defect Findings (`[E]` / `[R]`)

Verified with unmocked Chromium via `.data/runs/2026-12-07-fkg-spike/verify_ui.mjs` (`0` console errors, `0` page errors, `0` failed requests across `32` GraphQL POSTs against real `uvicorn` + `vite`, screenshots `ui-01` through `ui-11` under `.data/runs/2026-12-07-fkg-spike/`):

1. **C1 — Overview drill-down overwrite (`[E]` `ui-09-after-drilldown.png`):** With `55 nodes, 51 edges` on the detail canvas, clicking **Recipe (`9,669`)** -> **Drill down to Detail** flashed `50 nodes, 0 edges` briefly and settled at `65 nodes, 60 edges` with the pre-drilldown graph + 1 expanded recipe (`Narikol Pitha Recipe`), wiping the 50 drilled-down `Recipe` instances while keeping breadcrumb `Back to Overview / Class: Recipe (9669 instances)` (`App.tsx:716-719`).
2. **C3 — "Load more" dead on real hubs (`[E]` `ui-03`, `ui-04`):** Selecting hub `High Protein Non Vegetarian` expanded to `53 nodes, 51 edges` with button `Load more` and notice `More relationships are available for this entity.` Clicking `Load more` opened the preview dialog and sent `ExpandGraph` with `cursor: null`, leaving the canvas stuck at `53 nodes, 51 edges`. Meanwhile, the backend cursor worked when called directly in the benchmark (`expand_1hop_hub_salt_page2`).
3. **C4 — Semantic placeholders & missing datatype properties (`[E]` `benchmark.json`, `ui-02`, `ui-09`):**
   - `get_resource_metadata` returned `semantic_kind: "NAMED_INDIVIDUAL"` on `fkg:Recipe` (an `owl:Class`) and `fkg:hasIngredient` (an `owl:ObjectProperty`), `aliases: []` even on ingredients with `skos:altLabel`, `descriptions: []`, `source_graphs: []`, `build_id: null`.
   - `get_active_profile.predicates` returned `iri: null, label: null` on all 5 predicates.
   - `get_class_instances` returned `kind: "NAMED_INDIVIDUAL"` instead of `"Recipe"`, and all 8 `Recipe` datatype properties (`prepTimeMinutes`: `9,391`, `cookTimeMinutes`: `9,140`, `fermentTimeMinutes`: `7`, `totalTimeMinutes`: `9,518`, `difficulty`: `986`, `servings`: `9,159`, `sourceUrl`: `9,670`, `externalId`: `9,670`, totaling `57,541` triples `[E]`; `9,670` on `sourceUrl`/`externalId` reflects merged record `#6451`) are invisible in the explorer UI.
4. **C5 — Consistency text & path direction (`[E]` `ui-08`, `ui-10`):**
   - Because `inferred_count == 0`, `get_build_status` returned `consistency: "unknown"` (`Status: unknown`), yet `ConsistencyPanel` still rendered green reassurance cards `"All classes are satisfiable (0 unsatisfiable classes)"` and `"All OWL 2 constructs in profile are supported"` even though `reasoner_status` is `"none"`.
   - Highlighting the 2-hop `SUCCESS` path (`Achari Paneer Masala Recipe -> onions -> Achari Paneer Mini Bread Bowl With Cheesy Twist Recipe`) in `PathBuilder` rendered both step arrows identically and pushed a left-to-right edge chain onto the graph (`App.tsx:871-887`), whereas the second RDF triple points `Mini Bread Bowl -> hasIngredient -> onions`.
   - `find_path` BFS order (`[E]`): `Achari Paneer Masala Recipe` (English) and `अचारी पनीर मसाला रेसिपी - Achari Paneer Masala Recipe` (Hindi) share `North Indian Recipes`, `Lunch`, and `High Protein Vegetarian`, yet `find_path` hit `BUDGET_EXHAUSTED` (`2,059` visited) because BFS expanded a high-degree ingredient first and exceeded `visited_node_limit: 2000` before reaching the shared taxonomy nodes.
5. **C7 — Unbounded Python-side evaluation at 241k triples (`[E]` `benchmark.json`):**
   - `get_overview` took `4.49 s` p50 (`5.24 s` p95) running store-wide joins across 241,805 triples.
   - `search("recipes")` took `4.21 s` p50 (`4.66 s` p95) because `CONTAINS(LCASE(STR(?entity)), "recipes")` matched all `16,935` entity IRIs (`https://fkg-india.org/ontology/recipes#...`) and `_search` has no SPARQL `LIMIT`, calling `_get_entity` 16,935 times in Python. Notice any query containing `"recipes"` (even in a multi-word search if matched as substring, or `"fkg"`) triggers full-corpus hydration; `"North Indian Recipes"` in `recipes.jsonl` is safe only when searched with a multi-word string not contained in the base IRI (`"north indian recipes"` does not match `"recipes"` as substring of the full query, whereas `"recipes"` alone does).
   - Hub `expand_graph` (`salt`, `Vegetarian`) took `~1.22–1.26 s` p50 (`~1.5 s` p95) even for a 50-edge page because `_expand_graph` loads all ~5,500–6,200 edges before slicing in Python (`repository.py:413-419`).
6. **C9 — Unwired UI controls (`[E]` `ui_verify.json`):**
   - Selecting `fkg (https://fkg-india.org/ontology/recipes#)` in SearchPanel's namespace dropdown dropped `Paneer` results from `25` to `0` (`SearchPanel.tsx:87-88` prefix vs full IRI mismatch).
   - Switching `LanguageSelector` from `English (en)` to `हिंदी (hi)` sent `0` GraphQL requests (`App.tsx:102` state disconnected from `RDF_LABEL_LANGUAGES`).
7. **C11 & C14 — Ontology neutrality and property-kind drift (`[E]` `ui-06`, `ui-09`):**
   - Ontology swap succeeded with zero code edits (`ONTOLOGY_PROFILE=config\fkg-spike-profile.yaml`), rendering 5 categories, 5 classes, and 13 properties (`FKG Recipes Spike v0.1.0`).
   - `PropertyBrowser` / `PropertyInspector` displayed raw `OBJECT_PROPERTY` / `DATATYPE_PROPERTY` badges (`C14`: CSS/mock expects `'ObjectProperty'`) and raw RDF type IRIs under `LOGICAL CHARACTERISTICS`.
   - In `Compare`, searching `"Vegan"` via `search_entities` picked `Cuisine` (`cuisine_vegan_...`, sorted before `diet_vegan_...`) instead of `Diet` (`Vegan`), yielding `"Unique to High Protein Non Vegetarian (1): Diet / Unique to Vegan (1): Cuisine"` (`ui_verify.json`).

---

## 7. Dataset Quality Observations (`[E]`)

- **Quantity/prep noise in `recipes.jsonl.ingredients`:** `3,283` of `6,990` `Ingredient` nodes came from `recipes.jsonl` tokens not matched to `ingredients.jsonl` because many recipe ingredient entries embed quantities and prep instructions (for example `"200 grams Paneer (Homemade Cottage Cheese)"`, `"1 1/2 teaspoon Butter (Salted)"`, `"0.25 teaspoon oil or ghee (clarified butter)"`).
- **Source encoding/splitting artifacts:** `ingredients.jsonl` contained `66` empty/punctuation/fragment rows (`''`, `'`, `)`, `(adjust`, `only optional)`), 1 mojibake replacement (`"â0. vanilla essence"`), and `178` raw ambiguous synonyms (`171` post-cleaning); `recipes.jsonl` contained `429` `"Non Vegeterian"` diet typos and truncated HTML entity fragments in `cuisine` (for example `"Indian (Andhra &amp"` from splitting `"Indian (Andhra &amp; ...)"`).
- **Duplicate/bilingual recipe entries:** `recipes.jsonl` contains paired English and bilingual Hindi-English records (such as `"Achari Paneer Masala Recipe"` and `"अचारी पनीर मसाला रेसिपी - Achari Paneer Masala Recipe"`) using separate language ingredient lists (`"onions"` vs `"प्याज"`), which limits cross-lingual ingredient connectivity unless aligned via `skos:altLabel` or canonical ingredient IDs.

---

## 8. Integration Options (Options Only — Decisions Parked)

Consistent with `docs/next-steps.md` §4 (#6, #12, #13), the following are evaluated options rather than decisions:

1. **Option A — Keep Repositories Separate; Link via GraphQL API / Deep-Link Parameter:** `Web-App-for-FKG.in` retains Typesense + LLM/Whisper search; `graphql_layer` serves the RDF knowledge graph (`241,805` triples) as a graph-exploration and neighborhood backend. *Pre-requisites:* settle cross-repo integration and lab collaboration/authorship (§4 #12–13), clean/normalize quantity-prefixed ingredient strings if higher ingredient recall is desired, and fix `C1`/`C3`/`C7` (bounded SPARQL `LIMIT` and `get_overview` caching/precomputation, since `search("recipes")` and `get_overview` currently take `4.2–4.5 s` p50).
2. **Option B — Use the Converted Dataset as a Real Tier-S/M Performance & QA Fixture:** Keep `scripts/convert_fkg_recipes.py` (with derived RDF/store outputs kept in gitignored `.data/fkg-spike/`) as the local developer/benchmark dataset (`241,805` triples, real hubs of degree `3.4k–6.2k`, real `@hi`/`@en` labels) alongside `fixtures/food_ontology.owl` (`16,263` triples) to validate `C7` query-limit fixes before pursuing 10M-triple Tier-M targets (§4 #6).
3. **Option C — Enrich the Graph Before Explorer Rollout:** Parse quantities/units out of `recipes.jsonl.ingredients` (or use `ingredient_description` structured keys where cleaner), link multilingual `skos:altLabel`s / `owl:sameAs` across Hindi and English ingredient pairs, and surface datatype properties (`prepTimeMinutes`, `cookTimeMinutes`, `servings`, `sourceUrl`) in `ResourceInspector` (`C4`).
