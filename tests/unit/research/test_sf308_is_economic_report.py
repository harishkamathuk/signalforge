"""SF-308 fictional four-set IS gross-R: independent arithmetic and custody tests."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import sf308_guarded_diagnostic as op
from scripts import sf308_is_economic_report as cli
from signalforge.research.sf308_historical_identity import POLICIES, PROFILES
from signalforge.research.sf308_is_economic_report import (
    _is_pair,
    classify_four,
    reconstruct_four_is_saved,
)

REVISION = "b" * 40


def _operator(monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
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
        marker = json.loads((root / op.MARKER).read_text())
        op._worker(root, marker["policy"], marker["profile"], marker["kind"])
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(op.subprocess, "run", fake_scope)


def _sets(root: Path) -> dict[tuple[str, str], object]:
    for policy in POLICIES:
        for profile in PROFILES:
            assert op._parent(root, policy, profile, op.FIXTURE_KIND) == "COMPLETE"
    return {
        (policy, profile): op._saved_set(
            root, policy, profile, op.FIXTURE_KIND, REVISION,
        )
        for policy in POLICIES for profile in PROFILES
    }


def _grant(root: Path, sets: dict[tuple[str, str], object],
           recipient: str = "owner") -> Path:
    raw = {
        "contract": cli.GRANT_CONTRACT,
        "study_id": "SF308_SYNTHETIC_ECONOMIC_PROOF_V1",
        "revision": REVISION,
        "recipient": recipient,
        "owner_uid": os.getuid(),
        "source_kind": op.FIXTURE_KIND,
        "scope": "IS_ONLY_GROSS_MODELED_R",
        "revoked": False,
        "saved_sha256": {
            op._name(policy, profile): {
                "result": sha256(e.result).hexdigest(),
                "source": sha256(e.source).hexdigest(),
                "strict": sha256(e.strict).hexdigest(),
                "worker": sha256(e.worker_receipt).hexdigest(),
                "parent": sha256(e.parent_ack).hexdigest(),
            }
            for (policy, profile), e in sets.items()
        },
    }
    dest = root / cli.GRANT_FILE
    dest.write_text(json.dumps(raw))
    dest.chmod(0o600)
    return dest


def _row(r: str, q: int = 100, a: int = 100) -> dict[str, object]:
    return {
        "created_opportunities_a": a,
        "qualified_is_contained_closed_q": q,
        "exclusion_fraction": {
            "status": "UNDEFINED", "reason": "NO_CREATED_OPPORTUNITIES",
        } if a == 0 else {
            "status": "DEFINED", "value": str(Decimal(a - q) / Decimal(a)),
        },
        "average_r_expectancy": {
            "status": "UNDEFINED", "reason": "NO_CLOSED_TRADES",
        } if q == 0 else {"status": "DEFINED", "value": r},
        "total_gross_modeled_r": str(Decimal(r) * q),
    }


def _four(means: tuple[str, str, str, str], q: int = 100,
          a: int = 100) -> dict[tuple[str, str], dict[str, object]]:
    return {
        k: _row(value, q=q, a=a)
        for k, value in zip(
            ((p, f) for p in POLICIES for f in PROFILES), means, strict=True,
        )
    }


@pytest.mark.parametrize(("means", "expected"), [
    (("0.10", "0.10", "0.10", "0.10"), "POSITIVE"),
    (("-0.10", "-0.10", "-0.10", "-0.10"), "NEGATIVE"),
    (("0.1000000000000000001", "0.20", "0.10", "0.11"), "POSITIVE"),
    (("0.0999999999999999999", "0.20", "0.10", "0.11"), "INCONCLUSIVE"),
    (("-0.0999999999999999999", "-0.20", "-0.10", "-0.11"), "INCONCLUSIVE"),
    (("0.20", "-0.20", "0.20", "-0.20"), "INCONCLUSIVE"),
])
def test_independent_exact_threshold_classification(
    means: tuple[str, str, str, str], expected: str,
) -> None:
    assert classify_four(_four(means)) == expected


@pytest.mark.parametrize(("a", "q", "expected"), [
    (100, 100, "POSITIVE"), (100, 99, "INCONCLUSIVE"),
    (100, 0, "INCONCLUSIVE"), (0, 0, "INCONCLUSIVE"),
    (400, 300, "POSITIVE"), (400, 299, "INCONCLUSIVE"),
    (133, 100, "POSITIVE"), (134, 100, "INCONCLUSIVE"),
])
def test_independent_cohort_and_exclusion_boundary(
    a: int, q: int, expected: str,
) -> None:
    assert classify_four(_four(("0.10",) * 4, q=q, a=a)) == expected


def test_cutoff_same_is_different_oos_and_cross_window() -> None:
    begin = datetime(2026, 1, 1, tzinfo=UTC)
    def at(minutes: int) -> str:
        return (begin + timedelta(minutes=minutes)).isoformat()
    close = {
        "signal_interval_end": at(5), "terminal_event_bucket": at(8),
        "entry_bucket": at(6), "exit_bucket": at(8),
        "state": "CLOSED", "reason": "TARGET", "r": Decimal("1"),
        "holding_span_1m_buckets": 3,
    }
    crossing = {
        "signal_interval_end": at(15), "terminal_event_bucket": at(17),
        "entry_bucket": at(15), "exit_bucket": at(17),
        "state": "CLOSED", "reason": "STOP", "r": Decimal("-1"),
        "holding_span_1m_buckets": 3,
    }
    common = {"is_observed": 3, "outcomes": [close, crossing]}
    population = {
        "created_opportunities": 2, "blocked_actionable_signals": 1,
    }
    # Independent hand arithmetic: Q=1 of A=2, 1R, 3 inclusive 1m buckets.
    # Exit at split is OOS; a signal ending exactly at split remains IS.
    m = {"session_and_window": {
        "is_start": at(0), "oos_start": at(15),
    }}
    a = _is_pair(m, common, population)
    changed = {
        "is_observed": 3,
        "outcomes": [close, {**crossing, "reason": "TARGET",
                             "r": Decimal("50"),
                             "terminal_event_bucket": at(24),
                             "exit_bucket": at(24)}],
    }
    b = _is_pair(m, changed, population)
    assert a == b
    assert a["qualified_is_contained_closed_q"] == 1
    assert a["created_opportunities_a"] == 2
    assert a["excluded_or_censored_x"] == 1
    assert a["total_gross_modeled_r"] == "1"
    assert a["cutoff_lifecycle"]["right_censored_armed"] == 1
    assert a["holding_duration_1m_buckets"]["average_1m_buckets"] == "3"
    assert "STOP" not in a["modeled_exit_reason_counts"]


def test_independent_gross_arithmetic_positive_negative_zero_and_undefined() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    def at(minutes: int) -> str:
        return (start + timedelta(minutes=minutes)).isoformat()
    manifest = {"session_and_window": {
        "is_start": at(0), "oos_start": at(30),
    }}
    outcomes = [
        {
            "signal_interval_end": at(5), "terminal_event_bucket": at(7),
            "entry_bucket": at(6), "exit_bucket": at(7),
            "state": "CLOSED", "reason": "TARGET", "r": Decimal("1"),
            "holding_span_1m_buckets": 2,
        },
        {
            "signal_interval_end": at(15), "terminal_event_bucket": at(17),
            "entry_bucket": at(16), "exit_bucket": at(17),
            "state": "CLOSED", "reason": "STOP", "r": Decimal("-1"),
            "holding_span_1m_buckets": 2,
        },
    ]
    counts = {"created_opportunities": 2, "blocked_actionable_signals": 0}
    report = _is_pair(manifest, {"is_observed": 6, "outcomes": outcomes}, counts)
    assert report["total_gross_modeled_r"] == "0"
    assert Decimal(report["average_r_expectancy"]["value"]) == Decimal(0)
    assert Decimal(report["win_rate"]["value"]) == Decimal("0.5")
    assert Decimal(report["profit_factor_r"]["value"]) == Decimal(1)
    assert Decimal(report["maximum_cumulative_r_drawdown"]["value"]) == Decimal(1)
    assert report["modeled_exit_reason_counts"] == {"STOP": 1, "TARGET": 1}
    assert report["holding_duration_1m_buckets"]["minimum_1m_buckets"] == 2
    assert report["holding_duration_1m_buckets"]["maximum_1m_buckets"] == 2

    negative = _is_pair(
        manifest, {"is_observed": 6, "outcomes": outcomes[1:]},
        {"created_opportunities": 1, "blocked_actionable_signals": 0},
    )
    assert negative["total_gross_modeled_r"] == "-1"
    assert Decimal(negative["average_r_expectancy"]["value"]) == Decimal(-1)
    assert Decimal(negative["profit_factor_r"]["value"]) == Decimal(0)
    assert Decimal(negative["maximum_cumulative_r_drawdown"]["value"]) == Decimal(1)

    empty = _is_pair(
        manifest, {"is_observed": 6, "outcomes": []},
        {"created_opportunities": 0, "blocked_actionable_signals": 0},
    )
    assert empty["average_r_expectancy"]["status"] == "UNDEFINED"
    assert empty["profit_factor_r"]["reason"] == "NO_CLOSED_TRADES"
    assert empty["exclusion_fraction"]["reason"] == "NO_CREATED_OPPORTUNITIES"
    assert empty["qualified_is_contained_closed_q"] == 0


def test_same_guarded_four_persisted_sets_no_rerun_and_owner_grant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = tmp_path / "private"
    _operator(monkeypatch, root)
    sets = _sets(root)
    _grant(root, sets)

    def no_runner(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("a detached economic reader must never run strategy")
    monkeypatch.setattr(op, "_worker", no_runner)
    report = reconstruct_four_is_saved(
        sets, revision=REVISION, synthetic_test_only=True,
    )
    assert report["status"] == "SYNTHETIC_TEST_ONLY"
    assert report["oos"] == "SEALED"
    assert set(report["four_combinations"]) == set(PROFILES)
    assert report["classification"] == "INCONCLUSIVE"
    assert cli.main(["--synthetic-only", "--root", str(root),
                     "--recipient", "owner"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["authenticated_owner_only"] is True
    assert output["oos"] == "SEALED"
    assert all(forbidden not in json.dumps(output) for forbidden in (
        "entry_price", "exit_price", "signal_interval_start",
        "oos_observed", "gross_r_sorted", "entry_bucket", "exit_bucket",
    ))
    assert cli.main(["--root", str(root), "--recipient", "owner"]) == 2
    assert "four_combinations" not in capsys.readouterr().out


def test_denials_no_partial_economics_and_protected_never_enabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = tmp_path / "private"
    _operator(monkeypatch, root)
    sets = _sets(root)
    grant = _grant(root, sets)
    assert op.PROTECTED_EXECUTION_DECISION is None
    for mutation in ("wrong_recipient", "revoke", "wrong_bytes"):
        raw = json.loads(grant.read_text())
        if mutation == "wrong_recipient":
            raw["recipient"] = "someone_else"
        elif mutation == "revoke":
            raw["revoked"] = True
        else:
            first = next(iter(raw["saved_sha256"]))
            raw["saved_sha256"][first]["result"] = "0" * 64
        grant.write_text(json.dumps(raw))
        assert cli.main(["--synthetic-only", "--root", str(root),
                         "--recipient", "owner"]) == 2
        denial = json.loads(capsys.readouterr().out)
        assert denial == {
            "contract": cli.PUBLIC_CONTRACT, "status": "RELEASE_BLOCKED",
            "oos": "SEALED", "economic_release": "WITHHELD",
        }
    _grant(root, sets)
    file = root / op._name(POLICIES[0], PROFILES[0]) / "scenario-result.json"
    file.write_bytes(file.read_bytes() + b"forged")
    assert cli.main(["--synthetic-only", "--root", str(root),
                     "--recipient", "owner"]) == 2
    assert "four_combinations" not in capsys.readouterr().out


def test_protected_is_release_disabled_even_with_existing_fictional_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = tmp_path / "private"
    _operator(monkeypatch, root)
    saved = _sets(root)
    _grant(root, saved)
    assert cli.PROTECTED_IS_RELEASE_DECISION is None
    assert op.PROTECTED_EXECUTION_DECISION is None
    assert op.PROTECTED_STUDY_MATRIX_SHA256 is None
    for args in (
        ["--protected-is", "--root", str(root), "--recipient", "owner"],
        ["--root", str(root), "--recipient", "owner"],
    ):
        assert cli.main(args) == 2
        assert json.loads(capsys.readouterr().out) == {
            "contract": cli.PUBLIC_CONTRACT,
            "status": "RELEASE_BLOCKED",
            "oos": "SEALED",
            "economic_release": "WITHHELD",
        }
    monkeypatch.setattr(cli, "PROTECTED_IS_RELEASE_DECISION",
                        "https://example.invalid/forged-owner-decision")
    assert cli.main(["--protected-is", "--root", str(root),
                     "--recipient", "owner"]) == 2
    assert "four_combinations" not in capsys.readouterr().out


def test_protected_release_grant_rejects_mismatched_authority(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "private"
    _operator(monkeypatch, root)
    saved = _sets(root)
    decision = "https://example.invalid/owner-release-fixture"
    matrix = "e" * 64
    monkeypatch.setattr(op, "PROTECTED_EXECUTION_DECISION",
                        "https://example.invalid/computation-fixture")
    monkeypatch.setattr(op, "PROTECTED_STUDY_MATRIX_SHA256", matrix)
    monkeypatch.setattr(cli, "PROTECTED_IS_RELEASE_DECISION", decision)
    hashes = {
        op._name(policy, profile): {
            "result": sha256(e.result).hexdigest(),
            "source": sha256(e.source).hexdigest(),
            "strict": sha256(e.strict).hexdigest(),
            "worker": sha256(e.worker_receipt).hexdigest(),
            "parent": sha256(e.parent_ack).hexdigest(),
        }
        for (policy, profile), e in saved.items()
    }
    grant = {
        "contract": "sf308-protected-is-gross-release-v1",
        "study_id": op.ECONOMIC_STUDY,
        "study_matrix_sha256": matrix,
        "execution_revision": REVISION,
        "reporter_revision": REVISION,
        "decision_url": decision,
        "decision": "AUTHORISE_QUALIFIED_IS_GROSS_R_DISCLOSURE",
        "recipient": "owner",
        "owner_uid": os.getuid(),
        "source_kind": op.SOURCE_KIND,
        "scope": "IS_ONLY_GROSS_MODELED_R",
        "revoked": False,
        "saved_sha256": hashes,
    }
    file = root / cli.PROTECTED_RELEASE_GRANT_FILE
    file.write_text(json.dumps(grant))
    file.chmod(0o600)
    # Contract validation only on fabricated identities; no historical read.
    cli._protected_release_grant(root, REVISION, "owner", saved)
    # Distinct later approved reader revision need not rewrite original T2.
    future_reader = "c" * 40
    monkeypatch.setattr(op.guard, "_checkout", lambda: future_reader)
    file.write_text(json.dumps({**grant, "reporter_revision": future_reader}))
    cli._protected_release_grant(root, REVISION, "owner", saved)
    monkeypatch.setattr(op.guard, "_checkout", lambda: REVISION)
    for field, value in (
        ("study_id", "SF308_NON_ECONOMIC_IS_V1"),
        ("study_matrix_sha256", "0" * 64),
        ("execution_revision", "0" * 40),
        ("reporter_revision", "0" * 40),
        ("recipient", "other"),
        ("revoked", True),
        ("source_kind", op.FIXTURE_KIND),
        ("decision_url", "https://example.invalid/forged"),
        ("saved_sha256", {}),
    ):
        file.write_text(json.dumps({**grant, field: value}))
        with pytest.raises(op.AdmissionBlocked):
            cli._protected_release_grant(root, REVISION, "owner", saved)



def test_g5_protected_is_release_full_cli_success_on_existing_fictional_saved_sets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F1: true protected CLI composition with only fictional evidence adapters.

    Production protected SOURCE_KIND, guarded computation/release grant
    validation, original T2 saved-byte reads, and IS science remain intact.
    Only the protected-source loader and protected historical-science identity
    are adapted at test boundaries to existing verified fictional saved sets.
    """
    root = tmp_path / op.RECOVERY_ATTEMPT_ID
    _operator(monkeypatch, root)
    _qualified_fiction(monkeypatch, positive=True, oos_variant=False)
    saved = _sets(root)
    _grant(root, saved)
    code, fictional_bytes = _released_bytes(root, capsys)
    assert code == 0
    fictional = json.loads(fictional_bytes)
    assert fictional["classification"] == "POSITIVE"
    assert fictional["oos"] == "SEALED"
    assert all(
        fictional["four_combinations"][profile][policy][
            "qualified_is_contained_closed_q"
        ] == 100
        for policy in POLICIES for profile in PROFILES
    )

    computation = "https://example.invalid/fictional-computation-only"
    disclosure = "https://example.invalid/fictional-disclosure-only"
    matrix = op._matrix_sha256()
    reader_revision = "c" * 40
    monkeypatch.setattr(op, "PROTECTED_EXECUTION_DECISION", computation)
    monkeypatch.setattr(op, "PROTECTED_STUDY_MATRIX_SHA256", matrix)
    monkeypatch.setattr(cli, "PROTECTED_IS_RELEASE_DECISION", disclosure)
    monkeypatch.setattr(op.guard, "_checkout", lambda: reader_revision)

    # Two distinct 0600 grants: test-local decisions, never production pins.
    compute_grant = {
        "schema": "sf308-protected-economic-computation-grant-v1",
        "decision_url": computation,
        "decision": "AUTHORISE_SF308_RESOURCE_AMENDMENT_AND_ONE_FRESH_HISTORICAL_ATTEMPT",
        "attempt_id": op.RECOVERY_ATTEMPT_ID,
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
        "policies": list(POLICIES),
        "profiles": list(PROFILES),
        "oos": "SEALED",
        "economic_release": "WITHHELD",
    }
    (root / op.AUDIT).write_text(json.dumps(compute_grant))
    (root / op.AUDIT).chmod(0o600)
    release_grant = {
        "contract": "sf308-protected-is-gross-release-v1",
        "study_id": op.ECONOMIC_STUDY,
        "study_matrix_sha256": matrix,
        "execution_revision": REVISION,
        "reporter_revision": reader_revision,
        "decision_url": disclosure,
        "decision": "AUTHORISE_QUALIFIED_IS_GROSS_R_DISCLOSURE",
        "recipient": "owner",
        "owner_uid": os.getuid(),
        "source_kind": op.SOURCE_KIND,
        "scope": "IS_ONLY_GROSS_MODELED_R",
        "revoked": False,
        "saved_sha256": {
            op._name(policy, profile): {
                "result": sha256(e.result).hexdigest(),
                "source": sha256(e.source).hexdigest(),
                "strict": sha256(e.strict).hexdigest(),
                "worker": sha256(e.worker_receipt).hexdigest(),
                "parent": sha256(e.parent_ack).hexdigest(),
            }
            for (policy, profile), e in saved.items()
        },
    }
    release_file = root / cli.PROTECTED_RELEASE_GRANT_FILE
    release_file.write_text(json.dumps(release_grant))
    release_file.chmod(0o600)

    # SOURCE_KIND remains the production value; only the test fixture's
    # storage identity is translated. The real _saved_set reads and verifies
    # all original fictional canonical/T2 bytes; no protected input is opened.
    saved_reader = op._saved_set
    original_reconstruct = cli.reconstruct_four_is_saved
    visited: list[tuple[str, str, str, str]] = []

    def fictional_storage_adapter(
        directory: Path, policy: str, profile: str,
        kind: str, revision: str,
    ) -> object:
        assert kind == op.SOURCE_KIND
        assert revision == REVISION
        visited.append((policy, profile, kind, revision))
        return saved_reader(directory, policy, profile, op.FIXTURE_KIND, revision)

    def qualified_fictional_science_adapter(
        evidence: dict[tuple[str, str], object], *,
        revision: str, synthetic_test_only: bool = False,
    ) -> dict[str, object]:
        # The real saved-byte verifier and IS scientific qualification MUST
        # succeed on the existing independently reviewed fictional evidence.
        assert synthetic_test_only is False
        report = original_reconstruct(
            evidence, revision=revision, synthetic_test_only=True,
        )
        assert report["status"] == "SYNTHETIC_TEST_ONLY"
        return {**report, "status": "UNRELEASED_PROTECTED_RESEARCH"}

    monkeypatch.setattr(op, "_saved_set", fictional_storage_adapter)
    monkeypatch.setattr(
        cli, "reconstruct_four_is_saved", qualified_fictional_science_adapter,
    )

    assert cli.main([
        "--protected-is", "--root", str(root), "--recipient", "owner",
    ]) == 0
    literal = capsys.readouterr().out
    assert len(visited) == 4
    assert {(p, f) for p, f, _, _ in visited} == {
        (p, f) for p in POLICIES for f in PROFILES
    }
    expected = {
        **fictional,
        "status": "IS_GROSS_MODELED_R_QUALIFIED",
    }
    # Exact emitted bytes, not a subset of favorable parsed fields.
    assert literal == json.dumps(
        expected, sort_keys=True, separators=(",", ":"),
    ) + "\n"
    assert all(forbidden not in literal for forbidden in (
        "oos_observed", "oos_gross", "oos_source", "source_diagnostic_id",
        "dataset_content_hash", "worker_receipt", "parent_ack",
        "entry_price", "exit_price", "signal_interval_start",
        "entry_bucket", "exit_bucket", "gross_r_sorted",
    ))

    # Same complete CLI path must refuse cross-revision reclassification.
    release_file.write_text(json.dumps({
        **release_grant, "reporter_revision": "d" * 40,
    }))
    assert cli.main([
        "--protected-is", "--root", str(root), "--recipient", "owner",
    ]) == 2
    assert json.loads(capsys.readouterr().out) == {
        "contract": cli.PUBLIC_CONTRACT, "status": "RELEASE_BLOCKED",
        "oos": "SEALED", "economic_release": "WITHHELD",
    }
    release_file.write_text(json.dumps({
        **release_grant, "execution_revision": "d" * 40,
    }))
    assert cli.main([
        "--protected-is", "--root", str(root), "--recipient", "owner",
    ]) == 2
    assert json.loads(capsys.readouterr().out) == {
        "contract": cli.PUBLIC_CONTRACT, "status": "RELEASE_BLOCKED",
        "oos": "SEALED", "economic_release": "WITHHELD",
    }


# 04 F1/F2: the REAL fictional parent -> worker -> independently saved
# source/strict/v2 -> SF-296 T2 receipt/ack -> detached owner CLI path.
# Only the test's synthetic bars and eligibility decisions are fabricated.
# Production strategy, source, scenario simulation and reporting are unchanged.
def _qualified_fiction(
    monkeypatch: pytest.MonkeyPatch, *, positive: bool, oos_variant: bool,
) -> None:
    from dataclasses import replace

    from signalforge.domain.market import CompletedCandle
    from signalforge.domain.money import Price
    from signalforge.domain.time import CandleInterval
    from signalforge.research.btc_raw_diagnostic_input import RawDiagnosticSource
    from signalforge.research.historical_bars import HistoricalBarDataset
    from signalforge.research.historical_grid import HistoricalBarGrid
    from signalforge.research.scenario_execution import ScenarioResourcePolicy
    from signalforge.runtime.btc_momentum_baseline_v0 import (
        BtcMomentumBaselineDecision,
        BtcMomentumBaselineV0Strategy,
    )

    original_request = op._request

    def fictional_request(kind: str, policy: str, profile: str,
                          revision: str, root: Path) -> object:
        request = original_request(kind, policy, profile, revision, root)
        assert kind == op.FIXTURE_KIND
        source = request.source
        source_start = source.dataset.bars[0].interval.start
        base = source.dataset.bars[0]
        # 250 warmup candles precede 101 measured IS candles (Q=100).
        # 1,250 warmup + 505 IS + 25 OOS = 1,780 one-minute bars.
        minutes, is_at, split_at = 1780, 1250, 1755
        bars = []
        for i in range(minutes):
            instant = source_start + timedelta(minutes=i)
            open_, high, low, close = (
                Decimal("100"), Decimal("100.05"),
                Decimal("99.95"), Decimal("100"),
            )
            if is_at <= i < split_at and i % 5 == 0:
                # The entry is at the observed OPEN above the frozen 0.1%
                # trigger. Its assumed path then reaches TARGET or STOP,
                # in both registered OHLC/OLHC models and both RAW profiles.
                open_ = Decimal("100.15")
                if positive:
                    high, low, close = (
                        Decimal("102"), Decimal("100.05"), Decimal("100.2"),
                    )
                else:
                    high, low, close = (
                        Decimal("100.2"), Decimal("99.3"), Decimal("99.9"),
                    )
            elif i >= split_at and oos_variant:
                # Different but still valid OOS-only crossing events and
                # modeled trade outcomes, not merely a changed source hash.
                if i % 5 == 0:
                    open_, high, low, close = (
                        Decimal("100.15"), Decimal("102"),
                        Decimal("100.05"), Decimal("100.2"),
                    )
                else:
                    high, low = Decimal("100.09"), Decimal("99.91")
            bars.append(replace(
                base,
                interval=CandleInterval(instant, instant + timedelta(minutes=1)),
                open=Price(open_), high=Price(high),
                low=Price(low), close=Price(close),
                provider_timestamp_raw=instant.isoformat(),
                provider_timestamp_interpreted=instant,
            ))
        end = source_start + timedelta(minutes=minutes)
        manifest = replace(
            source.dataset.manifest,
            requested_end=end, returned_end=end,
            raw_row_count=minutes, canonical_row_count=minutes,
            grid=HistoricalBarGrid(
                "scenario-synthetic", "1",
                (CandleInterval(source_start, end),),
            ),
        )
        dataset = HistoricalBarDataset(manifest, tuple(bars))
        return replace(
            request,
            source=RawDiagnosticSource(
                dataset, source.source_diagnostic_id,
            ),
            is_start=source_start + timedelta(minutes=is_at),
            oos_start=source_start + timedelta(minutes=split_at),
            measured_end=end,
            resources=ScenarioResourcePolicy(
                "FINITE_FAIL_CLOSED", "1.0.0",
                2500, 3000, 3000, 15000, 1,
            ),
            synthetic_fixture_identity="synthetic-sf308-04-oracle-v1",
        )

    monkeypatch.setattr(op, "_request", fictional_request)

    def fictional_action(
        self: BtcMomentumBaselineV0Strategy, context: object,
    ) -> BtcMomentumBaselineDecision:
        assert hasattr(context, "candle")
        candle = context.candle
        assert isinstance(candle, CompletedCandle)
        return BtcMomentumBaselineDecision(
            candle.instrument_id, candle.interval,
            True, True, ("qualified", "actionable"),
            None,
        )

    # Mock eligibility ONLY for this fictional research oracle.
    monkeypatch.setattr(
        BtcMomentumBaselineV0Strategy,
        "evaluate_completed_candle", fictional_action,
    )


def _released_bytes(
    root: Path, capsys: pytest.CaptureFixture[str],
    *,
    recipient: str = "owner",
) -> tuple[int, bytes]:
    import io
    from contextlib import redirect_stdout

    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = cli.main([
            "--synthetic-only", "--root", str(root),
            "--recipient", recipient,
        ])
    # Keep literal output bytes, not a re-serialised report-under-test.
    assert capsys.readouterr().out == ""
    return code, buffer.getvalue().encode("utf-8")


@pytest.mark.parametrize("positive", [True, False])
def test_g4_independent_qualified_100_trade_guarded_saved_oracle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], positive: bool,
) -> None:
    root = tmp_path / "qualified"
    _operator(monkeypatch, root)
    _qualified_fiction(monkeypatch, positive=positive, oos_variant=False)
    saved = _sets(root)
    _grant(root, saved)
    code, data = _released_bytes(root, capsys)
    assert code == 0
    result = json.loads(data)
    assert result["classification"] == (
        "POSITIVE" if positive else "NEGATIVE"
    )
    for profile in PROFILES:
        for policy in POLICIES:
            pair = result["four_combinations"][profile][policy]
            # Hand count: 101 IS-created signals; 100 close inside IS.
            # The last signal finishes exactly at the split, so its next
            # entry minute belongs to OOS and it is censored at the split.
            assert pair["created_opportunities_a"] == 101
            assert pair["blocked_actionable_signals_b"] == 0
            assert pair["qualified_is_contained_closed_q"] == 100
            assert pair["excluded_or_censored_x"] == 1
            assert Decimal(pair["exclusion_fraction"]["value"]) == (
                Decimal(1) / Decimal(101)
            )
            assert pair["cutoff_lifecycle"]["right_censored_armed"] == 1
            assert pair["expected_5m_decisions"] == 101
            assert pair["observed_5m_decisions"] == 101
            assert pair["cutoff_lifecycle"]["CLOSED"] == 100
            assert pair["holding_duration_1m_buckets"]["minimum_1m_buckets"] == 1
            assert pair["holding_duration_1m_buckets"]["maximum_1m_buckets"] == 1
            assert pair["modeled_exit_reason_counts"] == {
                "TARGET" if positive else "STOP": 100,
            }
            expected_frequency = Decimal(100000) / Decimal(101)
            assert abs(Decimal(
                pair["frequency_per_1000_expected_5m_decisions"]["value"]
            ) - expected_frequency) < Decimal("1e-18")
            # External oracle from the independently fixed fictional bars
            # and the approved RAW slippage constants, NOT report fields.
            entry = Decimal("100.15") * (
                Decimal("1.001") if profile == "ADVERSE_RAW"
                else Decimal(1)
            )
            stop = Decimal("99.95" if positive else "99.3")
            risk = entry - stop
            if positive:
                target = entry + Decimal("1.5") * risk
                exit_price = target * (
                    Decimal("0.999") if profile == "ADVERSE_RAW"
                    else Decimal(1)
                )
            else:
                exit_price = stop * (
                    Decimal("0.999") if profile == "ADVERSE_RAW"
                    else Decimal(1)
                )
            expected_r = (exit_price - entry) / risk
            expected_total = expected_r * 100
            expectation = Decimal(pair["average_r_expectancy"]["value"])
            total = Decimal(pair["total_gross_modeled_r"])
            assert abs(expectation - expected_r) < Decimal("1e-18")
            assert abs(total - expected_total) < Decimal("1e-16")
            assert (expectation > Decimal("0.10")) if positive else (
                expectation < Decimal("-0.10")
            )
            assert Decimal(pair["win_rate"]["value"]) == (
                Decimal(1) if positive else Decimal(0)
            )
            assert pair["profit_factor_r"]["status"] == (
                "UNDEFINED" if positive else "DEFINED"
            )
            assert Decimal(
                pair["maximum_cumulative_r_drawdown"]["value"]
            ) == (
                Decimal(0) if positive else abs(expected_total)
            ) if profile == "REFERENCE_RAW" else abs(
                Decimal(pair["maximum_cumulative_r_drawdown"]["value"])
                - (Decimal(0) if positive else abs(expected_total))
            ) < Decimal("1e-16")


def test_g5_pair_of_admissible_four_set_saved_runs_oos_independence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    outputs: list[bytes] = []
    saved_first: dict[tuple[str, str], object] | None = None
    for differing_oos in (False, True):
        root = tmp_path / ("variant" if differing_oos else "baseline")
        with monkeypatch.context() as patch:
            _operator(patch, root)
            _qualified_fiction(
                patch, positive=True, oos_variant=differing_oos,
            )
            saved = _sets(root)
            _grant(root, saved)
            code, report_bytes = _released_bytes(root, capsys)
            assert code == 0
            parsed = json.loads(report_bytes)
            assert parsed["classification"] == "POSITIVE"
            assert parsed["authenticated_owner_only"] is True
            assert parsed["oos"] == "SEALED"
            assert all(key not in report_bytes.decode("utf-8") for key in (
                "oos_observed", "source_diagnostic_id", "dataset_content_hash",
                "worker_receipt", "parent_ack", "interval_mask",
                "entry_price", "exit_price", "signal_interval_start",
            ))
            code_denied, denied = _released_bytes(
                root, capsys, recipient="other-recipient",
            )
            assert code_denied == 2
            assert json.loads(denied)["status"] == "RELEASE_BLOCKED"
            assert "four_combinations" not in denied.decode("utf-8")
            if saved_first is None:
                saved_first = saved
            else:
                from signalforge.research.scenario_reportability import (
                    _decode_canonical,
                )

                changed_oos = False
                for k in saved:
                    original = _decode_canonical(saved_first[k].result)["result"]
                    variant = _decode_canonical(saved[k].result)["result"]
                    assert saved[k].result != saved_first[k].result
                    assert saved[k].source != saved_first[k].source
                    split = _decode_canonical(saved[k].result)[
                        "manifest"
                    ]["session_and_window"]["oos_start"]
                    is_original = [
                        row for row in original["outcomes"]
                        if row["signal_interval_end"] <= split
                    ]
                    is_variant = [
                        row for row in variant["outcomes"]
                        if row["signal_interval_end"] <= split
                    ]
                    # Same IS-origin original outcomes may differ in their
                    # later OOS lifecycle, but cutoff-visible IS evidence
                    # must be identical; the released bytes prove it.
                    assert len(is_original) == len(is_variant)
                    if original["outcomes"] != variant["outcomes"]:
                        changed_oos = True
                assert changed_oos, "F1 requires changed modeled OOS outcomes"
            outputs.append(report_bytes)
    # The exact authorised ECONOMIC output bytes must not encode admissible
    # OOS changes, original raw hashes, T2 receipts or crossing outcomes.
    assert outputs[0] == outputs[1]
