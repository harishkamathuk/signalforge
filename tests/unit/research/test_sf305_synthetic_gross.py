"""SF-305 synthetic-only paired gross-R implementation and safety tests.

The handcrafted cutoff oracles are independent unit-level economic checks;
mocked-systemd composition is not a real guarded-host operational proof.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import sf296_guarded_v2 as guard
from scripts import sf305_synthetic_gross as cli
from signalforge.research import _sf305_synthetic_gross as sf

START = datetime(2026, 11, 1, 10, 0, tzinfo=UTC)
SPLIT = START + timedelta(hours=5)


def _hand_record(index: int, r: str = "0.25") -> dict[str, object]:
    signal = START + timedelta(minutes=5 * (index + 1))
    entry = signal + timedelta(minutes=1)
    exit_at = entry + timedelta(minutes=1)
    return {
        "signal_interval_end": signal.isoformat(),
        "terminal_event_bucket": exit_at.isoformat(),
        "entry_bucket": entry.isoformat(),
        "exit_bucket": exit_at.isoformat(),
        "state": "CLOSED",
        "reason": "TARGET" if not r.startswith("-") else "STOP",
        "r": r,
        "holding_span_1m_buckets": 1,
    }


def _cutoff_fixture(
    count: int, r: str = "0.25", *,
    unresolved: int = 0, blocked: int = 0,
) -> dict[str, object]:
    rows = [_hand_record(i, r) for i in range(count)]
    for i in range(unresolved):
        signal = SPLIT - timedelta(minutes=5 * (unresolved - i))
        entry = signal + timedelta(minutes=1)
        # Synthetic hand-oracle final OOS terminal is deliberately ignored.
        rows.append({
            "signal_interval_end": signal.isoformat(),
            "terminal_event_bucket": (SPLIT + timedelta(minutes=i)).isoformat(),
            "entry_bucket": entry.isoformat(),
            "exit_bucket": (SPLIT + timedelta(minutes=i)).isoformat(),
            "state": "CLOSED",
            "reason": "TARGET",
            "r": "10",
            "holding_span_1m_buckets": 1,
        })
    return {
        "manifest": {
            "session_and_window": {
                "is_start": START.isoformat(), "oos_start": SPLIT.isoformat(),
            },
            "fills": {"profile_id": "REFERENCE_RAW"},
        },
        "result": {
            "is_observed": 60,
            "outcomes": rows,
            "blocked_decisions": [
                {"interval_end": (START + timedelta(minutes=5 * (i + 1))).isoformat()}
                for i in range(blocked)
            ],
        },
    }


def _hand_cutoff(monkeypatch, fixture: dict[str, object]) -> dict[str, object]:
    monkeypatch.setattr(sf, "verify_v2_structure", lambda *a, **kw: "COMPLETE")
    monkeypatch.setattr(sf, "_decode_canonical", lambda *_: fixture)
    row, _ = sf._cutoff(b"synthetic", b"source", b"strict")
    return row


@pytest.mark.parametrize("r,expected", [
    ("0.25", "POSITIVE_CONDITIONAL_SCREEN"),
    ("0.249", "INCONCLUSIVE"),
    ("-0.5", "NEGATIVE_CONDITIONAL_SCREEN"),
])
def test_independent_30_closed_and_mean_boundaries(monkeypatch, r, expected):
    row = _hand_cutoff(monkeypatch, _cutoff_fixture(30, r))
    assert row["population"]["A"] == 30
    assert row["population"]["T"] == 30
    assert row["population"]["C"] == 30
    assert row["gross_r"]["average_r_expectancy"] == {
        "status": "DEFINED", "value": r,
    }
    assert sf._classify([row, row]) == expected


def test_cutoff_ignores_eventual_oos_closed_and_terminal_at_split(monkeypatch):
    fixture = _cutoff_fixture(30, "0.25", unresolved=10, blocked=10)
    row = _hand_cutoff(monkeypatch, fixture)
    pop = row["population"]
    assert (pop["A"], pop["B"], pop["T"], pop["C"]) == (40, 10, 50, 30)
    assert pop["U_open"] == 10 and pop["U_armed"] == 0
    assert pop["unresolved_fraction"] == {"status": "DEFINED", "value": "0.25"}
    assert pop["blocked_fraction"] == {"status": "DEFINED", "value": "0.2"}
    assert sf._classify([row, row]) == "POSITIVE_CONDITIONAL_SCREEN"
    # No future outcome P&L, terminal status or signal IDs appear in the row.
    assert "10" not in json.dumps(row["gross_r"]["average_r_expectancy"])
    # A terminal exactly at the split must be censored, never IS-contained.
    fixture["result"]["outcomes"][-1]["terminal_event_bucket"] = SPLIT.isoformat()
    row2 = _hand_cutoff(monkeypatch, fixture)
    assert row2["population"] == pop
    assert row2["gross_r"] == row["gross_r"]


def test_blocked_boundary_and_empty_undefined(monkeypatch):
    good = _hand_cutoff(monkeypatch, _cutoff_fixture(30, "0.25", blocked=10))
    assert good["population"]["blocked_fraction"]["value"] == "0.25"
    assert sf._classify([good, good]) == "POSITIVE_CONDITIONAL_SCREEN"
    over = _hand_cutoff(monkeypatch, _cutoff_fixture(30, "0.25", blocked=11))
    assert sf._classify([good, over]) == "INCONCLUSIVE"
    zero = _hand_cutoff(monkeypatch, _cutoff_fixture(0))
    assert zero["gross_r"]["average_r_expectancy"] == {
        "status": "UNDEFINED", "reason": "NO_CLOSED_TRADES", "value": None,
    }
    assert zero["population"]["blocked_fraction"]["status"] == "UNDEFINED"
    assert sf._classify([zero, zero]) == "INCONCLUSIVE"


def test_both_raw_required_and_discordant_screens(monkeypatch):
    ref = _hand_cutoff(monkeypatch, _cutoff_fixture(30, "0.5"))
    adv = _hand_cutoff(monkeypatch, _cutoff_fixture(30, "-0.5"))
    assert sf._classify([ref, adv]) == "MIXED"
    with pytest.raises(sf.SyntheticBlocked):
        sf._classify([ref])


def test_missing_science_never_yields_partial_gross(monkeypatch):
    def not_qualified(*args, **kwargs):
        return "WITHHELD"
    monkeypatch.setattr(sf, "verify_v2_structure", not_qualified)
    monkeypatch.setattr(sf, "_decode_canonical", lambda *_: _cutoff_fixture(30))
    with pytest.raises(sf.ScienceUnqualified):
        sf._cutoff(b"result", b"source", b"strict")


def test_public_denial_on_authentication_and_unqualified_sources(
    monkeypatch, tmp_path: Path,
):
    tmp_path.chmod(0o700)
    monkeypatch.setattr(sf.os, "geteuid", lambda: tmp_path.stat().st_uid + 1)
    assert sf.safe_report(tmp_path) == sf.DENIAL
    assert sf.owner_status(tmp_path) == sf.DENIAL
    monkeypatch.setattr(sf.os, "geteuid", lambda: tmp_path.stat().st_uid)
    monkeypatch.setattr(sf, "project_paired", lambda *a: (_ for _ in ()).throw(
        sf.ScienceUnqualified("INTERNAL_PRIVATE_REASON"),
    ))
    assert sf.owner_status(tmp_path) == {
        "contract": sf.STATUS_CONTRACT, "status": "SCIENCE_UNQUALIFIED",
    }
    assert sf.safe_report(tmp_path) == sf.DENIAL


def test_cli_no_external_source_or_recipient_and_generic_denial(capsys):
    assert cli.main(["--run-paired", "--root", "/not-real", "--source", "/protected"]) == 1
    assert json.loads(capsys.readouterr().out) == sf.DENIAL
    assert cli.main(["--report", "--root", "/not-real", "--recipient", "owner"]) == 1
    assert json.loads(capsys.readouterr().out) == sf.DENIAL


def test_paired_real_saved_bytes_with_mocked_systemd_only(
    monkeypatch, tmp_path: Path,
):
    """Real frozen runner, two producers, original v2 and parent+worker T2.

    This mocks only systemd cgroup launching; no claim of actual guarded host
    execution is made by this CI test.
    """
    tmp_path.chmod(0o700)
    monkeypatch.setattr(guard, "_checkout", lambda: "synthetic-sf305-test-revision")
    monkeypatch.setattr(guard, "_limits", lambda: None)
    monkeypatch.setattr(guard, "_command", lambda *a: ["mock-synthetic-scope"])
    monkeypatch.setattr(guard, "_stop", lambda *_: True)

    def simulate_worker(command, **_kwargs):
        assert command == ["mock-synthetic-scope"]
        marker = json.loads((tmp_path / guard.MARKER).read_bytes())
        guard._worker(tmp_path, marker["profile"], marker["attempt"])
        return SimpleNamespace(returncode=0)

    with monkeypatch.context() as context:
        context.setattr(guard.subprocess, "run", simulate_worker)
        report = sf.run_paired(tmp_path)
    assert report["status"] == "IS_ONLY_QUALIFIED"
    assert report["classification"] == "INCONCLUSIVE"
    assert [p["profile_id"] for p in report["profiles"]] == list(guard.PROFILES)
    assert report["oos"] == "SEALED"
    assert "adjusted_r" not in json.dumps(report)
    assert "funding_events" not in json.dumps(report)
    for profile in guard.PROFILES:
        name = guard._name(profile, 1)
        assert (tmp_path / name / guard.WORKER_RECEIPT).exists()
        assert (tmp_path / (name + ".complete.json")).exists()
        assert guard._verify_set(tmp_path, name) == "COMPLETE"
    assert sf.project_paired(tmp_path) == report
    assert sf.owner_status(tmp_path)["status"] == "COMPLETE"

    # A one-byte corrupt saved source, without changing T2 receipt, denies all
    # economics despite the other RAW profile being intact.
    path = tmp_path / guard._name(guard.PROFILES[1], 1) / guard.FILES[0]
    path.write_bytes(path.read_bytes() + b" ")
    assert sf.safe_report(tmp_path) == sf.DENIAL
    assert sf.owner_status(tmp_path)["status"] == "DENIED"
    assert not (tmp_path / guard.MARKER).exists()


def _frozen_strategy_wave_request(
    profile: str, revision: str, original, *, negative: bool,
):
    """Independent fictional 1m OHLC stimulus, never an injected strategy.

    Exact unchanged BTC strategy/RAW/scenario engine and independent producers
    execute after this test-only source creation; no guarded API/schema change.
    """
    from dataclasses import replace
    from decimal import Decimal

    from signalforge.domain.money import Price
    from signalforge.domain.time import CandleInterval
    from signalforge.research.btc_raw_diagnostic_input import RawDiagnosticSource
    from signalforge.research.historical_bars import HistoricalBarDataset
    from signalforge.research.historical_grid import HistoricalBarGrid

    request = original(profile, revision)
    dataset = request.source.dataset
    original = dataset.bars[0]
    start = dataset.manifest.effective_grid.coverage[0].start
    minute_count = 4450
    end = start + timedelta(minutes=minute_count)
    close = Decimal("100")
    bars = []
    for i in range(minute_count):
        # Eight bullish then eight bearish 5m candles, with a modest net drift.
        # This stimulates the actual EMA/RSI/ADX gates, not a mock signal.
        phase = i // 5 % 16
        move = Decimal("0.17") if phase < 8 else Decimal("-0.10")
        if phase == 3:
            # Keep the next completed signal outside frozen RSI upper bound;
            # a second signal here would manufacture a blocked-rate failure.
            move = Decimal("0.20")
        elif phase == 4:
            # Retain exact net cycle drift and positive-trend indicator basis.
            move = Decimal("0.14")
        if negative and phase == 3:
            # Enter before a later 1m stop in the same 5m candle: the
            # independent strict runner can observe the causal minute order.
            step = tuple(map(Decimal, ("0.18", "0.15", "-0.55", "0.20", "0.22")))[i % 5]
        else:
            step = move / 5
        next_close = close + step
        at = start + timedelta(minutes=i)
        bars.append(replace(
            original, interval=CandleInterval(at, at + timedelta(minutes=1)),
            open=Price(close), close=Price(next_close),
            high=Price(max(close, next_close) + Decimal("0.001")),
            low=Price(min(close, next_close) - Decimal("0.001")),
            provider_timestamp_raw=at.isoformat(),
            provider_timestamp_interpreted=at,
        ))
        close = next_close
    manifest = replace(
        dataset.manifest,
        requested_end=end, returned_end=end,
        grid=HistoricalBarGrid(
            "scenario-synthetic", "1", (CandleInterval(start, end),),
        ),
        raw_row_count=minute_count, canonical_row_count=minute_count,
    )
    fixture = ("synthetic-sf305-wave-loss-v1" if negative
               else "synthetic-sf305-wave-gain-v1")
    source = RawDiagnosticSource(HistoricalBarDataset(manifest, tuple(bars)), fixture)
    return replace(
        request, source=source, synthetic_fixture_identity=fixture,
        oos_start=start + timedelta(minutes=4250), measured_end=end,
        resources=replace(
            request.resources, max_bars=4000, max_events=6000,
            max_outcomes=2500, max_trace_records=12000,
        ),
    )


@pytest.mark.parametrize(("negative", "expected"), [
    (False, "POSITIVE_CONDITIONAL_SCREEN"),
    (True, "NEGATIVE_CONDITIONAL_SCREEN"),
])
def test_frozen_btc_strategy_wave_through_actual_parent_worker_producers(
    monkeypatch, tmp_path: Path, negative: bool, expected: str,
):
    """True frozen strategy; only OS scope and synthetic source are test doubles.

    Synthetic hand-authored OHLC, never historical SF-088/SF-095 admission.
    CI does not establish an actual Linux cgroup-host run.
    """
    tmp_path.chmod(0o700)
    original = guard._fixture_and_request
    monkeypatch.setattr(
        guard, "_fixture_and_request",
        lambda profile, revision: _frozen_strategy_wave_request(
            profile, revision, original, negative=negative,
        ),
    )
    monkeypatch.setattr(guard, "_checkout", lambda: "synthetic-sf305-wave-revision")
    monkeypatch.setattr(guard, "_limits", lambda: None)
    monkeypatch.setattr(guard, "_command", lambda *args: ["mock-synthetic-scope"])
    monkeypatch.setattr(guard, "_stop", lambda *_: True)

    def simulate_worker(command, **_kwargs):
        assert command == ["mock-synthetic-scope"]
        marker = json.loads((tmp_path / guard.MARKER).read_bytes())
        guard._worker(tmp_path, marker["profile"], marker["attempt"])
        return SimpleNamespace(returncode=0)

    with monkeypatch.context() as context:
        context.setattr(guard.subprocess, "run", simulate_worker)
        report = sf.run_paired(tmp_path)
    rows = report["profiles"]
    assert [x["profile_id"] for x in rows] == list(guard.PROFILES)
    counts = [x["population"]["C"] for x in rows]
    assert min(counts) >= 30, (
        "Synthetic frozen-strategy stimulus did not prove 30 IS closes: "
        + repr([(x["profile_id"], x["population"],
                 x["gross_r"]["average_r_expectancy"]) for x in rows])
    )
    assert report["classification"] == expected, (
        "Unexpected synthetic gross classification: " + repr([
            (x["profile_id"], x["population"], x["gross_r"]["average_r_expectancy"])
            for x in rows
        ])
    )
    assert report["oos"] == "SEALED"
    assert all(guard._verify_set(tmp_path, guard._name(p, 1)) == "COMPLETE"
               for p in guard.PROFILES)


def _oos_variant_request(profile: str, revision: str, original, *, upward: bool):
    """Change only fictional postcutoff 1m OHLC; source/strict stay independent."""
    from dataclasses import replace
    from decimal import Decimal

    from signalforge.domain.money import Price
    from signalforge.research.btc_raw_diagnostic_input import RawDiagnosticSource
    from signalforge.research.historical_bars import HistoricalBarDataset

    request = original(profile, revision)
    delta = Decimal("0.003") if upward else Decimal("-0.003")
    start = request.oos_start
    bars = []
    for original_bar in request.source.dataset.bars:
        if original_bar.interval.start < start:
            bars.append(original_bar)
            continue
        minute = int(
            (original_bar.interval.start - start) / timedelta(minutes=1)
        )
        opened = Decimal("100") + delta * minute
        closed = opened + delta
        bars.append(replace(
            original_bar, open=Price(opened), close=Price(closed),
            high=Price(max(opened, closed) + Decimal("0.05")),
            low=Price(min(opened, closed) - Decimal("0.05")),
        ))
    ds = request.source.dataset
    fixture = "synthetic-sf305-oos-up-v1" if upward else "synthetic-sf305-oos-down-v1"
    source = RawDiagnosticSource(HistoricalBarDataset(ds.manifest, tuple(bars)), fixture)
    return replace(
        request, source=source, synthetic_fixture_identity=fixture,
    )


def test_same_is_different_admissible_oos_has_identical_actual_path_research(
    monkeypatch, tmp_path: Path,
):
    """Two genuine guarded-parent/producer/v2/T2 paths, mocked OS scope only."""
    original = guard._fixture_and_request
    reports = []
    source_sha = []
    for upward in (True, False):
        root = tmp_path / ("up" if upward else "down")
        root.mkdir(mode=0o700)
        with monkeypatch.context() as patch:
            patch.setattr(guard, "_checkout", lambda: "synthetic-sf305-oos-pair-revision")
            patch.setattr(guard, "_limits", lambda: None)
            patch.setattr(guard, "_command", lambda *args: ["mock-synthetic-scope"])
            patch.setattr(guard, "_stop", lambda *_: True)
            patch.setattr(
                guard, "_fixture_and_request",
                lambda profile, revision, upward=upward: _oos_variant_request(
                    profile, revision, original, upward=upward,
                ),
            )

            def simulate_worker(command, *, root=root, **_kwargs):
                assert command == ["mock-synthetic-scope"]
                marker = json.loads((root / guard.MARKER).read_bytes())
                guard._worker(root, marker["profile"], marker["attempt"])
                return SimpleNamespace(returncode=0)

            patch.setattr(guard.subprocess, "run", simulate_worker)
            reports.append(sf.run_paired(root))
            source_sha.append(
                (root / guard._name("REFERENCE_RAW", 1)
                 / "scenario-result.json").read_bytes()
            )
    # The canonical full-run bytes differ; the permitted IS report does not.
    assert source_sha[0] != source_sha[1]
    assert reports[0] == reports[1]
    assert reports[0]["oos"] == "SEALED"
    assert "adjusted_r" not in json.dumps(reports[0])


def test_closed_versioned_selector_rejects_untrusted_source_cases():
    """Do not infer source admission from an arbitrary case string or path."""
    import pytest

    for case in ("flat-v1", "gain-v1", "loss-v1"):
        request = guard._selected_request(
            "REFERENCE_RAW", "synthetic-review-revision", case,
        )
        binding = guard._source_binding(request)
        assert binding["source_digest"] == request.source.dataset.content_hash
        assert binding["fixture_identity"] == request.synthetic_fixture_identity
        assert request.source.execution_valid is False
        assert "SYNTHETIC_TEST_ONLY" in request.source.dataset.manifest.limitations
    for case in ("", "source.json", "../protected", "SF088_HISTORICAL", "gain-v2"):
        with pytest.raises(guard.OperatorBlocked):
            guard._selected_request("REFERENCE_RAW", "revision", case)


def test_fixed_case_identity_and_receipt_binding_fail_closed(
    monkeypatch, tmp_path: Path,
):
    """Parent/worker real saved evidence and T2, with mocked OS scope only."""
    tmp_path.chmod(0o700)
    monkeypatch.setattr(guard, "_checkout", lambda: "synthetic-case-binding-revision")
    monkeypatch.setattr(guard, "_limits", lambda: None)
    monkeypatch.setattr(guard, "_command", lambda *args: ["mock-scope"])
    monkeypatch.setattr(guard, "_stop", lambda *_: True)

    def worker(command, **_kwargs):
        assert command == ["mock-scope"]
        marker = json.loads((tmp_path / guard.MARKER).read_bytes())
        guard._worker(
            tmp_path, marker["profile"], marker["attempt"], marker["case"],
        )
        return SimpleNamespace(returncode=0)

    with monkeypatch.context() as context:
        context.setattr(guard.subprocess, "run", worker)
        assert guard._parent(tmp_path, "REFERENCE_RAW", 1, "flat-v1") == "COMPLETE"
    name = guard._name("REFERENCE_RAW", 1)
    ack_path = tmp_path / (name + ".complete.json")
    ack = json.loads(ack_path.read_bytes())
    assert ack["case"] == "flat-v1"
    assert ack["case_version"] == "sf305-synthetic-fixture-case-v1"
    assert ack["source_binding"]["fixture_identity"] == "synthetic-sf296-flat-v1"
    assert guard._verify_set(tmp_path, name) == "COMPLETE"
    assert sf.safe_report(tmp_path) == sf.DENIAL  # second RAW profile absent

    # Replacing only owner-settable ack case is detected before any economics.
    ack["case"] = "loss-v1"
    ack_path.write_text(json.dumps(ack) + "\n", encoding="utf-8")
    with pytest.raises(guard.OperatorBlocked):
        guard._verify_set(tmp_path, name)
    assert sf.safe_report(tmp_path) == sf.DENIAL


@pytest.mark.parametrize("fault", ["case", "case_version", "source_digest"])
def test_guarded_worker_rejects_tampered_case_or_source_binding(
    monkeypatch, tmp_path: Path, fault: str,
):
    """Verify child rejects changed marker before producing an economic report."""
    tmp_path.chmod(0o700)
    monkeypatch.setattr(guard, "_checkout", lambda: "synthetic-binding-test-revision")
    monkeypatch.setattr(guard, "_limits", lambda: None)
    monkeypatch.setattr(guard, "_command", lambda *args: ["mock-scope"])
    monkeypatch.setattr(guard, "_stop", lambda *_: True)

    def tamper_and_launch(command, **_kwargs):
        assert command == ["mock-scope"]
        marker_path = tmp_path / guard.MARKER
        marker = json.loads(marker_path.read_bytes())
        if fault == "source_digest":
            marker["source_binding"]["source_digest"] = "0" * 64
        elif fault == "case_version":
            marker["case_version"] = "unapproved-version"
        else:
            marker["case"] = "loss-v1"
        marker_path.write_text(
            json.dumps(marker, sort_keys=True) + "\n", encoding="utf-8",
        )
        with pytest.raises(guard.OperatorBlocked):
            guard._worker(tmp_path, "REFERENCE_RAW", 1, "flat-v1")
        return SimpleNamespace(returncode=1)

    with monkeypatch.context() as context:
        context.setattr(guard.subprocess, "run", tamper_and_launch)
        with pytest.raises(guard.OperatorBlocked):
            guard._parent(tmp_path, "REFERENCE_RAW", 1, "flat-v1")

    name = guard._name("REFERENCE_RAW", 1)
    assert not (tmp_path / name).exists()
    assert not (tmp_path / (name + ".complete.json")).exists()
    assert sf.safe_report(tmp_path) == sf.DENIAL


def test_verify_rejects_explicit_case_parameter_instead_of_ignoring_it(
    tmp_path: Path, capsys,
):
    """Verification discovers authenticated case from T2, not caller assertions."""
    tmp_path.chmod(0o700)
    status = guard.main([
        "--verify", "--root", str(tmp_path),
        "--profile", "REFERENCE_RAW", "--attempt", "1",
        "--case", "loss-v1",
    ])
    assert status == 1
    assert json.loads(capsys.readouterr().out) == guard._status("VALIDATION_BLOCKED")
