"""Fictional full-inventory registration, publication and reconcile-before-retry.

Existing immutable artifact, qualification lock and chart tables are reused.
Authentic populations and the proposed scientific verdict remain inoperative.
"""

import os
import re
import secrets
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, model_validator
from sqlalchemy.engine import Connection, Engine

from signalforge.explorer.artifact import (
    MAX_RECEIPT,
    ArtifactStore,
    QualificationStatus,
    Receipt,
    digest,
    encoded,
    metadata,
    read_private,
    sync_dir,
    write_new,
)
from signalforge.explorer.chart_import import (
    current_qualification,
    projection_for_key,
    registered_receipt,
)
from signalforge.explorer.contracts import AdapterUnavailable, Candle, Lanes, StrictModel
from signalforge.explorer.create_artifact import QUALIFICATION, publication_lock
from signalforge.explorer.diagnostics import Category, OperationalFailure
from signalforge.explorer.inspection_scope import ProjectionSelection
from signalforge.explorer.inventory_import import (
    authority_identity,
    reconcile_inventory,
    require_current_qualification,
)
from signalforge.explorer.population_cohort import (
    PopulationPins,
    PreparedCohort,
    fictional_authority_identity,
    population_pins_payload,
)
from signalforge.explorer.population_context import (
    PopulationView,
    context,
    population_assurance,
)
from signalforge.explorer.population_source import Parent
from signalforge.explorer.projection import decision_fields
from signalforge.explorer.scope import Hex64, utc
from signalforge.persistence.research_chart import (
    WITHHELD_R,
    chart_categories,
    projection,
    publish_chart,
    read_chart,
)
from signalforge.persistence.research_inventory import Projection, _digest, _load
from signalforge.persistence.research_provenance import StudyProvenance

SCHEMA = "sf367-population-chart-fixture-v1"
AUTHENTIC_SCHEMA = "sf367-population-chart-authentic-v1"


def artifact_schema(pins: PopulationPins) -> str:
    return (
        "sf367-population-authentic-artifact-v1"
        if pins.classification == "AUTHENTIC"
        else "sf367-population-fictional-artifact-v1"
    )


def source_key_for_authentic(identity: StudyProvenance) -> str:
    """Match the accepted representative candle source, not an invented cohort key."""
    return digest(encoded({
        "domain": "sf367-chart-source-v1", "classification": "AUTHENTIC",
        "dataset_id": identity.dataset_id,
        "source_content_hash": identity.source_content_hash,
        "source_diagnostic_id": identity.source_diagnostic_id,
        "original_audit_sha256": identity.original_audit_sha256,
    }))


class PopulationArtifact(StrictModel):
    """Small immutable per-decision disposition or final complete-inventory manifest."""

    schema_id: Literal[
        "sf367-population-fictional-artifact-v1",
        "sf367-population-authentic-artifact-v1",
    ] = Field(alias="schema")
    kind: Literal["MANIFEST", "DECISION"]
    pins_sha256: Hex64
    inventory_sha256: Hex64
    parent_set_sha256: Hex64
    entries_sha256: Hex64 | None = None
    decision: str | None = None
    disposition: Literal[
        "REGISTERED_INVENTORY_COMPLETE", "SUPPORTED", "PRESERVED", "UNSUPPORTED", "UNAVAILABLE"
    ]
    reason: Literal["NONE", "LIFECYCLE_UNSUPPORTED", "CONTEXT_UNSUPPORTED", "MISSING_CANDLES"]
    view: PopulationView | None = None

    @model_validator(mode="after")
    def check_record(self) -> "PopulationArtifact":
        """Deny partial or contradictory manifest/disposition representations."""
        if self.kind == "MANIFEST":
            if (
                self.disposition != "REGISTERED_INVENTORY_COMPLETE"
                or self.decision is not None
                or self.view is not None
                or self.entries_sha256 is None
                or self.reason != "NONE"
            ):
                raise AdapterUnavailable()
        elif (
            self.decision is None
            or self.entries_sha256 is not None
            or self.disposition == "REGISTERED_INVENTORY_COMPLETE"
            or (self.disposition == "SUPPORTED") != (self.view is not None)
            or (self.disposition in ("SUPPORTED", "PRESERVED")) != (self.reason == "NONE")
        ):
            raise AdapterUnavailable()
        if self.view is not None:
            for paths in self.view.lanes.model_dump().values():
                for lane in paths.values():
                    if lane["membership"] == "CREATED" and lane["r"] != WITHHELD_R:
                        raise AdapterUnavailable()
        return self

    def wire_bytes(self) -> bytes:
        """Bound the existing artifact channel; no large population payload file."""
        raw = self.model_dump_json(by_alias=True).encode()
        if len(raw) > 256 * 1024:
            raise AdapterUnavailable()
        return raw


def population_case(study_id: str, decision: str | None = None) -> str:
    """One deterministic manifest/decision slot per existing fictional study."""
    return "sf367-population-" + digest(encoded([study_id, decision]))[:48]


def _index_rows_by_decision(rows: Projection) -> dict[str, dict[tuple[str, str], str]]:
    """Index admitted inventory categories by decision timestamp, failing closed on duplicates."""
    indexed: dict[str, dict[tuple[str, str], str]] = {}
    for stamp, path, profile, category in rows:
        lane_map = indexed.setdefault(stamp, {})
        lane_key = (path, profile)
        if lane_key in lane_map:
            raise AdapterUnavailable()
        lane_map[lane_key] = category
    return indexed


def required_windows(
    cohort: PreparedCohort, scope: ProjectionSelection
) -> tuple[tuple[str, str], ...]:
    """Derive logical windows before source mapping; no outcome-based selection."""
    by_decision = _index_rows_by_decision(cohort.rows)
    windows = []
    for decision in sorted(cohort.causes):
        if set(by_decision.get(decision, {}).values()) & {"CENSORED", "UNSUPPORTED"}:
            continue
        selected = scope.model_copy(update={"selected_decision_end": decision})
        try:
            fields = decision_fields(cohort.lanes, cohort.causes[decision], [], selected)
            left, right, _ = context(decision, Lanes.model_validate(fields["lanes"]))
        except ValueError:
            continue
        windows.append((left, right))
    return tuple(windows)


def _check_parent_projection(
    proof: dict[str, object],
    candles: tuple[Candle, ...],
    scope: ProjectionSelection,
    pins: PopulationPins,
) -> None:
    from signalforge.explorer.boundary_source import BoundaryBinding

    parents = proof.get("parents")
    if (
        not isinstance(parents, list)
        or not parents
        or proof.get("schema") != "sf367-population-parent-set-v1"
        or proof.get("projection_sha256") != digest(encoded([c.model_dump() for c in candles]))
    ):
        raise AdapterUnavailable()
    records = []
    for parent in parents:
        record = parent["parent"]
        raw = record["binding"]
        binding = BoundaryBinding(
            **{**raw, "chunk_start": utc(raw["chunk_start"]), "chunk_end": utc(raw["chunk_end"])}
        )
        binding.validate()
        diagnostic = scope.source_binding.diagnostic_id
        # Synthetic diagnostic IDs are names, not original source hashes. Their
        # private pin is explicitly hashed for fictional binding compatibility.
        expected_diagnostic = diagnostic if len(diagnostic) == 64 else digest(diagnostic.encode())
        if (
            binding.study_identity_sha256 != (
                pins.study_provenance_sha256 if pins.classification == "AUTHENTIC"
                else pins.study_id
            )
            or binding.qualification_sha256 != pins.qualification_id
            or (pins.classification == "AUTHENTIC"
                and binding.evidence_manifest_sha256 != pins.manifest_sha256)
            or binding.authority_sha256 != pins.authority_sha256
            or binding.independent_audit_sha256 != scope.source_binding.independent_audit_sha256
            or binding.diagnostic_sha256 != expected_diagnostic
        ):
            raise AdapterUnavailable()
        records.append(record)
    if digest(encoded(records)) != pins.parent_bindings_sha256:
        raise AdapterUnavailable()


def check_population_revocation(store: ArtifactStore) -> None:
    """Deny population use when either existing authority marker is present."""
    if any(os.path.lexists(store.root / name) for name in ("view.revoked", "projection.revoked")):
        raise AdapterUnavailable()


def _guard(connection: Connection, store: ArtifactStore, pins: PopulationPins) -> Projection:
    """Revalidate complete inventory, current qualification and mode-bound authority.

    A proposed authentic pin is never itself an access grant. The case must be
    the canonical existing registered owner-private authentic case and the DB's
    immutable provenance must agree with all independently registered pins.
    """
    rows, _, qid, raw = _load(connection, pins.study_id)
    if qid != pins.qualification_id or _digest(rows) != pins.inventory_sha256:
        raise AdapterUnavailable()
    current_qualification(connection, pins.study_id, qid)
    if pins.classification == "AUTHENTIC":
        if raw is None or pins.anchor_case is None:
            raise AdapterUnavailable()
        identity = StudyProvenance.model_validate_json(raw)
        if (identity.study_id() != pins.study_id
                or identity.qualification_id != qid
                or tuple(identity.lanes) != pins.lanes
                or pins.study_provenance_sha256 != digest(identity.canonical().encode())
                or pins.source_key != source_key_for_authentic(identity)
                or pins.authority_sha256 != identity.status_authority_sha256
                or pins.authority_sha256 != authority_identity(store, pins.anchor_case)
                or reconcile_inventory(connection, store, pins.anchor_case) != pins.study_id):
            raise AdapterUnavailable()
        require_current_qualification(store, pins.anchor_case, qid)
    else:
        if (raw is not None or pins.anchor_case is not None
                or pins.authority_sha256
                != fictional_authority_identity(store, pins.study_id, qid)):
            raise AdapterUnavailable()
        path = store.root / "qualifications" / (qid + ".json")
        if os.path.lexists(path):
            state = QualificationStatus.model_validate(metadata(read_private(path, 4096)))
            if state.qualification_sha256 != qid or state.state != "VALID":
                raise AdapterUnavailable()
    check_population_revocation(store)
    return rows


def _register(
    store: ArtifactStore,
    case: str,
    artifact: PopulationArtifact,
    pins: PopulationPins,
    revision: str,
    parent_proof: dict[str, object],
) -> str:
    receipt = Receipt.model_validate(
        {
            "schema": (
                "sf367-population-authentic-publication-v1"
                if pins.classification == "AUTHENTIC"
                else "sf367-population-fictional-publication-v1"
            ),
            "authority": (
                "SF367_AUTHENTIC_POPULATION_PROPOSED_NONOPERATIVE_V1"
                if pins.classification == "AUTHENTIC"
                else "FICTIONAL_SF367_POPULATION_REVIEW_V1"
            ),
            "qualification_reference": QUALIFICATION,
            "creator_revision": revision,
            "payload_sha256": digest(artifact.wire_bytes()),
            "qualification_sha256": pins.qualification_id,
            "selection_sha256": digest(encoded(population_pins_payload(pins))),
            "provenance": {
                "pins": population_pins_payload(pins),
                "assurance": population_assurance(pins.classification),
                **({"parent_proof": parent_proof} if artifact.kind == "MANIFEST" else {}),
            },
        }
    )
    if len(receipt.model_dump_json(by_alias=True).encode()) > MAX_RECEIPT:
        raise OperationalFailure(Category.RESOURCE_EXHAUSTED)
    path = store.root / "registrations" / (case + ".json")
    if os.path.lexists(path):
        _, prior, _ = registered_receipt(store, case)
        if prior != receipt or store.load(case) != artifact.wire_bytes():
            raise AdapterUnavailable()
    else:
        # An incomplete status/object without registration is deliberately denied
        # by ArtifactStore. Never repair or overwrite uncertain file publication.
        store.publish(case, artifact, receipt)
    registration, _, _ = registered_receipt(store, case)
    return registration.receipt_sha256


def register_population(
    connection: Connection,
    store: ArtifactStore,
    cohort: PreparedCohort,
    scope: ProjectionSelection,
    candles: tuple[Candle, ...],
    parent_proof: dict[str, object],
    *,
    revision: str,
    check: Callable[[], None],
    authentic_bulk_gate: Callable[[], None] | None = None,
    progress: Callable[[str, int, int], None] = lambda stage, done, total: None,
) -> None:
    """Register every admitted decision, then commit the immutable manifest last.

    An interruption between complete child registrations is resumable by exact
    comparison. An incomplete ArtifactStore write denies and needs investigation.
    No chart becomes a registered population member until the manifest exists.
    """
    pins = cohort.pins
    if pins.classification == "AUTHENTIC":
        if authentic_bulk_gate is None:
            raise AdapterUnavailable()
        authentic_bulk_gate()
    try:
        with publication_lock(store.root):
            rows = _guard(connection, store, pins)
            if rows != cohort.rows or set(cohort.causes) != {r[0] for r in rows}:
                raise AdapterUnavailable()
            check()
            by_time = {c.bucket_start: c for c in candles}
            if len(by_time) != len(candles):
                raise AdapterUnavailable()
            parent_digest = str(parent_proof["aggregate_sha256"])
            expected_proof = {k: v for k, v in parent_proof.items() if k != "aggregate_sha256"}
            if (
                digest(encoded(expected_proof)) != parent_digest
                or parent_proof.get("bindings_sha256") != pins.parent_bindings_sha256
            ):
                raise AdapterUnavailable()
            pins_digest = digest(encoded(population_pins_payload(pins)))
            _check_parent_projection(parent_proof, candles, scope, pins)
            by_decision = _index_rows_by_decision(rows)
            entries = []
            total = len(cohort.causes)
            progress("DECISION_REGISTRATION", 0, total)
            for index, decision in enumerate(sorted(cohort.causes), 1):
                check()
                if pins.classification == "AUTHENTIC":
                    assert authentic_bulk_gate is not None
                    authentic_bulk_gate()
                _guard(connection, store, pins)
                previous, previous_record = registered_population(
                    store,
                    pins.study_id,
                    rows,
                    pins.qualification_id,
                    decision,
                )
                authentic_prior = None
                if pins.classification == "AUTHENTIC":
                    _, _, _, provenance = _load(connection, pins.study_id)
                    if provenance is None or pins.anchor_case is None:
                        raise AdapterUnavailable()
                    authentic_prior = projection_for_key(
                        store, pins.anchor_case,
                        StudyProvenance.model_validate_json(provenance), decision,
                    )
                prior = read_chart(
                    connection, pins.study_id, decision, rows, pins.classification,
                    previous if previous is not None else authentic_prior,
                )
                fields = None
                disposition, reason = "UNSUPPORTED", "LIFECYCLE_UNSUPPORTED"
                decision_categories = by_decision[decision]
                categories = set(decision_categories.values())
                if prior["status"] == "AVAILABLE" and (
                    previous_record is None or previous_record.disposition == "PRESERVED"
                ):
                    disposition, reason = "PRESERVED", "NONE"
                elif not categories & {"CENSORED", "UNSUPPORTED"}:
                    # R is transiently checked by admission but never retained or
                    # disclosed. Use the existing per-field permission/mask logic.
                    permissions = [
                        p.model_copy(update={"fields": [f for f in p.fields if f != "r"]})
                        for p in scope.disclosure.lanes
                    ]
                    selected = scope.model_copy(
                        update={
                            "selected_decision_end": decision,
                            "disclosure": scope.disclosure.model_copy(
                                update={"lanes": permissions}
                            ),
                        }
                    )
                    try:
                        candidate = decision_fields(
                            cohort.lanes, cohort.causes[decision], [], selected
                        )
                        left, right, count = context(
                            decision, Lanes.model_validate(candidate["lanes"])
                        )
                    except ValueError:
                        disposition, reason = "UNSUPPORTED", "CONTEXT_UNSUPPORTED"
                    else:
                        required = [
                            (utc(left) + timedelta(minutes=i)).isoformat() for i in range(count)
                        ]
                        if any(t not in by_time for t in required):
                            disposition, reason = "UNAVAILABLE", "MISSING_CANDLES"
                        else:
                            candidate.update(
                                schema="signalforge-explorer-authentic-is-v1",
                                candles=[by_time[t] for t in required],
                            )
                            fields = PopulationView.model_validate(candidate)
                            if len(fields.wire_bytes()) > scope.limits.max_view_bytes:
                                raise OperationalFailure(Category.RESOURCE_EXHAUSTED)
                            view = _view(fields)
                            if chart_categories(view) != decision_categories:
                                raise AdapterUnavailable()
                            disposition, reason = "SUPPORTED", "NONE"
                artifact = PopulationArtifact.model_validate(
                    {
                        "schema": artifact_schema(pins),
                        "kind": "DECISION",
                        "pins_sha256": pins_digest,
                        "inventory_sha256": pins.inventory_sha256,
                        "parent_set_sha256": parent_digest,
                        "decision": decision,
                        "disposition": disposition,
                        "reason": reason,
                        "view": fields,
                    }
                )
                receipt_sha = _register(
                    store,
                    population_case(pins.study_id, decision),
                    artifact,
                    pins,
                    revision,
                    parent_proof,
                )
                entries.append([decision, receipt_sha])
                if index % 100 == 0 or index == total:
                    progress("DECISION_REGISTRATION", index, total)
            manifest = PopulationArtifact.model_validate(
                {
                    "schema": artifact_schema(pins),
                    "kind": "MANIFEST",
                    "pins_sha256": pins_digest,
                    "inventory_sha256": pins.inventory_sha256,
                    "parent_set_sha256": parent_digest,
                    "entries_sha256": digest(encoded(entries)),
                    "disposition": "REGISTERED_INVENTORY_COMPLETE",
                    "reason": "NONE",
                }
            )
            check()
            if pins.classification == "AUTHENTIC":
                assert authentic_bulk_gate is not None
                authentic_bulk_gate()
            _guard(connection, store, pins)
            progress("MANIFEST_REGISTRATION", 0, 1)
            _register(store, population_case(pins.study_id), manifest, pins, revision, parent_proof)
            progress("MANIFEST_REGISTRATION", 1, 1)
    finally:
        cohort.clear()


def _view(view: PopulationView) -> dict[str, Any]:
    return view.model_dump(
        exclude={"schema_id", "provenance", "view_id", "certainty", "execution_valid", "window"}
    )


def _verify_original_parent_manifest(
    identity: StudyProvenance,
    pins: PopulationPins,
    source_root: Path,
    parents: tuple[Parent, ...],
    diagnostic_report: Path,
    evidence_report: Path,
    budget: object,
) -> None:
    """Reuse the representative's frozen original manifest→raw SHA proof.

    Caller-chosen parent hashes, candidate sidecars and observed file sizes do
    not establish historical source provenance. This check runs only during
    separately gated initial LOCAL preparation, never registered readback or
    recovery. Original economic bytes are not opened by this check.
    """
    from signalforge.explorer.private_io import TrustedLocalReadMeter
    from signalforge.explorer.representative import _metadata, manifest_pin
    from signalforge.research.delta_historical_dataset_acquisition import (
        build_sf088_chunk_plan,
    )

    if (not isinstance(budget, TrustedLocalReadMeter) or not parents
            or source_root.name != "generation-0001"
            or source_root.resolve(strict=True) != source_root):
        raise AdapterUnavailable()
    plan = {item.identity: item for item in build_sf088_chunk_plan()}
    first = plan.get(parents[0].binding.chunk_identity)
    if first is None:
        raise AdapterUnavailable()
    diagnostic = _metadata(diagnostic_report, budget)
    manifest = _metadata(evidence_report, budget)
    verified_sha, _, _ = manifest_pin(diagnostic, manifest, identity, first.index)
    if verified_sha != pins.manifest_sha256:
        raise AdapterUnavailable()
    raw_pins = manifest["first_pass_raw_sha256"]
    for parent in parents:
        source = plan.get(parent.binding.chunk_identity)
        if (source is None
                or parent.relative_path != f"pass-1/chunk-{source.index:06d}.json"
                or parent.binding.chunk_start != source.start
                or parent.binding.chunk_end != source.end
                or parent.binding.evidence_manifest_sha256 != verified_sha
                or parent.binding.parent_raw_sha256 != raw_pins[source.index]):
            raise AdapterUnavailable()


def _require_original_parent_coverage(
    parents: tuple[Parent, ...], windows: tuple[tuple[str, str], ...]
) -> None:
    """Require every frozen plan parent spanning the required IS windows."""
    from signalforge.research.delta_historical_dataset_acquisition import (
        build_sf088_chunk_plan,
    )

    if not windows:
        return  # No chartable window; retain categorical unavailable dispositions.
    left = min(utc(a) for a, _ in windows)
    right = max(utc(b) for _, b in windows)
    required = tuple(
        chunk for chunk in build_sf088_chunk_plan()
        if chunk.start < right and chunk.end > left
    )
    if not required or required[0].start > left or required[-1].end < right:
        raise AdapterUnavailable()
    supplied = {parent.binding.chunk_identity for parent in parents}
    if not {chunk.identity for chunk in required}.issubset(supplied):
        raise AdapterUnavailable()


def _prepare_population(
    engine: Engine,
    store: ArtifactStore,
    scope: ProjectionSelection,
    pins: PopulationPins,
    custody_root: Path,
    source_root: Path,
    parents: tuple[Parent, ...],
    *,
    revision: str,
    check: Callable[[], None],
    authentic_bulk_gate: Callable[[], None] | None,
    diagnostic_report: Path | None,
    evidence_report: Path | None,
    progress: Callable[[str, int, int], None] = lambda stage, done, total: None,
) -> None:
    """Reuse the accepted four-lane admission and per-decision registration.

    Authentic processing needs existing owner-private authority plus a separate
    bulk gate. This function is never called by the hosted research API.
    """
    from signalforge.explorer.boundary_private_io import (
        ApprovedObservedReader,
        ObservedSizeRef,
    )
    from signalforge.explorer.boundary_source import (
        boundary_resources,
        trusted_local_resources,
    )
    from signalforge.explorer.population_cohort import prepare_cohort
    from signalforge.explorer.population_source import parent_set_pin, prepare_parents
    from signalforge.explorer.private_io import (
        ApprovedReader,
        PinnedFileRef,
        ReadBudget,
        TrustedLocalReadMeter,
    )
    from signalforge.explorer.service import _saved_cohort_reader

    authentic = pins.classification == "AUTHENTIC"
    if authentic and (authentic_bulk_gate is None
                      or diagnostic_report is None or evidence_report is None):
        raise AdapterUnavailable()
    if not parents or parent_set_pin(parents) != pins.parent_bindings_sha256:
        raise AdapterUnavailable()
    if authentic:
        from signalforge.explorer.runtime_identity import require_disjoint

        assert diagnostic_report is not None and evidence_report is not None
        for original_root in (
            custody_root, source_root, diagnostic_report.parent, evidence_report.parent,
        ):
            require_disjoint(store.root, (original_root,))
    if authentic:
        # The original SF088 chunk plan establishes chronology and parent identity;
        # a caller-selected subset cannot invent or reorder plan membership.
        from signalforge.research.delta_historical_dataset_acquisition import (
            build_sf088_chunk_plan,
        )

        plan = {chunk.identity: chunk for chunk in build_sf088_chunk_plan()}
        indices = []
        for parent in parents:
            chunk = plan.get(parent.binding.chunk_identity)
            if (chunk is None or chunk.start != parent.binding.chunk_start
                    or chunk.end != parent.binding.chunk_end):
                raise AdapterUnavailable()
            indices.append(chunk.index)
        if indices != sorted(set(indices)):
            raise AdapterUnavailable()
        assert authentic_bulk_gate is not None
        authentic_bulk_gate()

    limits = scope.limits
    budget: ReadBudget | TrustedLocalReadMeter
    if authentic:
        budget = TrustedLocalReadMeter()
        resources = trusted_local_resources(budget)
    else:
        budget = ReadBudget(
            limits.max_total_read_bytes,
            limits.max_original_file_count,
            limits.max_component_bytes,
        )
        resources = boundary_resources(
            budget,
            wall_seconds=limits.wall_seconds,
            cpu_seconds=limits.cpu_seconds,
            address_bytes=limits.memory_bytes,
        )

    cohort = None
    try:
        with engine.connect() as connection:
            with resources as resource_check:

                def guard() -> None:
                    resource_check()
                    check()
                    if authentic:
                        assert authentic_bulk_gate is not None
                        authentic_bulk_gate()
                    _guard(connection, store, pins)

                rows = _guard(connection, store, pins)
                _, existing = registered_population(
                    store, pins.study_id, rows, pins.qualification_id, None,
                )
                if existing is not None:
                    if existing.pins_sha256 != digest(encoded(population_pins_payload(pins))):
                        raise AdapterUnavailable()
                    guard()
                    return
                if authentic:
                    assert diagnostic_report is not None and evidence_report is not None
                    _, _, _, raw_identity = _load(connection, pins.study_id)
                    if raw_identity is None:
                        raise AdapterUnavailable()
                    progress("ORIGINAL_PROVENANCE", 0, 1)
                    _verify_original_parent_manifest(
                        StudyProvenance.model_validate_json(raw_identity),
                        pins, source_root, parents, diagnostic_report,
                        evidence_report, budget,
                    )
                    guard()
                    progress("ORIGINAL_PROVENANCE", 1, 1)
                reader = _saved_cohort_reader(scope, custody_root, budget, guard)
                cohort = prepare_cohort(
                    scope, reader, pins, rows,
                    maximum_component_bytes=limits.max_component_bytes,
                    check=guard, resource_check=resource_check, progress=progress,
                )
                windows = required_windows(cohort, scope)
                if authentic:
                    _require_original_parent_coverage(parents, windows)
                pinned = []
                observed = []
                for parent in parents:
                    binding = parent.binding
                    if binding.size_policy == "PINNED_HISTORICAL":
                        if binding.parent_historical_size is None:
                            raise AdapterUnavailable()
                        pinned.append(PinnedFileRef(
                            parent.relative_path, binding.parent_raw_sha256,
                            binding.parent_historical_size,
                        ))
                    else:
                        if not authentic:
                            raise AdapterUnavailable()
                        observed.append(ObservedSizeRef(
                            parent.relative_path, binding.parent_raw_sha256,
                        ))
                source: object
                if authentic:
                    source_map: dict[str, object] = {}
                    if pinned:
                        pinned_reader = ApprovedReader(
                            source_root, tuple(pinned), budget,
                            accepted_modes=frozenset(limits.accepted_raw_modes),
                            check=guard,
                        )
                        source_map.update({ref.relative_path: pinned_reader for ref in pinned})
                    if observed:
                        observed_reader = ApprovedObservedReader(
                            source_root, tuple(observed), budget,
                            accepted_modes=frozenset(limits.accepted_raw_modes),
                            check=guard,
                        )
                        source_map.update({ref.relative_path: observed_reader for ref in observed})
                    source = source_map
                else:
                    source = ApprovedReader(
                        source_root, tuple(pinned), budget,
                        accepted_modes=frozenset(limits.accepted_raw_modes),
                        check=guard,
                    )
                candles, proof = prepare_parents(
                    source, parents,
                    expected_bindings_sha256=pins.parent_bindings_sha256,
                    check=guard,
                    allow_volume=(
                        scope.disclosure.allow_context_volume
                        and scope.candle_binding.volume_unit == "CONTRACT_COUNT"
                    ),
                    windows=windows,
                    resource_check=resource_check, progress=progress,
                )
                def register_check() -> None:
                    # register_population invokes authentic_bulk_gate() and
                    # _guard() directly at entry, each decision, and pre-manifest;
                    # avoid duplicating those immediately consecutive calls.
                    resource_check()
                    check()

                register_population(
                    connection, store, cohort, scope, candles, proof,
                    revision=revision, check=register_check,
                    authentic_bulk_gate=authentic_bulk_gate, progress=progress,
                )
    except MemoryError:
        raise OperationalFailure(Category.RESOURCE_EXHAUSTED) from None
    finally:
        if cohort is not None:
            cohort.clear()


def prepare_fictional_population(
    engine: Engine,
    store: ArtifactStore,
    scope: ProjectionSelection,
    pins: PopulationPins,
    custody_root: Path,
    source_root: Path,
    parents: tuple[Parent, ...],
    *,
    revision: str,
    check: Callable[[], None] = lambda: None,
) -> None:
    """Preserve the previously accepted fictional admission entry point."""
    if pins.classification != "FICTIONAL":
        raise AdapterUnavailable()
    _prepare_population(
        engine, store, scope, pins, custody_root, source_root, parents,
        revision=revision, check=check, authentic_bulk_gate=None,
        diagnostic_report=None, evidence_report=None,
    )


def prepare_authentic_population(
    engine: Engine,
    store: ArtifactStore,
    scope: ProjectionSelection,
    pins: PopulationPins,
    custody_root: Path,
    source_root: Path,
    parents: tuple[Parent, ...],
    *,
    revision: str,
    authentic_bulk_gate: Callable[[], None],
    diagnostic_report: Path,
    evidence_report: Path,
    check: Callable[[], None] = lambda: None,
    progress: Callable[[str, int, int], None] = lambda stage, done, total: None,
) -> None:
    """Trusted LOCAL only. The caller must verify separate owner bulk authority.

    Implementation approval alone is not a bulk grant. No default/fallback
    authentic gate exists, and no API or scheduled process invokes this entry.
    """
    if pins.classification != "AUTHENTIC":
        raise AdapterUnavailable()
    _prepare_population(
        engine, store, scope, pins, custody_root, source_root, parents,
        revision=revision, check=check,
        authentic_bulk_gate=authentic_bulk_gate,
        diagnostic_report=diagnostic_report, evidence_report=evidence_report,
        progress=progress,
    )


def registered_population(
    store: ArtifactStore,
    study_id: str,
    rows: Projection,
    qualification_id: str,
    decision: str | None,
) -> tuple[dict[str, Any] | None, PopulationArtifact | None]:
    """Reconstruct selected expected projection without any original evidence IO."""
    root = population_case(study_id)
    if not os.path.lexists(store.root / "registrations" / (root + ".json")):
        if os.path.lexists(store.root / "status" / (root + ".json")):
            raise AdapterUnavailable()
        return None, None
    check_population_revocation(store)
    root_raw = store.load(root)
    manifest = PopulationArtifact.model_validate_json(root_raw)
    _, receipt, _ = registered_receipt(store, root)
    pins = PopulationPins.model_validate_json(encoded(receipt.provenance["pins"]))
    if pins.classification == "AUTHENTIC":
        if (pins.anchor_case is None
                or pins.authority_sha256 != authority_identity(store, pins.anchor_case)):
            raise AdapterUnavailable()
        require_current_qualification(store, pins.anchor_case, qualification_id)
    elif pins.authority_sha256 != fictional_authority_identity(store, study_id, qualification_id):
        raise AdapterUnavailable()
    if receipt.schema_id != (
        "sf367-population-authentic-publication-v1"
        if pins.classification == "AUTHENTIC"
        else "sf367-population-fictional-publication-v1"
    ):
        raise AdapterUnavailable()
    proof = receipt.provenance["parent_proof"]
    if (
        not isinstance(proof, dict)
        or proof.get("aggregate_sha256") != manifest.parent_set_sha256
        or proof.get("bindings_sha256") != pins.parent_bindings_sha256
        or digest(encoded({k: v for k, v in proof.items() if k != "aggregate_sha256"}))
        != manifest.parent_set_sha256
    ):
        raise AdapterUnavailable()
    if (
        receipt.provenance.get("assurance") != population_assurance(pins.classification)
        or receipt.qualification_sha256 != qualification_id
        or receipt.selection_sha256 != digest(encoded(population_pins_payload(pins)))
        or manifest.schema_id != artifact_schema(pins)
        or pins.study_id != study_id
        or pins.qualification_id != qualification_id
        or pins.inventory_sha256 != _digest(rows)
        or manifest.kind != "MANIFEST"
        or manifest.pins_sha256 != digest(encoded(population_pins_payload(pins)))
    ):
        raise AdapterUnavailable()
    entries = []
    selected = None
    selected_reg = None
    for key in sorted({r[0] for r in rows}):
        case = population_case(study_id, key)
        reg, child_receipt, reg_raw = registered_receipt(store, case)
        child = PopulationArtifact.model_validate_json(store.load(case))
        if (
            child_receipt.provenance != {
                "pins": receipt.provenance["pins"],
                "assurance": population_assurance(pins.classification),
            }
            or child_receipt.schema_id != receipt.schema_id
            or child.schema_id != artifact_schema(pins)
            or child.pins_sha256 != manifest.pins_sha256
            or child.decision != key
            or child.inventory_sha256 != manifest.inventory_sha256
            or child.parent_set_sha256 != manifest.parent_set_sha256
            or child.kind != "DECISION"
        ):
            raise AdapterUnavailable()
        entries.append([key, reg.receipt_sha256])
        if key == decision:
            selected, selected_reg = child, (reg, child_receipt, reg_raw)
    if digest(encoded(entries)) != manifest.entries_sha256 or store.load(root) != root_raw:
        raise AdapterUnavailable()
    check_population_revocation(store)
    if decision is None:
        return None, manifest
    if selected is None or selected_reg is None:
        raise AdapterUnavailable()
    if selected.view is None:
        return None, selected
    reg, child_receipt, reg_raw = selected_reg
    binding = {
        "schema": AUTHENTIC_SCHEMA if pins.classification == "AUTHENTIC" else SCHEMA,
        "manifest_sha256": digest(root_raw),
        "registration_sha256": digest(reg_raw),
        "receipt_sha256": reg.receipt_sha256,
        "qualification_id": qualification_id,
        "parent_set_sha256": manifest.parent_set_sha256,
        "assurance": population_assurance(pins.classification),
    }
    source_key = pins.source_key if pins.classification == "AUTHENTIC" else digest(
        encoded(
            {"domain": "sf367-chart-source-v1", "classification": "FICTIONAL", "study_id": study_id}
        )
    )
    if source_key is None:
        raise AdapterUnavailable()
    expected = projection(
        study_id, pins.classification, source_key, binding, _view(selected.view)
    )
    check_population_revocation(store)
    return expected, selected


class PopulationRecoveryRequired(AdapterUnavailable):
    """Commit uncertainty requires exact reconciliation before any next publication."""

    def __init__(self, phase: str) -> None:
        super().__init__()
        self.phase = phase


def _pending(store: ArtifactStore, study_id: str, key: str, expected: dict[str, Any]) -> Path:
    """Append a durable precommit marker; never overwrite uncertainty history."""
    path = store.root / "logs" / ("sf367-" + study_id + "-" + secrets.token_hex(16) + ".json")
    write_new(
        path,
        encoded(
            {"study_id": study_id, "decision": key, "projection_sha256": digest(encoded(expected))}
        ),
    )
    sync_dir(path.parent)
    return path


def _reconcile_pending(engine: Engine, store: ArtifactStore, study_id: str) -> None:
    """Resolve every uncertain attempt from a fresh exact DB/artifact comparison."""
    for path in sorted((store.root / "logs").glob("sf367-" + study_id + "-*.json")):
        if path.name.endswith(".resolved.json"):
            continue
        resolved = path.with_suffix(".resolved.json")
        marker = metadata(read_private(path, 4096))
        if not isinstance(marker, dict) or set(marker) != {
            "study_id",
            "decision",
            "projection_sha256",
        }:
            raise AdapterUnavailable()
        prior: dict[str, Any] | None = None
        if os.path.lexists(resolved):
            parsed = metadata(read_private(resolved, 4096))
            if not isinstance(parsed, dict):
                raise AdapterUnavailable()
            prior = parsed
            if prior not in (
                {"marker_sha256": digest(encoded(marker)), "state": "COMMITTED"},
                {"marker_sha256": digest(encoded(marker)), "state": "NOT_COMMITTED"},
            ):
                raise AdapterUnavailable()
        with engine.connect() as connection:
            rows, _, qid, raw = _load(connection, study_id)
            if marker["study_id"] != study_id:
                raise AdapterUnavailable()
            pins = _pins_for_study(store, study_id)
            if (raw is not None) != (pins.classification == "AUTHENTIC"):
                raise AdapterUnavailable()
            _guard(connection, store, pins)
            key = str(marker["decision"])
            expected, _ = registered_population(store, study_id, rows, qid, key)
            if expected is None or digest(encoded(expected)) != marker["projection_sha256"]:
                raise AdapterUnavailable()
            result = read_chart(
                connection, study_id, key, rows, pins.classification, expected
            )
            _guard(connection, store, pins)
            registered_population(store, study_id, rows, qid, key)
        state = "COMMITTED" if result["status"] == "AVAILABLE" else "NOT_COMMITTED"
        if prior is not None:
            if prior["state"] == "COMMITTED" and state != "COMMITTED":
                raise AdapterUnavailable()
        else:
            write_new(resolved, encoded({"marker_sha256": digest(encoded(marker)), "state": state}))
            sync_dir(resolved.parent)


def _pins_for_study(store: ArtifactStore, study_id: str) -> PopulationPins:
    """Load mode-bound immutable population pins without opening original evidence."""
    root = population_case(study_id)
    _, receipt, _ = registered_receipt(store, root)
    pins = PopulationPins.model_validate_json(encoded(receipt.provenance["pins"]))
    if pins.study_id != study_id:
        raise AdapterUnavailable()
    return pins


def publish_population(
    engine: Engine,
    store: ArtifactStore,
    study_id: str,
    *,
    reconcile_only: bool = False,
    check: Callable[[], None] = lambda: None,
    checkpoint: Callable[[str], None] = lambda phase: None,
    authentic_bulk_gate: Callable[[], None] | None = None,
    progress: Callable[[str, int, int], None] = lambda stage, done, total: None,
) -> None:
    """Per-decision atomic publication and fresh reconciliation; no automatic retry.

    Re-entry first reconciles already committed rows. Explicit reconcile-only
    mode never inserts. No original parents or saved results are reopened.
    """
    if re.fullmatch(r"[0-9a-f]{64}", study_id) is None:
        raise AdapterUnavailable()
    pins = _pins_for_study(store, study_id)
    if pins.classification == "AUTHENTIC":
        # A trusted LOCAL caller must enforce the separately approved bulk
        # publication authority. No gate: no authentic publication or resume.
        if authentic_bulk_gate is None:
            raise AdapterUnavailable()
        authentic_bulk_gate()
    with publication_lock(store.root):
        if pins.classification == "AUTHENTIC":
            assert authentic_bulk_gate is not None
            authentic_bulk_gate()
        _reconcile_pending(engine, store, study_id)
        with engine.connect() as connection:
            rows, _, qid, raw = _load(connection, study_id)
            _guard(connection, store, pins)
            _, manifest = registered_population(store, study_id, rows, qid, None)
            if manifest is None:
                raise AdapterUnavailable()
        keys = sorted({r[0] for r in rows})
        stage = "RECONCILIATION" if reconcile_only else "PUBLICATION"
        progress(stage, 0, len(keys))
        for index, key in enumerate(keys, 1):
            phase = "PRECOMMIT"
            try:
                check()
                if pins.classification == "AUTHENTIC":
                    assert authentic_bulk_gate is not None
                    authentic_bulk_gate()
                with engine.begin() as connection:
                    fresh, _, fresh_qid, raw = _load(connection, study_id)
                    if fresh != rows or fresh_qid != qid:
                        raise AdapterUnavailable()
                    _guard(connection, store, pins)
                    expected, record = registered_population(store, study_id, rows, qid, key)
                    if record is None:
                        raise AdapterUnavailable()
                    authentic_prior = None
                    if pins.classification == "AUTHENTIC" and pins.anchor_case is not None:
                        if raw is None:
                            raise AdapterUnavailable()
                        authentic_prior = projection_for_key(
                            store, pins.anchor_case,
                            StudyProvenance.model_validate_json(raw), key,
                        )
                    prior = read_chart(
                        connection, study_id, key, rows, pins.classification,
                        expected if expected is not None else authentic_prior,
                    )
                    if record.disposition == "PRESERVED":
                        if prior["status"] != "AVAILABLE":
                            raise AdapterUnavailable()
                    elif expected is not None:
                        if not reconcile_only:
                            publish_chart(connection, study_id, expected)
                    elif prior["status"] == "AVAILABLE":
                        raise AdapterUnavailable()
                    check()
                    _guard(connection, store, pins)
                    registered_population(store, study_id, rows, qid, key)
                    phase = "COMMIT_UNCERTAIN"
                    if expected is not None and not reconcile_only:
                        _pending(store, study_id, key, expected)
                    checkpoint(phase)
                    # A revocation during the final checkpoint must roll back
                    # publication rather than commit under stale authority.
                    if pins.classification == "AUTHENTIC":
                        assert authentic_bulk_gate is not None
                        authentic_bulk_gate()
                        _guard(connection, store, pins)
                    check_population_revocation(store)
                phase = "COMMITTED_UNVERIFIED"
                checkpoint(phase)
                with engine.connect() as connection:
                    _guard(connection, store, pins)
                    fresh, _, _, provenance = _load(connection, study_id)
                    expected, record = registered_population(store, study_id, fresh, qid, key)
                    authentic_prior = None
                    if (pins.classification == "AUTHENTIC"
                            and pins.anchor_case is not None and provenance is not None):
                        authentic_prior = projection_for_key(
                            store, pins.anchor_case,
                            StudyProvenance.model_validate_json(provenance), key,
                        )
                    actual = read_chart(
                        connection, study_id, key, fresh, pins.classification,
                        expected if expected is not None else authentic_prior,
                    )
                    if expected is not None and actual["status"] != "AVAILABLE":
                        if not reconcile_only or actual.get("reason_code") != "NOT_PERSISTED":
                            raise AdapterUnavailable()
                check()
                _reconcile_pending(engine, store, study_id)
                checkpoint("RECONCILED")
                check_population_revocation(store)
                if index % 100 == 0 or index == len(keys):
                    progress(stage, index, len(keys))
            except BaseException:
                if phase != "PRECOMMIT":
                    raise PopulationRecoveryRequired(phase) from None
                raise
