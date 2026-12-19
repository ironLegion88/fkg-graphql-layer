"""HermiT diagnostics, artefact filtering and recorded consistency, without Java."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
import yaml
from pyoxigraph import NamedNode, Store

from ingestion.build_store import build_store
from ingestion.reasoners.hermit_provider import HermitProvider
from ingestion.reasoners.provider import ReasoningResult
from ingestion.reasoning import materialize_semantics

RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
OWL_ONTOLOGY = "http://www.w3.org/2002/07/owl#Ontology"
ARTEFACT = "http://inferrences"


def _fake_worker(
    self: HermitProvider, ontology_path: Path, output_path: Path
) -> ReasoningResult:
    output_path.write_text(
        f"<{ARTEFACT}> <{RDF_TYPE}> <{OWL_ONTOLOGY}> .\n"
        f"<http://example.org/x> <{RDF_TYPE}> <http://example.org/Thing> .\n",
        encoding="utf-8",
    )
    return ReasoningResult(
        is_consistent=True,
        unsatisfiable_classes=[],
        inferred_triples_file=output_path,
        diagnostics=None,
        provider_name="HermiT",
        build_id="pending",
        execution_time_ms=1.0,
    )


def test_worker_error_is_not_hidden_by_the_owlready2_banner(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(
            args,
            1,
            stdout='{"is_consistent": false, "error": "Java heap space"}',
            stderr="* Owlready2 * Running HermiT...",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)

    result = HermitProvider().check_consistency(tmp_path / "ontology.nt")

    assert result.diagnostics is not None
    assert "Java heap space" in result.diagnostics


def test_materialization_drops_the_inference_ontology_triple(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(HermitProvider, "classify_and_materialize", _fake_worker)
    store = Store()

    count = materialize_semantics(store, "hermit")

    assert count == 1
    assert not list(store.quads_for_pattern(NamedNode(ARTEFACT), None, None, None))


def _write_manifest(tmp_path: Path, profile: str) -> Path:
    (tmp_path / "onto.ttl").write_text(
        "@prefix ex: <http://example.org/> .\nex:x a ex:Thing .\n", encoding="utf-8"
    )
    manifest = tmp_path / "sources.yaml"
    manifest.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "sources": [
                    {"path": "onto.ttl", "format": "turtle", "graph": "urn:fkg:graph:asserted"}
                ],
                "imports": {"mode": "disabled", "allowlist": []},
                "reasoning_profile": profile,
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return manifest


def _recorded_consistency(tmp_path: Path, profile: str) -> str:
    result = build_store(_write_manifest(tmp_path, profile), tmp_path / "output")
    metadata = json.loads(
        (Path(result.build_path) / "store-manifest.json").read_text(encoding="utf-8")
    )
    return metadata["consistency"]


def test_hermit_build_records_consistency(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(HermitProvider, "classify_and_materialize", _fake_worker)

    assert _recorded_consistency(tmp_path, "hermit") == "consistent"


@pytest.mark.parametrize("profile", ["none", "rdfs-wine-parity"])
def test_other_profiles_still_record_unknown(tmp_path: Path, profile: str) -> None:
    assert _recorded_consistency(tmp_path, profile) == "unknown"
