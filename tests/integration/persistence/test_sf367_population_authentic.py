"""Synthetic authentic-study metadata tests, without original research bytes."""

import pytest
from test_sf367_chart import engine as engine
from test_sf367_chart import registered as registered

from signalforge.explorer.artifact import digest, encoded
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.population import (
    PopulationArtifact,
    PopulationRecoveryRequired,
    _guard,
    _register,
    population_case,
    publish_population,
    registered_population,
    source_key_for_authentic,
)
from signalforge.explorer.population_cohort import PopulationPins
from signalforge.explorer.population_context import PopulationView
from signalforge.explorer.research_api import ResearchAPI
from signalforge.persistence.research_chart import read_chart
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


def test_authentic_population_registered_chart_postgres_api_readback(registered):
    """Invented accepted-study metadata proves the new join without original bytes."""
    engine, store, identity, key, rows, view, source = registered
    pins = _pins(identity, rows, source)
    # Existing representative used extra future context; population derives
    # only the maximum actual four-lane terminal, with no inferred padding.
    from signalforge.explorer.contracts import Lanes
    from signalforge.explorer.population_context import context
    from signalforge.explorer.scope import utc

    left, right, count = context(key, Lanes.model_validate(view["lanes"]))
    population_view = PopulationView.model_validate({
        **view,
        "schema": "signalforge-explorer-authentic-is-v1",
        "provenance": "AUTHENTIC_SAVED_IS",
        "view_id": "APPROVED_SINGLE_DECISION",
        "certainty": "SCENARIO_CONDITIONED",
        "execution_valid": False,
        "window": "IS",
        "candles": [c for c in view["candles"] if utc(left) <= utc(c["bucket_start"]) < utc(right)],
    })
    assert len(population_view.candles) == count
    parent_proof = {
        "schema": "sf367-population-parent-set-v1",
        "bindings_sha256": pins.parent_bindings_sha256,
        "parents": [{"synthetic_original_parent": True}],
        "projection_sha256": "a" * 64,
    }
    parent_proof["aggregate_sha256"] = digest(encoded(parent_proof))
    children = PopulationArtifact.model_validate({
        "schema": "sf367-population-authentic-artifact-v1",
        "kind": "DECISION",
        "pins_sha256": digest(encoded(pins.model_dump(mode="json"))),
        "inventory_sha256": pins.inventory_sha256,
        "parent_set_sha256": parent_proof["aggregate_sha256"],
        "decision": key,
        "disposition": "SUPPORTED",
        "reason": "NONE",
        "view": population_view,
    })
    child_sha = _register(
        store, population_case(identity.study_id(), key),
        children, pins, "a" * 40, parent_proof,
    )
    manifest = PopulationArtifact.model_validate({
        "schema": "sf367-population-authentic-artifact-v1",
        "kind": "MANIFEST",
        "pins_sha256": digest(encoded(pins.model_dump(mode="json"))),
        "inventory_sha256": pins.inventory_sha256,
        "parent_set_sha256": parent_proof["aggregate_sha256"],
        "entries_sha256": digest(encoded([[key, child_sha]])),
        "disposition": "REGISTERED_INVENTORY_COMPLETE",
        "reason": "NONE",
    })
    _register(
        store, population_case(identity.study_id()),
        manifest, pins, "a" * 40, parent_proof,
    )
    with engine.connect() as connection:
        _guard(connection, store, pins)
        expected, record = registered_population(
            store, identity.study_id(), rows, identity.qualification_id, key,
        )
        assert expected is not None and record is not None
    allowed = True

    def gate():
        if not allowed:
            raise AdapterUnavailable()

    def withdraw(phase):
        nonlocal allowed
        if phase == "COMMIT_UNCERTAIN":
            allowed = False

    with pytest.raises(PopulationRecoveryRequired):
        publish_population(
            engine, store, identity.study_id(),
            authentic_bulk_gate=gate, checkpoint=withdraw,
        )
    with engine.connect() as connection:
        assert read_chart(
            connection, identity.study_id(), key, rows, "AUTHENTIC", expected,
        )["status"] == "UNAVAILABLE"
    allowed = True
    publish_population(
        engine, store, identity.study_id(),
        reconcile_only=True, authentic_bulk_gate=gate,
    )
    with engine.connect() as connection:
        assert read_chart(
            connection, identity.study_id(), key, rows, "AUTHENTIC", expected,
        )["status"] == "UNAVAILABLE"
    publish_population(
        engine, store, identity.study_id(), authentic_bulk_gate=gate,
    )
    with engine.connect() as connection:
        assert read_chart(
            connection, identity.study_id(), key, rows, "AUTHENTIC", expected,
        )["status"] == "AVAILABLE"
    # Reconcile-only recovery must not reopen any source or stage a new chart.
    with pytest.raises(AdapterUnavailable):
        publish_population(engine, store, identity.study_id(), reconcile_only=True)
    publish_population(
        engine, store, identity.study_id(),
        reconcile_only=True, authentic_bulk_gate=lambda: None,
    )
    api = ResearchAPI(engine, "accepted", store=store, case="case")
    status, raw = api.request(f"/v2/studies/accepted/decisions/{key}/chart")
    assert status == 200
    import json
    packet = json.loads(raw)
    assert packet["schema"] == "sf-research-chart-population-v1"
    assert packet["data_mode"] == "AUTHENTIC"
    assert packet["assurance"]["adoption"] == "PROPOSED"
    assert packet["assurance"]["verification"] == "AUTHENTIC_POPULATION_NOT_VERIFIED"
    assert packet["chart"]["status"] == "AVAILABLE"
    assert packet["chart"]["view"]["decision"]["signal_interval_end"] == key
    for paths in packet["chart"]["view"]["lanes"].values():
        for lane in paths.values():
            if lane["membership"] == "CREATED":
                assert lane["r"] == {"status": "WITHHELD", "reason_code": "NOT_APPROVED"}
    # A status/qualification revocation must deny the same already-read chart.
    marker = store.root / "projection.revoked"
    marker.write_bytes(b"revoked")
    marker.chmod(0o600)
    status, raw = api.request(f"/v2/studies/accepted/decisions/{key}/chart")
    assert status == 503
