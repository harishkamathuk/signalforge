"""SF367 selective IS candle projector; never reinterpret an existing v1 selection.

The caller establishes exact source/study/qualification authority before passing a
closed binding. This module cannot authorise original research source access.
"""

from __future__ import annotations

import hashlib
import json
import mmap
import re
import resource
import signal
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import partial
from typing import Literal

from signalforge.explorer.contracts import (
    IS_END as IS_END,
)
from signalforge.explorer.contracts import (
    IS_START as IS_START,
)
from signalforge.explorer.contracts import (
    AdapterUnavailable,
    Candle,
)
from signalforge.explorer.diagnostics import AdmissionAbort, Category, OperationalFailure
from signalforge.explorer.private_io import ReadBudget, TrustedLocalReadMeter

_SCHEMA = "sf367-boundary-is-source-admission-v1"
_VERSION = "sf367-selective-json-v1"
_NUMBER = re.compile(rb"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
_DECIMAL = re.compile(rb"[0-9]+(?:\.[0-9]+)?\Z")
_FIELDS = frozenset({"time", "open", "high", "low", "close", "volume"})
_WHITESPACE = b" \t\r\n"


def _digest(payload: object) -> str:
    """Canonical SHA-256 of approved structured fields, without parent economics."""
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=True, allow_nan=False).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class BoundaryBinding:
    """Private independently established pins; constructing this is not authority."""

    schema: Literal["sf367-boundary-is-source-admission-v1"]
    study_identity_sha256: str
    qualification_sha256: str
    authority_sha256: str
    evidence_manifest_sha256: str
    independent_audit_sha256: str
    diagnostic_sha256: str
    parent_raw_sha256: str
    chunk_identity: str
    chunk_start: datetime
    chunk_end: datetime
    size_policy: Literal["PINNED_HISTORICAL", "OBSERVED_RESOURCE_ONLY"]
    parent_historical_size: int | None = None

    def validate(self) -> None:
        """Fail closed on an incomplete or contradictory binding."""
        pins = (
            self.study_identity_sha256, self.qualification_sha256,
            self.authority_sha256, self.evidence_manifest_sha256,
            self.independent_audit_sha256, self.diagnostic_sha256,
            self.parent_raw_sha256,
        )
        if (self.schema != _SCHEMA
                or any(not isinstance(v, str) or re.fullmatch(r"[0-9a-f]{64}", v) is None
                       for v in pins)
                or not self.chunk_identity or len(self.chunk_identity) > 256
                or self.size_policy not in ("PINNED_HISTORICAL", "OBSERVED_RESOURCE_ONLY")
                or self.chunk_start.tzinfo is None or self.chunk_end.tzinfo is None
                or self.chunk_start.utcoffset() != timedelta(0)
                or self.chunk_end.utcoffset() != timedelta(0)
                or self.chunk_start.second or self.chunk_end.second
                or self.chunk_start.microsecond or self.chunk_end.microsecond
                or not self.chunk_start < self.chunk_end
                or ((self.size_policy == "PINNED_HISTORICAL")
                    != (type(self.parent_historical_size) is int
                        and self.parent_historical_size > 0))):
            raise AdapterUnavailable()


@dataclass(frozen=True)
class BoundaryProjection:
    """Validated IS-only candles and separate private ancestry identity."""

    candles: tuple[Candle, ...]
    is_semantic_sha256: str
    private_lineage_sha256: str
    observed_resource_bytes: int



def _advance_utf8(raw: bytes | mmap.mmap, offset: int) -> int:
    """Validate UTF-8 bytes without decoding OOS economic text."""
    lead = raw[offset]
    bounds: tuple[tuple[int, int], ...]
    if 0xC2 <= lead <= 0xDF:
        bounds = ((0x80, 0xBF),)
    elif lead == 0xE0:
        bounds = ((0xA0, 0xBF), (0x80, 0xBF))
    elif 0xE1 <= lead <= 0xEC or 0xEE <= lead <= 0xEF:
        bounds = ((0x80, 0xBF),) * 2
    elif lead == 0xED:
        bounds = ((0x80, 0x9F), (0x80, 0xBF))
    elif lead == 0xF0:
        bounds = ((0x90, 0xBF), (0x80, 0xBF), (0x80, 0xBF))
    elif 0xF1 <= lead <= 0xF3:
        bounds = ((0x80, 0xBF),) * 3
    elif lead == 0xF4:
        bounds = ((0x80, 0x8F), (0x80, 0xBF), (0x80, 0xBF))
    else:
        raise AdapterUnavailable()
    for step, (low, high) in enumerate(bounds, 1):
        if offset + step >= len(raw) or not low <= raw[offset + step] <= high:
            raise AdapterUnavailable()
    return offset + len(bounds) + 1


class _Scanner:
    """Finite JSON scalar scanner; excludes all economic object deserialisation."""

    def __init__(self, raw: bytes | mmap.mmap, *, max_token: int, max_records: int) -> None:
        self.raw = raw
        self.at = 0
        self.max_token = max_token
        self.max_records = max_records

    def whitespace(self) -> None:
        start = self.at
        while self.at < len(self.raw) and self.raw[self.at] in _WHITESPACE:
            self.at += 1
            if isinstance(self.raw, mmap.mmap) and self.at - start > self.max_token:
                raise AdapterUnavailable()

    def consume(self, expected: int) -> None:
        self.whitespace()
        if self.at >= len(self.raw) or self.raw[self.at] != expected:
            raise AdapterUnavailable()
        self.at += 1

    def scalar(self) -> tuple[int, int]:
        """Validate one scalar token structurally, retaining opaque byte offsets."""
        self.whitespace()
        start = self.at
        if start == len(self.raw):
            raise AdapterUnavailable()
        token = self.raw[start]
        if token == 34:
            self.at += 1
            while self.at < len(self.raw):
                if self.at - start > self.max_token:
                    raise AdapterUnavailable()
                char = self.raw[self.at]
                if char == 34:
                    self.at += 1
                    break
                if char == 92:
                    self.at += 1
                    if self.at >= len(self.raw):
                        raise AdapterUnavailable()
                    escape = self.raw[self.at]
                    if escape == 117:
                        for n in range(1, 5):
                            if (self.at + n >= len(self.raw)
                                    or self.raw[self.at + n]
                                    not in b"0123456789abcdefABCDEF"):
                                raise AdapterUnavailable()
                        self.at += 4
                    elif escape not in b'"\\/bfnrt':
                        raise AdapterUnavailable()
                elif char < 32:
                    raise AdapterUnavailable()
                elif char >= 128:
                    self.at = _advance_utf8(self.raw, self.at)
                    continue
                self.at += 1
            else:
                raise AdapterUnavailable()
        elif token in b"-0123456789":
            # Preserve the legacy byte-parser path; the new finite scan is
            # confined to the trusted LOCAL sealed-parent mapping.
            if isinstance(self.raw, mmap.mmap):
                match = _NUMBER.match(
                    self.raw, start, min(len(self.raw), start + self.max_token + 1),
                )
            else:
                match = _NUMBER.match(self.raw, start)
            if match is None:
                raise AdapterUnavailable()
            self.at = match.end()
        else:
            length = next((len(v) for v in (b"true", b"false", b"null")
                           if self.raw[start:start + len(v)] == v), None)
            if length is None:
                raise AdapterUnavailable()
            self.at += length
        if self.at - start > self.max_token:
            raise AdapterUnavailable()
        return start, self.at

    def key(self) -> str:
        start, end = self.scalar()
        if self.raw[start] != 34:
            raise AdapterUnavailable()
        try:
            name = json.loads(self.raw[start:end].decode("utf-8"))
        except (ValueError, UnicodeError):
            raise AdapterUnavailable() from None
        if type(name) is not str or len(name) > 128:
            raise AdapterUnavailable()
        return name

    def members(self, allowed: frozenset[str], callback: Callable[[str], None]) -> None:
        self.consume(123)
        seen: set[str] = set()
        self.whitespace()
        if self.at < len(self.raw) and self.raw[self.at] == 125:
            self.at += 1
            return
        while True:
            name = self.key()
            if name not in allowed or name in seen:
                raise AdapterUnavailable()
            seen.add(name)
            self.consume(58)
            callback(name)
            self.whitespace()
            if self.at == len(self.raw):
                raise AdapterUnavailable()
            delimiter = self.raw[self.at]
            self.at += 1
            if delimiter == 125:
                return
            if delimiter != 44:
                raise AdapterUnavailable()

    def field(self, target: dict[str, tuple[int, int]], name: str) -> None:
        """Capture one field without loop-state closure."""
        span = self.scalar()
        if name != "time" and self.raw[span[0]] not in b'"-0123456789':
            raise AdapterUnavailable()
        target[name] = span

    def rows(self, callback: Callable[[dict[str, tuple[int, int]]], None]) -> None:
        self.consume(91)
        self.whitespace()
        if self.at < len(self.raw) and self.raw[self.at] == 93:
            self.at += 1
            return
        count = 0
        while True:
            count += 1
            if count > self.max_records:
                raise AdapterUnavailable()
            fields: dict[str, tuple[int, int]] = {}
            self.members(_FIELDS, partial(self.field, fields))
            if fields.keys() != _FIELDS:
                raise AdapterUnavailable()
            callback(fields)
            self.whitespace()
            if self.at == len(self.raw):
                raise AdapterUnavailable()
            delimiter = self.raw[self.at]
            self.at += 1
            if delimiter == 93:
                return
            if delimiter != 44:
                raise AdapterUnavailable()


def _decode_is(
    raw: bytes | mmap.mmap, span: tuple[int, int], *, volume: bool,
) -> tuple[Decimal, str]:
    """Only permitted IS economic fields reach numeric conversion."""
    token = raw[span[0]:span[1]]
    if token.startswith(b'"'):
        try:
            value = json.loads(token.decode("utf-8"))
        except (ValueError, UnicodeError):
            raise AdapterUnavailable() from None
        if type(value) is not str:
            raise AdapterUnavailable()
        source = value.encode("ascii", errors="strict")
    else:
        source = token
        value = source.decode("ascii", errors="strict")
    # The original source parser accepts quoted fixed-point Decimal strings,
    # including leading zeros. JSON numeric grammar applies to bare numbers;
    # preserve already accepted fixed-point source lexemes exactly.
    quoted_fixed = token.startswith(b'"') and _DECIMAL.fullmatch(source) is not None
    if len(source) > 84 or (not quoted_fixed and _NUMBER.fullmatch(source) is None):
        raise AdapterUnavailable()
    try:
        decimal = Decimal(value)
    except (ValueError, InvalidOperation):
        raise AdapterUnavailable() from None
    if not decimal.is_finite():
        raise AdapterUnavailable()
    # Scientific notation is admitted only after an exact Decimal conversion and
    # a bounded fixed-point normalisation; never construct an oversized string.
    exponent = decimal.as_tuple().exponent
    if not isinstance(exponent, int):
        raise AdapterUnavailable()
    if decimal.is_zero():
        if decimal.is_signed():
            raise AdapterUnavailable()
        fixed = value if quoted_fixed else "0"
    elif abs(exponent) > 84:
        raise AdapterUnavailable()
    else:
        try:
            fixed = value if quoted_fixed else format(decimal, "f")
        except (ValueError, InvalidOperation, OverflowError):
            raise AdapterUnavailable() from None
    if (len(fixed) > 84
            or _DECIMAL.fullmatch(fixed.encode("ascii", errors="strict")) is None):
        raise AdapterUnavailable()
    if (volume and (decimal != decimal.to_integral_value()
                    or decimal > 9007199254740991)):
        raise AdapterUnavailable()
    return decimal, fixed


def project_boundary_parent(
    raw: bytes | mmap.mmap, binding: BoundaryBinding, *,
    observed_resource_bytes: int,
    allow_volume: bool,
    authority_check: Callable[[], None],
    resource_check: Callable[[], None] | None = None,
    on_economic_decode: Callable[[str], None] | None = None,
    on_snapshot_verified: Callable[[int], None] | None = None,
    on_structure_complete: Callable[[int], None] | None = None,
    max_token_bytes: int = 1024,
    max_records: int = 200_000,
) -> BoundaryProjection:
    """Validate pinned bytes and project only the complete original IS intersection.

    The caller supplies the approved resource policy: legacy admission retains
    fixed budgets; the authorised representative LOCAL route uses OS-managed
    mapped-parent admission. Neither policy confers source/qualification authority.
    The authority callback runs at admission checkpoints; an optional separate
    resource callback handles per-record work. Without it, retain the existing
    callback at every record.
    """
    try:
        binding.validate()
        if (type(raw) not in (bytes, mmap.mmap) or type(observed_resource_bytes) is not int
                or observed_resource_bytes != len(raw)
                or not 0 < len(raw)
                or (type(raw) is bytes and len(raw) > 512 * 1024**2)
                or not 1 <= max_token_bytes <= 1024
                or not 1 <= max_records <= 200_000
                or type(allow_volume) is not bool):
            raise AdapterUnavailable()
        authority_check()
        check_work = authority_check if resource_check is None else resource_check
        if hashlib.sha256(raw).hexdigest() != binding.parent_raw_sha256:
            raise AdapterUnavailable()
        if on_snapshot_verified is not None:
            on_snapshot_verified(len(raw))
        if (binding.size_policy == "PINNED_HISTORICAL"
                and len(raw) != binding.parent_historical_size):
            raise AdapterUnavailable()
        left = max(binding.chunk_start, IS_START)
        right = min(binding.chunk_end, IS_END)
        if (left >= right or (right - left) % timedelta(minutes=1)
                or (binding.chunk_end - binding.chunk_start) % timedelta(minutes=1)):
            raise AdapterUnavailable()
        parent_count = (binding.chunk_end - binding.chunk_start) // timedelta(minutes=1)
        is_count = (right - left) // timedelta(minutes=1)
        if not 0 < is_count <= parent_count <= max_records:
            raise AdapterUnavailable()
        seen: set[int] = set()
        selected_fields: dict[int, dict[str, tuple[int, int]]] = {}
        scanner = _Scanner(raw, max_token=max_token_bytes, max_records=max_records)

        def candle(fields: dict[str, tuple[int, int]]) -> None:
            check_work()
            a, b = fields["time"]
            token = raw[a:b]
            if (not token.isascii() or not token.isdigit()
                    or len(token) > 12 or token.startswith(b"0")):
                raise AdapterUnavailable()
            at = int(token)
            if (at % 60 or at in seen
                    or not int(binding.chunk_start.timestamp()) <= at
                    < int(binding.chunk_end.timestamp())):
                raise AdapterUnavailable()
            seen.add(at)
            if not int(left.timestamp()) <= at < int(right.timestamp()):
                return
            selected_fields[at] = fields

        fields_seen: set[str] = set()

        def top(key: str) -> None:
            fields_seen.add(key)
            if key == "success":
                a, b = scanner.scalar()
                if raw[a:b] != b"true":
                    raise AdapterUnavailable()
            else:
                scanner.rows(candle)

        scanner.members(frozenset({"success", "result"}), top)
        scanner.whitespace()
        if scanner.at != len(raw) or fields_seen != {"success", "result"}:
            raise AdapterUnavailable()
        # Unique aligned timestamps within the interval plus cardinality prove completeness.
        if len(seen) != parent_count or len(selected_fields) != is_count:
            raise AdapterUnavailable()
        if on_structure_complete is not None:
            on_structure_complete(len(raw))
        # No selected economic fields are decoded before all structural and
        # timestamp-completeness checks have succeeded.
        # Recheck scientific authority after structural classification and before
        # any economic conversion; per-record resource checks remain inexpensive.
        authority_check()
        selected: dict[int, Candle] = {}
        for at, fields in sorted(selected_fields.items()):
            check_work()
            values: dict[str, Decimal] = {}
            lexemes: dict[str, str] = {}
            for field in ("open", "high", "low", "close", "volume"):
                if on_economic_decode is not None:
                    on_economic_decode(field)
                values[field], lexemes[field] = _decode_is(
                    raw, fields[field], volume=field == "volume")
            if (not 0 < values["low"] <= min(values["open"], values["close"])
                    or values["high"] < max(values["open"], values["close"])
                    or values["volume"] < 0):
                raise AdapterUnavailable()
            selected[at] = Candle(
                bucket_start=datetime.fromtimestamp(at, UTC).isoformat(),
                open=lexemes["open"], high=lexemes["high"],
                low=lexemes["low"], close=lexemes["close"],
                volume=int(values["volume"]) if allow_volume else None,
            )
        candles = tuple(selected[t] for t in sorted(selected))
        semantic = _digest([{**c.model_dump(), "time": t}
                            for t, c in zip(sorted(selected), candles, strict=True)])
        lineage = _digest({
            "schema": _SCHEMA, "projector": _VERSION,
            "study": binding.study_identity_sha256,
            "qualification": binding.qualification_sha256,
            "authority": binding.authority_sha256,
            "manifest": binding.evidence_manifest_sha256,
            "audit": binding.independent_audit_sha256,
            "diagnostic": binding.diagnostic_sha256,
            "parent": binding.parent_raw_sha256,
            "chunk": binding.chunk_identity,
            "chunk_start": binding.chunk_start.isoformat(),
            "chunk_end": binding.chunk_end.isoformat(),
            "left": left.isoformat(), "right": right.isoformat(),
            "size_policy": binding.size_policy,
            "historical_size": binding.parent_historical_size,
            "is_semantic": semantic, "complete": True,
        })
        authority_check()
        return BoundaryProjection(candles, semantic, lineage, observed_resource_bytes)
    except OperationalFailure:
        raise
    except MemoryError:
        raise OperationalFailure(Category.RESOURCE_EXHAUSTED) from None
    except Exception:
        raise AdapterUnavailable() from None


_active_budget: ReadBudget | TrustedLocalReadMeter | None = None


@contextmanager
def boundary_resources(
    budget: ReadBudget, *, wall_seconds: int = 600, cpu_seconds: int = 600,
    address_bytes: int = 4 * 1024**3,
) -> Iterator[Callable[[], None]]:
    """One dedicated LOCAL main-thread admission scope, shared across all parents.

    Reuse the existing admission signal and read-budget conventions. No nested
    timers or concurrent work are permitted in this process-wide scope.
    """
    global _active_budget
    if (_active_budget is not None
            or threading.current_thread() is not threading.main_thread()
            or threading.active_count() != 1
            or signal.getitimer(signal.ITIMER_REAL) != (0.0, 0.0)
            or not 0 < wall_seconds <= 600 or not 0 < cpu_seconds <= 600
            or not 0 < address_bytes <= 4 * 1024**3
            or not 0 < budget.remaining_bytes <= 2 * 1024**3
            or not 0 < budget.max_component_bytes <= 512 * 1024**2
            or not 0 < budget.remaining_reads <= 200_000):
        raise AdapterUnavailable()
    old_as = resource.getrlimit(resource.RLIMIT_AS)
    old_cpu = resource.getrlimit(resource.RLIMIT_CPU)
    old_handlers = {sig: signal.getsignal(sig) for sig in (signal.SIGALRM, signal.SIGXCPU)}
    wall_start, cpu_start = time.monotonic(), time.process_time()

    def check() -> None:
        if time.monotonic() - wall_start >= wall_seconds:
            raise AdmissionAbort(Category.ADMISSION_TIMEOUT)
        if time.process_time() - cpu_start >= cpu_seconds:
            raise AdmissionAbort(Category.RESOURCE_EXHAUSTED)

    def interrupt(signum: int, frame: object) -> None:
        raise AdmissionAbort(Category.ADMISSION_TIMEOUT if signum == signal.SIGALRM
                             else Category.RESOURCE_EXHAUSTED)

    def tighter(old: int, requested: int) -> int:
        return requested if old == resource.RLIM_INFINITY else min(old, requested)

    try:
        resource.setrlimit(resource.RLIMIT_AS, (tighter(old_as[0], address_bytes), old_as[1]))
        cpu_limit = int(cpu_start) + cpu_seconds + 1
        resource.setrlimit(resource.RLIMIT_CPU, (tighter(old_cpu[0], cpu_limit), old_cpu[1]))
        for sig in old_handlers:
            signal.signal(sig, interrupt)
        signal.setitimer(signal.ITIMER_REAL, wall_seconds)
        check()
        _active_budget = budget
        yield check
        check()
    except AdmissionAbort as exc:
        raise OperationalFailure(exc.category) from None
    except MemoryError:
        raise OperationalFailure(Category.RESOURCE_EXHAUSTED) from None
    finally:
        _active_budget = None
        signal.setitimer(signal.ITIMER_REAL, 0)
        resource.setrlimit(resource.RLIMIT_AS, old_as)
        resource.setrlimit(resource.RLIMIT_CPU, old_cpu)
        for sig, handler in old_handlers.items():
            signal.signal(sig, handler)

@contextmanager
def trusted_local_resources(
    meter: TrustedLocalReadMeter, *,
    on_exit: Callable[[], None] | None = None,
) -> Iterator[Callable[[], None]]:
    """Owner-approved SF367 only: OS-governed resource use, Ctrl-C cancellation.

    Legacy RLIMIT, signal timers and ReadBudget are unchanged. No concurrent
    admission is permitted in the trusted LOCAL process.
    """
    global _active_budget
    if (type(meter) is not TrustedLocalReadMeter
            or _active_budget is not None
            or threading.current_thread() is not threading.main_thread()
            or threading.active_count() != 1
            or signal.getitimer(signal.ITIMER_REAL) != (0.0, 0.0)):
        raise AdapterUnavailable()

    def check() -> None:
        # Python signal dispatch interrupts the parser at its existing checkpoints.
        return None

    _active_budget = meter
    try:
        yield check
    except KeyboardInterrupt:
        raise OperationalFailure(Category.INTERRUPTED) from None
    except MemoryError:
        raise OperationalFailure(Category.RESOURCE_EXHAUSTED) from None
    finally:
        _active_budget = None
        if on_exit is not None:
            try:
                on_exit()
            except (OSError, ValueError):
                pass  # Never mask the primary fail-closed admission outcome.


def admit_boundary_parent(
    reader: object, relative_path: str, binding: BoundaryBinding, *,
    allow_volume: bool, authority_check: Callable[[], None],
    resource_check: Callable[[], None] | None = None,
    on_economic_decode: Callable[[str], None] | None = None,
) -> BoundaryProjection:
    """Internal two-policy reader bridge; does not change existing v1 selection."""
    from signalforge.explorer.boundary_private_io import ApprovedObservedReader
    from signalforge.explorer.private_io import ApprovedReader

    try:
        if (not isinstance(reader, ApprovedReader) or _active_budget is None
                or reader._budget is not _active_budget):
            raise AdapterUnavailable()
        binding.validate()
        authority_check()
        if binding.size_policy == "PINNED_HISTORICAL":
            if type(reader) is not ApprovedReader:
                raise AdapterUnavailable()
            legacy_budget = reader._budget
            if not isinstance(legacy_budget, (ReadBudget, TrustedLocalReadMeter)):
                raise AdapterUnavailable()
            ref = reader._refs.get(relative_path)
            if (ref is None or ref.sha256 != binding.parent_raw_sha256
                    or ref.size_bytes != binding.parent_historical_size):
                raise AdapterUnavailable()
            if isinstance(legacy_budget, ReadBudget):
                if legacy_budget.remaining_bytes <= ref.size_bytes:
                    raise OperationalFailure(Category.RESOURCE_EXHAUSTED)
                legacy_budget.remaining_bytes -= 1
            # The trusted LOCAL meter preserves exact pin verification without
            # inventing historical sizes or weakening the legacy ReadBudget.
            raw = reader.read(relative_path)
            observed = len(raw)
        else:
            if type(reader) is not ApprovedObservedReader:
                raise AdapterUnavailable()
            observed_ref = reader._observed_refs.get(relative_path)
            if observed_ref is None or observed_ref.sha256 != binding.parent_raw_sha256:
                raise AdapterUnavailable()
            local_meter = reader._budget
            if isinstance(local_meter, TrustedLocalReadMeter):
                with reader.mapped_observed(relative_path) as (mapped_raw, observed):
                    projected = project_boundary_parent(
                        mapped_raw, binding, observed_resource_bytes=observed,
                        allow_volume=allow_volume, authority_check=authority_check,
                        resource_check=resource_check,
                        on_economic_decode=on_economic_decode,
                        on_snapshot_verified=local_meter.snapshot_verified,
                        on_structure_complete=local_meter.structure_completed)
                    return projected
            raw, observed = reader.read_observed(relative_path)
        return project_boundary_parent(
            raw, binding, observed_resource_bytes=observed,
            allow_volume=allow_volume, authority_check=authority_check,
            resource_check=resource_check, on_economic_decode=on_economic_decode)
    except OperationalFailure:
        raise
    except MemoryError:
        raise OperationalFailure(Category.RESOURCE_EXHAUSTED) from None
    except Exception:
        raise AdapterUnavailable() from None
