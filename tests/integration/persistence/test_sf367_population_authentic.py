"""Synthetic authentic-study metadata tests, without original research bytes."""

from dataclasses import replace

import pytest

from test_sf367_chart import registered as registered

from signalforge.explorer.artifact import digest, encoded
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.population import _guard, source_key_for_authentic
from signalforge.explorer.population_cohort import PopulationPins
from signalforge.persistence.research_inventory import _digest


def _pins(identity, rows, source_key):
    return PopulationPins.model_validate({
        "schema_id": "sf367-population-authentic-pins-v1",
        "classification": "AUTHENTIC",
        "study_id": identity.study_id(),
        "qualification_id": identity.qualification_id,
        "authority_sha256": identity.status_authority_sha256,
        "selection_sha256": "1" * 64,
        "inventory_sha256": _digest(rows),
        "parent_bindings_sha256": "2" * 64,
        "anchor_case": "case",
        "source_key": source_key,
        "study_provenance_sha256": digest(identity.canonical().encode()),
        "manifest_sha256": "3" * 64,
        "lanes": tuple(identity.lanes),
    })


def test_authentic_population_uses_existing_admitted_study_authority(registered):
    engine, store, identity, key, rows, view, source = registered
    pins = _pins(identity, rows, source)
    assert source_key_for_authentic(identity) == source
    with engine.connect() as connection:
        assert _guard(connection, store, pins) == rows


@pytest.mark.parametrize("field", [
    "study_id", "qualification_id", "authority_sha256", "source_key",
    "study_provenance_sha256", "inventory_sha256",
])
def test_authentic_population_rejects_unbound_identity(registered, field):
    engine, store, identity, key, rows, view, source = registered
    pins = _pins(identity, rows, source)
    mutated = pins.model_copy(update={field: "f" * 64})
    with engine.connect() as connection:
        with pytest.raises(AdapterUnavailable):
            _guard(connection, store, mutated)


def test_authentic_population_denies_revoked_original_authority(registered):
    engine, store, identity, key, rows, view, source = registered
    pins = _pins(identity, rows, source)
    marker = store.root / "projection.revoked"
    marker.write_bytes(b"revoked")
    marker.chmod(0o600)
    with engine.connect() as connection:
        with pytest.raises(AdapterUnavailable):
            _guard(connection, store, pins)
