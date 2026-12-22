"""Population-only context; representative validation is deliberately unchanged."""

from datetime import timedelta

from pydantic import model_validator

from signalforge.explorer.contracts import (
    IS_END,
    IS_START,
    AdapterUnavailable,
    AuthenticView,
    Created,
    Lanes,
    minute,
)
from signalforge.explorer.scope import utc

MINUTE = timedelta(minutes=1)
ASSURANCE = {
    "contract": "sf367-population-v1",
    "adoption": "PROPOSED",
    "verification": "FICTIONAL_INTEGRATED_REVIEW_ONLY",
    "oos_economic_consistency": "NOT_VERIFIED",
    "full_window_r_reconciliation": "NOT_VERIFIED",
    "oos": "SEALED",
    "execution_valid": False,
}
WIRE_SCHEMA = "sf-research-chart-population-v1"
# Separate closed and expressly non-operative authentic proposal. Approval for
# implementation does not establish original producer applicability or bulk rights.
AUTHENTIC_ASSURANCE = {
    "contract": "sf367-authentic-population-v1",
    "adoption": "PROPOSED",
    "verification": "AUTHENTIC_POPULATION_NOT_VERIFIED",
    "oos_economic_consistency": "NOT_VERIFIED",
    "full_window_r_reconciliation": "NOT_VERIFIED",
    "oos": "SEALED",
    "execution_valid": False,
}


def population_assurance(classification: str) -> dict[str, object]:
    if classification == "FICTIONAL":
        return ASSURANCE
    if classification == "AUTHENTIC":
        return AUTHENTIC_ASSURANCE
    raise AdapterUnavailable()



def context(decision: str, lanes: Lanes) -> tuple[str, str, int]:
    """Derive the exact common half-open window from validated recorded lifecycle.

    Expiry-boundary interpretation requires source/producer verification before
    constructing these lanes. This structural function supplies no such authority.
    Raises fixed denial for missing, contradictory or out-of-contract evidence.
    """
    at = minute(decision)
    left, right = at - 5 * MINUTE, at + MINUTE
    if at.minute % 5:
        raise AdapterUnavailable()
    for paths in (lanes.REFERENCE_RAW, lanes.ADVERSE_RAW):
        for lane in (paths.BTC_OHLC_PATH_V1, paths.BTC_OLHC_PATH_V1):
            if not isinstance(lane, Created):
                continue
            terminal = utc(lane.terminal_event_bucket)
            valid = utc(lane.valid_until_boundary)
            cutoff = utc(lane.strategy_cutoff_boundary) if lane.strategy_cutoff_boundary else None
            if valid != at + 5 * MINUTE or terminal < at:
                raise AdapterUnavailable()
            if lane.entry_bucket is not None:
                entry = minute(lane.entry_bucket)
                if not at <= entry < valid or cutoff is not None and entry >= cutoff:
                    raise AdapterUnavailable()
            elif lane.reason == "VALIDITY_WINDOW_END":
                if terminal != valid or cutoff is not None and cutoff < valid:
                    raise AdapterUnavailable()
            elif terminal >= valid or cutoff is not None and terminal >= cutoff:
                raise AdapterUnavailable()
            # A completed-minute expiry is an exclusive boundary. Filled exits
            # and invalidations are opening buckets and require their candle.
            end = terminal if lane.reason == "VALIDITY_WINDOW_END" else terminal + MINUTE
            right = max(right, end)
    count = (right - left) // MINUTE
    if not IS_START <= left < at < right <= IS_END or not 6 <= count <= 120:
        raise AdapterUnavailable()
    return left.isoformat(), right.isoformat(), count


class PopulationView(AuthenticView):
    """Fictional review artifact with population-specific coverage validation."""

    @model_validator(mode="after")
    def check_context(self) -> "PopulationView":
        """Override only population coverage; keep all lane/value shape validators."""
        start, end, count = context(self.decision.signal_interval_end, self.lanes)
        if (
            self.decision.signal_interval_start != start
            or len(self.candles) != count
            or self.candles[0].bucket_start != start
            or utc(self.candles[-1].bucket_start) + MINUTE != utc(end)
        ):
            raise AdapterUnavailable()
        previous = utc(start) - MINUTE
        for candle in self.candles:
            at = minute(candle.bucket_start)
            if at - previous != MINUTE or (candle.volume is None) != (
                self.units.volume_unit == "UNAVAILABLE"
            ):
                raise AdapterUnavailable()
            previous = at
        return self
