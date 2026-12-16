"""SF-308 fictional guarded-path acceptance. No protected original source read."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import sf308_guarded_diagnostic as op
from signalforge.research.scenario_reportability import ReportabilityError
from signalforge.research.sf308_historical_identity import POLICIES, PROFILES
from signalforge.research.sf308_is_comparison import compare_saved_is_only

REVISION = "b" * 40


def _fictional_operator(monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    # Fictional tests must model the PRE-ACTIVATION no-computation authority.
    # This test-local override never changes the source-pinned owner decision.
    monkeypatch.setattr(op, "PROTECTED_EXECUTION_DECISION", None)
    monkeypatch.setattr(op, "PROTECTED_STUDY_MATRIX_SHA256", None)
    monkeypatch.setattr(op.guard, "_checkout", lambda: REVISION)
    monkeypatch.setattr(op, "_effective_limits", lambda: None)
    monkeypatch.setattr(op.guard, "_stop", lambda _scope: True)
    monkeypatch.setattr(op, "_command", lambda *_args: ["fictional-guarded-worker"])

    def fake_scope(_cmd: list[str], **_kwargs: object) -> SimpleNamespace:
        assert _kwargs["timeout"] == op.SF308_WALL_SECONDS + 45
        marker = json.loads((root / op.MARKER).read_text())
        op._worker(root, marker["policy"], marker["profile"], marker["kind"])
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(op.subprocess, "run", fake_scope)


def _all_four(root: Path) -> None:
    for policy in POLICIES:
        for profile in PROFILES:
            assert op._parent(root, policy, profile, op.FIXTURE_KIND) == "COMPLETE"


def test_sf308_all_four_v2_original_saved_bytes_synthetic_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "private"
    _fictional_operator(monkeypatch, root)
    _all_four(root)

    result = op._compare(root, op.FIXTURE_KIND)
    assert result["status"] == "SYNTHETIC_TEST_ONLY"
    assert result["execution_valid"] is False
    assert result["economic_release"] == "WITHHELD"
    assert result["oos_release"] == "SEALED"
    assert set(result["profiles"]) == set(PROFILES)
    for profile in PROFILES:
        assert set(result["profiles"][profile]) == set(POLICIES)
        for policy in POLICIES:
            counts = result["profiles"][profile][policy]
            assert counts["source_signal_denominator"] == (
                counts["created_opportunities"] + counts["blocked_actionable_signals"]
            )
            assert counts["right_censored_at_is_cutoff"] == (
                counts["OPEN"] + counts["ARMED"]
            )
    forbidden = (
        "signal_interval_start", "exit_price", "entry_price", "gross_r",
        "outcome_id", "oos_observed", "source_identity", "TARGET", "STOP",
    )
    public = str(result)
    assert all(word not in public for word in forbidden)

    for policy in POLICIES:
        for profile in PROFILES:
            directory = root / op._name(policy, profile)
            assert directory.stat().st_mode & 0o777 == 0o700
            for item in (*op.FILES, op.RECEIPT):
                assert (directory / item).stat().st_mode & 0o777 == 0o600
            assert (root / (directory.name + ".complete.json")).is_file()

    with pytest.raises(op.AdmissionBlocked):
        op._parent(root, POLICIES[0], PROFILES[0], op.FIXTURE_KIND)


def test_sf308_t2_receipt_tamper_and_missing_set_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "private"
    _fictional_operator(monkeypatch, root)
    _all_four(root)
    name = op._name(POLICIES[0], PROFILES[0])
    file = root / name / "scenario-result.json"
    before = file.read_bytes()
    file.write_bytes(before + b"\n")
    with pytest.raises(ReportabilityError, match="NONCANONICAL_SAVED_BYTES"):
        op._compare(root, op.FIXTURE_KIND)
    file.write_bytes(before)
    ack = root / (name + ".complete.json")
    ack.unlink()
    with pytest.raises((FileNotFoundError, op.guard.OperatorBlocked)):
        op._compare(root, op.FIXTURE_KIND)


def test_sf308_no_partial_comparator_or_swapped_raw_or_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "private"
    _fictional_operator(monkeypatch, root)
    _all_four(root)
    original = {
        (policy, profile): op._saved_set(
            root, policy, profile, op.FIXTURE_KIND, REVISION,
        )
        for policy in POLICIES for profile in PROFILES
    }
    with pytest.raises(ValueError, match="SF308_WITHHELD"):
        compare_saved_is_only(dict(list(original.items())[:3]), revision=REVISION,
                              synthetic_test_only=True)
    shuffled = dict(original)
    shuffled[(POLICIES[0], PROFILES[0])] = original[(POLICIES[1], PROFILES[0])]
    with pytest.raises(ValueError, match="SF308_WITHHELD"):
        compare_saved_is_only(shuffled, revision=REVISION,
                              synthetic_test_only=True)
    with pytest.raises(ValueError, match="SF308_WITHHELD"):
        compare_saved_is_only(original, revision="0" * 40,
                              synthetic_test_only=True)


def test_sf308_protected_mode_denied_before_loader_or_operator(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "private"
    _fictional_operator(monkeypatch, root)
    assert op.PROTECTED_EXECUTION_DECISION is None
    with pytest.raises(op.AdmissionBlocked):
        op._parent(root, POLICIES[0], PROFILES[0], op.SOURCE_KIND)
    with pytest.raises(op.AdmissionBlocked):
        op._request(op.SOURCE_KIND, POLICIES[0], PROFILES[0], REVISION, root)
    with pytest.raises(op.AdmissionBlocked):
        op._compare(root, op.SOURCE_KIND)
    assert not any(root.iterdir())


def test_sf308_protected_economic_grant_requires_distinct_pinned_matrix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No non-economic alias, self-issued matrix or disabled-pin bypass."""
    root = tmp_path / op.RECOVERY_ATTEMPT_ID
    root.mkdir(mode=0o700)
    # Exercise disabled -> decision-only -> fully pinned authority explicitly.
    # Production computation pins remain owner-authorised and unchanged.
    monkeypatch.setattr(op, "PROTECTED_EXECUTION_DECISION", None)
    monkeypatch.setattr(op, "PROTECTED_STUDY_MATRIX_SHA256", None)
    decision = "https://github.com/example/decision-approved-only-for-test"
    matrix_file = tmp_path / "prereg-copy.md"
    original_matrix_bytes = op.STUDY_MATRIX.read_bytes()
    matrix_file.write_bytes(original_matrix_bytes)
    monkeypatch.setattr(op, "STUDY_MATRIX", matrix_file)
    matrix = op._matrix_sha256()
    record = {
        "schema": "sf308-protected-single-scenario-diagnostic-grant-v1",
        "attempt_id": op.RECOVERY_ATTEMPT_ID,
        "decision_url": decision,
        "decision": op.DIAGNOSTIC_DECISION,
        "cpu_seconds": op.SF308_CPU_SECONDS,
        "wall_seconds": op.SF308_WALL_SECONDS,
        "memory_bytes": op.guard.MEMORY,
        "swap_bytes": 0,
        "tasks_max": op.guard.PIDS,
        "address_bytes": op.guard.ADDRESS,
        "file_size_bytes": op.guard.FILE_LIMIT,
        "study_matrix_sha256": matrix,
        "source_generation": "generation-0001",
        "original_audit_sha256": op.FROZEN_ORIGINAL_AUDIT_SHA256,
        "dataset_content_hash": op.FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
        "source_kind": op.SOURCE_KIND,
        "study": op.ECONOMIC_STUDY,
        "revision": REVISION,
        "owner_uid": os.getuid(),
        "policies": [op.DIAGNOSTIC_POLICY],
        "profiles": [op.DIAGNOSTIC_PROFILE],
        "oos": "SEALED",
        "economic_release": "WITHHELD",
    }
    file = root / op.AUDIT
    file.write_text(json.dumps(record))
    file.chmod(0o600)
    assert op.PROTECTED_EXECUTION_DECISION is None
    assert op.PROTECTED_STUDY_MATRIX_SHA256 is None
    with pytest.raises(op.AdmissionBlocked):
        op._grant(root, REVISION)
    monkeypatch.setattr(op, "PROTECTED_EXECUTION_DECISION", decision)
    with pytest.raises(op.AdmissionBlocked):
        op._grant(root, REVISION)
    monkeypatch.setattr(op, "PROTECTED_STUDY_MATRIX_SHA256", matrix)
    op._grant(root, REVISION)  # Contract parsing only; NO source read.
    # Consumed v1/v2/v3 roots cannot be admitted even with otherwise valid v4 data.
    for old_id in ("sf308-historical-is-gross-r-v1", "sf308-historical-is-gross-r-v2",
                   "sf308-historical-is-gross-r-v3"):
        original_attempt = root.parent / old_id
        original_attempt.mkdir(mode=0o700)
        old_grant = original_attempt / op.AUDIT
        old_grant.write_text(json.dumps(record))
        old_grant.chmod(0o600)
        with pytest.raises(op.AdmissionBlocked):
            op._grant(original_attempt, REVISION)
    # Even an otherwise matching 0600 grant cannot pin stale matrix bytes.
    matrix_file.write_bytes(matrix_file.read_bytes() + b"changed-prereg")
    with pytest.raises(op.AdmissionBlocked):
        op._grant(root, REVISION)
    matrix_file.write_bytes(original_matrix_bytes)
    op._grant(root, REVISION)
    for field, value in (
        ("study", "SF308_NON_ECONOMIC_IS_V1"),
        ("study_matrix_sha256", "0" * 64),
        ("decision", "AUTHORISE_SF308_RESOURCE_AMENDMENT_AND_ONE_FRESH_HISTORICAL_ATTEMPT"),
        ("decision", "AUTHORISE_PROTECTED_NON_ECONOMIC_EXECUTION"),
        ("economic_release", "IS_GROSS_R_RELEASED"),
        ("owner_uid", os.getuid() + 1),
        ("revision", "0" * 40),
        ("attempt_id", "sf308-historical-is-gross-r-v1"),
        ("attempt_id", "sf308-historical-is-gross-r-v3"),
        ("decision_url", "https://github.com/example/old-decision"),
        ("decision", "AUTHORISE_SF308_OPTIMISED_FINAL_FULL_YEAR_HISTORICAL_ATTEMPT"),
        ("policies", list(POLICIES)),
        ("profiles", list(PROFILES)),
        ("policies", [POLICIES[1]]),
        ("profiles", [PROFILES[1]]),
        ("cpu_seconds", 1200),
        ("wall_seconds", 1200),
        ("memory_bytes", op.guard.MEMORY + 1),
    ):
        malformed = {**record, field: value}
        file.write_text(json.dumps(malformed))
        with pytest.raises(op.AdmissionBlocked):
            op._grant(root, REVISION)
    file.write_text(json.dumps({
        **record, "schema": "sf308-protected-non-economic-grant-v1",
    }))
    with pytest.raises(op.AdmissionBlocked):
        op._grant(root, REVISION)

def test_sf308_operator_public_projection_is_is_only_and_denial_has_no_partial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = tmp_path / "private"
    _fictional_operator(monkeypatch, root)
    _all_four(root)
    assert op.main(["--compare-synthetic", "--root", str(root)]) == 0
    published = json.loads(capsys.readouterr().out)
    assert published["status"] == "NON_ECONOMIC_EVIDENCE_VERIFIED"
    assert published["diagnostic_tier"] == "SYNTHETIC_TEST_ONLY"
    assert published["oos"] == "SEALED"
    assert published["economic_release"] == "WITHHELD"
    assert set(published["is_non_economic_counts"]) == set(PROFILES)
    assert all(x not in json.dumps(published) for x in (
        "gross_r", "exit_price", "entry_price", "signal_interval_start",
        "oos_observed", "TARGET", "STOP",
    ))

    original = root / op._name(POLICIES[0], PROFILES[0]) / "scenario-result.json"
    original.write_bytes(original.read_bytes() + b"forged")
    assert op.main(["--compare-synthetic", "--root", str(root)]) == 1
    denial = json.loads(capsys.readouterr().out)
    assert denial["status"] == "VALIDATION_BLOCKED"
    assert "is_non_economic_counts" not in denial
    assert "diagnostic_tier" not in denial


def test_sf308_protected_operational_projection_is_fixed_coarse_enum() -> None:
    sensitive = {
        "status": "UNQUALIFIED_HISTORICAL_METADATA",
        "profiles": {"REFERENCE_RAW": {"gross_r": "999", "entry_price": "1"}},
    }
    assert op._status("NON_ECONOMIC_EVIDENCE_VERIFIED", sensitive,
                      protected=True) == {
        "contract": "sf308-protected-owner-operational-status-v1",
        "status": "COMPLETE",
        "oos": "SEALED",
        "economic_release": "WITHHELD",
    }
    assert op._status("WITHHELD", sensitive, protected=True) == {
        "contract": "sf308-protected-owner-operational-status-v1",
        "status": "DENIED",
        "oos": "SEALED",
        "economic_release": "WITHHELD",
    }


def test_sf308_is_cutoff_censors_differing_oos_stop_vs_target() -> None:
    from signalforge.research.sf308_is_comparison import _population

    begin = datetime(2026, 1, 1, tzinfo=UTC)
    split = begin + timedelta(minutes=10)
    past = begin + timedelta(minutes=15)
    origin = {
        "signal_interval_start": begin.isoformat(),
        "signal_interval_end": (begin + timedelta(minutes=5)).isoformat(),
        "entry_bucket": (begin + timedelta(minutes=6)).isoformat(),
        "terminal_event_bucket": past.isoformat(),
        "state": "CLOSED",
    }
    future = {
        **origin,
        "signal_interval_start": split.isoformat(),
        "signal_interval_end": past.isoformat(),
        "entry_bucket": (past + timedelta(minutes=1)).isoformat(),
        "terminal_event_bucket": (past + timedelta(minutes=2)).isoformat(),
    }
    a, signals_a = _population({
        "outcomes": [{**origin, "reason": "TARGET"},
                     {**future, "reason": "STOP"}],
        "blocked_decisions": [],
    }, split, begin)
    b, signals_b = _population({
        "outcomes": [{**origin, "reason": "STOP"},
                     {**future, "reason": "TARGET"}],
        "blocked_decisions": [],
    }, split, begin)
    assert a == b
    assert signals_a == signals_b
    assert a["actionable_signals"] == 1
    assert a["OPEN"] == 1
    assert a["CLOSED"] == 0
    assert a["right_censored_at_is_cutoff"] == 1


def test_sf308_science_insufficient_must_withhold_all_four(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "private"
    _fictional_operator(monkeypatch, root)
    _all_four(root)
    import signalforge.research.sf308_is_comparison as comparison

    monkeypatch.setattr(comparison, "verify_v2_structure", lambda *_a, **_kw: "WITHHELD")
    with pytest.raises(ValueError, match="SF308_WITHHELD"):
        op._compare(root, op.FIXTURE_KIND)


def test_sf308_recovery_cpu_wall_contract_scoped_to_sf308(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    monkeypatch.setattr(op.shutil, "which", lambda tool: f"/usr/bin/{tool}")
    cmd = op._command(
        tmp_path, POLICIES[0], PROFILES[0], op.FIXTURE_KIND, "fake.scope",
    )
    assert op.guard.SECONDS == 1200
    assert op.SF308_CPU_SECONDS == 3600
    assert op.SF308_WALL_SECONDS == 5400
    assert "5400s" in cmd
    assert "--cpu=3600:3600" in cmd
    assert f"MemoryMax={op.guard.MEMORY}" in cmd
    assert "MemorySwapMax=0" in cmd
    assert f"TasksMax={op.guard.PIDS}" in cmd
    assert f"--as={op.guard.ADDRESS}:{op.guard.ADDRESS}" in cmd
    assert f"--fsize={op.guard.FILE_LIMIT}:{op.guard.FILE_LIMIT}" in cmd


@pytest.mark.parametrize(
    ("cpu_soft", "cpu_hard", "accepted"),
    [(3600, 3600, True), (1200, 1200, False),
     (3599, 3599, False), (3600, 3599, False),
     (3601, 3601, False), (3600, 3601, False),
     (0, 3600, False)],
)
def test_sf308_effective_worker_cpu_limit_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
    cpu_soft: int, cpu_hard: int, accepted: bool,
) -> None:
    orig_read = Path.read_text

    def read(
        path: Path, encoding: str | None = None, errors: str | None = None,
    ) -> str:
        p = str(path)
        if p == "/proc/self/cgroup":
            return "0::/sf308-test.scope\n"
        values = {
            "memory.max": str(op.guard.MEMORY),
            "memory.swap.max": "0",
            "pids.max": str(op.guard.PIDS),
        }
        if p.startswith("/sys/fs/cgroup/sf308-test.scope/"):
            return values[Path(p).name]
        return orig_read(path, encoding=encoding, errors=errors)

    def limit(kind: int) -> tuple[int, int]:
        values = {
            op.resource.RLIMIT_AS: (op.guard.ADDRESS, op.guard.ADDRESS),
            op.resource.RLIMIT_FSIZE: (op.guard.FILE_LIMIT, op.guard.FILE_LIMIT),
            op.resource.RLIMIT_CPU: (cpu_soft, cpu_hard),
        }
        return values[kind]

    monkeypatch.setattr(Path, "read_text", read)
    monkeypatch.setattr(op.resource, "getrlimit", limit)
    if accepted:
        op._effective_limits()
    else:
        with pytest.raises(op.AdmissionBlocked):
            op._effective_limits()


def test_sf308_private_phase_telemetry_non_economic(
    tmp_path: Path,
) -> None:
    path = tmp_path / "phase.jsonl"
    tracker = op._PhaseTelemetry(path)
    tracker.update("SCENARIO_REPLAY")
    tracker.update("STRICT_REFERENCE")
    tracker.close()
    assert path.stat().st_mode & 0o777 == 0o600
    records = [json.loads(line) for line in path.read_text().splitlines()]
    assert [row["phase"] for row in records] == [
        "SCENARIO_REPLAY", "STRICT_REFERENCE",
    ]
    assert all(set(row) == {
        "schema", "phase", "elapsed_seconds", "cpu_seconds",
        "peak_rss_bytes",
    } for row in records)
    with pytest.raises(FileExistsError):
        op._PhaseTelemetry(path)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("memory.max", op.guard.MEMORY + 1),
        ("memory.swap.max", 1),
        ("pids.max", op.guard.PIDS + 1),
        ("rlimit_as", op.guard.ADDRESS + 1),
        ("rlimit_fsize", op.guard.FILE_LIMIT + 1),
    ],
)
def test_sf308_non_cpu_effective_limits_denied(
    monkeypatch: pytest.MonkeyPatch, field: str, value: int,
) -> None:
    orig_read = Path.read_text
    cgroup = {
        "memory.max": op.guard.MEMORY,
        "memory.swap.max": 0,
        "pids.max": op.guard.PIDS,
    }
    if field in cgroup:
        cgroup[field] = value
    effective = {
        op.resource.RLIMIT_AS: op.guard.ADDRESS,
        op.resource.RLIMIT_FSIZE: op.guard.FILE_LIMIT,
        op.resource.RLIMIT_CPU: op.SF308_CPU_SECONDS,
    }
    if field == "rlimit_as":
        effective[op.resource.RLIMIT_AS] = value
    elif field == "rlimit_fsize":
        effective[op.resource.RLIMIT_FSIZE] = value

    def read(
        path: Path, encoding: str | None = None, errors: str | None = None,
    ) -> str:
        p = str(path)
        if p == "/proc/self/cgroup":
            return "0::/sf308-negative.scope\n"
        if p.startswith("/sys/fs/cgroup/sf308-negative.scope/"):
            return str(cgroup[Path(p).name])
        return orig_read(path, encoding=encoding, errors=errors)

    monkeypatch.setattr(Path, "read_text", read)
    monkeypatch.setattr(
        op.resource, "getrlimit",
        lambda kind: (effective[kind], effective[kind]),
    )
    with pytest.raises(op.AdmissionBlocked):
        op._effective_limits()


# SF-322: fictional-only diagnostics, never protected historical execution.
def test_sf322_private_diagnostics_are_bounded_and_do_not_include_exception_text(
    tmp_path: Path,
) -> None:
    file = tmp_path / "private-diagnostic.jsonl"
    diagnostic = op._PrivateDiagnostics(file)
    try:
        diagnostic.record("CANONICAL_WRITE", "ENTER")
        diagnostic.record(
            "IS_VERIFICATION", "FAIL", failure="INVALID_EVIDENCE",
            exception="EvidenceBlocked", disposition="INVALID_EVIDENCE",
        )
    finally:
        diagnostic.close()
    assert file.stat().st_mode & 0o777 == 0o600
    rows = [json.loads(line) for line in file.read_text().splitlines()]
    assert [(r["phase"], r["event"]) for r in rows] == [
        ("CANONICAL_WRITE", "ENTER"), ("IS_VERIFICATION", "FAIL")
    ]
    assert all(r["schema"] == "sf308-private-failure-diagnostic-v1" for r in rows)
    assert all("message" not in r and "traceback" not in r for r in rows)
    assert op._exception_family(ValueError("PRIVATE_PRICE_999")) == "ValueError"
    assert op._exception_family(RuntimeError("PRIVATE_PRICE_999")) == "Other"
    assert "PRIVATE_PRICE_999" not in file.read_text()
    with pytest.raises((FileExistsError, op.AdmissionBlocked)):
        op._PrivateDiagnostics(file)


def test_sf322_private_memory_counters_are_direct_observations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    counters = {"oom": 2, "oom_kill": 1, "max": 3}
    monkeypatch.setattr(op, "_scope_memory_events", lambda: counters)
    diag = op._PrivateDiagnostics(tmp_path / "events.jsonl")
    try:
        diag.record("IS_VERIFICATION", "FAIL", failure="PYTHON_EXCEPTION",
                    exception="MemoryError", disposition="UNKNOWN")
    finally:
        diag.close()
    row = json.loads((tmp_path / "events.jsonl").read_text())
    assert row["memory_events"] == counters
    assert row["exception_type"] == "MemoryError"
    assert "gross_r" not in str(row)


def test_sf322_diagnostic_rejects_unapproved_fields_and_enums(
    tmp_path: Path,
) -> None:
    diag = op._PrivateDiagnostics(tmp_path / "events.jsonl")
    try:
        with pytest.raises(op.AdmissionBlocked):
            diag.record("PRICE_1234", "FAIL")
        with pytest.raises(op.AdmissionBlocked):
            diag.record("IS_VERIFICATION", "FAIL", failure="GROSS_R")
        with pytest.raises(op.AdmissionBlocked):
            diag.record("IS_VERIFICATION", "FAIL", exception="PRIVATE_ERROR")
    finally:
        diag.close()
    assert (tmp_path / "events.jsonl").read_bytes() == b""


@pytest.mark.parametrize("status", [0, 1, -9, None])
def test_sf322_launcher_return_is_not_claimed_as_worker_exit(
    tmp_path: Path, status: int | None,
) -> None:
    op._record_parent_exit(tmp_path, "fictional", status)
    path = tmp_path / "fictional-parent-exit.json"
    record = json.loads(path.read_text())
    assert path.stat().st_mode & 0o777 == 0o600
    assert record["launcher_exit_code"] == status
    assert record["worker_exit_code"] is None
    assert record["worker_signal"] is None
    assert record["failure_class"] == "UNKNOWN"
    assert record["memory_events"] == {"oom": None, "oom_kill": None, "max": None}


def test_sf322_synthetic_end_to_end_checkpoint_and_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "private"
    _fictional_operator(monkeypatch, root)
    assert op._parent(root, POLICIES[0], PROFILES[0], op.FIXTURE_KIND) == "COMPLETE"
    name = op._name(POLICIES[0], PROFILES[0])
    records = [
        json.loads(line) for line in
        (root / (name + "-failure-diagnostic.jsonl")).read_text().splitlines()
    ]
    assert ("IS_VERIFICATION", "COMPLETE") in [
        (r["phase"], r["event"]) for r in records
    ]
    assert records[-1]["phase"] == "RECEIPT_WRITE"
    assert records[-1]["event"] == "COMPLETE"
    assert records[-1]["verifier_disposition"] == "COMPLETE"
    assert all(r["phase"] != "WORKER_COMPLETE" for r in records)
    assert (root / name / op.RECEIPT).is_file()
    assert (root / (name + ".complete.json")).is_file()
    assert json.loads((root / (name + "-parent-exit.json")).read_text())[
        "launcher_exit_code"
    ] == 0


def test_sf322_synthetic_verifier_rejection_cannot_create_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from signalforge.research import prospective_saved_verifier as verifier

    root = tmp_path / "private"
    _fictional_operator(monkeypatch, root)
    monkeypatch.setattr(verifier, "verify_v2_structure", lambda *_a, **_k: "WITHHELD")
    with pytest.raises(op.AdmissionBlocked):
        op._parent(root, POLICIES[0], PROFILES[0], op.FIXTURE_KIND)
    name = op._name(POLICIES[0], PROFILES[0])
    records = [
        json.loads(line) for line in
        (root / (name + "-failure-diagnostic.jsonl")).read_text().splitlines()
    ]
    assert any(
        r["failure_class"] == "SCIENTIFIC_WITHHELD"
        and r["verifier_disposition"] == "WITHHELD" for r in records
    )
    assert not (root / (name + ".staging") / op.RECEIPT).exists()
    assert not (root / (name + ".complete.json")).exists()
    assert not (root / name).exists()


def test_sf322_unknown_memory_counters_when_worker_scope_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_read = Path.read_text

    def no_cgroup(
        path: Path, encoding: str | None = None, errors: str | None = None,
    ) -> str:
        if str(path) == "/proc/self/cgroup":
            raise FileNotFoundError("fictional missing worker scope")
        return original_read(path, encoding=encoding, errors=errors)

    monkeypatch.setattr(Path, "read_text", no_cgroup)
    assert op._scope_memory_events() == {
        "oom": None, "oom_kill": None, "max": None,
    }


def test_sf322_nonzero_launcher_status_preserves_incomplete_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "private"
    _fictional_operator(monkeypatch, root)
    monkeypatch.setattr(
        op.subprocess, "run", lambda *_a, **_k: SimpleNamespace(returncode=1),
    )
    with pytest.raises(op.AdmissionBlocked, match="WORKER_FAILED"):
        op._parent(root, POLICIES[0], PROFILES[0], op.FIXTURE_KIND)
    name = op._name(POLICIES[0], PROFILES[0])
    assert (root / (name + ".staging")).is_dir()
    assert not (root / (name + ".staging") / op.RECEIPT).exists()
    assert not (root / name).exists()
    assert not (root / (name + ".complete.json")).exists()
    assert not (root / op.MARKER).exists()
    parent = json.loads((root / (name + "-parent-exit.json")).read_text())
    assert parent["launcher_exit_code"] == 1
    assert parent["worker_exit_code"] is None
    assert parent["worker_signal"] is None
    assert parent["memory_events"] == {"oom": None, "oom_kill": None, "max": None}


def test_sf322_receipt_persistence_failure_is_not_completion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "private"
    _fictional_operator(monkeypatch, root)
    original_json = op.guard._json

    def fail_receipt(path: Path, record: dict[str, object]) -> None:
        if path.name == op.RECEIPT:
            raise OSError("fictional receipt write failed")
        original_json(path, record)

    monkeypatch.setattr(op.guard, "_json", fail_receipt)
    with pytest.raises(op.AdmissionBlocked, match="WORKER_FAILED"):
        op._parent(root, POLICIES[0], PROFILES[0], op.FIXTURE_KIND)
    name = op._name(POLICIES[0], PROFILES[0])
    rows = [
        json.loads(line) for line in
        (root / (name + "-failure-diagnostic.jsonl")).read_text().splitlines()
    ]
    assert any(
        r["phase"] == "RECEIPT_WRITE"
        and r["event"] == "FAIL" and r["exception_type"] == "OSError"
        for r in rows
    )
    assert all(r["phase"] != "WORKER_COMPLETE" for r in rows)
    assert not (root / (name + ".staging") / op.RECEIPT).exists()
    assert not (root / (name + ".complete.json")).exists()
    assert not (root / name).exists()


def test_sf322_telemetry_close_failure_cannot_claim_worker_completion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "private"
    _fictional_operator(monkeypatch, root)
    original_close = op._PhaseTelemetry.close

    def fail_after_close(tracker: op._PhaseTelemetry) -> None:
        original_close(tracker)
        raise OSError("fictional telemetry finalisation failed")

    monkeypatch.setattr(op._PhaseTelemetry, "close", fail_after_close)
    with pytest.raises(op.AdmissionBlocked, match="WORKER_FAILED"):
        op._parent(root, POLICIES[0], PROFILES[0], op.FIXTURE_KIND)
    name = op._name(POLICIES[0], PROFILES[0])
    rows = [
        json.loads(line) for line in
        (root / (name + "-failure-diagnostic.jsonl")).read_text().splitlines()
    ]
    assert all(r["phase"] != "WORKER_COMPLETE" for r in rows)
    assert (root / (name + ".staging") / op.RECEIPT).exists()
    assert not (root / (name + ".complete.json")).exists()
    assert not (root / name).exists()


def test_sf322_invalid_evidence_failure_is_classified_and_not_admitted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from signalforge.research import prospective_saved_verifier as verifier

    root = tmp_path / "private"
    _fictional_operator(monkeypatch, root)

    def invalid(*_args: object, **_kwargs: object) -> str:
        raise verifier.EvidenceBlocked("fictional invalid canonical content")

    monkeypatch.setattr(verifier, "verify_v2_structure", invalid)
    with pytest.raises(verifier.EvidenceBlocked):
        op._parent(root, POLICIES[0], PROFILES[0], op.FIXTURE_KIND)
    name = op._name(POLICIES[0], PROFILES[0])
    rows = [
        json.loads(line) for line in
        (root / (name + "-failure-diagnostic.jsonl")).read_text().splitlines()
    ]
    assert any(
        r["phase"] == "IS_VERIFICATION"
        and r["failure_class"] == "INVALID_EVIDENCE"
        and r["exception_type"] == "EvidenceBlocked"
        and r["verifier_disposition"] == "INVALID_EVIDENCE"
        for r in rows
    )
    assert "fictional invalid canonical content" not in str(rows)
    assert not (root / (name + ".staging") / op.RECEIPT).exists()
    assert not (root / name).exists()
    assert not (root / (name + ".complete.json")).exists()


@pytest.mark.parametrize(
    ("policy", "profile"),
    [
        (POLICIES[0], PROFILES[1]),
        (POLICIES[1], PROFILES[0]),
        (POLICIES[1], PROFILES[1]),
    ],
)
def test_sf308_v4_protected_other_three_scenarios_denied_before_operator(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    policy: str, profile: str,
) -> None:
    """Denied scenarios never create staging, a worker, or source access."""
    root = tmp_path / "private"
    _fictional_operator(monkeypatch, root)
    monkeypatch.setattr(
        op, "PROTECTED_EXECUTION_DECISION",
        "https://github.com/harishkamathuk/signalforge/issues/308"
        "#issuecomment-7445564289",
    )
    with pytest.raises(op.AdmissionBlocked):
        op._parent(root, policy, profile, op.SOURCE_KIND)
    with pytest.raises(op.AdmissionBlocked):
        op._request(op.SOURCE_KIND, policy, profile, REVISION, root)
    with pytest.raises(op.AdmissionBlocked):
        op._saved_set(root, policy, profile, op.SOURCE_KIND, REVISION)
    assert not any(root.iterdir())


def test_sf308_v4_single_scenario_gate_and_no_historical_comparison(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Scenario allowlist is independent of any mutable private grant."""
    for policy in POLICIES:
        for profile in PROFILES:
            if (policy, profile) == (op.DIAGNOSTIC_POLICY, op.DIAGNOSTIC_PROFILE):
                op._admit_historical_scenario(policy, profile)
            else:
                with pytest.raises(op.AdmissionBlocked):
                    op._admit_historical_scenario(policy, profile)
    root = tmp_path / "private"
    _fictional_operator(monkeypatch, root)
    monkeypatch.setattr(op, "PROTECTED_EXECUTION_DECISION", "v4-owner-test")
    with pytest.raises(op.AdmissionBlocked):
        op._compare(root, op.SOURCE_KIND)


def test_sf308_v4_prereg_digest_is_exact_source_pin() -> None:
    """Protected admission fails if v4 source-controlled matrix bytes drift."""
    assert op._matrix_sha256() == op.PROTECTED_STUDY_MATRIX_SHA256
    assert op.RECOVERY_ATTEMPT_ID == "sf308-single-scenario-diagnostic-v4"
    assert op.DIAGNOSTIC_DECISION == (
        "AUTHORISE_SF308_SINGLE_SCENARIO_PROTECTED_DIAGNOSTIC_V4"
    )


@pytest.mark.parametrize(
    ("policy", "profile"),
    [
        (POLICIES[0], PROFILES[1]),
        (POLICIES[1], PROFILES[0]),
        (POLICIES[1], PROFILES[1]),
    ],
)
def test_sf308_v4_direct_internal_worker_denies_unapproved_pair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    policy: str, profile: str,
) -> None:
    """A forged internal-worker call cannot bypass the single-pair gate."""
    root = tmp_path / "private"
    _fictional_operator(monkeypatch, root)
    with pytest.raises(op.AdmissionBlocked):
        op._worker(root, policy, profile, op.SOURCE_KIND)
    assert not any(root.iterdir())
