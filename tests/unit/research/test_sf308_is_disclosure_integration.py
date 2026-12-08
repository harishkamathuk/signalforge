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


def _qualified_fictional_oos(
    monkeypatch: pytest.MonkeyPatch, *, altered_oos: bool,
) -> None:
    """Adapt accepted G5 qualified fixture: same IS, genuine OOS outcome changes.

    The synthetic actionable-decision oracle is confined to test setup,
    exactly as in accepted G5. Saved-byte validation, cohorts, economics,
    and private disclosure continue through their real implementations.
    """
    from datetime import timedelta
    from decimal import Decimal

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

    original_request = operator._request

    def fictional_request(kind: str, policy: str, profile: str,
                          revision: str, root: Path) -> object:
        request = original_request(kind, policy, profile, revision, root)
        assert kind == operator.FIXTURE_KIND
        source = request.source
        source_start = source.dataset.bars[0].interval.start
        base = source.dataset.bars[0]
        # Same accepted G5 synthetic grid: 250 warmup candles, 101 IS
        # completed 5m decisions and a separate 25m OOS segment.
        minutes, is_at, split_at = 1780, 1250, 1755
        bars = []
        for i in range(minutes):
            instant = source_start + timedelta(minutes=i)
            open_, high, low, close = (
                Decimal("100"), Decimal("100.05"),
                Decimal("99.95"), Decimal("100"),
            )
            if is_at <= i < split_at and i % 5 == 0:
                open_, high, low, close = (
                    Decimal("100.15"), Decimal("102"),
                    Decimal("100.05"), Decimal("100.2"),
                )
            elif i >= split_at and altered_oos:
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
            source=RawDiagnosticSource(dataset, source.source_diagnostic_id),
            is_start=source_start + timedelta(minutes=is_at),
            oos_start=source_start + timedelta(minutes=split_at),
            measured_end=end,
            resources=ScenarioResourcePolicy(
                "FINITE_FAIL_CLOSED", "1.0.0",
                2500, 3000, 3000, 15000, 1,
            ),
            synthetic_fixture_identity="synthetic-sf308-04-oracle-v1",
        )

    monkeypatch.setattr(operator, "_request", fictional_request)

    def fictional_action(
        self: BtcMomentumBaselineV0Strategy, context: object,
    ) -> BtcMomentumBaselineDecision:
        assert hasattr(context, "candle")
        candle = context.candle
        assert isinstance(candle, CompletedCandle)
        return BtcMomentumBaselineDecision(
            candle.instrument_id, candle.interval,
            True, True, ("qualified", "actionable"), None,
        )

    monkeypatch.setattr(
        BtcMomentumBaselineV0Strategy,
        "evaluate_completed_candle", fictional_action,
    )


def _fictional_saved_study(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *,
    altered_oos: bool = False,
    qualified_oos: bool = False,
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
    if qualified_oos:
        _qualified_fictional_oos(monkeypatch, altered_oos=altered_oos)
    elif altered_oos:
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
        "fresh_release_decision": (
            "https://github.com/harishkamathuk/signalforge/"
            "issues/308#issuecomment-9999999999"
        ),
        "fresh_release_body_sha256": "a" * 64,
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
        "schema", "science_admission_contract", "strict_reference",
        "study_id", "attempt_id",
        "is_start_inclusive",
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
        "admission_cor_decision", "fresh_release_decision",
        "fresh_release_body_sha256", "original_saved_schema",
        "original_saved_report_contract", "original_historical_admission",
        "new_scientific_admission",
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
    assert report["strict_reference"]["scope"] == "IS_ONLY"
    assert report["strict_reference"]["execution_eligibility_proven"] is False
    assert set(report["strict_reference"]["status_by_scenario"]) == set(disclosure.NAMES)
    assert report["provenance"]["original_saved_schema"] == disclosure.ORIGINAL_REPORT_SCHEMA
    assert report["provenance"]["new_scientific_admission"] == disclosure.ADMISSION_CONTRACT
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



@pytest.mark.parametrize("component", [
    "strict-reference.json", "source-quality.json",
    "scenario-result.json", "actionable-decisions.json",
])
def test_real_disclosure_caller_rejects_changed_authenticated_component(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], component: str,
) -> None:
    """No forged saved scientific input bypasses original detached T2 custody."""
    root, _ = _fictional_saved_study(tmp_path, monkeypatch)
    target = root / disclosure.NAMES[0] / component
    target.write_bytes(target.read_bytes() + b"FORGED")
    assert disclosure.main() == 2
    assert json.loads(capsys.readouterr().out) == {
        "status": "RELEASE_BLOCKED", "oos": "SEALED",
        "execution_valid": False,
    }
    assert not disclosure.report_path().exists()



def _cutoff_is_evidence(root: Path, name: str) -> dict[str, object]:
    """Independent saved-file read; do not substitute disclosure projection."""
    saved = _decode_canonical((root / name / "scenario-result.json").read_bytes())
    result = saved["result"]
    split = _utc(saved["manifest"]["session_and_window"]["oos_start"])
    events = []
    for row in result["outcomes"]:
        signal = _utc(row["signal_interval_end"])
        if signal > split:
            continue
        # An IS-origin outcome may terminate in OOS: its later lifecycle
        # cannot be used to change an IS-qualified closed-trade population.
        terminal = _utc(row["terminal_event_bucket"])
        if terminal >= split:
            events.append((
                row["signal_interval_end"], "CENSORED_AT_IS_CUTOFF",
            ))
        else:
            # Opportunity IDs bind whole-source provenance, including OOS
            # bytes. They are not IS decision, cohort or modeled economics.
            events.append({k: v for k, v in row.items()
                           if k != "opportunity_id"})
    return {
        "is_observed": result["is_observed"],
        "actionable_decisions": _decode_canonical(
            (root / name / "actionable-decisions.json").read_bytes(),
        )["actionable_5m_decision_ends"],
        "cutoff_visible_outcomes": events,
    }


def _modeled_oos_outcomes(
    root: Path, name: str,
) -> list[dict[str, object]]:
    """Read actual modeled OOS-origin outcomes, excluding hash-derived IDs."""
    saved = _decode_canonical((root / name / "scenario-result.json").read_bytes())
    split = _utc(saved["manifest"]["session_and_window"]["oos_start"])
    return [
        {k: v for k, v in row.items() if k != "opportunity_id"}
        for row in saved["result"]["outcomes"]
        if _utc(row["signal_interval_end"]) > split
    ]


def test_same_is_different_oos_no_economic_information_flow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F03-R1: non-vacuous OOS outcomes; exact IS-only release invariance."""
    reports: list[dict[str, Any]] = []
    originals: list[dict[str, dict[str, Any]]] = []
    cutoff: list[dict[str, dict[str, object]]] = []
    oos: list[dict[str, list[dict[str, object]]]] = []
    for suffix, different in (("baseline", False), ("variant", True)):
        with monkeypatch.context() as patch:
            path = tmp_path / suffix
            path.mkdir(mode=0o700)
            root, _ = _fictional_saved_study(
                path, patch, altered_oos=different, qualified_oos=True,
            )
            original: dict[str, dict[str, Any]] = {}
            cutoff_in_this_run: dict[str, dict[str, object]] = {}
            oos_in_this_run: dict[str, list[dict[str, object]]] = {}
            for name in disclosure.NAMES:
                saved = _decode_canonical(
                    (root / name / "scenario-result.json").read_bytes(),
                )
                original[name] = saved["result"]
                cutoff_in_this_run[name] = _cutoff_is_evidence(root, name)
                oos_in_this_run[name] = _modeled_oos_outcomes(root, name)
            assert disclosure.main() == 0
            assert json.loads(capsys.readouterr().out) == {
                "status": "PRIVATE_IS_RELEASE_RECORDED",
                "oos": "SEALED", "execution_valid": False,
            }
            final = disclosure.report_path()
            raw = (final / "report.json").read_bytes()
            report = json.loads(raw)
            assert report["oos"] == "SEALED"
            assert report["execution_valid"] is False
            assert set(report["scenario_sets"]) == set(disclosure.NAMES)
            assert set(report["assumption_sensitivity"]) == {
                "basis", "path_ohlc_minus_olhc_by_profile",
                "raw_reference_minus_adverse_by_path",
            }
            assert all(token not in raw.decode("utf-8") for token in (
                "oos_observed", "oos_outcomes", "entry_price",
                "signal_interval_start", "gross_r_sorted",
                "holding_span_1m_buckets_sorted",
            ))
            receipt = json.loads((final / "receipt.json").read_bytes())
            assert receipt["report_sha256"] == hashlib.sha256(raw).hexdigest()
            originals.append(original)
            cutoff.append(cutoff_in_this_run)
            oos.append(oos_in_this_run)
            reports.append(report)

    changed = []
    for name in disclosure.NAMES:
        if oos[0][name] != oos[1][name]:
            changed.append(name)
        assert cutoff[0][name] == cutoff[1][name]
    assert changed, "OOS perturbation must change modeled outcomes (not hashes)"
    assert all(originals[0][n]["is_observed"] == originals[1][n]["is_observed"]
               for n in disclosure.NAMES)
    assert _economic_projection(reports[0]) == _economic_projection(reports[1])
    assert reports[0]["classification"] == reports[1]["classification"]
    assert reports[0]["oos"] == reports[1]["oos"] == "SEALED"
