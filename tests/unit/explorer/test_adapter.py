"""Synthetic contract, custody IO, projection and admission-denial regressions."""

import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from explorer_fixtures import (
    DECISION,
    EARLIER,
    chart,
    chunk_fixture,
    lanes,
    row,
    scope,
    scope_dict,
    view_bytes,
)

from signalforge.explorer import authority, saved_evidence, service
from signalforge.explorer.candles import read_candle_window
from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable, AuthenticView
from signalforge.explorer.private_io import ApprovedReader, PinnedFileRef, ReadBudget
from signalforge.explorer.projection import project_approved_decision
from signalforge.explorer.scope import ApprovedScope, LocalConfig, strict_json
from signalforge.research.sf308_science_v2 import cross_lane_decision_causes


def write(path: Path, raw: bytes) -> PinnedFileRef:
    path.write_bytes(raw)
    path.chmod(0o600)
    return PinnedFileRef(path.name, hashlib.sha256(raw).hexdigest(), len(raw))


def test_duplicate_json_and_scope_mutations() -> None:
    with pytest.raises(AdapterUnavailable):
        strict_json(b'{"scope":1,"scope":2}')
    for field, value in (
        ("allow_mixed_saved_authentication", False),
        ("allow_full_saved_structure_checks", False),
        ("selected_decision_end", IS_END.isoformat()),
        ("sets", []),
        ("revoked", True),
        ("revoked", 0),
        ("allow_mixed_saved_authentication", 1),
        ("allow_full_saved_structure_checks", 1),
        ("owner_login", "not-owner"),
    ):
        data = scope_dict()
        data[field] = value
        with pytest.raises(ValueError):
            ApprovedScope.model_validate(data)


def test_pinned_reader_checks_exact_bytes_and_scope(tmp_path: Path) -> None:
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    ref = write(root / "approved", b"abc")
    budget = ReadBudget(3, 1, 3)
    reader = ApprovedReader(root, (ref,), budget)
    assert reader.read("approved") == b"abc"
    with pytest.raises(AdapterUnavailable):
        reader.read("approved")
    with pytest.raises(AdapterUnavailable):
        reader.read("../approved")
    (root / "alias").symlink_to(root / "approved")
    alias = PinnedFileRef("alias", ref.sha256, ref.size_bytes)
    reader = ApprovedReader(root, (alias,), ReadBudget(3, 1, 3))
    with pytest.raises(AdapterUnavailable):
        reader.read("alias")
    (root / "hardlink").hardlink_to(root / "approved")
    with pytest.raises(AdapterUnavailable):
        ApprovedReader(root, (ref,), ReadBudget(3, 1, 3)).read("approved")
    (root / "hardlink").unlink()
    (root / "approved").write_bytes(b"xyz")
    with pytest.raises(AdapterUnavailable):
        ApprovedReader(root, (ref,), ReadBudget(3, 1, 3)).read("approved")


def test_membership_and_marker_checks(tmp_path: Path) -> None:
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    folder = root / "lane"
    folder.mkdir(mode=0o700)
    write(folder / "approved", b"abc")
    reader = ApprovedReader(
        root, (), ReadBudget(1, 1, 1),
        membership={"lane": frozenset({"approved"})}, absent=frozenset({"active"}),
    )
    reader.check_membership("lane")
    reader.require_absent("active")
    (root / "active").symlink_to(root / "absent")
    with pytest.raises(AdapterUnavailable):
        reader.require_absent("active")
    write(folder / "unexpected", b"x")
    with pytest.raises(AdapterUnavailable):
        reader.check_membership("lane")
    with pytest.raises(AdapterUnavailable):
        reader.check_membership("unapproved")


def test_control_denial_precedes_original_io(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    def deny(*_args: object) -> None:
        raise AdapterUnavailable()
    def spy(*_args: object, **_kwargs: object) -> None:
        calls.append("original")
        raise AssertionError("original IO reached")
    monkeypatch.setattr(service, "ApprovedReader", spy)
    with pytest.raises(AdapterUnavailable):
        service.build_approved_view(SimpleNamespace(refresh=deny))
    assert calls == []


def test_original_anchors_cannot_be_replaced_by_fixture_pins() -> None:
    with pytest.raises(AdapterUnavailable):
        saved_evidence.check_anchors(scope())


def test_exact_owner_comment_and_live_revocation(tmp_path: Path) -> None:
    control = tmp_path / "control"
    control.mkdir(mode=0o700)
    now = datetime.now(UTC)
    raw = scope_dict(now)
    body = "\n".join((
        "decision: APPROVE_SF335_IS_SINGLE_DECISION_READ_ONLY_V1",
        f"software_revision: {raw['software_revision']}",
        f"implementation_pr: {raw['implementation_pr_number']}",
        f"approval_slot: {raw['approval_slot']}",
        "scope: ONE_PRIVATE_IS_DECISION", "allow_mixed_saved_authentication: true",
        "allow_full_saved_structure_checks: true",
        "candle_binding: OWNER_RETAINED_ACCEPTED_ORIGINAL_AUDIT",
        "display: OWNER_PRIVATE_LOOPBACK_ONLY",
        "private_scope: OWNER_RETAINED_EXACT_FILES_FIELDS_LIMITS",
    ))
    raw["owner_uid"] = os.getuid()
    file = control / "scope.json"
    config_file = control / "config.json"
    config = {
        "schema": "sf335-local-explorer-config-v1", "mode": "AUTHENTIC_IS_SINGLE_DECISION",
        "control_root": str(control), "scope_file": str(file),
        "custody_root": str(tmp_path / "missing-original"),
        "candle_source_root": str(tmp_path / "missing-candles"), "web_port": 4174,
    }
    config_raw = json.dumps(config).encode()
    write(config_file, config_raw)
    raw["config_sha256"] = hashlib.sha256(config_raw).hexdigest()
    scope_raw = json.dumps(raw).encode()
    write(file, scope_raw)
    body += "\n" + f"scope_commitment: {authority.scope_commitment(scope_raw)}"
    decision_url = ("https://github.com/harishkamathuk/signalforge/"
                    "issues/335#issuecomment-9999999999")
    comment = {"issue_url": authority.API + "/issues/335",
               "user": {"login": "harishkamathuk"}, "body": body,
               "created_at": (now - timedelta(minutes=2)).isoformat(),
               "updated_at": (now - timedelta(minutes=2)).isoformat()}
    pr = {"merged": True, "merge_commit_sha": raw["software_revision"],
          "base": {"ref": "develop", "repo": {"full_name": "harishkamathuk/signalforge"}},
          "merged_at": (now - timedelta(minutes=3)).isoformat()}
    def get(path: str) -> dict:
        return comment if "/comments/" in path else pr
    loaded = authority.load_config(config_file)
    assert isinstance(loaded, LocalConfig)
    live = authority.verify_authority(
        loaded, config_path=config_file, decision_url=decision_url, now=now,
            running_revision="a" * 40, get=get,
    )
    live.refresh(now + timedelta(seconds=1))
    for field, value in (("body", body.replace("scope: ONE", "scope: OTHER")),
                         ("user", {"login": "not-owner"})):
        original = comment[field]
        comment[field] = value
        with pytest.raises(AdapterUnavailable):
            authority.verify_authority(
                loaded, config_path=config_file, decision_url=decision_url, now=now,
            running_revision="a" * 40, get=get,
            )
        comment[field] = original
    with pytest.raises(AdapterUnavailable):
        authority.verify_authority(
            loaded, config_path=config_file, decision_url=decision_url, now=now,
            running_revision="f" * 40, get=get,
        )
    # Even an exactly pinned body must contain the exact approved scope fields.
    for invalid in (
        "GO", body.replace("ONE_PRIVATE_IS_DECISION", "G6"),
        body + "\n" + f"approval_slot: {raw['approval_slot']}",
        body.replace("OWNER_PRIVATE_LOOPBACK_ONLY", "PUBLIC"),
    ):
        comment["body"] = invalid
        with pytest.raises(AdapterUnavailable):
            authority.verify_authority(
                loaded, config_path=config_file, decision_url=decision_url, now=now,
            running_revision="a" * 40, get=get,
            )
    comment["body"] = body
    write(file, scope_raw)
    # Same comment and slot cannot authorize replacement before first admission.
    for key, value in (("allow_manual_same_scope_restart", True),
                       ("runtime_sha256", "b" * 64), ("commitment_nonce", "a" * 64)):
        changed = {**raw, key: value}
        write(file, json.dumps(changed).encode())
        with pytest.raises(AdapterUnavailable):
            authority.verify_authority(
                loaded, config_path=config_file, decision_url=decision_url, now=now,
                running_revision="a" * 40, get=get,
            )
    # Repin a fully self-consistent changed source and sidecar. The previously
    # published approval commitment must still reject the new private scope.
    original_chunk = raw["candle_binding"]["chunks"][0]
    alternate, _, _ = chunk_fixture({
        int(DECISION.timestamp()): ("100", "104", "98", "101"),
    })
    raw["candle_binding"]["chunks"][0] = alternate
    write(file, json.dumps(raw).encode())
    with pytest.raises(AdapterUnavailable):
        authority.verify_authority(
            loaded, config_path=config_file, decision_url=decision_url, now=now,
            running_revision="a" * 40, get=get,
        )
    raw["candle_binding"]["chunks"][0] = original_chunk
    write(file, scope_raw)
    lock = authority.claim_session(live)
    try:
        with pytest.raises((AdapterUnavailable, OSError)):
            authority.claim_session(live)
    finally:
        os.close(lock)
    with pytest.raises((AdapterUnavailable, OSError)):
        authority.claim_session(live)
    for field, value in (("merged", False), ("merged_at", (now + timedelta(days=1)).isoformat())):
        original = pr[field]
        pr[field] = value
        with pytest.raises(AdapterUnavailable):
            authority.verify_authority(
                loaded, config_path=config_file, decision_url=decision_url, now=now,
            running_revision="a" * 40, get=get,
            )
        pr[field] = original
    write(config_file, config_raw + b" ")
    with pytest.raises(AdapterUnavailable):
        live.refresh(now + timedelta(seconds=2))
    write(config_file, config_raw)
    write(control / "sf335.revoked", b"revoked")
    with pytest.raises(AdapterUnavailable):
        live.refresh(now + timedelta(seconds=2))
    (control / "sf335.revoked").unlink()

    def revoke_while_fetching(path: str) -> dict:
        if "/pulls/" in path:
            write(control / "sf335.revoked", b"revoked")
        return get(path)
    live.get = revoke_while_fetching
    with pytest.raises(AdapterUnavailable):
        live.refresh(live.checked_until)
    (control / "sf335.revoked").unlink()
    # A separately committed manual-restart scope can be restarted, but not
    # run concurrently. It does not reuse the nonrestartable grant.
    raw["allow_manual_same_scope_restart"] = True
    raw["approval_slot"] = "fictional-slot-restart"
    raw["candle_binding"]["audit_binding"]["owner_scope_slot"] = raw["approval_slot"]
    restart_raw = json.dumps(raw).encode()
    write(file, restart_raw)
    comment["body"] = body.replace("fictional-slot-0001", raw["approval_slot"]).replace(
        authority.scope_commitment(scope_raw), authority.scope_commitment(restart_raw),
    )
    restarted = authority.verify_authority(
        loaded, config_path=config_file, decision_url=decision_url, now=now,
        running_revision="a" * 40, get=get,
    )
    lock = authority.claim_session(restarted)
    try:
        with pytest.raises((AdapterUnavailable, OSError)):
            authority.claim_session(restarted)
    finally:
        os.close(lock)
    os.close(authority.claim_session(restarted))


def test_bounded_candle_reader(tmp_path: Path) -> None:
    configured = scope()
    ref, raw, meta = chunk_fixture()
    root = tmp_path / "candles"
    root.mkdir(mode=0o700)
    (root / "pass-1").mkdir(mode=0o700)
    refs = []
    for item, data in ((ref["raw"], raw), (ref["sidecar"], meta)):
        path = root / item["relative_path"]
        write(path, data)
        refs.append(PinnedFileRef(item["relative_path"], item["sha256"], item["size_bytes"]))
    reader = ApprovedReader(root, tuple(refs), ReadBudget(8 * 1024**2, 2, 1024**2))
    result = read_candle_window(configured, reader)
    assert len(result) == 12
    assert result[0].open == "100.00" and result[0].volume is None
    (root / ref["raw"]["relative_path"]).write_bytes(b"tampered")
    reader = ApprovedReader(root, tuple(refs), ReadBudget(8 * 1024**2, 2, 1024**2))
    with pytest.raises(AdapterUnavailable):
        read_candle_window(configured, reader)


def test_projection_preserves_exact_gap_values_and_withholding() -> None:
    payload = view_bytes()
    assert b"private-earlier" not in payload and b"private-selected" not in payload
    view = AuthenticView.model_validate(strict_json(payload))
    ref = view.lanes.REFERENCE_RAW.BTC_OHLC_PATH_V1
    assert ref.state == "CLOSED"
    assert ref.r.value == "2.2500"
    assert ref.exit_price.value == "102.2500"
    assert view.lanes.ADVERSE_RAW.BTC_OHLC_PATH_V1.r.status == "WITHHELD"
    assert view.lanes.ADVERSE_RAW.BTC_OLHC_PATH_V1.state == "BLOCKED"
    expired = view.lanes.REFERENCE_RAW.BTC_OLHC_PATH_V1
    assert expired.state == "EXPIRED" and expired.modeled_stop_price.value == "99"
    assert expired.entry_price.status == "NOT_APPLICABLE"
    assert view.execution_valid is False
    data = json.loads(payload)
    expired_wire = data["lanes"]["REFERENCE_RAW"]["BTC_OLHC_PATH_V1"]
    expired_wire["terminal_event_bucket"] = (DECISION + timedelta(minutes=2)).isoformat()
    with pytest.raises(ValueError):
        AuthenticView.model_validate(data)
    expired_wire["terminal_event_bucket"] = expired_wire["valid_until_boundary"]
    data["execution_valid"] = 0
    with pytest.raises(ValueError):
        AuthenticView.model_validate(data)
    data["execution_valid"] = False
    data["source_id"] = "forbidden"
    with pytest.raises(ValueError):
        AuthenticView.model_validate(data)


def test_cross_window_terminal_denied_and_nonselected_oos_excluded() -> None:
    records = lanes()
    ledger = cross_lane_decision_causes(
        records, {EARLIER.isoformat(), DECISION.isoformat()}, is_start=IS_START, oos_start=IS_END,
    )
    selected = ledger[DECISION.isoformat()]
    initial = project_approved_decision(records, selected, chart(), scope()).wire_bytes()
    for result in records.values():
        result["outcomes"].append(row("private-oos", IS_END + timedelta(minutes=5),
                                      IS_END + timedelta(minutes=6)))
    filtered = {key: saved_evidence._retain_is(result, DECISION.isoformat())
                for key, result in records.items()}
    assert project_approved_decision(filtered, selected, chart(), scope()).wire_bytes() == initial
    records[("BTC_OHLC_PATH_V1", "REFERENCE_RAW")]["outcomes"][1].update(
        terminal_event_bucket=IS_END.isoformat(), exit_bucket=IS_END.isoformat(),
    )
    with pytest.raises(AdapterUnavailable):
        project_approved_decision(records, selected, chart(), scope())


def test_service_clears_view_on_authority_failure() -> None:
    class Authority:
        revoked = False
        scope = scope()
        checked_until = datetime.now(UTC) + timedelta(seconds=30)
        def seconds_left(self) -> float:
            return (self.checked_until - datetime.now(UTC)).total_seconds()
        def refresh(self, _now: datetime) -> None:
            if self.revoked:
                raise AdapterUnavailable()
    control = Authority()
    approved = service.ApprovedViewService(control, view_bytes())
    assert approved.get_view()
    control.revoked = True
    with pytest.raises(AdapterUnavailable):
        approved.get_view()
    control.revoked = False
    with pytest.raises(AdapterUnavailable):
        approved.get_view()


def test_runtime_fingerprint_rejects_alias_and_changed_entry(tmp_path: Path) -> None:
    from signalforge.explorer.runtime_identity import Fingerprint, output_fingerprint, stage_output

    output = tmp_path / "output"
    output.mkdir()
    (output / "server").mkdir()
    entry = output / "server/index.mjs"
    entry.write_bytes(b"reviewed build")
    expected = output_fingerprint(output)
    staged = stage_output(output, tmp_path / "staged", expected, lambda: None)
    assert staged.read_bytes() == entry.read_bytes()
    first = Fingerprint(lambda: None)
    first.tree("output", output)
    entry.write_bytes(b"stale build")
    changed = Fingerprint(lambda: None)
    changed.tree("output", output)
    assert changed.hash.hexdigest() != first.hash.hexdigest()
    with pytest.raises(AdapterUnavailable):
        stage_output(output, tmp_path / "stale", expected, lambda: None)
    entry.unlink()
    entry.symlink_to(tmp_path / "missing")
    with pytest.raises((AdapterUnavailable, OSError)):
        Fingerprint(lambda: None).tree("output", output)


def test_guard_stops_reads_after_denial(tmp_path: Path) -> None:
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    ref = write(root / "approved", b"abc")
    def deny() -> None:
        raise AdapterUnavailable()
    reader = ApprovedReader(root, (ref,), ReadBudget(3, 1, 3), check=deny)
    with pytest.raises(AdapterUnavailable):
        reader.read("approved")


def test_admission_deadline_never_renews(monkeypatch: pytest.MonkeyPatch) -> None:
    from signalforge.explorer.authority import AdmissionGuard

    control = SimpleNamespace(scope=scope(), checked_until=datetime.now(UTC) + timedelta(seconds=2),
                              _check_local=lambda _now: None, seconds_left=lambda: 2.0)
    guard = AdmissionGuard(control)
    assert 0 < guard.seconds_left() <= 2
    control.checked_until += timedelta(minutes=5)
    monkeypatch.setattr(authority.time, "monotonic", lambda: guard.deadline + 1)
    with pytest.raises(AdapterUnavailable):
        guard.check()
