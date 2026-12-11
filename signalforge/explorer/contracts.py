"""Strict, source-independent wire contract for a single admitted IS decision."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

IS_START = datetime(2025, 10, 31, tzinfo=UTC)
IS_END = datetime(2026, 7, 1, tzinfo=UTC)
MAX_VIEW_BYTES = 256 * 1024
DecimalString = Annotated[str, StringConstraints(
    max_length=84, pattern=r"^-?[0-9]+(?:\.[0-9]+)?$",
)]
Minute = Annotated[str, StringConstraints(
    pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:00\+00:00$",
)]


class AdapterUnavailable(ValueError):
    """Fixed external denial without source information."""

    def __init__(self) -> None:
        super().__init__("SF335_EVIDENCE_UNAVAILABLE")


def _exact_bool(value: object) -> object:
    if type(value) is not bool:
        raise AdapterUnavailable()
    return value


StrictTrue = Annotated[Literal[True], BeforeValidator(_exact_bool)]
StrictFalse = Annotated[Literal[False], BeforeValidator(_exact_bool)]


class StrictModel(BaseModel):
    """Reject unknown or coerced fields at the presentation boundary."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Saved(StrictModel):
    """An explicitly disclosed saved decimal."""

    status: Literal["SAVED"]
    value: DecimalString


class Unavailable(StrictModel):
    """A value not persisted or supported by the source."""

    status: Literal["UNAVAILABLE"]
    reason_code: Literal["NOT_PERSISTED", "UNSUPPORTED"]


class Withheld(StrictModel):
    """A value outside the approved disclosure."""

    status: Literal["WITHHELD"]
    reason_code: Literal["NOT_APPROVED", "BOUNDARY_CENSORED"]


class NotApplicable(StrictModel):
    """A value that does not exist for this lifecycle."""

    status: Literal["NOT_APPLICABLE"]
    reason_code: Literal["NO_FILL", "NOT_CREATED"]


Value = Annotated[Saved | Unavailable | Withheld | NotApplicable, Field(discriminator="status")]


def minute(value: str) -> datetime:
    """Require an exact UTC minute in the supported chart window."""
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise AdapterUnavailable() from None
    if (parsed.utcoffset() != timedelta(0) or parsed.isoformat() != value
            or not IS_START <= parsed < IS_END
            or parsed.second or parsed.microsecond):
        raise AdapterUnavailable()
    return parsed


class Candle(StrictModel):
    """An admitted source minute; null volume is not zero volume."""

    bucket_start: Minute
    open: DecimalString
    high: DecimalString
    low: DecimalString
    close: DecimalString
    volume: Annotated[int, Field(ge=0, le=9007199254740991)] | None

    @model_validator(mode="after")
    def check_prices(self) -> "Candle":
        """Reject contradictory OHLC observations."""
        low, high = Decimal(self.low), Decimal(self.high)
        if not 0 < low <= min(Decimal(self.open), Decimal(self.close)):
            raise AdapterUnavailable()
        if high < max(Decimal(self.open), Decimal(self.close)):
            raise AdapterUnavailable()
        return self


class Decision(StrictModel):
    """Only persisted decision timing is represented."""

    signal_interval_start: Minute
    signal_interval_end: Minute
    raw_trigger: Unavailable
    signal_stop: Unavailable
    indicators: Unavailable
    exact_trace: Unavailable


class Units(StrictModel):
    """Explicit source price and volume interpretation."""

    price_unit: Literal["USD", "SOURCE_QUOTE_UNITS", "UNAVAILABLE"]
    price_basis: Literal["RAW_TRADED_SOURCE"]
    volume_unit: Literal["CONTRACT_COUNT", "UNAVAILABLE"]


class Blocked(StrictModel):
    """No second opportunity was created."""

    membership: Literal["BLOCKED"]
    state: Literal["BLOCKED"]
    reason: Literal["ACTIVE_SETUP_BLOCKED"]
    blocking_state: Literal["ARMED", "OPEN"]


class Created(StrictModel):
    """Saved terminal lifecycle with independently masked economics."""

    membership: Literal["CREATED"]
    state: Literal["CLOSED", "EXPIRED"]
    reason: Literal["STOP", "TARGET", "PRE_ENTRY_INVALIDATION", "VALIDITY_WINDOW_END"]
    terminal_event_bucket: Minute
    valid_until_boundary: Minute
    strategy_cutoff_boundary: Minute | None
    entry_bucket: Minute | None
    exit_bucket: Minute | None
    entry_price: Value
    modeled_stop_price: Value
    modeled_target_price: Value
    exit_price: Value
    r: Value

    @model_validator(mode="after")
    def check_lifecycle(self) -> "Created":
        """Do not reinterpret unfilled or opening-gap outcomes."""
        economics = (self.entry_price, self.modeled_stop_price,
                     self.modeled_target_price, self.exit_price, self.r)
        if self.state == "EXPIRED":
            if (self.reason not in ("PRE_ENTRY_INVALIDATION", "VALIDITY_WINDOW_END")
                    or self.entry_bucket is not None or self.exit_bucket is not None
                    or any(not isinstance(v, (NotApplicable, Withheld))
                           or (isinstance(v, NotApplicable) and v.reason_code != "NO_FILL")
                           for v in (self.entry_price, self.modeled_target_price,
                                     self.exit_price, self.r))
                    or isinstance(self.modeled_stop_price, NotApplicable)):
                raise AdapterUnavailable()
        else:
            if (self.reason not in ("STOP", "TARGET") or self.entry_bucket is None
                    or self.exit_bucket != self.terminal_event_bucket
                    or self.entry_bucket > self.terminal_event_bucket
                    or any(isinstance(v, NotApplicable) for v in economics)):
                raise AdapterUnavailable()
        for price in economics[:4]:
            if isinstance(price, Saved) and Decimal(price.value) <= 0:
                raise AdapterUnavailable()
        return self


Lane = Annotated[Created | Blocked, Field(discriminator="membership")]


class Paths(StrictModel):
    """Exactly the two registered modeled price paths."""

    BTC_OHLC_PATH_V1: Lane
    BTC_OLHC_PATH_V1: Lane


class Lanes(StrictModel):
    """Exactly the two registered RAW profiles."""

    REFERENCE_RAW: Paths
    ADVERSE_RAW: Paths


class AuthenticView(StrictModel):
    """Allowlisted presentation only, never an authority or scientific proof."""

    schema_id: Literal["signalforge-explorer-authentic-is-v1"] = Field(alias="schema")
    provenance: Literal["AUTHENTIC_SAVED_IS"]
    view_id: Literal["APPROVED_SINGLE_DECISION"]
    certainty: Literal["SCENARIO_CONDITIONED"]
    execution_valid: StrictFalse
    window: Literal["IS"]
    decision: Decision
    units: Units
    candles: Annotated[list[Candle], Field(min_length=6, max_length=120)]
    lanes: Lanes

    @model_validator(mode="after")
    def check_context(self) -> "AuthenticView":
        """Require complete contained chart context and known event buckets."""
        start = minute(self.decision.signal_interval_start)
        end = minute(self.decision.signal_interval_end)
        if end - start != timedelta(minutes=5) or end.minute % 5:
            raise AdapterUnavailable()
        times = [minute(c.bucket_start) for c in self.candles]
        if any(b - a != timedelta(minutes=1) for a, b in zip(times, times[1:], strict=False)):
            raise AdapterUnavailable()
        if start not in times or end not in times:
            raise AdapterUnavailable()
        for candle in self.candles:
            if (candle.volume is None) != (self.units.volume_unit == "UNAVAILABLE"):
                raise AdapterUnavailable()
        for paths in (self.lanes.REFERENCE_RAW, self.lanes.ADVERSE_RAW):
            for lane in (paths.BTC_OHLC_PATH_V1, paths.BTC_OLHC_PATH_V1):
                if isinstance(lane, Created):
                    valid = minute(lane.valid_until_boundary)
                    cutoff = (minute(lane.strategy_cutoff_boundary)
                              if lane.strategy_cutoff_boundary is not None else None)
                    terminal = minute(lane.terminal_event_bucket)
                    # Frozen BTC arm_intent: precisely the next five minutes.
                    if (valid != end + timedelta(minutes=5) or valid not in times
                            or (cutoff is not None and cutoff not in times)):
                        raise AdapterUnavailable()
                    if lane.entry_bucket is not None:
                        entry = minute(lane.entry_bucket)
                        if not end <= entry < valid or (cutoff is not None and entry >= cutoff):
                            raise AdapterUnavailable()
                    elif lane.reason == "VALIDITY_WINDOW_END":
                        # The final minute closes before validity expiry. A
                        # strictly earlier cutoff would have ended ARMED first;
                        # an equal cutoff does not displace completed-candle expiry.
                        if terminal != valid or (cutoff is not None and cutoff < valid):
                            raise AdapterUnavailable()
                    elif lane.reason == "PRE_ENTRY_INVALIDATION":
                        if terminal >= valid or (cutoff is not None and terminal >= cutoff):
                            raise AdapterUnavailable()
                    for bucket in (lane.entry_bucket, lane.exit_bucket, lane.terminal_event_bucket):
                        if bucket is not None and not (
                            end <= minute(bucket) and minute(bucket) in times
                        ):
                            raise AdapterUnavailable()
        return self

    def wire_bytes(self) -> bytes:
        """Serialize only the validated presentation, never original records."""
        result = self.model_dump_json(by_alias=True).encode("utf-8")
        if len(result) > MAX_VIEW_BYTES:
            raise AdapterUnavailable()
        return result
