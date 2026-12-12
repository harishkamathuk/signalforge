"""Artifact integrity, original-IO separation and private log retention."""

import io
import json
from pathlib import Path

import pytest
from test_saved_admission import generated_service

from signalforge.explorer.artifact import (
    ArtifactStore,
    ArtifactViewService,
    Receipt,
    digest,
    encoded,
)
from signalforge.explorer.contracts import AdapterUnavailable, AuthenticView
from signalforge.explorer.create_artifact import AUTHORITY, QUALIFICATION
from signalforge.explorer.diagnostics import StartupDiagnostics
from signalforge.explorer.inspection_scope import InspectionSelection
from signalforge.explorer.local_logs import LocalLogs


@pytest.fixture(scope="module")
def scientific_view(tmp_path_factory):
    from signalforge.explorer import inspection_scope
    from signalforge.explorer.scope import utc

    with pytest.MonkeyPatch.context() as patch:
        service, _, _ = generated_service(tmp_path_factory.mktemp("artifact-science"), patch)
        try:
            scope = service._authority.scope
            # Existing generated science has a shortened fictional IS window.
            # Substitute only this test trust edge; production boundaries stay fixed.
            patch.setattr(inspection_scope, "IS_START", utc(scope.is_start))
            patch.setattr(inspection_scope, "IS_END", utc(scope.is_end))
            selection = InspectionSelection.from_retained_scope(scope)
            view = AuthenticView.model_validate_json(service.get_view())
            receipt = Receipt.model_validate({
                "schema": "sf335-private-publication-v1",
                "payload_sha256": digest(view.wire_bytes()), "qualification_sha256": "a" * 64,
                "selection_sha256": digest(encoded(selection.model_dump(by_alias=True))),
                "creator_revision": "e" * 40, "qualification_reference": QUALIFICATION,
                "authority": AUTHORITY,
                "provenance": {"selection": selection.model_dump(by_alias=True)},
            })
            return view, receipt
        finally:
            service.close()


@pytest.fixture
def accepted(tmp_path, scientific_view):
    view, receipt = scientific_view
    store = ArtifactStore(tmp_path / "store", create=True)
    store.publish("case", view, receipt)
    return store, view, receipt


def test_ordinary_restart_has_no_original_io(accepted, monkeypatch):
    store, view, _ = accepted
    from signalforge.explorer import private_io
    def forbidden(*a, **k):
        raise AssertionError("Original reads forbidden during viewing")
    monkeypatch.setattr(private_io.ApprovedReader, "read", forbidden)
    for _ in range(2):
        service = ArtifactViewService(store, "case")
        assert service.get_snapshot() == (view.wire_bytes(), 15000)
        service.close()
    assert list((store.root / "registrations").iterdir())
    assert not list(store.root.rglob("*consumed*"))


@pytest.mark.parametrize("target", ["view.json", "receipt.json"])
def test_tampering_and_resealed_receipt_are_denied(accepted, target):
    store, _, _ = accepted
    obj, = (store.root / "objects").iterdir()
    path = obj / target
    path.write_bytes(b'{"forged":"content"}')
    with pytest.raises((AdapterUnavailable, ValueError)):
        store.load("case")


def test_resealed_wrong_run_still_fails_registration(accepted):
    store, _, _ = accepted
    obj, = (store.root / "objects").iterdir()
    raw = json.loads((obj / "receipt.json").read_bytes())
    raw["provenance"] = {"run": "another-run"}
    (obj / "receipt.json").write_bytes(encoded(raw))
    with pytest.raises(AdapterUnavailable):
        store.load("case")


@pytest.mark.parametrize("kind", ["revoked", "invalidated", "superseded"])
def test_current_status_denies_cached_view(accepted, kind):
    store, _, _ = accepted
    service = ArtifactViewService(store, "case")
    store.set_status("case", permission="REVOKED" if kind == "revoked" else "ACTIVE",
                     qualification="INVALID" if kind == "invalidated" else "VALID",
                     superseded_by="replacement" if kind == "superseded" else None)
    with pytest.raises(AdapterUnavailable):
        service.get_snapshot()
    if kind == "invalidated":
        with pytest.raises(AdapterUnavailable):
            store.set_status("case", permission="ACTIVE", qualification="VALID")


def test_partial_publication_and_no_overwrite(accepted):
    store, view, receipt = accepted
    with pytest.raises(FileExistsError):
        store.publish("case", view, receipt)
    assert store.load("case") == view.wire_bytes()
    # Unregistered objects cannot be chosen by treating their key as a case.
    for obj in (store.root / "objects").iterdir():
        with pytest.raises(FileNotFoundError):
            store.load(obj.name)


def test_projection_stage_interruption_never_registers(tmp_path, accepted, monkeypatch):
    _, view, receipt = accepted
    store = ArtifactStore(tmp_path / "interrupted", create=True)
    from signalforge.explorer import artifact
    write = artifact.write_new
    def interrupted(path, raw):
        if path.name == "receipt.json":
            raise OSError("Synthetic interrupted write")
        return write(path, raw)
    monkeypatch.setattr(artifact, "write_new", interrupted)
    with pytest.raises(OSError):
        store.publish("case", view, receipt)
    assert not list((store.root / "registrations").iterdir())
    with pytest.raises(FileNotFoundError):
        store.load("case")


def test_aliases_and_arbitrary_selection_denied(accepted, tmp_path):
    store, _, _ = accepted
    with pytest.raises(AdapterUnavailable):
        store.load("../original")
    obj, = (store.root / "objects").iterdir()
    (obj / "view.json").unlink()
    (obj / "view.json").symlink_to(tmp_path / "original")
    with pytest.raises((AdapterUnavailable, FileNotFoundError)):
        store.load("case")


def test_all_session_logs_survive_and_secrets_do_not(tmp_path):
    root = tmp_path / "logs"
    root.mkdir(mode=0o700)
    logs = LocalLogs(root, secrets_to_hide=("CANARY-CREDENTIAL",))
    diag = StartupDiagnostics(io.StringIO())
    diag.open(logs.directory)
    logs.event("SOFTWARE", detail="token=unknownsecret Bearer fakekey CANARY-CREDENTIAL")
    try:
        raise ValueError("OOS_CANARY price private-payload CANARY-CREDENTIAL")
    except ValueError as exc:
        logs.event("MIXED_FAILURE", error=exc, mixed=True)
    logs.close()
    diag.close()
    text = "".join(p.read_text() for p in logs.directory.iterdir())
    assert "MIXED_EVIDENCE_EXCEPTION_WITHHELD" in text
    assert "OOS_CANARY" not in text and "CANARY-CREDENTIAL" not in text
    assert "unknownsecret" not in text and "fakekey" not in text
    assert '"frames"' in text and '"function"' in text
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in logs.directory.iterdir())
    assert logs.directory.exists()


def test_logging_exhaustion_stops_instead_of_silent_loss(tmp_path):
    root = tmp_path / "logs"
    root.mkdir(mode=0o700)
    logs = LocalLogs(root, maximum_bytes=10)
    try:
        with pytest.raises(OSError):
            logs.event("SOFTWARE", detail="test")
        with pytest.raises(OSError):
            logs.check()
        assert logs.directory.exists()
    finally:
        logs.close()


def make_registered_artifact(tmp_path, monkeypatch):
    from signalforge.explorer.create_artifact import create_artifact

    service, _, _ = generated_service(tmp_path / "inputs", monkeypatch)
    try:
        scope = service._authority.scope
        from signalforge.explorer import inspection_scope
        from signalforge.explorer.scope import utc
        monkeypatch.setattr(inspection_scope, "IS_START", utc(scope.is_start))
        monkeypatch.setattr(inspection_scope, "IS_END", utc(scope.is_end))
        qualification = encoded({
            "schema": "sf335-private-preparation-record-v1", "four_lane_structure": "PASS",
            "candle_window": "PASS", "custody_anchors_matched": 16, "execution_valid": False,
            "strict_unknown_not_pass": True, "oos": "SEALED",
            "selected_decision_end": scope.selected_decision_end,
            "context_start": scope.context_start, "context_end": scope.context_end,
            "sets": [s.model_dump() for s in scope.sets],
            "candle_chunks": [c.model_dump() for c in scope.candle_binding.chunks],
            "disclosure": scope.disclosure.model_dump(),
            "source_binding": scope.source_binding.model_dump(),
            "original_audit_linkage": "Synthetic retained independent acceptance",
        })
        audit = scope.candle_binding.audit_binding.model_copy(update={
            "qualification_record_sha256": digest(qualification),
        })
        scope = scope.model_copy(update={"candle_binding": scope.candle_binding.model_copy(
            update={"audit_binding": audit},
        )})
        store = ArtifactStore(tmp_path / "store", create=True)
        logs = LocalLogs(store.root / "logs")
        diag = StartupDiagnostics(io.StringIO())
        diag.open(logs.directory)
        config = service._authority.config
        try:
            create_artifact(InspectionSelection.from_retained_scope(scope),
                            Path(config.custody_root), Path(config.candle_source_root),
                            qualification, store, "case", "e" * 40, diag, logs)
            assert store.load("case") == service.get_view()
            with pytest.raises(AdapterUnavailable):
                create_artifact(InspectionSelection.from_retained_scope(scope),
                                Path(config.custody_root), Path(config.candle_source_root),
                                qualification + b" ", store, "wrong", "e" * 40, diag, logs)
            return store
        finally:
            diag.close()
            logs.close()
    finally:
        service.close()


def test_actual_creator_reuses_retained_qualification(tmp_path, monkeypatch):
    store = make_registered_artifact(tmp_path, monkeypatch)
    assert store.load("case")


def test_oos_alternative_has_identical_inspection_content(tmp_path):
    contents = []
    for variant in (False, True):
        with pytest.MonkeyPatch.context() as patch:
            service, _, _ = generated_service(tmp_path / str(variant), patch, oos_variant=variant)
            try:
                contents.append(service.get_view())
            finally:
                service.close()
    assert contents[0] == contents[1]
    assert digest(contents[0]) == digest(contents[1])


def test_viewer_imports_have_no_original_capability():
    import subprocess
    import sys

    result = subprocess.run([sys.executable, "-I", "-B", "-c",
        "import sys; sys.path.insert(0,sys.argv[1]); "
        "import signalforge.explorer.view_artifact; "
        "assert not any(m.startswith('signalforge.research') or "
        "m in ('signalforge.explorer.authority','signalforge.explorer.saved_evidence',"
        "'signalforge.explorer.private_io','signalforge.explorer.create_artifact') "
        "for m in sys.modules)", str(Path.cwd())], capture_output=True)
    assert result.returncode == 0


@pytest.mark.parametrize("text", [
    'GH_TOKEN=unregistered-credential', 'GITHUB_TOKEN=unregistered-credential',
    'AWS_SECRET_ACCESS_KEY=unregistered-credential',
    '{"password": "unregistered-credential"}',
    '{"api_key": "unregistered-credential"}',
    'Authorization: Bearer unregistered-credential',
    'Cookie: user=one; auth=unregistered-credential',
])
def test_credential_forms_are_not_retained(tmp_path, text):
    root = tmp_path / "logs"
    root.mkdir(mode=0o700)
    logs = LocalLogs(root)
    logs.event("SOFTWARE", detail=text)
    logs.close()
    assert "unregistered-credential" not in (logs.directory / "operations.jsonl").read_text()


def test_actual_status_command_never_logs_untrusted_validation_input(accepted, capsys):
    from scripts.sf335_inspection import main

    store, _, _ = accepted
    (store.root / "registrations/case.json").write_bytes(
        b'{"schema":"FICTIONAL_OOS_PAYLOAD_CANARY"}',
    )
    assert main(["status", "--store", str(store.root), "--case", "case",
                 "--permission", "REVOKED", "--qualification", "VALID"]) == 1
    output = capsys.readouterr()
    logs = "".join(p.read_text() for p in (store.root / "logs").rglob("*.jsonl"))
    assert "FICTIONAL_OOS_PAYLOAD_CANARY" not in output.out + output.err + logs
    assert "MIXED_EVIDENCE_EXCEPTION_WITHHELD" in logs


def test_unsafe_store_rejected_before_writes(tmp_path, monkeypatch, capsys):
    from scripts import sf335_inspection
    from signalforge.explorer import create_artifact

    original = tmp_path / "original"
    original.mkdir(mode=0o700)
    (original / "sentinel").write_bytes(b"unchanged")
    monkeypatch.setattr(create_artifact, "retained_selection", lambda *a: (
        object(), original, tmp_path / "candles", b"qualified",
    ))
    assert sf335_inspection.main([
        "create", "--store", str(original), "--case", "case",
        "--retained-config", str(tmp_path / "control/config"),
        "--qualification", str(tmp_path / "control/qualification"),
    ]) == 1
    capsys.readouterr()
    assert [p.name for p in original.iterdir()] == ["sentinel"]
    assert (original / "sentinel").read_bytes() == b"unchanged"


def test_occupied_case_fails_before_original_read(accepted, monkeypatch):
    from explorer_fixtures import scope

    from signalforge.explorer import create_artifact

    store, _, _ = accepted
    monkeypatch.setattr(create_artifact, "validate_retained_qualification", lambda *a: None)
    calls = []
    monkeypatch.setattr(create_artifact, "extract_pinned_view", lambda *a, **k: calls.append(True))
    logs = LocalLogs(store.root / "logs")
    diag = StartupDiagnostics(io.StringIO())
    try:
        with pytest.raises(FileExistsError):
            create_artifact.create_artifact(InspectionSelection.from_retained_scope(scope()),
                Path("/invented-custody"), Path("/invented-candles"), b"fixture",
                store, "case", "e" * 40, diag, logs)
        assert not calls
    finally:
        logs.close()


def test_duplicate_permission_keys_denied(accepted):
    store, _, _ = accepted
    path = store.root / "status/case.json"
    status = path.read_bytes()
    path.write_bytes(status[:-1] + b',"permission":"REVOKED","permission":"ACTIVE"}')
    with pytest.raises(AdapterUnavailable):
        store.load("case")


def test_dangling_creation_revocation_stops_before_read(accepted, monkeypatch):
    from explorer_fixtures import scope

    from signalforge.explorer import create_artifact

    store, _, _ = accepted
    (store.root / "projection.revoked").symlink_to(store.root / "absent")
    monkeypatch.setattr(create_artifact, "validate_retained_qualification", lambda *a: None)
    def read(scope, custody, candles, check, **kwargs):
        check()
        raise AssertionError("Revocation must precede any original read")
    monkeypatch.setattr(create_artifact, "extract_pinned_view", read)
    logs = LocalLogs(store.root / "logs")
    try:
        with pytest.raises(AdapterUnavailable):
            create_artifact.create_artifact(InspectionSelection.from_retained_scope(scope()),
                Path("/invented-custody"), Path("/invented-candles"), b"fixture",
                store, "new-case", "e" * 40, StartupDiagnostics(io.StringIO()), logs)
    finally:
        logs.close()


def test_cleanup_attempts_every_component_after_failures(accepted, tmp_path, monkeypatch):
    import subprocess
    import sys
    from types import SimpleNamespace

    from signalforge.explorer import view_artifact

    store, _, _ = accepted
    app = tmp_path / "app"
    (app / ".output/server").mkdir(parents=True)
    (app / ".output/server/index.mjs").write_text("synthetic")
    closed = []
    class BrokenService:
        def __init__(self, *a):
            pass
        def close(self):
            closed.append("service")
            raise OSError("synthetic close failure")
    server = SimpleNamespace(server_port=12345, serve_forever=lambda: None,
                             server_close=lambda: closed.append("server"))
    def timeout(*a, **k):
        closed.append("wait")
        raise subprocess.TimeoutExpired("synthetic", 5)
    child = SimpleNamespace(pid=1234567, stdout=io.BytesIO(b"output\n"),
                            stderr=io.BytesIO(b"error\n"), wait=timeout)
    monkeypatch.setattr(view_artifact, "ArtifactViewService", BrokenService)
    monkeypatch.setattr(view_artifact, "bind_local_server", lambda *a: server)
    monkeypatch.setattr(view_artifact.shutil, "which", lambda _: sys.executable)
    monkeypatch.setattr(view_artifact.subprocess, "Popen", lambda *a, **k: child)
    monkeypatch.setattr(view_artifact.os, "killpg", lambda *a: closed.append("signal"))
    def failed(*a, **k):
        raise OSError("synthetic startup failure")
    monkeypatch.setattr(view_artifact, "wait_for_frontend", failed)
    logs = LocalLogs(store.root / "logs")
    try:
        assert view_artifact.serve_artifact(store, "case", app, logs,
                                          StartupDiagnostics(io.StringIO())) == 1
        assert "service" in closed and "server" in closed
        assert closed.count("wait") == 2 and closed.count("signal") == 2
        assert child.stdout.closed and child.stderr.closed
    finally:
        logs.close()


def test_oversize_child_line_has_durable_safe_reason(tmp_path):
    root = tmp_path / "logs"
    root.mkdir(mode=0o700)
    logs = LocalLogs(root)
    try:
        worker = logs.capture(io.BytesIO(b"PRIVATE_CANARY" + b"x" * (64 * 1024)), "NODE_STDERR")
        worker.join(timeout=2)
        with pytest.raises(OSError):
            logs.check()
        text = (logs.directory / "operations.jsonl").read_text()
        assert "CAPTURE_STOPPED" in text and "OVERSIZE_LINE" in text
        assert "PRIVATE_CANARY" not in text
    finally:
        logs.close()
