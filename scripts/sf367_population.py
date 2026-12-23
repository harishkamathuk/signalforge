"""Owner-local SF367 population runner; invoke as python -m scripts.sf367_population."""

import argparse
import os
import re
import subprocess
from pathlib import Path

from scripts.sf367_population_log import RunLog

AUTHORITY = "APPROVE_SF367_AUTHENTIC_LOCAL_POPULATION_DELIVERY_V1"
ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path.home() / ".config/signalforge"
GRANT = CONFIG / "sf367-bulk-authority"


def git(*args):
    return subprocess.check_output(
        ["git", "-C", str(ROOT), *args], stderr=subprocess.DEVNULL, text=True,
    ).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "publish", "reconcile"))
    args = parser.parse_args()
    try:
        revision = git("rev-parse", "HEAD")
        if not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise RuntimeError("revision")
        log = RunLog(args.mode, revision)
    except Exception:
        print("SF367_STOPPED diagnostic_initialisation_failed", flush=True)
        return 1
    engine = None
    interrupted_failure = None
    status, code, error = "STOPPED", 1, None
    try:
        log.stage("CLEAN_TREE_CHECK")
        if git("status", "--porcelain"):
            raise RuntimeError("dirty tree")
        log.stage("IMPORTS")
        import sqlalchemy as sa
        from sqlalchemy.engine import make_url

        from signalforge.explorer.artifact import ArtifactStore, digest, encoded, read_private
        from signalforge.explorer.chart_import import admitted_chart, registered_receipt
        from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable
        from signalforge.explorer.diagnostics import Category, OperationalFailure
        from signalforge.explorer.population import (
            check_population_revocation,
            prepare_authentic_population,
            publish_population,
            registered_population,
            source_key_for_authentic,
        )
        from signalforge.explorer.scope import strict_json
        from signalforge.persistence.research_inventory import _digest, _load
        from signalforge.persistence.research_provenance import StudyProvenance

        interrupted_failure = (OperationalFailure, Category.INTERRUPTED)

        grant_bytes = f"{AUTHORITY}\n{revision}\n".encode()

        def authority():
            if read_private(GRANT, 4096) != grant_bytes:
                raise AdapterUnavailable()

        def gate():
            authority()
            check_population_revocation(store)
            log.gate_passed()

        def control(path):
            value = strict_json(read_private(path, 4 * 1024**2))
            if not isinstance(value, dict):
                raise AdapterUnavailable()
            return value

        log.stage("AUTHORITY_CHECK")
        authority()
        log.stage("REFERENCE_LOADING")
        refs = control(CONFIG / "sf367-source-references.json")
        adoption = control(Path(refs["adoption_control"]))
        store = ArtifactStore(Path(adoption["store"]))
        case = adoption["case"]
        gate()
        log.stage("DATABASE_CONFIGURATION")
        url = make_url(os.environ["SF367_DATABASE_URL"])
        if (url.drivername != "postgresql+psycopg"
                or url.host not in ("localhost", "127.0.0.1")
                or url.query or not url.database or not url.username):
            raise AdapterUnavailable()
        engine = sa.create_engine(
            url, hide_parameters=True, poolclass=sa.pool.NullPool,
            connect_args={"connect_timeout": 5,
                          "options": "-c statement_timeout=60000 -c lock_timeout=10000"},
        )
        log.stage("REGISTERED_ANCHOR")
        with engine.connect() as connection:
            sid, _, _ = admitted_chart(connection, store, case)
            rows, _, qid, raw = _load(connection, sid)
            if raw is None:
                raise AdapterUnavailable()
            identity = StudyProvenance.model_validate_json(raw)
            _, existing = registered_population(store, sid, rows, qid, None)
        log.emit("INVENTORY_RECONCILED", inventory_rows=len(rows),
                 existing_registration=existing is not None)
        gate()
        if args.mode == "prepare":
            log.stage("PREPARE_METADATA")
            from signalforge.explorer.boundary_source import BoundaryBinding
            from signalforge.explorer.create_artifact import retained_selection
            from signalforge.explorer.population_cohort import (
                PopulationPins,
                population_pins_payload,
            )
            from signalforge.explorer.population_source import Parent, parent_set_pin
            from signalforge.explorer.private_io import TrustedLocalReadMeter
            from signalforge.explorer.representative import _metadata, manifest_pin
            from signalforge.explorer.runtime_identity import require_disjoint
            from signalforge.explorer.saved_evidence import check_anchors
            from signalforge.research.delta_historical_dataset_acquisition import (
                build_sf088_chunk_plan,
            )

            config = Path(refs["retained_config"])
            qualification = Path(refs["retained_qualification"])
            diagnostic = Path(refs["frozen_diagnostic_report"])
            evidence = Path(refs["original_evidence_report"])
            log.stage("RETAINED_SELECTION")
            scope, custody, source, qualification_raw = retained_selection(
                config, qualification,
            )
            check_anchors(scope)
            _, receipt, _ = registered_receipt(store, case)
            selection = scope.model_dump(by_alias=True)
            if digest(qualification_raw) != qid or receipt.provenance["selection"] != selection:
                raise AdapterUnavailable()
            for path in (custody, source, config.parent, qualification.parent,
                         diagnostic.parent, evidence.parent):
                require_disjoint(store.root, (path,))
            gate()
            log.stage("FROZEN_METADATA")
            meter = TrustedLocalReadMeter()
            diagnostic_meta = _metadata(diagnostic, meter)
            manifest = _metadata(evidence, meter)
            chunks = tuple(c for c in build_sf088_chunk_plan()
                           if c.start < IS_END and c.end > IS_START)
            if not chunks:
                raise AdapterUnavailable()
            manifest_sha, _, _ = manifest_pin(
                diagnostic_meta, manifest, identity, chunks[0].index,
            )
            provenance_sha = digest(identity.canonical().encode())
            parents = tuple(
                Parent(f"pass-1/chunk-{c.index:06d}.json", BoundaryBinding(
                    schema="sf367-boundary-is-source-admission-v1",
                    study_identity_sha256=provenance_sha, qualification_sha256=qid,
                    authority_sha256=identity.status_authority_sha256,
                    evidence_manifest_sha256=manifest_sha,
                    independent_audit_sha256=identity.original_audit_sha256,
                    diagnostic_sha256=identity.source_diagnostic_id,
                    parent_raw_sha256=manifest["first_pass_raw_sha256"][c.index],
                    chunk_identity=c.identity, chunk_start=c.start, chunk_end=c.end,
                    size_policy="OBSERVED_RESOURCE_ONLY",
                )) for c in chunks
            )
            log.emit("PARENT_BINDINGS_DERIVED", parent_count=len(parents))
            pins = PopulationPins(
                schema_id="sf367-population-authentic-pins-v1",
                classification="AUTHENTIC", study_id=sid, qualification_id=qid,
                authority_sha256=identity.status_authority_sha256,
                selection_sha256=digest(encoded(selection)), inventory_sha256=_digest(rows),
                parent_bindings_sha256=parent_set_pin(parents), anchor_case=case,
                source_key=source_key_for_authentic(identity),
                study_provenance_sha256=provenance_sha,
                manifest_sha256=manifest_sha, lanes=tuple(identity.lanes),
            )
            expected_pins_sha = digest(encoded(population_pins_payload(pins)))
            # Always route through core prepare_authentic_population so an existing
            # registration undergoes canonical provenance and exact pin validation
            # without rereading original payloads.
            log.stage("PREPARE_REGISTRATION")
            prepare_authentic_population(
                engine, store, scope, pins, custody, source, parents,
                revision=revision, authentic_bulk_gate=gate, diagnostic_report=diagnostic,
                evidence_report=evidence, progress=log.progress,
            )
            log.stage("REGISTRATION_READBACK")
            with engine.connect() as connection:
                fresh, _, fresh_qid, _ = _load(connection, sid)
                _, registered = registered_population(store, sid, fresh, fresh_qid, None)
                if (registered is None or fresh != rows or fresh_qid != qid
                        or registered.pins_sha256 != expected_pins_sha):
                    raise AdapterUnavailable()
            gate()
            status = "ALREADY_REGISTERED" if existing is not None else "REGISTERED"
        else:
            if existing is None:
                raise AdapterUnavailable()
            log.stage("PUBLICATION_OR_RECONCILIATION")
            publish_population(
                engine, store, sid, reconcile_only=args.mode == "reconcile",
                authentic_bulk_gate=gate, checkpoint=log.stage, progress=log.progress,
            )
            status = "RECONCILED" if args.mode == "reconcile" else "PUBLICATION_COMPLETED"
        code = 0
    except KeyboardInterrupt as exc:
        status, code, error = "INTERRUPTED", 2, exc
    except Exception as exc:
        if (interrupted_failure is not None
                and isinstance(exc, interrupted_failure[0])
                and exc.category == interrupted_failure[1]):
            status, code, error = "INTERRUPTED", 2, exc
        else:
            status, code, error = "STOPPED", 1, exc
    finally:
        try:
            if engine is not None:
                engine.dispose()
        except Exception as exc:
            status, code, error = "CLEANUP_FAILED", 1, exc
        try:
            log.finish(status, code, error)
        except Exception:
            print("SF367_STOPPED diagnostic_finalisation_failed; inspect local state", flush=True)
            code = 1
    return code


if __name__ == "__main__":
    raise SystemExit(main())
