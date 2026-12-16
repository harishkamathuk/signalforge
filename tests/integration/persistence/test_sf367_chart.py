"""SF367 chart persistence proof; only invented data in a disposable database."""

import copy
import json
import os
import secrets
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from threading import Event
from time import monotonic, sleep

import pytest
import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy.engine import make_url

from alembic import command
from scripts import sf367_chart
from signalforge.explorer.artifact import ArtifactStore, Receipt, digest, encoded
from signalforge.explorer.chart_import import admitted_chart, registered_projection
from signalforge.explorer.contracts import IS_END, AdapterUnavailable, AuthenticView
from signalforge.explorer.create_artifact import AUTHORITY, QUALIFICATION
from signalforge.explorer.inspection_scope import InspectionSelection
from signalforge.explorer.inventory_import import authority_identity
from signalforge.explorer.scope import ApprovedScope
from signalforge.persistence.research_chart import (
    WITHHELD_R,
    fictional_projection,
    publish_fictional_chart,
    read_chart,
)
from signalforge.persistence.research_inventory import (
    _load,
    _publish_projection,
    import_fictional_projection,
    invalidate_qualification,
)
from signalforge.persistence.research_models import (
    chart_candles,
    chart_lanes,
    charts,
    decisions,
    outcomes,
    qualifications,
    studies,
)
from signalforge.persistence.research_provenance import StudyProvenance
from signalforge.research.scenario_execution import ScenarioAssumptionSet

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def engine():
    url = os.environ.get("DATABASE_URL")
    if url is None:
        pytest.skip("DATABASE_URL required for PostgreSQL integration")
    parsed = make_url(url)
    assert parsed.database == "signalforge_test"
    assert parsed.host in ("localhost", "127.0.0.1")
    assert os.environ.get("SIGNALFORGE_DESTRUCTIVE_MIGRATION_TESTS") == "1"
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as reader:
            assert reader.execute(sa.text("SELECT current_database(), current_user")).one() == (
                "signalforge_test", "signalforge",
            )
            assert reader.scalar(sa.text(
                "SELECT description FROM pg_shdescription WHERE objoid = "
                "(SELECT oid FROM pg_database WHERE datname = current_database()) "
                "AND classoid = 'pg_database'::regclass"
            )) == "signalforge:disposable-migration-tests:v1"
        yield engine
    finally:
        engine.dispose()


def _cleanup(engine, sid, qid, source_key):
    with engine.begin() as conn:
        for table in (chart_lanes, charts, outcomes, decisions, studies):
            conn.execute(table.delete().where(table.c.study_id == sid))
        conn.execute(chart_candles.delete().where(chart_candles.c.source_key == source_key))
        conn.execute(qualifications.delete().where(qualifications.c.qualification_id == qid))


def _counts(conn, sid, source_key):
    return (
        conn.scalar(sa.select(sa.func.count()).select_from(chart_candles).where(
            chart_candles.c.source_key == source_key,
        )),
        conn.scalar(sa.select(sa.func.count()).select_from(charts).where(charts.c.study_id == sid)),
        conn.scalar(sa.select(sa.func.count()).select_from(chart_lanes).where(
            chart_lanes.c.study_id == sid,
        )),
    )


@pytest.fixture
def fictional(engine):
    packet = json.loads((ROOT / "tests/fixtures/sf367/chart-v1.json").read_text())
    view, key = packet["chart"]["view"], packet["decision_id"]
    sid, qid = secrets.token_hex(32), secrets.token_hex(32)
    categories = (
        ("BTC_OHLC_PATH_V1", "REFERENCE_RAW", "TARGET"),
        ("BTC_OLHC_PATH_V1", "REFERENCE_RAW", "STOP"),
        ("BTC_OHLC_PATH_V1", "ADVERSE_RAW", "EXPIRED"),
        ("BTC_OLHC_PATH_V1", "ADVERSE_RAW", "BLOCKED"),
    )
    rows = tuple(sorted(
        [(key, path, profile, category) for path, profile, category in categories]
        + [(IS_END.isoformat(), path, profile, "CENSORED")
           for path, profile, _ in categories]
    ))
    source_key = fictional_projection(sid, view)["source_key"]
    try:
        with engine.begin() as conn:
            assert import_fictional_projection(conn, sid, qid, rows)
        yield engine, sid, qid, key, view, rows, source_key
    finally:
        _cleanup(engine, sid, qid, source_key)


def test_sf367_committed_roundtrip_idempotency_and_downgrade_refusal(fictional):
    engine, sid, _, key, view, rows, source = fictional
    # Exercise unconstrained NUMERIC and lexical fidelity beyond float precision.
    view["candles"][0]["open"] = "100.0000000000000000000000001"
    with engine.begin() as writer:
        assert read_chart(writer, sid, key, rows, "FICTIONAL", None) == {
            "status": "UNAVAILABLE", "reason_code": "NOT_PERSISTED",
        }
        assert publish_fictional_chart(writer, sid, view)
        with engine.connect() as reader:
            assert _counts(reader, sid, source) == (0, 0, 0)
    with engine.connect() as reader:
        assert _counts(reader, sid, source) == (11, 1, 4)
        result = read_chart(reader, sid, key, _load(reader, sid)[0], "FICTIONAL", None)
        assert result == {"status": "AVAILABLE", "view": view}
        first = reader.execute(sa.select(chart_candles).where(
            chart_candles.c.source_key == source,
        ).order_by(chart_candles.c.bucket_start)).mappings().first()
        assert first is not None
        assert first["open"] == Decimal(view["candles"][0]["open"])
        assert first["open_text"] == view["candles"][0]["open"]
        assert first["volume"] is None
        assert read_chart(reader, sid, IS_END.isoformat(), rows, "FICTIONAL", None) == {
            "status": "UNAVAILABLE", "reason_code": "UNSUPPORTED",
        }
    with engine.begin() as writer:
        assert not publish_fictional_chart(writer, sid, view)
        changed = copy.deepcopy(view)
        changed["candles"][1]["open"] = "100.00000"
        with pytest.raises(AdapterUnavailable):
            publish_fictional_chart(writer, sid, changed)
        assert read_chart(writer, sid, key, rows, "FICTIONAL", None)["view"] == view
    config = Config("alembic.ini")
    with pytest.raises(RuntimeError, match="Research chart evidence exists"):
        command.downgrade(config, "20261212_0012")
    with engine.connect() as reader:
        assert reader.scalar(sa.text("SELECT version_num FROM alembic_version")) == (
            "20261216_0013"
        )
        assert _counts(reader, sid, source) == (11, 1, 4)
        assert read_chart(reader, sid, key, rows, "FICTIONAL", None)["view"] == view


def test_sf367_atomic_rollback_conflict_and_partial_denial(fictional):
    engine, sid, qid, key, view, rows, source = fictional

    def interrupt(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO research_chart_lanes"):
            raise RuntimeError("fictional chart interruption")

    with engine.begin() as writer:
        sa.event.listen(writer, "before_cursor_execute", interrupt)
        try:
            with pytest.raises(RuntimeError, match="fictional chart interruption"):
                publish_fictional_chart(writer, sid, view)
        finally:
            sa.event.remove(writer, "before_cursor_execute", interrupt)
        assert _counts(writer, sid, source) == (0, 0, 0)
        with writer.begin_nested() as staged:
            assert publish_fictional_chart(writer, sid, view)
            staged.rollback()
        assert _counts(writer, sid, source) == (0, 0, 0)
        assert publish_fictional_chart(writer, sid, view)
    with engine.begin() as writer:
        writer.execute(chart_lanes.delete().where(
            chart_lanes.c.study_id == sid, chart_lanes.c.category == "BLOCKED",
        ))
        with pytest.raises(AdapterUnavailable):
            read_chart(writer, sid, key, rows, "FICTIONAL", None)
        with pytest.raises(AdapterUnavailable):
            publish_fictional_chart(writer, sid, view)
        assert _counts(writer, sid, source) == (11, 1, 3)
        invalidate_qualification(writer, qid)
        with pytest.raises(AdapterUnavailable):
            _load(writer, sid)
        with pytest.raises(AdapterUnavailable):
            publish_fictional_chart(writer, sid, view)


def test_sf367_concurrent_publication_reconciles_identical_chart(fictional):
    engine, sid, _, key, view, rows, source = fictional
    started = Event()
    backend = []

    def duplicate():
        with engine.begin() as conn:
            conn.execute(sa.text("SET LOCAL lock_timeout = '20s'"))
            backend.append(conn.scalar(sa.text("SELECT pg_backend_pid()")))
            started.set()
            return publish_fictional_chart(conn, sid, view)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with engine.begin() as publisher:
            pid = publisher.scalar(sa.text("SELECT pg_backend_pid()"))
            assert publish_fictional_chart(publisher, sid, view)
            future = pool.submit(duplicate)
            assert started.wait(10)
            deadline = monotonic() + 10
            with engine.connect() as observer:
                while not observer.scalar(sa.text(
                    "SELECT :publisher = ANY(pg_blocking_pids(:duplicate))"
                ), {"publisher": pid, "duplicate": backend[0]}):
                    assert not future.done(), "duplicate did not serialize against publisher"
                    assert monotonic() < deadline, "duplicate never waited for publisher"
                    sleep(0.02)
        assert future.result(timeout=15) is False
    with engine.connect() as reader:
        assert _counts(reader, sid, source) == (11, 1, 4)
        assert read_chart(reader, sid, key, rows, "FICTIONAL", None)["view"] == view


def test_sf367_candle_storage_conflict_and_corrupt_value_denied(fictional):
    engine, sid, _, key, view, rows, source = fictional
    with engine.begin() as writer:
        assert publish_fictional_chart(writer, sid, view)
        where = chart_candles.c.source_key == source
        with pytest.raises(sa.exc.IntegrityError), writer.begin_nested():
            writer.execute(chart_candles.update().where(where).values(open_text="99"))
        # A valid NUMERIC/lexeme pair with a different value is still not the
        # originally published chart: digest reconciliation must deny it.
        writer.execute(chart_candles.update().where(
            where, chart_candles.c.bucket_start == datetime.fromisoformat(
                view["candles"][0]["bucket_start"],
            ),
        ).values(open=Decimal("100.01"), open_text="100.01"))
        with pytest.raises(AdapterUnavailable):
            read_chart(writer, sid, key, rows, "FICTIONAL", None)
        with pytest.raises(AdapterUnavailable):
            publish_fictional_chart(writer, sid, view)
        assert _counts(writer, sid, source) == (11, 1, 4)


def _registered_case(tmp_path, monkeypatch, *, wrong_calculation=False):
    # Invented authority records exercise the real private-store and provenance
    # join. They are not generated or admitted authentic research evidence.
    monkeypatch.syspath_prepend(str(ROOT / "tests/unit/explorer"))
    from explorer_fixtures import scope_dict, view_bytes

    qid = secrets.token_hex(32)
    raw_scope = scope_dict()
    dataset = "sf367-fictional-" + qid
    raw_scope["source_binding"]["dataset_id"] = dataset
    raw_scope["candle_binding"]["source_dataset_id"] = dataset
    raw_scope["candle_binding"]["audit_binding"]["qualification_record_sha256"] = qid
    selection = InspectionSelection.from_retained_scope(
        ApprovedScope.model_validate(raw_scope),
    )
    source = selection.source_binding
    view = AuthenticView.model_validate_json(view_bytes())
    strategy = {
        "id": "btc_momentum_baseline_v0", "version": "0.1.0-experimental",
        "engine_calculation_version": "engine-v1", "config_hash": "a" * 64,
        "synthetic_fixture_identity": None,
    }
    proofs = {}
    originals = []
    for index, lane in enumerate(sorted(selection.sets, key=lambda x: (x.policy, x.profile))):
        assumptions = (ScenarioAssumptionSet.btc_ohlc_path_v1()
                       if lane.policy == "BTC_OHLC_PATH_V1"
                       else ScenarioAssumptionSet.btc_olhc_path_v1())
        run_id = digest(encoded({"fixture": qid, "lane": index}))
        result = lane.components.scenario_result.sha256
        oracle = lane.components.actionable_decisions.sha256
        proofs[lane.name] = {
            "strategy": strategy,
            "implementation": {
                "revision": source.producer_revision,
                "scenario_calculation_version": (
                    "wrong-calculation" if wrong_calculation and index == 0
                    else assumptions.calculation_version
                ),
            },
            "source": {"dataset_id": source.dataset_id, "content_hash": source.content_hash,
                       "source_diagnostic_id": source.diagnostic_id},
            "session_and_window": {"is_start": selection.is_start, "oos_start": selection.is_end},
            "classifications": {"source_quality": "VALIDATED_IS", "execution_valid": False},
            "scenario_run_id": run_id, "result_sha256": result, "oracle_sha256": oracle,
        }
        originals.append({
            "path": lane.policy, "profile": lane.profile, "run_id": run_id,
            "result_sha256": result, "oracle_sha256": oracle,
            "custody_sha256": digest(encoded(lane.records.model_dump())),
        })
    receipt = Receipt.model_validate({
        "schema": "sf335-private-publication-v1",
        "payload_sha256": digest(view.wire_bytes()), "qualification_sha256": qid,
        "selection_sha256": digest(encoded(selection.model_dump(by_alias=True))),
        "creator_revision": "e" * 40, "qualification_reference": QUALIFICATION,
        "authority": AUTHORITY,
        "provenance": {"selection": selection.model_dump(by_alias=True),
                       "validated_identities": proofs},
    })
    store = ArtifactStore(tmp_path / "store", create=True)
    store.publish("case", view, receipt)
    identity = StudyProvenance.model_validate({
        "qualification_id": qid, "status_authority_sha256": authority_identity(store, "case"),
        "dataset_id": source.dataset_id, "source_content_hash": source.content_hash,
        "source_diagnostic_id": source.diagnostic_id,
        "original_audit_sha256": source.independent_audit_sha256,
        "matrix_sha256": source.matrix_sha256, "strategy_id": strategy["id"],
        "strategy_version": strategy["version"], "config_hash": strategy["config_hash"],
        "engine_calculation_version": strategy["engine_calculation_version"],
        "producer_revision": source.producer_revision,
        "verifier_revision": source.verifier_revision,
        "is_start": selection.is_start, "is_end": selection.is_end, "lanes": originals,
    })
    expected_view = view.model_dump(exclude={
        "schema_id", "provenance", "view_id", "certainty", "execution_valid", "window",
    })
    # The fixture has legacy saved R. The new chart must never retain it.
    assert expected_view["lanes"]["REFERENCE_RAW"]["BTC_OHLC_PATH_V1"]["r"]["status"] == "SAVED"
    for paths in expected_view["lanes"].values():
        for lane in paths.values():
            if lane["membership"] == "CREATED":
                lane["r"] = WITHHELD_R
    return store, identity, expected_view


@pytest.fixture
def registered(engine, tmp_path, monkeypatch):
    store, identity, expected_view = _registered_case(tmp_path, monkeypatch)
    key = expected_view["decision"]["signal_interval_end"]
    sid, qid = identity.study_id(), identity.qualification_id
    rows = tuple(sorted((
        (key, "BTC_OHLC_PATH_V1", "REFERENCE_RAW", "TARGET"),
        (key, "BTC_OLHC_PATH_V1", "REFERENCE_RAW", "EXPIRED"),
        (key, "BTC_OHLC_PATH_V1", "ADVERSE_RAW", "TARGET"),
        (key, "BTC_OLHC_PATH_V1", "ADVERSE_RAW", "BLOCKED"),
    )))
    source_key = digest(encoded({
        "domain": "sf367-chart-source-v1", "classification": "AUTHENTIC",
        "dataset_id": identity.dataset_id, "source_content_hash": identity.source_content_hash,
        "source_diagnostic_id": identity.source_diagnostic_id,
        "original_audit_sha256": identity.original_audit_sha256,
    }))
    try:
        with engine.begin() as writer:
            assert _publish_projection(writer, sid, qid, rows, identity)
        yield engine, store, identity, key, rows, expected_view, source_key
    finally:
        _cleanup(engine, sid, qid, source_key)


@pytest.mark.parametrize("invalidation", ["file", "database"])
def test_sf367_registered_join_redaction_and_dual_validity(registered, tmp_path, invalidation):
    engine, store, identity, key, rows, view, source = registered
    sid, qid = identity.study_id(), identity.qualification_id
    # No original files exist in this fixture; only the registered artifact.
    original = store.load("case")
    with pytest.raises(AdapterUnavailable):
        registered_projection(store, "case", identity.model_copy(update={"config_hash": "0" * 64}))
    expected = registered_projection(store, "case", identity)
    assert expected["source_key"] == source
    assert expected["decision_end"] == key
    assert expected["binding"]["study_provenance_sha256"] == digest(identity.canonical().encode())
    with engine.begin() as writer:
        assert admitted_chart(writer, store, "case", publish=True) == (sid, key, True)
    with engine.connect() as reader:
        assert admitted_chart(reader, store, "case") == (sid, key, False)
        assert read_chart(reader, sid, key, rows, "AUTHENTIC", expected) == {
            "status": "AVAILABLE", "view": view,
        }
        with pytest.raises(AdapterUnavailable):
            read_chart(reader, sid, key, rows, "AUTHENTIC", None)
    assert store.load("case") == original
    with engine.begin() as writer:
        assert admitted_chart(writer, store, "case", publish=True) == (sid, key, False)
    stale_path = tmp_path / "stale"
    shutil.copytree(store.root, stale_path)
    with engine.connect() as reader:
        with pytest.raises(AdapterUnavailable):
            admitted_chart(reader, ArtifactStore(stale_path), "case")
    if invalidation == "file":
        store.set_status("case", permission="ACTIVE", qualification="INVALID")
    else:
        with engine.begin() as writer:
            invalidate_qualification(writer, qid)
    with engine.connect() as reader:
        with pytest.raises(AdapterUnavailable):
            admitted_chart(reader, store, "case")
        assert _counts(reader, sid, source) == (len(view["candles"]), 1, 4)
    with engine.begin() as writer:
        with pytest.raises(AdapterUnavailable):
            admitted_chart(writer, store, "case", publish=True)


def test_sf367_registered_wrong_calculation_denied(tmp_path, monkeypatch):
    store, identity, _ = _registered_case(tmp_path, monkeypatch, wrong_calculation=True)
    with pytest.raises(AdapterUnavailable):
        registered_projection(store, "case", identity)


@pytest.mark.parametrize("fault", ["ack_lost", "not_committed", "postcommit"])
def test_sf367_cli_uncertain_commit_and_fresh_reconciliation(
    registered, monkeypatch, capsys, fault,
):
    engine, store, identity, key, _, view, source = registered
    sid = identity.study_id()
    monkeypatch.setenv("SF367_DATABASE_URL", os.environ["DATABASE_URL"])
    args = ["sf367_chart", "--store", str(store.root), "--case", "case",
            "--confirm-local-readiness"]
    monkeypatch.setattr(sys, "argv", args)
    with monkeypatch.context() as patch:
        if fault == "postcommit":
            original = sf367_chart.admitted_chart

            def fail_read(conn, *args, publish=False, **kwargs):
                if not publish:
                    raise AdapterUnavailable()
                return original(conn, *args, publish=publish, **kwargs)

            patch.setattr(sf367_chart, "admitted_chart", fail_read)
        else:
            original = sa.create_engine

            def create_fault_engine(*args, **kwargs):
                importer = original(*args, **kwargs)
                real_commit = importer.dialect.do_commit

                def fail_commit(dbapi_connection):
                    if fault == "ack_lost":
                        real_commit(dbapi_connection)
                    else:
                        importer.dialect.do_rollback(dbapi_connection)
                    raise RuntimeError("fictional commit acknowledgement unavailable")

                importer.dialect.do_commit = fail_commit
                return importer

            patch.setattr(sa, "create_engine", create_fault_engine)
        assert sf367_chart.main() == 2
    output = capsys.readouterr().out
    expected_code = ("SF367_COMMITTED_UNVERIFIED" if fault == "postcommit"
                     else "SF367_COMMIT_UNCERTAIN")
    assert expected_code in output
    assert "SF367_PUBLISHED" not in output
    with engine.connect() as reader:
        assert _counts(reader, sid, source) == (
            (0, 0, 0) if fault == "not_committed" else (len(view["candles"]), 1, 4)
        )
    monkeypatch.setattr(sys, "argv", args + ["--reconcile"])
    assert sf367_chart.main() == (1 if fault == "not_committed" else 0)
    output = capsys.readouterr().out
    assert ("SF367_UNAVAILABLE" if fault == "not_committed" else "SF367_RECONCILED") in output
    # A new publish is allowed only after the independent absence proof.
    monkeypatch.setattr(sys, "argv", args)
    assert sf367_chart.main() == 0
    output = capsys.readouterr().out
    assert ("SF367_PUBLISHED" if fault == "not_committed" else "SF367_ALREADY_PUBLISHED") in output
    with engine.connect() as reader:
        assert admitted_chart(reader, store, "case") == (sid, key, False)
        assert _counts(reader, sid, source) == (len(view["candles"]), 1, 4)
