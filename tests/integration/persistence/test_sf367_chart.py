"""SF367 chart persistence proof; only invented data in a disposable database."""

import copy
import json
import os
import secrets
import select
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta
from decimal import Decimal
from http.client import HTTPConnection
from pathlib import Path
from threading import Event
from time import monotonic, sleep

import pytest
import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy.engine import make_url

from alembic import command
from scripts import sf367_chart
from signalforge.explorer import research_api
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
def fictional(engine, request):
    packet = json.loads((ROOT / "tests/fixtures/sf367/chart-v1.json").read_text())
    view, key = packet["chart"]["view"], packet["decision_id"]
    sid, qid = secrets.token_hex(32), secrets.token_hex(32)
    categories = (
        ("BTC_OHLC_PATH_V1", "REFERENCE_RAW", "TARGET"),
        ("BTC_OLHC_PATH_V1", "REFERENCE_RAW", "STOP"),
        ("BTC_OHLC_PATH_V1", "ADVERSE_RAW", "EXPIRED"),
        ("BTC_OLHC_PATH_V1", "ADVERSE_RAW", "BLOCKED"),
    )
    extended = getattr(request, "param", False)
    extra = ((5, "BLOCKED"), (10, "UNSUPPORTED"), (15, "CENSORED")) if extended else ()
    rows = tuple(sorted(
        [(key, path, profile, category) for path, profile, category in categories]
        + [((datetime.fromisoformat(key) + timedelta(minutes=n)).isoformat(), path, profile, cat)
           for n, cat in extra
           for path, profile, _ in categories]
        + [(IS_END.isoformat(), path, profile, "BLOCKED" if extended else "CENSORED")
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


def _registered_case(tmp_path, monkeypatch, *, wrong_calculation=False,
                     dataset_id=None, lexeme_conflict=False, legacy_receipt=False,
                     qualification_raw=None, diagnostic_sha=None):
    # Invented authority records exercise the real private-store and provenance
    # join. They are not generated or admitted authentic research evidence.
    monkeypatch.syspath_prepend(str(ROOT / "tests/unit/explorer"))
    from explorer_fixtures import scope_dict, view_bytes

    qid = (digest(qualification_raw) if qualification_raw is not None else secrets.token_hex(32))
    raw_scope = scope_dict()
    if diagnostic_sha is not None:
        raw_scope["source_binding"]["diagnostic_id"] = diagnostic_sha
        raw_scope["candle_binding"]["source_diagnostic_id"] = diagnostic_sha
    dataset = dataset_id or "sf367-fictional-" + qid
    raw_scope["source_binding"]["dataset_id"] = dataset
    raw_scope["candle_binding"]["source_dataset_id"] = dataset
    raw_scope["candle_binding"]["audit_binding"]["qualification_record_sha256"] = qid
    selection = InspectionSelection.from_retained_scope(
        ApprovedScope.model_validate(raw_scope),
    )
    source = selection.source_binding
    if lexeme_conflict:
        # Preserve numeric equality while changing the stored decimal lexeme.
        payload = json.loads(view_bytes())
        original_open = payload["candles"][0]["open"]
        payload["candles"][0]["open"] = (
            original_open + "0" if "." in original_open else original_open + ".0"
        )
        view = AuthenticView.model_validate(payload)
    else:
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
            "result_sha256": result, "oracle_sha256": oracle,
        }
        # Match the accepted PR361 receipt producer: it authenticated all
        # saved evidence but did not persist the scenario run ID in the receipt.
        if not legacy_receipt:
            proofs[lane.name]["scenario_run_id"] = run_id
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


def test_sf386_retained_pr361_receipt_restricted_publisher(
    engine, restricted_engines, tmp_path, monkeypatch, capsys,
):
    """Accepted PR361 receipt lacks run IDs; only admitted SF365 identity supplies them."""
    importer, reader = restricted_engines
    store, identity, view = _registered_case(tmp_path, monkeypatch, legacy_receipt=True)
    key = view["decision"]["signal_interval_end"]
    sid, qid = identity.study_id(), identity.qualification_id
    rows = tuple(sorted((
        (key, "BTC_OHLC_PATH_V1", "REFERENCE_RAW", "TARGET"),
        (key, "BTC_OLHC_PATH_V1", "REFERENCE_RAW", "EXPIRED"),
        (key, "BTC_OHLC_PATH_V1", "ADVERSE_RAW", "TARGET"),
        (key, "BTC_OLHC_PATH_V1", "ADVERSE_RAW", "BLOCKED"),
    )))
    expected = registered_projection(store, "case", identity)
    source = expected["source_key"]
    # Inspect the producer-compatible fictional receipt, not protected bytes.
    receipt, = (store.root / "objects").iterdir()
    proofs = json.loads((receipt / "receipt.json").read_text())["provenance"][
        "validated_identities"
    ]
    assert len(proofs) == 4
    assert all("scenario_run_id" not in proof for proof in proofs.values())
    args = ["sf367_chart", "--store", str(store.root), "--case", "case",
            "--confirm-local-readiness"]
    try:
        with engine.begin() as admin:
            assert _publish_projection(admin, sid, qid, rows, identity)
        with reader.connect() as conn:
            admitted_raw = _load(conn, sid)[3]
            assert admitted_raw == identity.canonical()
        monkeypatch.setenv("SF367_DATABASE_URL", importer.url.render_as_string(
            hide_password=False,
        ))
        monkeypatch.setattr(sys, "argv", args)
        assert sf367_chart.main() == 0
        assert "SF367_PUBLISHED" in capsys.readouterr().out
        monkeypatch.setattr(sys, "argv", args + ["--reconcile"])
        assert sf367_chart.main() == 0
        assert "SF367_RECONCILED" in capsys.readouterr().out
        monkeypatch.setattr(sys, "argv", args)
        assert sf367_chart.main() == 0
        assert "SF367_ALREADY_PUBLISHED" in capsys.readouterr().out
        with reader.connect() as conn:
            assert _load(conn, sid)[3] == admitted_raw
            assert _counts(conn, sid, source) == (len(view["candles"]), 1, 4)
            assert admitted_chart(conn, store, "case") == (sid, key, False)
            assert read_chart(conn, sid, key, rows, "AUTHENTIC", expected) == {
                "status": "AVAILABLE", "view": view,
            }
            assert conn.scalar(sa.text(
                "SELECT has_table_privilege(current_user, 'research_charts', 'INSERT')"
            )) is False
        with importer.connect() as conn:
            assert conn.scalar(sa.text(
                "SELECT has_table_privilege(current_user, 'research_studies', 'UPDATE')"
            )) is False
    finally:
        _cleanup(engine, sid, qid, source)


def test_sf386_pre_fix_legacy_receipt_reproduces_key_error(tmp_path, monkeypatch):
    """Execute the exact historical module against the same fictional receipt."""
    store, identity, _ = _registered_case(tmp_path, monkeypatch, legacy_receipt=True)
    revision = "1a2407965c56705ed2149d3238f895fae74c14b5"
    source = subprocess.check_output(
        ["git", "show", f"{revision}:signalforge/explorer/chart_import.py"], cwd=ROOT,
    )
    namespace = {"__name__": "sf386_pre_fix_chart_import"}
    exec(compile(source, f"{revision}:chart_import.py", "exec"), namespace)
    with pytest.raises(KeyError) as error:
        namespace["_registered_projection"](store, "case", identity)
    assert error.value.args == ("scenario_run_id",)
    assert registered_projection(store, "case", identity)["binding"][
        "study_provenance_sha256"
    ] == digest(identity.canonical().encode())


def test_sf386_persisted_conflicting_lane_pin_denies_publisher(
    engine, restricted_engines, tmp_path, monkeypatch, capsys,
):
    """A self-consistent but conflicting fictional admitted identity must deny."""
    importer, reader = restricted_engines
    store, identity, view = _registered_case(tmp_path, monkeypatch, legacy_receipt=True)
    source = registered_projection(store, "case", identity)["source_key"]
    wrong = identity.model_dump()
    wrong["lanes"][0]["result_sha256"] = "0" * 64
    conflicting = StudyProvenance.model_validate(wrong)
    sid, qid = conflicting.study_id(), conflicting.qualification_id
    key = view["decision"]["signal_interval_end"]
    rows = tuple(sorted((
        (key, "BTC_OHLC_PATH_V1", "REFERENCE_RAW", "TARGET"),
        (key, "BTC_OLHC_PATH_V1", "REFERENCE_RAW", "EXPIRED"),
        (key, "BTC_OHLC_PATH_V1", "ADVERSE_RAW", "TARGET"),
        (key, "BTC_OLHC_PATH_V1", "ADVERSE_RAW", "BLOCKED"),
    )))
    try:
        with engine.begin() as admin:
            assert _publish_projection(admin, sid, qid, rows, conflicting)
        with reader.connect() as conn:
            assert _load(conn, sid)[3] == conflicting.canonical()
            assert _counts(conn, sid, source) == (0, 0, 0)
        monkeypatch.setenv("SF367_DATABASE_URL", importer.url.render_as_string(
            hide_password=False,
        ))
        monkeypatch.setattr(sys, "argv", [
            "sf367_chart", "--store", str(store.root), "--case", "case",
            "--confirm-local-readiness",
        ])
        assert sf367_chart.main() == 1
        assert "SF367_UNAVAILABLE" in capsys.readouterr().out
        with reader.connect() as conn:
            assert _load(conn, sid)[3] == conflicting.canonical()
            assert _counts(conn, sid, source) == (0, 0, 0)
    finally:
        _cleanup(engine, sid, qid, source)


def test_sf386_legacy_receipt_rejects_provenance_pin_conflicts(tmp_path, monkeypatch):
    store, identity, _ = _registered_case(tmp_path, monkeypatch, legacy_receipt=True)
    original = identity.model_dump()
    for field in ("result_sha256", "oracle_sha256", "custody_sha256"):
        wrong = copy.deepcopy(original)
        wrong["lanes"][0][field] = "0" * 64
        with pytest.raises(AdapterUnavailable):
            registered_projection(store, "case", StudyProvenance.model_validate(wrong))
    swapped = copy.deepcopy(original)
    swapped["lanes"][0]["run_id"] = swapped["lanes"][1]["run_id"]
    with pytest.raises((AdapterUnavailable, ValueError)):
        registered_projection(store, "case", StudyProvenance.model_validate(swapped))


def test_sf386_new_receipt_run_id_conflict_denied(tmp_path, monkeypatch):
    store, identity, _ = _registered_case(tmp_path, monkeypatch)
    wrong = identity.model_dump()
    # Keep four distinct valid run IDs: the later receipt must still reject a
    # cross-lane swap rather than relying only on Pydantic shape validation.
    wrong["lanes"][0]["run_id"], wrong["lanes"][1]["run_id"] = (
        wrong["lanes"][1]["run_id"], wrong["lanes"][0]["run_id"],
    )
    with pytest.raises(AdapterUnavailable):
        registered_projection(store, "case", StudyProvenance.model_validate(wrong))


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


@contextmanager
def _standalone(sid, alias):
    token = secrets.token_hex(32)
    with subprocess.Popen(
        [sys.executable, str(ROOT / "scripts/sf366_research_api.py"), "--alias", alias,
         "--fictional-study-id", sid, "--confirm-local-readiness"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        env={"SF366_DATABASE_URL": os.environ["DATABASE_URL"], "SF366_API_TOKEN": token},
    ) as process:
        try:
            assert process.stdout and select.select([process.stdout], [], [], 20)[0]
            marker, port = process.stdout.readline().split()
            assert marker == "SF366_LISTENING"

            def request(path, status=200, *, method="GET", headers=None, body=None):
                client = HTTPConnection("127.0.0.1", int(port), timeout=20)
                try:
                    client.request(method, path, body=body, headers={
                        "Authorization": "Bearer " + token, **(headers or {}),
                    })
                    response = client.getresponse()
                    raw = response.read()
                    assert response.status == status
                    assert response.getheader("Cache-Control") == "no-store, private"
                    assert response.getheader("Access-Control-Allow-Origin") is None
                    assert response.getheader("Location") is None
                    if status in (404, 405):
                        assert raw == b""
                        return None
                    assert response.getheader("Content-Type") == "application/json"
                    assert 0 < len(raw) <= 256 * 1024
                    return json.loads(raw)
                finally:
                    client.close()

            yield request
        finally:
            process.terminate()
            stdout, stderr = process.communicate(timeout=20)
            assert not stdout and not stderr


@pytest.mark.parametrize("fictional", [True], indirect=True)
def test_sf367_standalone_chart_contract(fictional):
    engine, sid, qid, key, view, _, source = fictional
    expected = json.loads((ROOT / "tests/fixtures/sf367/chart-v1.json").read_text())
    alias = expected["study_id"]
    common = {k: v for k, v in expected.items() if k not in ("chart", "decision_id")}
    capability = dict(common, ready=True, chart_supported=True, cache_ttl_ms=0)
    denied = {"schema": common["schema"], "code": "EVIDENCE_UNAVAILABLE"}
    status = "/v2/chart/status"
    detail = f"/v1/studies/{alias}/decisions/{key}"

    def route(decision):
        return f"/v2/studies/{alias}/decisions/{decision}/chart"

    def later(minutes):
        return (datetime.fromisoformat(key) + timedelta(minutes=minutes)).isoformat()

    with _standalone(sid, alias) as get:
        assert json.dumps(get(status), sort_keys=True) == json.dumps(capability, sort_keys=True)
        categorical = get(detail)
        assert categorical["chart"] == {"status": "UNAVAILABLE", "reason_code": "UNSUPPORTED"}
        assert get("/v1/status")["chart"] is False
        for decision in (key, later(5), later(10), later(15), IS_END.isoformat()):
            reason = "NOT_PERSISTED" if decision in (key, later(5)) else "UNSUPPORTED"
            assert get(route(decision)) == dict(
                common, decision_id=decision,
                chart={"status": "UNAVAILABLE", "reason_code": reason},
            )
        with engine.begin() as conn:
            assert publish_fictional_chart(conn, sid, view)
        assert json.dumps(get(route(key)), sort_keys=True) == json.dumps(expected, sort_keys=True)
        assert get(detail) == categorical
        for path in (status + "?", status + "/", route(key) + "?range=1", route("bad"),
                     route(later(1)), route(key.replace("+", "%2B")), route(key[:-6] + "Z"),
                     route(key).replace(alias, "BAD"), status + "x" * 2048):
            assert get(path, 400) == {"schema": common["schema"], "code": "INVALID_QUERY"}
        for path in (route(later(20)), route(key).replace(alias, "other-study")):
            assert get(path, 503) == denied

    with _standalone(sid, alias) as get:
        assert get(status) == capability
        assert get(route(key)) == expected
        with engine.begin() as conn:
            conn.execute(chart_candles.update().where(
                chart_candles.c.source_key == source,
            ).values(open_text="100.0"))
        assert get(route(key), 503) == denied
        with engine.begin() as conn:
            conn.execute(chart_candles.update().where(
                chart_candles.c.source_key == source,
            ).values(open_text="100.0000"))
        assert get(route(key)) == expected
        with engine.begin() as conn:
            invalidate_qualification(conn, qid)
        for path in (status, route(key), route(later(5))):
            assert get(path, 503) == denied


def test_sf367_chart_readonly_snapshot_and_fresh_qualification(fictional, monkeypatch):
    engine, sid, _, key, view, *_ = fictional
    with engine.begin() as writer:
        assert publish_fictional_chart(writer, sid, view)
    transactions = []
    original_chart = research_api.read_chart
    original_qualification = research_api.current_qualification

    def check_snapshot(connection, *args, **kwargs):
        assert connection.scalar(sa.text("SHOW transaction_read_only")) == "on"
        assert connection.scalar(sa.text("SHOW transaction_isolation")) == "repeatable read"
        transactions.append(connection.get_transaction())
        return original_chart(connection, *args, **kwargs)

    def check_qualification(connection, *args, **kwargs):
        assert connection.scalar(sa.text("SHOW transaction_read_only")) == "on"
        transactions.append(connection.get_transaction())
        return original_qualification(connection, *args, **kwargs)

    monkeypatch.setattr(research_api, "read_chart", check_snapshot)
    monkeypatch.setattr(research_api, "current_qualification", check_qualification)
    # Deliberately use the disposable writer engine here: the API must enforce
    # read-only itself, not depend solely on the restricted role used in B4.
    service = research_api.ResearchAPI(engine, "example-study", fictional_id=sid)
    status, body = service.request(f"/v2/studies/example-study/decisions/{key}/chart")
    assert status == 200
    assert json.loads(body)["chart"] == {"status": "AVAILABLE", "view": view}
    assert len(transactions) == 2
    assert all(transaction is not None for transaction in transactions)
    assert transactions[0] is not transactions[1]


def test_sf367_standalone_transport(fictional):
    _, sid, _, key, *_ = fictional
    with _standalone(sid, "example-study") as get:
        for path in ("/v2/chart/status", f"/v2/studies/example-study/decisions/{key}/chart"):
            get(path, 404, headers={"Authorization": "Bearer " + secrets.token_hex(32)})
            get(path, 404, headers={"Origin": "https://example.invalid"})
            get(path, 404, body=b"x")
            get(path, 404, headers={"Content-Length": "0", "content-length": "1"}, body=b"x")
            get(path, 405, method="POST")


# The real owner-local importer has SELECT/INSERT on seven research tables and
# UPDATE(valid) only on qualifications. Each test role below is created in the
# already-guarded disposable database and uses independent physical connections.
@pytest.fixture
def restricted_engines(engine):
    tag = secrets.token_hex(6)
    importer, reader = f"sf367_importer_{tag}", f"sf367_reader_{tag}"
    password = secrets.token_hex(24)  # Disposable synthetic CI credential only.
    all_tables = (
        "research_qualifications, research_studies, research_decisions, "
        "research_outcomes, research_chart_candles, research_charts, research_chart_lanes"
    )
    with engine.begin() as admin:
        for role in (importer, reader):
            admin.execute(sa.text(f"CREATE ROLE {role} LOGIN NOINHERIT PASSWORD '{password}'"))
            admin.execute(sa.text(f"GRANT USAGE ON SCHEMA public TO {role}"))
        admin.execute(sa.text(f"GRANT SELECT, INSERT ON {all_tables} TO {importer}"))
        admin.execute(sa.text(
            f"GRANT UPDATE (valid) ON research_qualifications TO {importer}"
        ))
        admin.execute(sa.text(f"GRANT SELECT ON {all_tables} TO {reader}"))
    url = make_url(os.environ["DATABASE_URL"])
    importer_engine = sa.create_engine(
        url.set(username=importer, password=password), poolclass=sa.pool.NullPool,
    )
    reader_engine = sa.create_engine(
        url.set(username=reader, password=password), poolclass=sa.pool.NullPool,
    )
    try:
        with importer_engine.connect() as conn:
            assert conn.scalar(sa.text("SELECT current_user")) == importer
            assert conn.scalar(sa.text(
                "SELECT has_column_privilege(current_user, "
                "'research_qualifications', 'valid', 'UPDATE')"
            )) is True
            assert conn.scalar(sa.text(
                "SELECT has_table_privilege(current_user, 'research_studies', 'UPDATE')"
            )) is False
        with reader_engine.connect() as conn:
            assert conn.scalar(sa.text("SELECT current_user")) == reader
            assert conn.scalar(sa.text(
                "SELECT has_table_privilege(current_user, 'research_charts', 'INSERT')"
            )) is False
        yield importer_engine, reader_engine
    finally:
        importer_engine.dispose()
        reader_engine.dispose()
        with engine.begin() as admin:
            for role in (importer, reader):
                # No role owns objects; revoke its temporary test grants.
                admin.execute(sa.text(f"DROP OWNED BY {role}"))
                admin.execute(sa.text(f"DROP ROLE {role}"))


def _assert_backend_blocked(engine, holder_pid, waiter_pid, future):
    deadline = monotonic() + 10
    with engine.connect() as observer:
        while holder_pid not in observer.scalar(sa.text(
            "SELECT pg_blocking_pids(:pid)"
        ), {"pid": waiter_pid}):
            assert not future.done(), "second transaction completed without waiting"
            assert monotonic() < deadline, "separate connection never blocked"
            sleep(0.02)


def test_sf367_restricted_role_reproduces_original_lock_failure(fictional, restricted_engines):
    _, sid, _, _, view, _, _ = fictional
    importer, reader = restricted_engines
    with importer.connect() as conn:
        with pytest.raises(sa.exc.DBAPIError, match="permission denied"):
            conn.execute(sa.select(studies.c.study_id).where(
                studies.c.study_id == sid,
            ).with_for_update()).scalar_one()
        conn.rollback()
    # The approved replacement keeps the qualification lock and no study UPDATE.
    with importer.begin() as writer:
        assert publish_fictional_chart(writer, sid, view)
    with reader.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(charts).where(
            charts.c.study_id == sid,
        )) == 1


def test_sf367_restricted_publication_idempotence_reader_and_mutation_denial(
    fictional, restricted_engines,
):
    _, sid, qid, key, view, rows, source = fictional
    importer, reader = restricted_engines
    with importer.begin() as conn:
        assert publish_fictional_chart(conn, sid, view)
    with importer.begin() as conn:
        assert not publish_fictional_chart(conn, sid, view)
    with reader.connect() as conn:
        assert _counts(conn, sid, source) == (11, 1, 4)
        assert read_chart(conn, sid, key, rows, "FICTIONAL", None)["view"] == view
    prohibited = [
        studies.update().where(studies.c.study_id == sid).values(decision_count=0),
        studies.delete().where(studies.c.study_id == sid),
        decisions.delete().where(decisions.c.study_id == sid),
        outcomes.update().where(outcomes.c.study_id == sid).values(category="STOP"),
        qualifications.update().where(qualifications.c.qualification_id == qid).values(
            qualification_id=secrets.token_hex(32),
        ),
        charts.update().where(charts.c.study_id == sid).values(candle_count=6),
    ]
    for statement in prohibited:
        with importer.connect() as conn:
            with pytest.raises(sa.exc.DBAPIError, match="permission denied"):
                conn.execute(statement)
    with reader.connect() as conn:
        with pytest.raises(sa.exc.DBAPIError, match="permission denied"):
            conn.execute(sa.text(
                "INSERT INTO research_charts (study_id) VALUES (:sid)"
            ), {"sid": sid})
    with reader.connect() as conn:
        with pytest.raises(sa.exc.DBAPIError, match="permission denied"):
            conn.execute(qualifications.update().where(
                qualifications.c.qualification_id == qid,
            ).values(valid=False))
    with reader.connect() as conn:
        assert _counts(conn, sid, source) == (11, 1, 4)
        assert read_chart(conn, sid, key, rows, "FICTIONAL", None)["view"] == view


def test_sf367_restricted_role_rollback_has_no_partial_chart(fictional, restricted_engines):
    _, sid, _, _, view, _, source = fictional
    importer, reader = restricted_engines

    def fault(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO research_chart_lanes"):
            raise RuntimeError("synthetic interrupted write")

    with importer.begin() as writer:
        sa.event.listen(writer, "before_cursor_execute", fault)
        try:
            with pytest.raises(RuntimeError, match="synthetic interrupted write"):
                publish_fictional_chart(writer, sid, view)
        finally:
            sa.event.remove(writer, "before_cursor_execute", fault)
        assert _counts(writer, sid, source) == (0, 0, 0)
    with reader.connect() as conn:
        assert _counts(conn, sid, source) == (0, 0, 0)


@pytest.mark.parametrize("conflict", ["chart", "inventory", "invalidation"])
def test_sf367_restricted_overlap_serializes_qualification(
    fictional, restricted_engines, conflict,
):
    engine, sid, qid, key, view, rows, source = fictional
    importer, reader = restricted_engines
    ready = Event()
    backends = []

    def competitor():
        with importer.begin() as conn:
            conn.execute(sa.text("SET LOCAL lock_timeout = '20s'"))
            backends.append(conn.scalar(sa.text("SELECT pg_backend_pid()")))
            ready.set()
            if conflict == "chart":
                return publish_fictional_chart(conn, sid, view)
            if conflict == "inventory":
                return import_fictional_projection(conn, sid, qid, rows)
            invalidate_qualification(conn, qid)
            return "INVALIDATED"

    with ThreadPoolExecutor(max_workers=1) as pool:
        with importer.begin() as holder:
            holder_pid = holder.scalar(sa.text("SELECT pg_backend_pid()"))
            assert publish_fictional_chart(holder, sid, view)
            future = pool.submit(competitor)
            assert ready.wait(10)
            _assert_backend_blocked(engine, holder_pid, backends[0], future)
        expected = {"chart": False, "inventory": False, "invalidation": "INVALIDATED"}
        assert future.result(timeout=15) == expected[conflict]
    with reader.connect() as conn:
        assert _counts(conn, sid, source) == (11, 1, 4)
        if conflict == "invalidation":
            with pytest.raises(AdapterUnavailable):
                _load(conn, sid)
        else:
            assert read_chart(conn, sid, key, rows, "FICTIONAL", None)["view"] == view


def test_sf367_shared_authentic_source_conflict_across_qualifications(
    engine, restricted_engines, tmp_path, monkeypatch,
):
    importer, reader = restricted_engines
    shared = "sf367-fictional-common-source"
    prepared = []
    for index in range(3):
        child = tmp_path / str(index)
        child.mkdir()
        store, identity, view = _registered_case(
            child, monkeypatch, dataset_id=shared, lexeme_conflict=index == 2,
        )
        key = view["decision"]["signal_interval_end"]
        sid, qid = identity.study_id(), identity.qualification_id
        rows = tuple(sorted((
            (key, "BTC_OHLC_PATH_V1", "REFERENCE_RAW", "TARGET"),
            (key, "BTC_OLHC_PATH_V1", "REFERENCE_RAW", "EXPIRED"),
            (key, "BTC_OHLC_PATH_V1", "ADVERSE_RAW", "TARGET"),
            (key, "BTC_OLHC_PATH_V1", "ADVERSE_RAW", "BLOCKED"),
        )))
        source = registered_projection(store, "case", identity)["source_key"]
        prepared.append((store, identity, sid, qid, key, rows, view, source))
    assert len({item[-1] for item in prepared}) == 1
    try:
        with engine.begin() as admin:
            for _, identity, sid, qid, _, rows, _, _ in prepared:
                assert _publish_projection(admin, sid, qid, rows, identity)
        for store, _, sid, _, key, _, _, _ in prepared[:2]:
            with importer.begin() as conn:
                assert admitted_chart(conn, store, "case", publish=True) == (sid, key, True)
        with reader.connect() as conn:
            source = prepared[0][-1]
            candle_count = conn.scalar(sa.select(sa.func.count()).select_from(
                chart_candles,
            ).where(chart_candles.c.source_key == source))
            assert candle_count >= len(prepared[0][6]["candles"])
            for store, identity, sid, _, key, rows, view, _ in prepared[:2]:
                assert _counts(conn, sid, source) == (candle_count, 1, 4)
                expected = registered_projection(store, "case", identity)
                assert read_chart(conn, sid, key, rows, "AUTHENTIC", expected)["view"] == view
        with importer.begin() as conn:
            with pytest.raises(AdapterUnavailable):
                admitted_chart(conn, prepared[2][0], "case", publish=True)
        with reader.connect() as conn:
            for _, _, sid, _, _, _, _, source in prepared[:2]:
                assert _counts(conn, sid, source) == (candle_count, 1, 4)
            assert _counts(conn, prepared[2][2], prepared[2][-1]) == (
                candle_count, 0, 0,
            )
    finally:
        for _, _, sid, qid, _, _, _, source in prepared:
            _cleanup(engine, sid, qid, source)


def test_sf367_representative_boundary_to_database_and_api(
    engine, tmp_path, monkeypatch, capsys,
):
    """Actual mixed parser, immutable artifact, PostgreSQL and unchanged chart API."""
    from signalforge.explorer import boundary_source, representative
    from signalforge.explorer.chart_import import registered_receipt, representative_case
    from signalforge.explorer.contracts import IS_START
    from signalforge.explorer.create_artifact import publication_lock
    from signalforge.research.delta_historical_dataset_acquisition import (
        SF088_ACQUISITION_VERSION,
        SF088_END,
        SF088_START,
        SF088_SYMBOL,
        _sha256_json,
        build_sf088_chunk_plan,
    )
    plan = build_sf088_chunk_plan()
    chunk = plan[0]
    root = tmp_path / "generation-0001"
    root.mkdir(mode=0o700)
    folder = root / "pass-1"
    folder.mkdir(mode=0o700)
    raw = json.dumps({"success": True, "result": [
        {"open": value, "high": value, "low": value, "close": value, "volume": 7, "time": t}
        for t in range(int(chunk.start.timestamp()), int(chunk.end.timestamp()), 60)
        for value in ["100.000" if t >= int(IS_START.timestamp()) else "OPAQUE_EXCLUDED"]
    ]}).encode()
    raw_sha = digest(raw)
    manifest = {
        "generation_namespace": "generation-0001", "mode": "EVIDENCE_ONLY",
        "source_product_id": 27, "source_symbol": SF088_SYMBOL,
        "acquisition_version": SF088_ACQUISITION_VERSION,
        "frozen_start": SF088_START.isoformat(), "frozen_end": SF088_END.isoformat(),
        "chunk_identities": [c.identity for c in plan], "chunk_count_per_pass": len(plan),
        "first_pass_raw_sha256": [raw_sha] + ["a" * 64] * (len(plan) - 1),
        "first_pass_semantic_sha256": ["b" * 64] * len(plan),
    }
    manifest["report_sha256"] = _sha256_json(manifest)
    diagnostic = {
        "source_generation": "generation-0001",
        "independent_audit_sha256": "d" * 64,
        "independent_audit_status": "PASS_WITH_UNQUALIFIED_METADATA",
        "evidence_report_sha256": manifest["report_sha256"],
    }
    diagnostic["report_sha256"] = _sha256_json(diagnostic)
    qualification_raw = b"fictional retained qualification"
    store, identity, original_view = _registered_case(
        tmp_path, monkeypatch, qualification_raw=qualification_raw,
        diagnostic_sha=diagnostic["report_sha256"],
    )
    from explorer_fixtures import DECISION, lanes

    _, original_receipt, _ = registered_receipt(store, "case")
    retained = InspectionSelection.model_validate(original_receipt.provenance["selection"])
    custody = tmp_path / "custody"
    custody.mkdir(mode=0o700)
    metadata_dir = tmp_path / "control"
    metadata_dir.mkdir(mode=0o700)

    def private_file(path, value):
        path.write_bytes(value)
        path.chmod(0o600)
        return path

    diagnostic_path = private_file(metadata_dir / "diagnostic.json", encoded(diagnostic))
    manifest_path = private_file(metadata_dir / "manifest.json", encoded(manifest))
    candidate = private_file(folder / "chunk-000000.json", raw)
    private_file(folder / "chunk-000000.meta.json", encoded({
        "acquisition_version": SF088_ACQUISITION_VERSION,
        "canonical_start": chunk.start.isoformat(), "canonical_end": chunk.end.isoformat(),
        "provider_start": chunk.provider_start, "provider_end": chunk.provider_end,
        "chunk_identity": chunk.identity, "raw_sha256": raw_sha, "semantic_sha256": "b" * 64,
        "row_count": chunk.expected_minutes, "duplicate_count": 0, "missing_count": 0,
        "request_url": ("https://api.india.delta.exchange/v2/history/candles?"
                        f"resolution=1m&symbol=BTCUSD&start={chunk.provider_start}"
                        f"&end={chunk.provider_end}"),
    }))
    # Only the already independently tested saved-cohort admission and the
    # private retained-qualification fixture are replaced. The new manifest,
    # boundary byte reader, projector, publication and API are real.
    monkeypatch.setattr(representative, "check_anchors", lambda _: None)
    monkeypatch.setattr(representative, "retained_selection",
                        lambda *_: (retained, custody, root, qualification_raw))
    new_key = (IS_START + timedelta(minutes=10)).isoformat()
    delta = datetime.fromisoformat(new_key) - DECISION
    cohort = lanes()
    causes = {}
    for lane, data in cohort.items():
        for group in data.values():
            for row in group:
                for k, v in row.items():
                    if isinstance(v, str) and v.endswith("+00:00"):
                        row[k] = (datetime.fromisoformat(v) + delta).isoformat()
        if lane == ("BTC_OLHC_PATH_V1", "ADVERSE_RAW"):
            causes[lane] = ("BLOCKED", "private-earlier")
        else:
            causes[lane] = ("CREATED", "private-selected")

    def saved(scope, custody_root, budget, check, proofs):
        check()
        proofs.update(original_receipt.provenance["validated_identities"])
        return cohort, causes

    monkeypatch.setattr(representative, "read_saved_cohort", saved)
    old_key = original_view["decision"]["signal_interval_end"]
    categories = [
        ("BTC_OHLC_PATH_V1", "REFERENCE_RAW", "TARGET"),
        ("BTC_OLHC_PATH_V1", "REFERENCE_RAW", "EXPIRED"),
        ("BTC_OHLC_PATH_V1", "ADVERSE_RAW", "TARGET"),
        ("BTC_OLHC_PATH_V1", "ADVERSE_RAW", "BLOCKED"),
    ]
    rows = tuple(sorted((key, *v) for key in (old_key, new_key) for v in categories))
    sid, qid = identity.study_id(), identity.qualification_id
    source = registered_projection(store, "case", identity)["source_key"]
    args = dict(config=metadata_dir / "config.json", qualification=metadata_dir / "qual.json",
                diagnostic_report=diagnostic_path, evidence_report=manifest_path,
                decision=new_key, context_start=(IS_START + timedelta(minutes=5)).isoformat(),
                context_end=(IS_START + timedelta(minutes=17)).isoformat(), revision="e" * 40)
    try:
        with engine.begin() as conn:
            assert _publish_projection(conn, sid, qid, rows, identity)
            assert admitted_chart(conn, store, "case", publish=True) == (sid, old_key, True)
        api = research_api.ResearchAPI(engine, "test-study", store=store, case="case")
        route = "/v2/studies/test-study/decisions/" + new_key + "/chart"
        old_route = "/v2/studies/test-study/decisions/" + old_key + "/chart"
        assert json.loads(api.request(route)[1])["chart"]["status"] == "UNAVAILABLE"
        original = api.request(old_route)
        # Candidate cannot authenticate its own bytes; fail with no new registration.
        private_file(candidate, raw.replace(b"100.000", b"101.000"))
        with publication_lock(store.root), engine.begin() as conn:
            with pytest.raises(AdapterUnavailable):
                representative.create_representative(conn, store, "case", **args)
        assert not (store.root / "registrations" / (
            representative_case(store, "case") + ".json"
        )).exists()
        assert api.request(old_route) == original
        private_file(candidate, raw)
        slot = representative_case(store, "case")
        registration = store.root / "registrations" / (slot + ".json")
        with engine.connect() as conn:
            original_counts = _counts(conn, sid, source)
        # Lose real database qualification at each critical admission boundary.
        # Roll back the fictional invalidation; no economic decode or registration
        # may occur after either loss (including after structural classification).
        mapped_observed = representative.ApprovedObservedReader.mapped_observed
        scan_rows = boundary_source._Scanner.rows

        def assert_authority_loss(checkpoint):
            losses = []
            with monkeypatch.context() as patch, pytest.raises(AdapterUnavailable):
                with publication_lock(store.root), engine.begin() as conn:
                    def revoke():
                        losses.append(checkpoint)
                        conn.execute(qualifications.update().where(
                            qualifications.c.qualification_id == qid,
                        ).values(valid=False))

                    @contextmanager
                    def lose_after_read(reader, path):
                        with mapped_observed(reader, path) as result:
                            revoke()
                            yield result

                    def lose_after_structure(scanner, callback):
                        scan_rows(scanner, callback)
                        revoke()

                    def unexpected_decode(*args, **kwargs):
                        pytest.fail("economic conversion after authority loss")

                    patch.setattr(boundary_source, "_decode_is", unexpected_decode)
                    if checkpoint == "after_read":
                        patch.setattr(representative.ApprovedObservedReader,
                                      "mapped_observed", lose_after_read)
                    else:
                        patch.setattr(boundary_source._Scanner, "rows", lose_after_structure)
                    representative.create_representative(conn, store, "case", **args)
            assert losses == [checkpoint]
            assert not registration.exists()
            assert api.request(old_route) == original
            with engine.connect() as conn:
                assert _counts(conn, sid, source) == original_counts

        assert_authority_loss("after_read")
        assert_authority_loss("after_structure")

        # Exercise the real CLI prepare/publish transaction with a lost commit
        # acknowledgement and proven rollback, after private registration.
        monkeypatch.setenv("SF367_DATABASE_URL", os.environ["DATABASE_URL"])
        cli = ["sf367_chart", "--store", str(store.root), "--case", "case",
               "--confirm-local-readiness", "--representative"]
        prepare = cli + ["--prepare-representative"]
        for name, value in args.items():
            if name != "revision":
                flag = "retained-config" if name == "config" else name.replace("_", "-")
                prepare.extend(["--" + flag, str(value)])
        authority_checks = []
        check_qualification = representative.current_qualification
        create_engine = sa.create_engine
        rolled_back = []

        def count_authority(*args):
            authority_checks.append(None)
            check_qualification(*args)

        def fail_commit_engine(*args, **kwargs):
            importer = create_engine(*args, **kwargs)

            def fail_commit(dbapi_connection):
                assert registration.exists()
                importer.dialect.do_rollback(dbapi_connection)
                rolled_back.append(True)
                raise RuntimeError("fictional commit acknowledgement unavailable")

            importer.dialect.do_commit = fail_commit
            return importer

        with monkeypatch.context() as patch:
            patch.setattr(representative, "current_qualification", count_authority)
            patch.setattr(sa, "create_engine", fail_commit_engine)
            patch.setattr(sys, "argv", prepare)
            assert sf367_chart.main() == 2
        assert rolled_back == [True]
        assert "SF367_COMMIT_UNCERTAIN" in capsys.readouterr().out
        # Authority checks stay bounded independently of parent candle count.
        assert 3 <= len(authority_checks) <= 10
        assert registration.exists()
        retained_registration = registered_receipt(store, slot)
        with engine.connect() as conn:
            assert _counts(conn, sid, source) == original_counts
        assert json.loads(api.request(route)[1])["chart"]["status"] == "UNAVAILABLE"
        assert api.request(old_route) == original
        candidate.unlink()

        # Prove absence through the existing reconciliation route before retry.
        # The retry uses only the retained registration, not original source.
        monkeypatch.setattr(sys, "argv", cli + ["--reconcile"])
        assert sf367_chart.main() == 1
        assert "SF367_UNAVAILABLE" in capsys.readouterr().out
        monkeypatch.setattr(sys, "argv", cli)
        assert sf367_chart.main() == 0
        assert "SF367_PUBLISHED" in capsys.readouterr().out
        monkeypatch.setattr(sys, "argv", cli + ["--reconcile"])
        assert sf367_chart.main() == 0
        assert "SF367_RECONCILED" in capsys.readouterr().out
        monkeypatch.setattr(sys, "argv", cli)
        assert sf367_chart.main() == 0
        assert "SF367_ALREADY_PUBLISHED" in capsys.readouterr().out
        assert registered_receipt(store, slot) == retained_registration
        status, packet = api.request(route)
        assert status == 200
        assert json.loads(packet)["chart"]["status"] == "AVAILABLE"
        assert b"OPAQUE_EXCLUDED" not in packet and raw_sha.encode() not in packet
        assert api.request(old_route) == original
        with engine.connect() as conn:
            assert _counts(conn, sid, source) == (24, 2, 8)
        store.set_status(representative_case(store, "case"),
                         permission="REVOKED", qualification="VALID")
        assert api.request(route)[0] == 503
        assert api.request(old_route) == original
    finally:
        _cleanup(engine, sid, qid, source)
