from pathlib import Path

import pytest

from domain.ontology_profile import OntologyPackage, load_ontology_profile
from ingestion.manifest import load_source_manifest


def test_load_wine_profile():
    profile_path = Path("config/wine-profile.yaml")
    assert profile_path.is_file(), "Wine profile does not exist"
    profile = load_ontology_profile(profile_path)
    
    assert profile.package_id == "fkg-wine"
    assert "Wine" in profile.categories
    assert "vin:Wine" in profile.categories["Wine"].class_iris
    assert "hasMaker" in profile.predicates.traversable_predicates

def test_load_pizza_profile():
    profile_path = Path("config/pizza-profile.yaml")
    assert profile_path.is_file(), "Pizza profile does not exist"
    profile = load_ontology_profile(profile_path)
    
    assert profile.package_id == "fkg-pizza"
    assert "Pizza" in profile.categories
    assert "pizza:Pizza" in profile.categories["Pizza"].class_iris
    assert "hasTopping" in profile.predicates.traversable_predicates


def test_load_fkg_spike_profile_and_manifest():
    profile_path = Path("config/fkg-spike-profile.yaml")
    manifest_path = Path("config/fkg-spike-sources.yaml")
    assert profile_path.is_file(), "FKG spike profile does not exist"
    assert manifest_path.is_file(), "FKG spike manifest does not exist"

    profile = load_ontology_profile(profile_path)
    assert profile.package_id == "fkg-recipes-spike"
    assert set(profile.categories) == {"Recipe", "Ingredient", "Cuisine", "Diet", "Course"}
    assert "hasIngredient" in profile.predicates.traversable_predicates
    assert "hasReplacement" in profile.predicates.traversable_predicates
    assert "skos:altLabel" in profile.labels.alternate_label_predicates

    manifest = load_source_manifest(manifest_path)
    assert manifest.reasoning_profile == "none"
    assert len(manifest.sources) == 4


def test_minimal_profile_validation():
    # A valid minimal package data according to our Pydantic schema
    minimal_data = {
        "package_id": "minimal-pkg",
        "version": "1.0",
        "title": "Minimal",
        "description": "A minimal package",
        "prefixes": {"base_iri": "http://example.org/"}
    }
    pkg = OntologyPackage.model_validate(minimal_data)
    assert pkg.package_id == "minimal-pkg"
    assert len(pkg.categories) == 0

def test_missing_required_fields():
    with pytest.raises(ValueError):
        OntologyPackage.model_validate({"package_id": "test"})
