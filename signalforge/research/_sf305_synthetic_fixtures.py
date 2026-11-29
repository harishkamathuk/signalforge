"""Closed, versioned fictional OHLC cases for SF-305 synthetic-only proof.

No file, URL, provider, historical source or unversioned external input is read.
The original guarded flat fixture is preserved without modification.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from signalforge.domain.money import Price
from signalforge.domain.time import CandleInterval
from signalforge.research.btc_raw_diagnostic_input import RawDiagnosticSource
from signalforge.research.historical_bars import HistoricalBarDataset
from signalforge.research.historical_grid import HistoricalBarGrid
from signalforge.research.scenario_execution import ScenarioResearchRequest

CASE_VERSION = "sf305-synthetic-fixture-case-v1"
FLAT = "flat-v1"
GAIN = "gain-v1"
LOSS = "loss-v1"
CASES = (FLAT, GAIN, LOSS)
IDENTITIES = {
    FLAT: ("synthetic-sf296", "synthetic-sf296-flat-v1"),
    GAIN: ("synthetic-sf305-gain-v1", "synthetic-sf305-gain-v1"),
    LOSS: ("synthetic-sf305-loss-v1", "synthetic-sf305-loss-v1"),
}


def select_case(
    baseline: ScenarioResearchRequest, case: str,
) -> ScenarioResearchRequest:
    """Select fixed artificial bars; retain frozen RAW, strategy and scenario."""
    if case not in CASES or type(case) is not str:
        raise ValueError("UNKNOWN_SYNTHETIC_CASE")
    if (
        baseline.synthetic_fixture_identity != IDENTITIES[FLAT][1]
        or baseline.source.source_diagnostic_id != IDENTITIES[FLAT][0]
        or baseline.source.execution_valid
    ):
        raise ValueError("NOT_ORIGINAL_SYNTHETIC_BASE")
    if case == FLAT:
        return baseline
    ds = baseline.source.dataset
    first = ds.manifest.effective_grid.coverage[0].start
    original = ds.bars[0]
    minute_count = 5650
    end = first + timedelta(minutes=minute_count)
    close = Decimal("100")
    bars = []
    for i in range(minute_count):
        phase = (i // 5) % 16
        move = Decimal("0.17") if phase < 8 else Decimal("-0.10")
        if phase == 3:
            move = Decimal("0.20")
        elif phase == 4:
            move = Decimal("0.14")
        if case == LOSS and phase == 3:
            step = (
                Decimal("0.18"), Decimal("0.15"), Decimal("-0.55"),
                Decimal("0.20"), Decimal("0.22"),
            )[i % 5]
        else:
            step = move / Decimal(5)
        after = close + step
        at = first + timedelta(minutes=i)
        bars.append(replace(
            original,
            interval=CandleInterval(at, at + timedelta(minutes=1)),
            open=Price(close), close=Price(after),
            high=Price(max(close, after) + Decimal("0.001")),
            low=Price(min(close, after) - Decimal("0.001")),
            provider_timestamp_raw=at.isoformat(),
            provider_timestamp_interpreted=at,
        ))
        close = after
    manifest = replace(
        ds.manifest,
        requested_end=end,
        returned_end=end,
        grid=HistoricalBarGrid(
            "scenario-synthetic", "1", (CandleInterval(first, end),),
        ),
        raw_row_count=minute_count,
        canonical_row_count=minute_count,
    )
    name = f"synthetic-sf305-{case}"
    return replace(
        baseline,
        source=RawDiagnosticSource(
            HistoricalBarDataset(manifest, tuple(bars)), name,
        ),
        synthetic_fixture_identity=name,
        oos_start=first + timedelta(minutes=5450),
        measured_end=end,
        resources=replace(
            baseline.resources,
            max_bars=5000,
            max_events=8000,
            max_outcomes=4000,
            max_trace_records=16000,
        ),
    )
