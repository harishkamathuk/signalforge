"""SF-335 fictional-only Backtest Explorer model. No filesystem readers or historical adapters.

All numbers and events in this module are invented solely to test visualization.
An opportunity is joined by canonical completed-five-minute *decision* identity,
never by scenario-specific opportunity ID or nearest timestamp.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

IS_START = datetime(2025, 10, 31, tzinfo=UTC)
IS_END = datetime(2026, 7, 1, tzinfo=UTC)
DECISION_END = "2025-11-03T10:00:00Z"
DECISION_ID = "FICTIONAL-5M-20251103T100000Z"
SOURCE_ID = "SF335-FICTIONAL-OHLCV-V1"
SCENARIOS = (
    "OHLC / REFERENCE_RAW", "OLHC / REFERENCE_RAW",
    "OHLC / ADVERSE_RAW", "OLHC / ADVERSE_RAW",
)
STATES = frozenset({"CLOSED", "EXPIRED", "REJECTED", "ARMED", "OPEN", "BLOCKED"})
ACTIONS = frozenset({"ENTRY", "STOP", "TARGET", "INVALIDATION", "EXPIRY"})


class EvidenceError(ValueError):
    """Malformed or inconsistent *fictional* visualization evidence."""


@dataclass(frozen=True)
class Candle:
    at: str  # UTC minute opening timestamp
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


@dataclass(frozen=True)
class Event:
    at: str
    action: str
    price: Decimal | None
    reason: str


@dataclass(frozen=True)
class Lane:
    scenario: str
    decision_id: str
    decision_end: str
    membership: Literal["CREATED", "BLOCKED"]
    opportunity_id: str | None
    state: str
    entry: Decimal | None
    stop: Decimal | None
    target: Decimal | None
    events: tuple[Event, ...]
    explanation: str


def utc(text: str) -> datetime:
    try:
        instant = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (ValueError, TypeError) as exc:
        raise EvidenceError("INVALID_UTC_TIMESTAMP") from exc
    if instant.tzinfo is None or instant.utcoffset() != UTC.utcoffset(instant):
        raise EvidenceError("TIMESTAMP_NOT_UTC")
    return instant.astimezone(UTC)


def validate(candles: tuple[Candle, ...], lanes: tuple[Lane, ...]) -> None:
    """Validate the whole fixture before allowing anything to render.

    These guards apply to fictional input only; not an admission contract for
    authentic SF-308 evidence. OOS rows are rejected, not filtered after display.
    """
    if not candles or len(lanes) != 4 or tuple(item.scenario for item in lanes) != SCENARIOS:
        raise EvidenceError("MISSING_OR_DUPLICATE_SCENARIO")
    if any(item.decision_id != DECISION_ID or item.decision_end != DECISION_END for item in lanes):
        raise EvidenceError("UNVERIFIED_DECISION_JOIN")
    boundary = utc(DECISION_END)
    if not IS_START <= boundary < IS_END:
        raise EvidenceError("DECISION_OUTSIDE_IS")
    times = [utc(c.at) for c in candles]
    if times != sorted(set(times)) or any(not IS_START <= t < IS_END for t in times):
        raise EvidenceError("INVALID_CANDLE_CHRONOLOGY_OR_WINDOW")
    if any((t.second or t.microsecond) for t in times):
        raise EvidenceError("NON_MINUTE_CANDLE")
    for c in candles:
        if not all(x.is_finite() for x in (c.open, c.high, c.low, c.close, c.volume)):
            raise EvidenceError("NONFINITE_CANDLE")
        if (c.low > min(c.open, c.close) or c.high < max(c.open, c.close)
                or c.low > c.high or c.volume < 0):
            raise EvidenceError("INVALID_OHLCV")
    for lane in lanes:
        if lane.state not in STATES:
            raise EvidenceError("UNKNOWN_LIFECYCLE")
        if lane.membership == "BLOCKED":
            if (lane.opportunity_id is not None or lane.events or lane.state != "BLOCKED"
                    or any(v is not None for v in (lane.entry, lane.stop, lane.target))):
                raise EvidenceError("FABRICATED_BLOCKED_TRADE")
        else:
            if not lane.opportunity_id or lane.state == "BLOCKED":
                raise EvidenceError("INVALID_CREATED_MEMBERSHIP")
            if any(v is None or not v.is_finite() for v in (lane.entry, lane.stop, lane.target)):
                raise EvidenceError("MISSING_MODELED_LEVELS")
            stop_level = lane.stop
            entry_level = lane.entry
            target_level = lane.target
            if stop_level is None or entry_level is None or target_level is None:
                raise EvidenceError("MISSING_MODELED_LEVELS")
            if not stop_level < entry_level < target_level:
                raise EvidenceError("INVALID_FICTIONAL_LEVELS")
        previous = boundary
        terminal = []
        for event in lane.events:
            at = utc(event.at)
            if not boundary <= at < IS_END or at < previous:
                raise EvidenceError("EVENT_OUTSIDE_WINDOW_OR_ORDER")
            if event.action not in ACTIONS or not event.reason:
                raise EvidenceError("UNSUPPORTED_EVENT")
            if event.price is not None and not event.price.is_finite():
                raise EvidenceError("INVALID_EVENT_PRICE")
            if event.action in {"STOP", "TARGET", "INVALIDATION", "EXPIRY"}:
                terminal.append(event.action)
            previous = at
        if len(terminal) > 1:
            raise EvidenceError("CONTRADICTORY_TERMINAL_EVENTS")
        if lane.state == "CLOSED" and (
            len(terminal) != 1 or terminal[0] not in {"STOP", "TARGET"}
            or not any(e.action == "ENTRY" for e in lane.events)
        ):
            raise EvidenceError("INVALID_CLOSED_LIFECYCLE")
        if lane.state == "EXPIRED" and (
            terminal != ["EXPIRY"] or any(e.action == "ENTRY" for e in lane.events)
        ):
            raise EvidenceError("INVALID_EXPIRY")
        if lane.state == "BLOCKED" and terminal:
            raise EvidenceError("BLOCKED_HAS_EVENTS")


def fixture() -> tuple[tuple[Candle, ...], tuple[Lane, ...]]:
    """Single invented five-minute decision and explicitly scenario-conditioned outcomes.

    The 10:02 candle crosses both a stop and target. OHLC/OLHC ordering is
    *assumed*, not observed. ADVERSE lanes deliberately test blocked/expired.
    No indicator snapshot, actual fill, or historical candle is available.
    """
    D = Decimal
    candles = (
        Candle("2025-11-03T09:58:00Z", D("100"), D("101"), D("99"), D("100"), D("12")),
        Candle("2025-11-03T09:59:00Z", D("100"), D("102"), D("100"), D("101"), D("15")),
        Candle("2025-11-03T10:00:00Z", D("101"), D("102"), D("100"), D("101.5"), D("17")),
        Candle("2025-11-03T10:01:00Z", D("101.5"), D("103"), D("100.5"), D("102.5"), D("21")),
        Candle("2025-11-03T10:02:00Z", D("102.5"), D("106"), D("98"), D("103"), D("29")),
        Candle("2025-11-03T10:03:00Z", D("103"), D("104"), D("102"), D("103.5"), D("11")),
        Candle("2025-11-03T10:04:00Z", D("103.5"), D("104"), D("102"), D("103"), D("10")),
    )
    entry = Event(
        "2025-11-03T10:01:00Z", "ENTRY", D("102"),
        "Fictional modeled stop-entry crossing",
    )
    lanes = (
        Lane(SCENARIOS[0], DECISION_ID, DECISION_END, "CREATED", "fictional-ohlc-ref-1",
             "CLOSED", D("102"), D("99"), D("105"),
             (entry, Event("2025-11-03T10:02:00Z", "TARGET", D("105"),
                           "OHLC assumed high-before-low: target first")),
             ("Modeled target under the assumed OHLC path; the candle does not reveal "
              "actual intraminute ordering.")),
        Lane(SCENARIOS[1], DECISION_ID, DECISION_END, "CREATED", "fictional-olhc-ref-1",
             "CLOSED", D("102"), D("99"), D("105"),
             (entry, Event("2025-11-03T10:02:00Z", "STOP", D("99"),
                           "OLHC assumed low-before-high: stop first")),
             "Modeled stop under the assumed OLHC path; this is not an observed fill."),
        Lane(SCENARIOS[2], DECISION_ID, DECISION_END, "BLOCKED", None, "BLOCKED",
             None, None, None, (),
             ("Actionable fictional decision blocked by a pre-existing modeled active "
              "state; no new trade was created.")),
        Lane(SCENARIOS[3], DECISION_ID, DECISION_END, "CREATED", "fictional-olhc-adv-1",
             "EXPIRED", D("107"), D("104"), D("110"),
             (Event("2025-11-03T10:04:00Z", "EXPIRY", None,
                    "Fictional setup validity window ended without entry"),),
             "Modeled setup expired unfilled; no entry or exit fill exists."),
    )
    validate(candles, lanes)
    return candles, lanes
