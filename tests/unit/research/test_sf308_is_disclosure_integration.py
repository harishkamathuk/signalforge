"""SF-308 COR F02/F03: real owner release entrypoint, canonical fictional v2 chains.

Only WSL-owner trust/host and synthetic source admission are replaced.
Original protected bars, permits and original experiment are never used.
Custody, canonical saved verification, IS maths, classification and private
atomic output execute as their actual production implementations.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from scripts import sf296_guarded_v2 as guard
from scripts import sf308_is_private_disclosure as disclosure
from scripts import sf308_protected_v2_custody as custody
from scripts import sf308_protected_v2_operator as operator
from signalforge.research.scenario_reportability import _decode_canonical, _utc
from signalforge.research.sf308_historical_identity import POLICIES, PROFILES
from signalforge.research.sf308_protected_v2_authority import consume_once

REV = "f" * 40
MATRIX = "0" * 64


def _fictional_saved_study(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *,
    altered_oos: bool = False,
) -> tuple[Path, dict[str, Any]]:
    """Produce real canonical fixture v2 saved sets and eight custody records."""
    root = tmp_path / "attempt"
    root.mkdir(mode=0o700)
    monkeypatch.setattr(guard, "_checkout", lambda: REV)
    monkeypatch.setattr(guard, "_limits", lambda: None)
    monkeypatch.setattr(guard, "_stop", lambda _scope: True)
    monkeypatch.setattr(operator, "_effective_limits", lambda **_k: None)
    monkeypatch.setattr(
        operator, "_command",
        lambda _root, policy, profile, _kind, _scope: [policy, profile],
    )
    if altered_oos:
        original = guard._fixture_and_request

        def different_oos(profile: str, revision: str):
            request = original(profile, revision)
            from decimal import Decimal

            from signalforge.domain.money import Price
            from signalforge.research.btc_raw_diagnostic_input import RawDiagnosticSource
            from signalforge.research.historical_bars import HistoricalBarDataset

            bars = list(request.source.dataset.bars)
            split = request.oos_start
            for index, bar in enumerate(bars):
                if bar.interval.start >= split:
                    bars[index] = replace(
                        bar, open=Price(Decimal("101")),
                        high=Price(Decimal("101.05")),
                        low=Price(Decimal("100.95")),
                        close=Price(Decimal("101")),
                    )
            source = RawDiagnosticSource(
                HistoricalBarDataset(request.source.dataset.manifest, tuple(bars)),
                "synthetic-sf296",
            )
            return replace(request, source=source)

        monkeypatch.setattr(guard, "_fixture_and_request", different_oos)

    def worker(command: list[str], **_kw: object) -> SimpleNamespace:
        operator._worker(
            root, command[0], command[1], operator.FIXTURE_KIND,
        )
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(operator.subprocess, "run", worker)
    for policy in POLICIES:
        for profile in PROFILES:
            operator._parent(root, policy, profile, operator.FIXTURE_KIND)
            operator._verify_fictional(root, policy, profile)

    first = operator._request(operator.FIXTURE_KIND, POLICIES[0], PROFILES[0], REV, root)
    source_identity = first.source.dataset.content_hash
    for policy in POLICIES:
        for profile in PROFILES:
            name = operator._name(policy, profile)
            blobs, worker_raw, ack_raw = custody.read_committed_set(
                root, name, revision=REV, policy=policy, profile=profile,
                source_identity=source_identity, matrix_sha256=MATRIX,
                allow_fictional=True,
            )
            execution_hash = hashlib.sha256(worker_raw).hexdigest()
            consume_once(
                root=root, permit_sha256=execution_hash,
                verifier_nonce="scenario-" + name, kind="execution",
            )
            verifier_hash = hashlib.sha256(("verifier-" + name).encode()).hexdigest()
            nonce = "fictional-" + name
            scope = "sf308-fictional-verify-" + name + ".scope"
            consume_once(
                root=root, permit_sha256=verifier_hash,
                verifier_nonce=nonce, kind="verify",
            )
            att = custody.verifier_attestation(
                permit_sha256=verifier_hash, revision=REV,
                source_identity=source_identity, matrix_sha256=MATRIX,
                policy=policy, profile=profile,
                worker_bytes=worker_raw, ack_bytes=ack_raw, blobs=blobs,
            )
            verified = root / (name + ".verified")
            verified.mkdir(mode=0o700)
            guard._json(verified / custody.ATTESTATION, att)
            att_raw = (verified / custody.ATTESTATION).read_bytes()
            guard._json(root / (name + ".verify-complete.json"), {
                "schema": "sf308-verifier-parent-ack-v1",
                "name": name, "scope_confirmed_inactive": True,
                "verifier_revision": REV, "scope": scope, "nonce": nonce,
                "permit_sha256": verifier_hash,
                "attestation_sha256": hashlib.sha256(att_raw).hexdigest(),
            })
    ids = {
        name: {
            "worker_receipt_sha256": hashlib.sha256(
                (root / name / custody.RECEIPT).read_bytes(),
            ).hexdigest(),
            "parent_ack_sha256": hashlib.sha256(
                (root / (name + ".complete.json")).read_bytes(),
            ).hexdigest(),
            "source_replay_attestation_sha256": hashlib.sha256(
                (root / (name + ".verified") / custody.ATTESTATION).read_bytes(),
            ).hexdigest(),
            "verifier_parent_ack_sha256": hashlib.sha256(
                (root / (name + ".verify-complete.json")).read_bytes(),
            ).hexdigest(),
        }
        for name in disclosure.NAMES
    }
    window = _decode_canonical(
        (root / disclosure.NAMES[0] / "scenario-result.json").read_bytes(),
    )["manifest"]["session_and_window"]
    approval: dict[str, Any] = {
        "matrix_sha256": MATRIX,
        "disclosure_revision": REV,
        "review_accept_url": disclosure.REVIEW_ACCEPT,
        "review_evidence_sha256": disclosure.REVIEW_ACCEPT_BODY_SHA256,
        "set_identities": ids,
        "owner_decision": disclosure.OWNER_DECISION,
    }
    monkeypatch.setattr(disclosure, "APPROVED_HISTORICAL_REVISION", REV)
    monkeypatch.setattr(disclosure, "FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH",
                        source_identity)
    monkeypatch.setattr(disclosure, "SAVED_SOURCE_KIND", custody.FICTIONAL_KIND)
    monkeypatch.setattr(disclosure, "IS_START", _utc(window["is_start"]))
    monkeypatch.setattr(disclosure, "IS_END", _utc(window["oos_start"]))
    monkeypatch.setattr(disclosure, "OOS_END", _utc(window["measured_end"]))
    monkeypatch.setattr(disclosure, "_authority", lambda _revision: dict(approval))
    monkeypatch.setattr(disclosure, "evidence_path", lambda: root)
    parent = tmp_path / "output"
    parent.mkdir(mode=0o700)
    monkeypatch.setattr(disclosure, "report_path",
                        lambda: parent / "sf308-is-disclosure")
    return root, approval


def _economic_projection(report: dict[str, Any]) -> dict[str, object]:
    return {
        "classification": report["classification"],
        "scenario_sets": report["scenario_sets"],
        "assumption_sensitivity": report["assumption_sensitivity"],
    }


def test_real_main_four_canonical_v2_sets_and_frozen_nested_allowlist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root, approval = _fictional_saved_study(tmp_path, monkeypatch)
    assert disclosure.main() == 0
    assert json.loads(capsys.readouterr().out) == {
        "status": "PRIVATE_IS_RELEASE_RECORDED",
        "oos": "SEALED", "execution_valid": False,
    }
    final = disclosure.report_path()
    raw = (final / "report.json").read_bytes()
    report = json.loads(raw)
    assert set(report) == {
        "schema", "study_id", "attempt_id", "is_start_inclusive",
        "is_end_exclusive", "oos", "execution_valid", "t09b",
        "certainty", "economic_basis", "classification", "scenario_sets",
        "assumption_sensitivity", "provenance", "limitations",
    }
    expected_fields = {
        "policy", "profile", "actionable_d", "created_a", "blocked_b",
        "qualified_is_closed_q", "excluded_unresolved_x", "coverage_q_over_a",
        "gross_modeled_r_total", "gross_modeled_r_mean_per_q",
        "win_rate", "holding_duration_1m_buckets", "profit_factor_r",
        "maximum_cumulative_r_drawdown",
        "frequency_per_1000_expected_5m_decisions",
        "modeled_exit_reason_counts", "cutoff_lifecycle", "predeclared_screens",
    }
    assert len(report["scenario_sets"]) == 4
    assert set(report["scenario_sets"]) == set(disclosure.NAMES)
    for row in report["scenario_sets"].values():
        assert set(row) == expected_fields
        assert row["actionable_d"] == row["created_a"] + row["blocked_b"]
        assert row["created_a"] == (row["qualified_is_closed_q"]
                                    + row["excluded_unresolved_x"])
        # Independent flat-price fixture oracle: no momentum signal is actionable.
        assert row["actionable_d"] == 0
        assert row["created_a"] == 0
        assert row["blocked_b"] == 0
        assert row["qualified_is_closed_q"] == 0
        assert row["excluded_unresolved_x"] == 0
        assert row["gross_modeled_r_total"] == "0"
        assert row["gross_modeled_r_mean_per_q"] == {
            "status": "UNDEFINED", "value": None,
            "reason": "NO_CLOSED_TRADES",
        }
        assert row["coverage_q_over_a"]["status"] == "UNDEFINED"
        assert row["predeclared_screens"]["q_at_least_100"] is False
    assert set(report["assumption_sensitivity"]) == {
        "basis", "path_ohlc_minus_olhc_by_profile",
        "raw_reference_minus_adverse_by_path",
    }
    assert set(report["assumption_sensitivity"][
        "path_ohlc_minus_olhc_by_profile"
    ]) == set(PROFILES)
    assert set(report["assumption_sensitivity"][
        "raw_reference_minus_adverse_by_path"
    ]) == set(POLICIES)
    assert set(report["provenance"]) == {
        "strategy", "instrument", "source_provider",
        "source_generation", "source_dataset_sha256", "source_audit_sha256",
        "source_report_sha256", "source_five_minute_sha256",
        "matrix_sha256", "execution_revision", "verifier_revision",
        "disclosure_revision", "owner_decision", "metrics_decision",
        "review_accept_url", "review_evidence_sha256",
    }
    for row in report["scenario_sets"].values():
        assert set(row["predeclared_screens"]) == {
            "a_positive", "q_at_least_100", "four_x_at_most_a",
            "signed_positive_0_10_per_q", "signed_negative_0_10_per_q",
        }
        assert set(row["coverage_q_over_a"]) == {
            "status", "numerator", "denominator", "value", "reason",
        }
        assert set(row["cutoff_lifecycle"]) == {
            "CLOSED", "EXPIRED", "REJECTED",
            "right_censored_open", "right_censored_armed",
        }
        assert set(row["modeled_exit_reason_counts"]) <= {"STOP", "TARGET"}
        for metric in ("win_rate", "profit_factor_r", "gross_modeled_r_mean_per_q"):
            assert set(row[metric]) in ({"status", "value"}, {"status", "reason"},
                                        {"status", "value", "reason"})
        assert set(row["holding_duration_1m_buckets"]) in (
            {"status", "reason"},
            {"status", "minimum_1m_buckets", "maximum_1m_buckets",
             "average_1m_buckets"},
        )
    assert report["classification"] == "INCONCLUSIVE"
    assert report["oos"] == "SEALED"
    assert report["execution_valid"] is False
    assert report["provenance"]["matrix_sha256"] == MATRIX
    confidential = (
        "scenario-result.json", "actionable-decisions.json", "entry_price",
        "exit_bucket", "signal_interval_start", "gross_r_sorted",
        "holding_span_1m_buckets_sorted", "oos_observed",
    )
    assert not any(x in raw.decode("utf-8") for x in confidential)
    assert (final / "receipt.json").is_file()
    receipt = json.loads((final / "receipt.json").read_bytes())
    assert receipt["report_sha256"] == hashlib.sha256(raw).hexdigest()
    assert all(x.stat().st_mode & 0o777 == 0o600 for x in final.iterdir())
    # Actual original custody still matches the accepted fictional identities.
    for name, accepted in approval["set_identities"].items():
        assert hashlib.sha256(
            (root / name / custody.RECEIPT).read_bytes(),
        ).hexdigest() == accepted["worker_receipt_sha256"]
    assert disclosure.main() == 2  # no second release
    assert json.loads(capsys.readouterr().out)["status"] == "RELEASE_BLOCKED"


def test_real_main_rejects_forged_saved_byte_before_private_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root, _ = _fictional_saved_study(tmp_path, monkeypatch)
    target = root / disclosure.NAMES[0] / "scenario-result.json"
    target.write_bytes(target.read_bytes() + b"FORGED")
    assert disclosure.main() == 2
    assert json.loads(capsys.readouterr().out)["status"] == "RELEASE_BLOCKED"
    assert not disclosure.report_path().exists()


def test_same_is_different_oos_no_economic_information_flow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    primary = tmp_path / "primary"
    primary.mkdir(mode=0o700)
    _fictional_saved_study(primary, monkeypatch, altered_oos=False)
    assert disclosure.main() == 0
    first = json.loads((disclosure.report_path() / "report.json").read_bytes())
    assert json.loads(capsys.readouterr().out)["status"] == (
        "PRIVATE_IS_RELEASE_RECORDED"
    )
    alternative = tmp_path / "alternative"
    alternative.mkdir(mode=0o700)
    _fictional_saved_study(alternative, monkeypatch, altered_oos=True)
    assert disclosure.main() == 0
    second = json.loads((disclosure.report_path() / "report.json").read_bytes())
    assert json.loads(capsys.readouterr().out)["status"] == (
        "PRIVATE_IS_RELEASE_RECORDED"
    )
    assert _economic_projection(first) == _economic_projection(second)
    assert first["classification"] == second["classification"]
    assert first["oos"] == second["oos"] == "SEALED"
