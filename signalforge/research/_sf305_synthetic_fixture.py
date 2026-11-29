"""Closed, deterministic SF-305 fictional OHLC stimuli for synthetic-only proof.

No file/path input, historical data adapter, imported strategy override or
source-kind conversion. All runs retain the approved registered BTC strategy.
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

FLAT = "SF296_FLAT_V1"
GAIN = "SF305_GAIN_V1"
LOSS = "SF305_LOSS_V1"
CASES = (FLAT, GAIN, LOSS)
IDENTITIES = {
    FLAT: "synthetic-sf296-flat-v1",
    GAIN: "synthetic-sf305-wave-gain-v1",
    LOSS: "synthetic-sf305-wave-loss-v1",
}


def synthetic_case(
    original: ScenarioResearchRequest, case: str,
) -> ScenarioResearchRequest:
    """Produce only hard-coded, versioned test data from a known flat fixture."""
    if case not in CASES:
        raise ValueError("UNREGISTERED_SYNTHETIC_CASE")
    if (
        original.synthetic_fixture_identity != IDENTITIES[FLAT]
        or original.source.source_diagnostic_id != "synthetic-sf296"
        or original.source.execution_valid
    ):
        raise ValueError("NOT_ORIGINAL_SYNTHETIC_BASE")
    if case == FLAT:
        return original

    dataset = original.source.dataset
    exemplar = dataset.bars[0]
    start = dataset.manifest.effective_grid.coverage[0].start
    minute_count = 4450
    end = start + timedelta(minutes=minute_count)
    close = Decimal("100")
    bars = []
    negative = case == LOSS
    for i in range(minute_count):
        phase = i // 5 % 16
        move = Decimal("0.17") if phase < 8 else Decimal("-0.10")
        if phase == 3:
            move = Decimal("0.20")
        elif phase == 4:
            move = Decimal("0.14")
        if negative and phase == 3:
            step = (
                Decimal("0.18"), Decimal("0.15"), Decimal("-0.55"),
                Decimal("0.20"), Decimal("0.22"),
            )[i % 5]
        else:
            step = move / 5
        following = close + step
        at = start + timedelta(minutes=i)
        bars.append(replace(
            exemplar,
            interval=CandleInterval(at, at + timedelta(minutes=1)),
            open=Price(close), close=Price(following),
            high=Price(max(close, following) + Decimal("0.001")),
            low=Price(min(close, following) - Decimal("0.001")),
            provider_timestamp_raw=at.isoformat(),
            provider_timestamp_interpreted=at,
        ))
        close = following
    manifest = replace(
        dataset.manifest,
        requested_end=end, returned_end=end,
        grid=HistoricalBarGrid(
            "scenario-synthetic", "1",
            (CandleInterval(start, end),),
        ),
        raw_row_count=minute_count,
        canonical_row_count=minute_count,
    )
    source = RawDiagnosticSource(
        HistoricalBarDataset(manifest, tuple(bars)), IDENTITIES[case],
    )
    return replace(
        original,
        source=source,
        synthetic_fixture_identity=IDENTITIES[case],
        oos_start=start + timedelta(minutes=4250),
        measured_end=end,
        resources=replace(
            original.resources,
            max_bars=4000,
            max_events=6000,
            max_outcomes=2500,
            max_trace_records=12000,
        ),
    )
