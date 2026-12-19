"""Convert Web-App-for-FKG.in JSONL recipe/ingredient datasets to Turtle RDF files."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from pyoxigraph import DefaultGraph, Literal, NamedNode, Quad, RdfFormat, Store

ONTOLOGY_IRI = "https://fkg-india.org/ontology/recipes"
FKG_NS = "https://fkg-india.org/ontology/recipes#"
OWL_NS = "http://www.w3.org/2002/07/owl#"
RDFS_NS = "http://www.w3.org/2000/01/rdf-schema#"
RDF_NS = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
XSD_NS = "http://www.w3.org/2001/XMLSchema#"
SKOS_NS = "http://www.w3.org/2004/02/skos/core#"

PREFIXES: dict[str, str] = {
    "fkg": FKG_NS,
    "owl": OWL_NS,
    "rdfs": RDFS_NS,
    "rdf": RDF_NS,
    "xsd": XSD_NS,
    "skos": SKOS_NS,
}

MAX_PART_BYTES = 45 * 1024 * 1024

DEFAULT_OUTPUT_DIR = Path(".data/fkg-spike/rdf")

RDF_TYPE = NamedNode(f"{RDF_NS}type")
RDFS_LABEL = NamedNode(f"{RDFS_NS}label")
RDFS_COMMENT = NamedNode(f"{RDFS_NS}comment")
RDFS_DOMAIN = NamedNode(f"{RDFS_NS}domain")
RDFS_RANGE = NamedNode(f"{RDFS_NS}range")
OWL_ONTOLOGY = NamedNode(f"{OWL_NS}Ontology")
OWL_CLASS = NamedNode(f"{OWL_NS}Class")
OWL_OBJECT_PROPERTY = NamedNode(f"{OWL_NS}ObjectProperty")
OWL_DATATYPE_PROPERTY = NamedNode(f"{OWL_NS}DatatypeProperty")
SKOS_ALT_LABEL = NamedNode(f"{SKOS_NS}altLabel")
XSD_INTEGER = NamedNode(f"{XSD_NS}integer")
XSD_STRING = NamedNode(f"{XSD_NS}string")

CLASS_SPECS: tuple[tuple[str, str, str], ...] = (
    ("Recipe", "Recipe", "A culinary recipe from the FKG Indian recipe dataset."),
    ("Ingredient", "Ingredient", "A culinary ingredient used in recipes or substitution pairs."),
    ("Cuisine", "Cuisine", "A regional or culinary tradition associated with recipes."),
    ("Diet", "Diet", "A dietary classification associated with recipes."),
    ("Course", "Course", "A meal course classification associated with recipes."),
)

OBJECT_PROPERTY_SPECS: tuple[tuple[str, str, str, str, str], ...] = (
    ("hasIngredient", "has ingredient", "Recipe", "Ingredient", "Links a recipe to an ingredient."),
    ("hasCuisine", "has cuisine", "Recipe", "Cuisine", "Links a recipe to a cuisine category."),
    ("belongsToDiet", "belongs to diet", "Recipe", "Diet", "Links a recipe to a dietary category."),
    ("hasCourse", "has course", "Recipe", "Course", "Links a recipe to a meal course."),
    (
        "hasReplacement",
        "has replacement",
        "Ingredient",
        "Ingredient",
        "Links an ingredient to a resolved substitute ingredient.",
    ),
)

DATATYPE_PROPERTY_SPECS: tuple[tuple[str, str, NamedNode, str], ...] = (
    ("prepTimeMinutes", "prep time (minutes)", XSD_INTEGER, "Preparation duration in minutes."),
    ("cookTimeMinutes", "cook time (minutes)", XSD_INTEGER, "Cooking duration in minutes."),
    (
        "fermentTimeMinutes",
        "ferment time (minutes)",
        XSD_INTEGER,
        "Fermentation duration in minutes.",
    ),
    ("totalTimeMinutes", "total time (minutes)", XSD_INTEGER, "Total duration in minutes."),
    ("difficulty", "difficulty", XSD_STRING, "Reported recipe difficulty level."),
    ("servings", "servings", XSD_STRING, "Reported recipe yield or serving count."),
    ("sourceUrl", "source URL", XSD_STRING, "Original recipe source URL."),
    ("externalId", "external ID", XSD_STRING, "Upstream identifier in the source dataset."),
)

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_ASCII_LETTER_RE = re.compile(r"[A-Za-z]")
_ALNUM_OR_DEV_RE = re.compile(r"[A-Za-z0-9\u0900-\u097F]")
_MOJIBAKE_RE = re.compile(r"â[\d\W]")
_NON_VEG_TYPO_RE = re.compile(r"\bnon\s+vegeterian\b", re.IGNORECASE)


@dataclass
class _IngredientEntry:
    canonical_lower: str
    label: str
    from_catalog: bool
    synonyms: dict[str, str] = field(default_factory=dict)
    replacements: set[str] = field(default_factory=set)


@dataclass(frozen=True, slots=True)
class _RecipeRecord:
    uri: str
    name: str
    ingredients: tuple[str, ...]
    cuisines: tuple[str, ...]
    diets: tuple[str, ...]
    courses: tuple[str, ...]
    prep_time: int | None
    cook_time: int | None
    ferment_time: int | None
    total_time: int | None
    difficulties: tuple[str, ...]
    servings: tuple[str, ...]
    source_urls: tuple[str, ...]
    external_ids: tuple[str, ...]
    comment: str | None


@dataclass(frozen=True, slots=True)
class ConversionStats:
    """Counts and file byte sizes produced by a conversion run."""

    recipe_count: int
    catalog_ingredient_count: int
    recipe_only_ingredient_count: int
    total_ingredient_count: int
    cuisine_count: int
    diet_count: int
    course_count: int
    alt_label_count: int
    resolved_replacement_count: int
    dropped_replacement_count: int
    schema_triples: int
    taxonomy_triples: int
    recipes_part_01_triples: int
    recipes_part_02_triples: int
    total_triples: int
    file_sizes: dict[str, int]


def mint_iri(kind_prefix: str, unique_key: str, display_hint: str) -> NamedNode:
    """Mint a deterministic FKG NamedNode from kind prefix, unique key, and display hint."""
    slug = re.sub(r"[^a-z0-9]+", "_", display_hint.lower()).strip("_")[:48] or "item"
    digest = hashlib.sha256(unique_key.encode("utf-8")).hexdigest()[:10]
    return NamedNode(f"{FKG_NS}{kind_prefix}_{slug}_{digest}")


def _as_list(value: object) -> list[str]:
    """Normalize a scalar or list JSONL field into non-None strings."""
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if item is not None]
    return [str(value)]


def _clean_string(raw: object) -> str | None:
    """Strip text and reject empty, NA, control-character, or mojibake strings."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text.lower() == "na":
        return None
    if any(ord(ch) < 32 or 0x7F <= ord(ch) <= 0x9F for ch in text):
        return None
    if "\ufffd" in text or _MOJIBAKE_RE.search(text):
        return None
    return text


def _clean_ingredient_token(raw: object) -> str | None:
    """Clean an ingredient or alias token and drop comma-split noise."""
    text = _clean_string(raw)
    if text is None or len(text) <= 1:
        return None
    if not _ALNUM_OR_DEV_RE.search(text):
        return None
    if text.startswith("(") and ")" not in text:
        return None
    if text.endswith(")") and "(" not in text:
        return None
    if text.lower() in {"optional", "to taste"}:
        return None
    return text


def _make_literal(text: str) -> Literal:
    """Tag Devanagari-only text as @hi, non-Devanagari as @en, and mixed script as untagged."""
    has_devanagari = bool(_DEVANAGARI_RE.search(text))
    has_ascii = bool(_ASCII_LETTER_RE.search(text))
    if has_devanagari and not has_ascii:
        return Literal(text, language="hi")
    if not has_devanagari:
        return Literal(text, language="en")
    return Literal(text)


def _clean_scalar_list(value: object) -> tuple[str, ...]:
    """Clean scalar-or-list string values and deduplicate preserving order."""
    seen: set[str] = set()
    result: list[str] = []
    for item in _as_list(value):
        cleaned = _clean_string(item)
        if cleaned is None:
            continue
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            result.append(cleaned)
    return tuple(result)


def _split_taxonomy_tokens(value: object, *, normalize_diet: bool = False) -> tuple[str, ...]:
    """Split comma-delimited taxonomy strings, clean tokens, and deduplicate per record."""
    seen: set[str] = set()
    result: list[str] = []
    for raw_item in _as_list(value):
        for piece in raw_item.split(","):
            cleaned = _clean_string(piece)
            if cleaned is None:
                continue
            if normalize_diet:
                cleaned = _NON_VEG_TYPO_RE.sub("Non Vegetarian", cleaned)
            key = cleaned.lower()
            if key not in seen:
                seen.add(key)
                result.append(cleaned)
    return tuple(result)


def _clean_int(value: object) -> int | None:
    """Return an integer value if present and not a boolean."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _build_recipe_comment(
    cuisines: tuple[str, ...],
    courses: tuple[str, ...],
    diets: tuple[str, ...],
    total_time: int | None,
    servings: tuple[str, ...],
    difficulties: tuple[str, ...],
) -> str | None:
    """Compose a concise structured comment capped at 120 chars; omit prose fields."""
    parts: list[str] = []
    if cuisines:
        parts.append(", ".join(cuisines))
    if courses:
        parts.append(", ".join(courses))
    if diets:
        parts.append(", ".join(diets))
    if total_time is not None:
        parts.append(f"{total_time} min")
    if servings:
        parts.append(f"Serves {servings[0]}")
    if difficulties:
        parts.append(difficulties[0])
    if not parts:
        return None
    summary = "; ".join(parts)
    if len(summary) > 120:
        return summary[:117].rstrip() + "..."
    return summary


def _iter_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    """Stream JSONL strictly line-by-line on \\r\\n / \\n without str.splitlines()."""
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            raw = line.rstrip("\r\n")
            if not raw.strip():
                continue
            yield json.loads(raw)


def _add_triple(store: Store, subject: NamedNode, predicate: NamedNode, obj: NamedNode | Literal) -> None:
    store.add(Quad(subject, predicate, obj, DefaultGraph()))


def _build_schema_store() -> Store:
    """Populate the TBox ontology declarations for 01-schema.ttl."""
    store = Store()
    ontology_node = NamedNode(ONTOLOGY_IRI)
    _add_triple(store, ontology_node, RDF_TYPE, OWL_ONTOLOGY)
    _add_triple(store, ontology_node, RDFS_LABEL, Literal("Indian Recipe Knowledge Graph", language="en"))
    _add_triple(
        store,
        ontology_node,
        RDFS_COMMENT,
        Literal(
            "OWL schema mapped from Web-App-for-FKG.in recipe and ingredient JSONL data.",
            language="en",
        ),
    )

    for local_name, label, comment in CLASS_SPECS:
        cls_node = NamedNode(f"{FKG_NS}{local_name}")
        _add_triple(store, cls_node, RDF_TYPE, OWL_CLASS)
        _add_triple(store, cls_node, RDFS_LABEL, Literal(label, language="en"))
        _add_triple(store, cls_node, RDFS_COMMENT, Literal(comment, language="en"))

    for local_name, label, domain_name, range_name, comment in OBJECT_PROPERTY_SPECS:
        prop_node = NamedNode(f"{FKG_NS}{local_name}")
        _add_triple(store, prop_node, RDF_TYPE, OWL_OBJECT_PROPERTY)
        _add_triple(store, prop_node, RDFS_LABEL, Literal(label, language="en"))
        _add_triple(store, prop_node, RDFS_COMMENT, Literal(comment, language="en"))
        _add_triple(store, prop_node, RDFS_DOMAIN, NamedNode(f"{FKG_NS}{domain_name}"))
        _add_triple(store, prop_node, RDFS_RANGE, NamedNode(f"{FKG_NS}{range_name}"))

    recipe_cls = NamedNode(f"{FKG_NS}Recipe")
    for local_name, label, range_node, comment in DATATYPE_PROPERTY_SPECS:
        prop_node = NamedNode(f"{FKG_NS}{local_name}")
        _add_triple(store, prop_node, RDF_TYPE, OWL_DATATYPE_PROPERTY)
        _add_triple(store, prop_node, RDFS_LABEL, Literal(label, language="en"))
        _add_triple(store, prop_node, RDFS_COMMENT, Literal(comment, language="en"))
        _add_triple(store, prop_node, RDFS_DOMAIN, recipe_cls)
        _add_triple(store, prop_node, RDFS_RANGE, range_node)

    return store


def _load_ingredient_catalog(
    ingredients_path: Path,
) -> tuple[dict[str, _IngredientEntry], dict[str, str]]:
    """Load, merge, and clean catalog ingredients plus unambiguous synonym lookup."""
    catalog: dict[str, _IngredientEntry] = {}
    for row in _iter_jsonl(ingredients_path):
        cleaned = _clean_ingredient_token(row.get("ingredient"))
        if cleaned is None:
            continue
        key = cleaned.lower()
        entry = catalog.get(key)
        if entry is None:
            entry = _IngredientEntry(canonical_lower=key, label=cleaned, from_catalog=True)
            catalog[key] = entry

        for syn_raw in _as_list(row.get("synonym")):
            syn_clean = _clean_ingredient_token(syn_raw)
            if syn_clean is None:
                continue
            syn_lower = syn_clean.lower()
            if syn_lower != key:
                entry.synonyms.setdefault(syn_lower, syn_clean)

        for rep_raw in _as_list(row.get("replacements")):
            rep_clean = _clean_ingredient_token(rep_raw)
            if rep_clean is None:
                continue
            rep_lower = rep_clean.lower()
            if rep_lower != key:
                entry.replacements.add(rep_lower)

    synonym_owners: dict[str, set[str]] = {}
    for key, entry in catalog.items():
        for syn_lower in entry.synonyms:
            synonym_owners.setdefault(syn_lower, set()).add(key)

    unambiguous_synonyms = {
        syn_lower: next(iter(owners))
        for syn_lower, owners in synonym_owners.items()
        if len(owners) == 1
    }
    return catalog, unambiguous_synonyms


def _resolve_ingredient_key(
    token_lower: str,
    catalog_keys: set[str] | dict[str, _IngredientEntry],
    unambiguous_synonyms: dict[str, str],
) -> str | None:
    """Resolve an ingredient or replacement key via direct catalog match or unambiguous synonym."""
    if token_lower in catalog_keys:
        return token_lower
    target = unambiguous_synonyms.get(token_lower)
    return target if target in catalog_keys else None


def _load_recipes_and_taxonomy(
    recipes_path: Path,
    ingredients_catalog: dict[str, _IngredientEntry],
    unambiguous_synonyms: dict[str, str],
) -> tuple[
    list[_RecipeRecord],
    dict[str, _IngredientEntry],
    dict[str, str],
    dict[str, str],
    dict[str, str],
]:
    """Stream recipes and collect all taxonomy terms and recipe-discovered ingredients."""
    all_ingredients = dict(ingredients_catalog)
    cuisines: dict[str, str] = {}
    diets: dict[str, str] = {}
    courses: dict[str, str] = {}
    recipes: list[_RecipeRecord] = []

    for row in _iter_jsonl(recipes_path):
        uri = _clean_string(row.get("uri"))
        name = _clean_string(row.get("name"))
        if uri is None or name is None:
            continue

        recipe_ingredients: list[str] = []
        seen_ing_keys: set[str] = set()
        for raw_ing in _as_list(row.get("ingredients")):
            cleaned_ing = _clean_ingredient_token(raw_ing)
            if cleaned_ing is None:
                continue
            tok_lower = cleaned_ing.lower()
            resolved_key = _resolve_ingredient_key(tok_lower, ingredients_catalog, unambiguous_synonyms)
            if resolved_key is None:
                resolved_key = tok_lower
                if resolved_key not in all_ingredients:
                    all_ingredients[resolved_key] = _IngredientEntry(
                        canonical_lower=resolved_key,
                        label=cleaned_ing,
                        from_catalog=False,
                    )
            if resolved_key not in seen_ing_keys:
                seen_ing_keys.add(resolved_key)
                recipe_ingredients.append(resolved_key)

        recipe_cuisines = _split_taxonomy_tokens(row.get("cuisine"))
        for token in recipe_cuisines:
            cuisines.setdefault(token.lower(), token)

        recipe_diets = _split_taxonomy_tokens(row.get("diet"), normalize_diet=True)
        for token in recipe_diets:
            diets.setdefault(token.lower(), token)

        recipe_courses = _split_taxonomy_tokens(row.get("course"))
        for token in recipe_courses:
            courses.setdefault(token.lower(), token)

        prep_time = _clean_int(row.get("prep_time"))
        cook_time = _clean_int(row.get("cook_time"))
        ferment_time = _clean_int(row.get("ferment_time"))
        total_time = _clean_int(row.get("total_time"))
        difficulties = _clean_scalar_list(row.get("difficulty"))
        servings = _clean_scalar_list(row.get("servings"))
        source_urls = _clean_scalar_list(row.get("url"))
        external_ids = _clean_scalar_list(row.get("id"))
        comment = _build_recipe_comment(
            recipe_cuisines,
            recipe_courses,
            recipe_diets,
            total_time,
            servings,
            difficulties,
        )

        recipes.append(
            _RecipeRecord(
                uri=uri,
                name=name,
                ingredients=tuple(recipe_ingredients),
                cuisines=recipe_cuisines,
                diets=recipe_diets,
                courses=recipe_courses,
                prep_time=prep_time,
                cook_time=cook_time,
                ferment_time=ferment_time,
                total_time=total_time,
                difficulties=difficulties,
                servings=servings,
                source_urls=source_urls,
                external_ids=external_ids,
                comment=comment,
            )
        )

    return recipes, all_ingredients, cuisines, diets, courses


def _mint_unique_iri(
    seen_iris: dict[str, tuple[str, str]],
    kind_prefix: str,
    unique_key: str,
    display_hint: str,
) -> NamedNode:
    node = mint_iri(kind_prefix, unique_key, display_hint)
    previous = seen_iris.get(node.value)
    identity = (kind_prefix, unique_key)
    if previous is not None and previous != identity:
        raise ValueError(f"Minted IRI collision for {node.value}: {previous} vs {identity}")
    seen_iris[node.value] = identity
    return node


def _build_taxonomy_store(
    all_ingredients: dict[str, _IngredientEntry],
    catalog_keys: set[str],
    unambiguous_synonyms: dict[str, str],
    cuisines: dict[str, str],
    diets: dict[str, str],
    courses: dict[str, str],
    seen_iris: dict[str, tuple[str, str]],
) -> tuple[
    Store,
    dict[str, NamedNode],
    dict[str, NamedNode],
    dict[str, NamedNode],
    dict[str, NamedNode],
    int,
    int,
    int,
]:
    """Build 02-taxonomy-and-ingredients.ttl and return IRI lookup tables + counts."""
    store = Store()
    ing_cls = NamedNode(f"{FKG_NS}Ingredient")
    cuisine_cls = NamedNode(f"{FKG_NS}Cuisine")
    diet_cls = NamedNode(f"{FKG_NS}Diet")
    course_cls = NamedNode(f"{FKG_NS}Course")
    has_replacement = NamedNode(f"{FKG_NS}hasReplacement")

    ing_iris: dict[str, NamedNode] = {}
    for key in sorted(all_ingredients):
        entry = all_ingredients[key]
        node = _mint_unique_iri(seen_iris, "ing", key, key)
        ing_iris[key] = node
        _add_triple(store, node, RDF_TYPE, ing_cls)
        _add_triple(store, node, RDFS_LABEL, _make_literal(entry.label))
        if entry.from_catalog:
            for syn_lower in sorted(entry.synonyms):
                _add_triple(store, node, SKOS_ALT_LABEL, _make_literal(entry.synonyms[syn_lower]))

    alt_label_count = sum(len(e.synonyms) for e in all_ingredients.values() if e.from_catalog)
    resolved_replacement_count = 0
    dropped_replacement_count = 0
    for key in sorted(all_ingredients):
        entry = all_ingredients[key]
        if not entry.from_catalog:
            continue
        src_node = ing_iris[key]
        emitted_targets: set[str] = set()
        for rep_lower in sorted(entry.replacements):
            target_key = _resolve_ingredient_key(rep_lower, catalog_keys, unambiguous_synonyms)
            if target_key is None or target_key == key:
                dropped_replacement_count += 1
                continue
            if target_key not in emitted_targets:
                emitted_targets.add(target_key)
                _add_triple(store, src_node, has_replacement, ing_iris[target_key])
                resolved_replacement_count += 1

    cuisine_iris: dict[str, NamedNode] = {}
    for key in sorted(cuisines):
        node = _mint_unique_iri(seen_iris, "cuisine", key, key)
        cuisine_iris[key] = node
        _add_triple(store, node, RDF_TYPE, cuisine_cls)
        _add_triple(store, node, RDFS_LABEL, _make_literal(cuisines[key]))

    diet_iris: dict[str, NamedNode] = {}
    for key in sorted(diets):
        node = _mint_unique_iri(seen_iris, "diet", key, key)
        diet_iris[key] = node
        _add_triple(store, node, RDF_TYPE, diet_cls)
        _add_triple(store, node, RDFS_LABEL, _make_literal(diets[key]))

    course_iris: dict[str, NamedNode] = {}
    for key in sorted(courses):
        node = _mint_unique_iri(seen_iris, "course", key, key)
        course_iris[key] = node
        _add_triple(store, node, RDF_TYPE, course_cls)
        _add_triple(store, node, RDFS_LABEL, _make_literal(courses[key]))

    return (
        store,
        ing_iris,
        cuisine_iris,
        diet_iris,
        course_iris,
        alt_label_count,
        resolved_replacement_count,
        dropped_replacement_count,
    )


def _build_recipes_store(
    recipes: list[_RecipeRecord],
    ing_iris: dict[str, NamedNode],
    cuisine_iris: dict[str, NamedNode],
    diet_iris: dict[str, NamedNode],
    course_iris: dict[str, NamedNode],
    seen_iris: dict[str, tuple[str, str]],
) -> Store:
    """Populate a Store with Recipe instances and their object/datatype assertions."""
    store = Store()
    recipe_cls = NamedNode(f"{FKG_NS}Recipe")
    has_ingredient = NamedNode(f"{FKG_NS}hasIngredient")
    has_cuisine = NamedNode(f"{FKG_NS}hasCuisine")
    belongs_to_diet = NamedNode(f"{FKG_NS}belongsToDiet")
    has_course = NamedNode(f"{FKG_NS}hasCourse")
    prep_pred = NamedNode(f"{FKG_NS}prepTimeMinutes")
    cook_pred = NamedNode(f"{FKG_NS}cookTimeMinutes")
    ferment_pred = NamedNode(f"{FKG_NS}fermentTimeMinutes")
    total_pred = NamedNode(f"{FKG_NS}totalTimeMinutes")
    difficulty_pred = NamedNode(f"{FKG_NS}difficulty")
    servings_pred = NamedNode(f"{FKG_NS}servings")
    url_pred = NamedNode(f"{FKG_NS}sourceUrl")
    id_pred = NamedNode(f"{FKG_NS}externalId")

    for recipe in recipes:
        node = _mint_unique_iri(seen_iris, "recipe", recipe.uri, recipe.name)
        _add_triple(store, node, RDF_TYPE, recipe_cls)
        _add_triple(store, node, RDFS_LABEL, _make_literal(recipe.name))
        if recipe.comment is not None:
            _add_triple(store, node, RDFS_COMMENT, _make_literal(recipe.comment))

        for ing_key in recipe.ingredients:
            _add_triple(store, node, has_ingredient, ing_iris[ing_key])
        for token in recipe.cuisines:
            _add_triple(store, node, has_cuisine, cuisine_iris[token.lower()])
        for token in recipe.diets:
            _add_triple(store, node, belongs_to_diet, diet_iris[token.lower()])
        for token in recipe.courses:
            _add_triple(store, node, has_course, course_iris[token.lower()])

        for pred, val in (
            (prep_pred, recipe.prep_time),
            (cook_pred, recipe.cook_time),
            (ferment_pred, recipe.ferment_time),
            (total_pred, recipe.total_time),
        ):
            if val is not None:
                _add_triple(store, node, pred, Literal(val))

        for pred, values in (
            (difficulty_pred, recipe.difficulties),
            (servings_pred, recipe.servings),
            (url_pred, recipe.source_urls),
            (id_pred, recipe.external_ids),
        ):
            for text in values:
                _add_triple(store, node, pred, Literal(text))

    return store


def _dump_store(store: Store, out_path: Path, max_file_bytes: int) -> int:
    """Serialize DefaultGraph triples to Turtle in binary mode and enforce size bound."""
    with out_path.open("wb") as handle:
        store.dump(handle, RdfFormat.TURTLE, from_graph=DefaultGraph(), prefixes=PREFIXES)
    size = out_path.stat().st_size
    if size >= max_file_bytes:
        raise ValueError(
            f"Generated Turtle file {out_path.name} is {size} bytes (limit: {max_file_bytes})"
        )
    return size


def convert_dataset(
    recipes_path: Path,
    ingredients_path: Path,
    output_dir: Path,
    *,
    max_file_bytes: int = MAX_PART_BYTES,
) -> ConversionStats:
    """Convert recipe and ingredient JSONL inputs into 4 size-bounded Turtle files."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ingredients_catalog, unambiguous_synonyms = _load_ingredient_catalog(ingredients_path)
    catalog_keys = set(ingredients_catalog)

    recipes, all_ingredients, cuisines, diets, courses = _load_recipes_and_taxonomy(
        recipes_path,
        ingredients_catalog,
        unambiguous_synonyms,
    )

    seen_iris: dict[str, tuple[str, str]] = {}
    schema_store = _build_schema_store()
    (
        taxonomy_store,
        ing_iris,
        cuisine_iris,
        diet_iris,
        course_iris,
        alt_label_count,
        resolved_replacement_count,
        dropped_replacement_count,
    ) = _build_taxonomy_store(
        all_ingredients,
        catalog_keys,
        unambiguous_synonyms,
        cuisines,
        diets,
        courses,
        seen_iris,
    )

    midpoint = (len(recipes) + 1) // 2
    recipes_part_01_store = _build_recipes_store(
        recipes[:midpoint],
        ing_iris,
        cuisine_iris,
        diet_iris,
        course_iris,
        seen_iris,
    )
    recipes_part_02_store = _build_recipes_store(
        recipes[midpoint:],
        ing_iris,
        cuisine_iris,
        diet_iris,
        course_iris,
        seen_iris,
    )

    outputs = (
        ("01-schema.ttl", schema_store),
        ("02-taxonomy-and-ingredients.ttl", taxonomy_store),
        ("03-recipes-part-01.ttl", recipes_part_01_store),
        ("04-recipes-part-02.ttl", recipes_part_02_store),
    )
    file_sizes: dict[str, int] = {}
    for filename, store in outputs:
        file_sizes[filename] = _dump_store(store, output_dir / filename, max_file_bytes)

    schema_triples = len(schema_store)
    taxonomy_triples = len(taxonomy_store)
    part_01_triples = len(recipes_part_01_store)
    part_02_triples = len(recipes_part_02_store)
    catalog_count = len(catalog_keys)
    total_ing_count = len(all_ingredients)

    return ConversionStats(
        recipe_count=len(recipes),
        catalog_ingredient_count=catalog_count,
        recipe_only_ingredient_count=total_ing_count - catalog_count,
        total_ingredient_count=total_ing_count,
        cuisine_count=len(cuisines),
        diet_count=len(diets),
        course_count=len(courses),
        alt_label_count=alt_label_count,
        resolved_replacement_count=resolved_replacement_count,
        dropped_replacement_count=dropped_replacement_count,
        schema_triples=schema_triples,
        taxonomy_triples=taxonomy_triples,
        recipes_part_01_triples=part_01_triples,
        recipes_part_02_triples=part_02_triples,
        total_triples=schema_triples + taxonomy_triples + part_01_triples + part_02_triples,
        file_sizes=file_sizes,
    )


def _existing_file(value: str) -> Path:
    path = Path(value)
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"no such file: {path}")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--recipes",
        type=_existing_file,
        required=True,
        help="recipes JSONL (data/recipes.jsonl in fkg-india/Web-App-for-FKG.in)",
    )
    parser.add_argument(
        "--ingredients",
        type=_existing_file,
        required=True,
        help="ingredients JSONL (data/ingredients.jsonl in fkg-india/Web-App-for-FKG.in)",
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--max-file-bytes", type=int, default=MAX_PART_BYTES)
    args = parser.parse_args()

    stats = convert_dataset(
        args.recipes,
        args.ingredients,
        args.output_dir,
        max_file_bytes=args.max_file_bytes,
    )
    print(json.dumps(asdict(stats), indent=2))


if __name__ == "__main__":
    main()
