"""Benchmark live GraphQL API performance and correctness against the FKG recipes store."""

from __future__ import annotations

import argparse
import json
import math
import statistics
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

SEARCH_QUERY = """
query Search($options: SearchInput!) {
  search(options: $options) {
    total_matches
    entities {
      __typename
      id
      label
      description
      ... on OntologyEntity {
        kind
      }
    }
  }
}
"""

EXPAND_GRAPH_QUERY = """
query ExpandGraph($id: ID!, $options: TraversalInput) {
  expand_graph(id: $id, options: $options) {
    center {
      id
      label
    }
    nodes {
      id
      label
      ... on OntologyEntity {
        kind
      }
    }
    relationships {
      relation
      predicate_iri
      predicate_label
      is_inferred
      source_graph
      explanation_handle
      source {
        id
        label
      }
      target {
        id
        label
      }
    }
    page_info {
      truncated
      next_cursor
    }
  }
}
"""

OVERVIEW_QUERY = """
query GetOverview {
  get_overview {
    total_instances
    total_relationships
    clusters {
      class_iri
      label
      instance_count
      color
    }
    edges {
      source_class
      target_class
      predicate
      count
    }
  }
}
"""

FIND_PATH_QUERY = """
query FindPath($source_id: ID!, $target_id: ID!) {
  find_path(source_id: $source_id, target_id: $target_id) {
    status
    visited_nodes
    path {
      relations
      entities {
        id
        label
      }
    }
  }
}
"""

COMPARE_QUERY = """
query Compare($id_a: ID!, $id_b: ID!) {
  compare(id_a: $id_a, id_b: $id_b) {
    common_types
    unique_types_a
    unique_types_b
    common_properties
    unique_properties_a
    unique_properties_b
    shared_neighbors {
      id
      label
    }
  }
}
"""

SCHEMA_CHECK_QUERY = """
query SchemaChecks($class_iri: String!, $resource_iri: String!) {
  get_active_profile {
    build_id
    reasoning_profile
    metadata {
      package_id
      version
      title
    }
    predicates {
      name
      iri
      label
      traversable
      hidden
    }
  }
  get_build_status {
    build_id
    status
    consistency
    triple_count
    inferred_count
    semantic_profile
    reasoner_status
    reasoner_name
    validation_summary
  }
  list_classes(limit: 100, offset: 0) {
    iri
    label
    instance_count
    direct_parents
    direct_children
    restrictions
  }
  list_properties(limit: 100, offset: 0) {
    iri
    label
    property_kind
    domains
    ranges
    characteristics
    usage_count
  }
  get_class_instances(class_iri: $class_iri, limit: 50) {
    id
    label
    kind
    description
  }
  get_resource_metadata(iri: $resource_iri) {
    iri
    semantic_kind
    asserted_types
    inferred_types
    preferred_label
    labels {
      value
      language
    }
    descriptions {
      value
      language
    }
    aliases {
      value
      language
    }
    source_graphs
    build_id
  }
}
"""


def post_graphql(
    client: httpx.Client,
    url: str,
    query: str,
    variables: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], float]:
    """Execute one GraphQL request and return (parsed_data, elapsed_ms)."""
    payload: dict[str, Any] = {"query": query}
    if variables is not None:
        payload["variables"] = variables
    started = time.perf_counter()
    response = client.post(url, json=payload)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    response.raise_for_status()
    body = response.json()
    if body.get("errors"):
        raise RuntimeError(f"GraphQL errors for query: {body['errors']}")
    return body["data"], elapsed_ms


def summarize_timings(times_ms: list[float]) -> dict[str, Any]:
    """Compute min, p50 (median), p95, and max in milliseconds."""
    ordered = sorted(times_ms)
    n = len(ordered)
    if n == 0:
        raise ValueError("Cannot summarize empty timing list")
    p95_idx = math.ceil(0.95 * n) - 1
    return {
        "runs": n,
        "min_ms": round(ordered[0], 3),
        "p50_ms": round(statistics.median(ordered), 3),
        "p95_ms": round(ordered[p95_idx], 3),
        "max_ms": round(ordered[-1], 3),
    }


def benchmark_operation(
    name: str,
    fn: Callable[[], dict[str, Any]],
    *,
    warmup: int,
    runs: int,
) -> dict[str, Any]:
    """Run warmup iterations then measured iterations, returning stats + sample."""
    last_data: dict[str, Any] = {}
    for _ in range(warmup):
        last_data = fn()

    samples: list[float] = []
    for _ in range(runs):
        t0 = time.perf_counter()
        last_data = fn()
        samples.append((time.perf_counter() - t0) * 1000.0)

    return {
        "name": name,
        "timings": summarize_timings(samples),
        "raw_ms": [round(x, 3) for x in samples],
        "sample": last_data,
    }


def _find_exact_or_first(
    client: httpx.Client,
    url: str,
    query_text: str,
    kind: str,
) -> dict[str, Any]:
    first_hit: dict[str, Any] | None = None
    offset = 0
    page_size = 50
    while True:
        data, _ = post_graphql(
            client,
            url,
            SEARCH_QUERY,
            {"options": {"query": query_text, "kinds": [kind], "limit": page_size, "offset": offset}},
        )
        search_res = data["search"]
        entities = search_res["entities"]
        if not entities:
            break
        if first_hit is None:
            first_hit = entities[0]
        for ent in entities:
            if ent["label"].strip().lower() == query_text.lower():
                return ent
        offset += len(entities)
        if offset >= search_res["total_matches"]:
            break
    if first_hit is None:
        raise RuntimeError(f"Discovery failed for query={query_text!r}, kind={kind!r}")
    return first_hit


def _discover_two_hop_success_pair(
    client: httpx.Client,
    url: str,
    seed_recipes: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Find two Recipe nodes whose find_path returns SUCCESS (typically 2 hops)."""
    for i, src in enumerate(seed_recipes[:10]):
        for tgt in seed_recipes[i + 1 : 12]:
            probe, _ = post_graphql(
                client,
                url,
                FIND_PATH_QUERY,
                {"source_id": src["id"], "target_id": tgt["id"]},
            )
            fp = probe["find_path"]
            if fp["status"] == "SUCCESS" and fp["path"] and len(fp["path"]["entities"]) == 3:
                return src, tgt, fp
    raise RuntimeError("Could not find a 2-hop SUCCESS recipe pair among seed recipes")


def discover_targets(
    client: httpx.Client,
    url: str,
    alias_probe: str,
) -> dict[str, Any]:
    """Discover real entity IDs dynamically from the running store."""
    paneer_recipes, _ = post_graphql(
        client,
        url,
        SEARCH_QUERY,
        {"options": {"query": "Paneer", "kinds": ["Recipe"], "limit": 20}},
    )
    recipe_hits = paneer_recipes["search"]["entities"]
    if len(recipe_hits) < 2:
        raise RuntimeError("Need at least 2 Paneer recipes for 2-hop path & compare probes")

    recipe_a = recipe_hits[0]
    recipe_b = recipe_hits[1]
    path_ok_a, path_ok_b, path_ok_preview = _discover_two_hop_success_pair(
        client, url, recipe_hits
    )

    salt = _find_exact_or_first(client, url, "salt", "Ingredient")
    oil = _find_exact_or_first(client, url, "oil", "Ingredient")
    vegetarian = _find_exact_or_first(client, url, "Vegetarian", "Diet")

    # Find a target that causes find_path(vegetarian -> target) to exhaust budget or miss
    # Prefer an ingredient that is isolated/rare or reached after >2000 visited nodes.
    miss_candidates = ["vanilla extract", "agar agar", "saffron", "paneer"]
    miss_target: dict[str, Any] | None = None
    miss_probe_info: dict[str, Any] | None = None
    for candidate in miss_candidates:
        try:
            ent = _find_exact_or_first(client, url, candidate, "Ingredient")
        except RuntimeError:
            continue
        probe, _ = post_graphql(
            client,
            url,
            FIND_PATH_QUERY,
            {"source_id": vegetarian["id"], "target_id": ent["id"]},
        )
        fp = probe["find_path"]
        if fp["status"] != "SUCCESS":
            miss_target = ent
            miss_probe_info = fp
            break
    if miss_target is None:
        # Fallback: pick oil
        miss_target = oil
        probe, _ = post_graphql(
            client,
            url,
            FIND_PATH_QUERY,
            {"source_id": vegetarian["id"], "target_id": oil["id"]},
        )
        miss_probe_info = probe["find_path"]

    return {
        "recipe_a": recipe_a,
        "recipe_b": recipe_b,
        "path_success_a": path_ok_a,
        "path_success_b": path_ok_b,
        "path_success_preview": path_ok_preview,
        "salt": salt,
        "oil": oil,
        "vegetarian": vegetarian,
        "miss_source": vegetarian,
        "miss_target": miss_target,
        "miss_probe_preview": miss_probe_info,
        "alias_probe": alias_probe,
    }


def run_benchmark(
    url: str,
    *,
    warmup: int = 3,
    runs: int = 15,
    alias_probe: str = "butter (to toast pav)",
) -> dict[str, Any]:
    """Execute the full benchmark suite and return a structured results payload."""
    with httpx.Client(timeout=30.0) as client:
        targets = discover_targets(client, url, alias_probe)

        recipe_a_id = targets["recipe_a"]["id"]
        recipe_b_id = targets["recipe_b"]["id"]
        path_ok_a_id = targets["path_success_a"]["id"]
        path_ok_b_id = targets["path_success_b"]["id"]
        salt_id = targets["salt"]["id"]
        oil_id = targets["oil"]["id"]
        veg_id = targets["vegetarian"]["id"]
        miss_src_id = targets["miss_source"]["id"]
        miss_tgt_id = targets["miss_target"]["id"]

        benchmarks: list[dict[str, Any]] = []

        def search_sample(label: str, options: dict[str, Any]) -> dict[str, Any]:
            def _call() -> dict[str, Any]:
                data, _ = post_graphql(client, url, SEARCH_QUERY, {"options": options})
                s = data["search"]
                return {
                    "total_matches": s["total_matches"],
                    "returned": len(s["entities"]),
                    "top_3": [
                        {"id": e["id"], "label": e["label"], "typename": e["__typename"], "kind": e.get("kind")}
                        for e in s["entities"][:3]
                    ],
                }

            return benchmark_operation(label, _call, warmup=warmup, runs=runs)

        benchmarks.append(search_sample("search_specific_paneer", {"query": "Paneer", "limit": 25}))
        benchmarks.append(search_sample("search_broad_masala", {"query": "Masala", "limit": 25}))
        benchmarks.append(search_sample("search_broad_curry", {"query": "Curry", "limit": 25}))
        benchmarks.append(
            search_sample(
                "search_prefix_collision_recipes",
                {"query": "recipes", "limit": 25},
            )
        )
        benchmarks.append(
            search_sample(
                "search_kind_filtered_cuisine",
                {"query": "Indian", "kinds": ["Cuisine"], "limit": 25},
            )
        )
        benchmarks.append(search_sample("search_devanagari_milk", {"query": "दूध", "limit": 25}))
        benchmarks.append(search_sample("search_alias_only_miss", {"query": alias_probe, "limit": 25}))

        def expand_summary(
            name: str,
            entity_id: str,
            *,
            cursor: str | None = None,
        ) -> dict[str, Any]:
            options: dict[str, Any] = {
                "direction": "BOTH",
                "node_limit": 50,
                "edge_limit": 100,
                "include_inferred": True,
                "cursor": cursor,
            }

            def _call() -> dict[str, Any]:
                data, _ = post_graphql(
                    client,
                    url,
                    EXPAND_GRAPH_QUERY,
                    {"id": entity_id, "options": options},
                )
                exp = data["expand_graph"]
                return {
                    "center": exp["center"],
                    "node_count": len(exp["nodes"]),
                    "relationship_count": len(exp["relationships"]),
                    "page_info": exp["page_info"],
                    "sample_relations": [
                        {
                            "source": r["source"]["id"],
                            "relation": r["relation"],
                            "target": r["target"]["id"],
                        }
                        for r in exp["relationships"][:3]
                    ],
                }

            return benchmark_operation(name, _call, warmup=warmup, runs=runs)

        benchmarks.append(expand_summary("expand_1hop_recipe", recipe_a_id))

        salt_p1 = expand_summary("expand_1hop_hub_salt_page1", salt_id)
        benchmarks.append(salt_p1)

        salt_cursor = salt_p1["sample"]["page_info"]["next_cursor"]
        if salt_cursor:
            salt_p2 = expand_summary("expand_1hop_hub_salt_page2", salt_id, cursor=salt_cursor)
            p1_rels = {
                (r["source"], r["relation"], r["target"])
                for r in salt_p1["sample"]["sample_relations"]
            }
            p2_rels = {
                (r["source"], r["relation"], r["target"])
                for r in salt_p2["sample"]["sample_relations"]
            }
            salt_p2["cursor_parity_sample_disjoint"] = len(p1_rels & p2_rels) == 0
            benchmarks.append(salt_p2)

        benchmarks.append(expand_summary("expand_1hop_hub_vegetarian_page1", veg_id))

        def _overview_call() -> dict[str, Any]:
            data, _ = post_graphql(client, url, OVERVIEW_QUERY)
            ov = data["get_overview"]
            return ov

        benchmarks.append(benchmark_operation("get_overview", _overview_call, warmup=warmup, runs=runs))

        def _path_call(src: str, tgt: str) -> Callable[[], dict[str, Any]]:
            def _inner() -> dict[str, Any]:
                data, _ = post_graphql(
                    client,
                    url,
                    FIND_PATH_QUERY,
                    {"source_id": src, "target_id": tgt},
                )
                return data["find_path"]

            return _inner

        benchmarks.append(
            benchmark_operation(
                "find_path_2hop_recipes_success",
                _path_call(path_ok_a_id, path_ok_b_id),
                warmup=warmup,
                runs=runs,
            )
        )
        benchmarks.append(
            benchmark_operation(
                "find_path_2hop_recipes_budget_miss",
                _path_call(recipe_a_id, recipe_b_id),
                warmup=warmup,
                runs=runs,
            )
        )
        benchmarks.append(
            benchmark_operation(
                "find_path_hub_miss",
                _path_call(miss_src_id, miss_tgt_id),
                warmup=warmup,
                runs=runs,
            )
        )

        def _compare_call(a: str, b: str) -> Callable[[], dict[str, Any]]:
            def _inner() -> dict[str, Any]:
                data, _ = post_graphql(client, url, COMPARE_QUERY, {"id_a": a, "id_b": b})
                cmp = data["compare"]
                return {
                    "common_types": cmp["common_types"],
                    "unique_types_a": cmp["unique_types_a"],
                    "unique_types_b": cmp["unique_types_b"],
                    "common_properties_count": len(cmp["common_properties"]),
                    "unique_properties_a_count": len(cmp["unique_properties_a"]),
                    "unique_properties_b_count": len(cmp["unique_properties_b"]),
                    "shared_neighbors_count": len(cmp["shared_neighbors"]),
                }

            return _inner

        benchmarks.append(
            benchmark_operation(
                "compare_recipes",
                _compare_call(recipe_a_id, recipe_b_id),
                warmup=warmup,
                runs=runs,
            )
        )
        benchmarks.append(
            benchmark_operation(
                "compare_hub_ingredients",
                _compare_call(salt_id, oil_id),
                warmup=warmup,
                runs=runs,
            )
        )

        schema_data, schema_ms = post_graphql(
            client,
            url,
            SCHEMA_CHECK_QUERY,
            {
                "class_iri": "https://fkg-india.org/ontology/recipes#Recipe",
                "resource_iri": recipe_a_id,
            },
        )
        # Also inspect get_resource_metadata on a Class and a Property to verify C4 behavior
        class_meta, _ = post_graphql(
            client,
            url,
            """query($iri: String!) { get_resource_metadata(iri: $iri) { iri semantic_kind asserted_types inferred_types preferred_label } }""",
            {"iri": "https://fkg-india.org/ontology/recipes#Recipe"},
        )
        prop_meta, _ = post_graphql(
            client,
            url,
            """query($iri: String!) { get_resource_metadata(iri: $iri) { iri semantic_kind asserted_types inferred_types preferred_label } }""",
            {"iri": "https://fkg-india.org/ontology/recipes#hasIngredient"},
        )

    return {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "endpoint": url,
        "warmup_runs": warmup,
        "measured_runs": runs,
        "discovered_targets": targets,
        "benchmarks": benchmarks,
        "schema_and_metadata": {
            "elapsed_ms": round(schema_ms, 3),
            "active_profile": schema_data["get_active_profile"],
            "build_status": schema_data["get_build_status"],
            "class_count": len(schema_data["list_classes"]),
            "classes": schema_data["list_classes"],
            "property_count": len(schema_data["list_properties"]),
            "properties": schema_data["list_properties"],
            "recipe_instances_sample_count": len(schema_data["get_class_instances"]),
            "recipe_instances_first_3": schema_data["get_class_instances"][:3],
            "recipe_resource_metadata": schema_data["get_resource_metadata"],
            "class_resource_metadata": class_meta["get_resource_metadata"],
            "property_resource_metadata": prop_meta["get_resource_metadata"],
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000/graphql")
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--runs", type=int, default=15)
    parser.add_argument("--alias-probe", default="butter (to toast pav)")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    results = run_benchmark(
        args.url,
        warmup=args.warmup,
        runs=args.runs,
        alias_probe=args.alias_probe,
    )
    encoded = json.dumps(results, indent=2, ensure_ascii=False)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded + "\n", encoding="utf-8")

    summary = [
        {
            "name": b["name"],
            **b["timings"],
        }
        for b in results["benchmarks"]
    ]
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
