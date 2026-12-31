"""Parameterised fictional historical acquisition adapter for Delta India (SF-510 / S1).

Implements the SF-505/SF-506 AcquisitionAdapter boundary with:
- Trusted policy enforcement independent of caller parameters.
- Pure in-memory preflight validating every planned chunk before any I/O.
- Deterministic chunk planning and immutable ``_write_once`` raw custody with SHA-256 sidecars.
- Bounded retries on HTTP 429/5xx and fail-closed handling of auth/4xx/schema drift.
- Resumable acquisition, tamper/conflict rejection, and non-destructive explicit refresh.

Fictional mock HTTP transport only in S1; no live network calls, no authentic acquisition,
and no access to protected ``.signalforge-data`` paths.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any

from signalforge.domain.time import require_aware, to_utc
from signalforge.research.delta_historical_qualification import (
    DeltaRawCapture,
    parse_delta_candles_response,
    parse_delta_product_response,
)

CHUNK_PLAN_VERSION = "delta-chunk-plan-v1"
FICTIONAL_PROVIDER = "fixture-delta-mock"
FICTIONAL_ADAPTER = "fictional-delta-historical-adapter"
_ONE_MINUTE = timedelta(minutes=1)


class AcquisitionStatus(StrEnum):
    """Fail-closed acquisition outcomes aligned with SF-505/SF-506."""

    ACQUIRED = "ACQUIRED"
    ALREADY_ACQUIRED = "ALREADY_ACQUIRED"
    ACCESS_DENIED = "ACCESS_DENIED"
    CONFLICT_REJECTED = "CONFLICT_REJECTED"
    INCOMPLETE_ACQUISITION = "INCOMPLETE_ACQUISITION"
    INTEGRITY_FAILED = "INTEGRITY_FAILED"
    VALIDATION_FAILED = "VALIDATION_FAILED"


@dataclass(frozen=True, slots=True)
class MockHttpResponse:
    """In-process mock HTTP response for fictional acquisition."""

    status_code: int
    body: bytes


HttpTransport = Callable[[str], MockHttpResponse]


@dataclass(frozen=True, slots=True)
class TrustedAcquisitionPolicy:
    """Trusted authorisation policy enforced independently of caller parameters."""

    allowed_classification: str = "FICTIONAL"
    allowed_provider: str = FICTIONAL_PROVIDER
    allowed_adapter: str = FICTIONAL_ADAPTER
    allowed_logical_instruments: frozenset[str] = frozenset({"SYNTH_DELTA:BTCUSD"})
    allowed_interval_minutes: frozenset[int] = frozenset({1})
    permitted_start: datetime = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    permitted_end: datetime = datetime(2026, 7, 1, 0, 0, tzinfo=UTC)
    forbidden_windows: tuple[tuple[datetime, datetime], ...] = (
        (datetime(2026, 7, 1, 0, 0, tzinfo=UTC), datetime(2026, 10, 30, 0, 0, tzinfo=UTC)),
    )
    max_chunk_minutes: int = 2000
    max_retries: int = 3
    retry_base_seconds: float = 0.05


@dataclass(frozen=True, slots=True)
class HistoricalAcquisitionRequest:
    """Caller request for bounded historical raw acquisition."""

    logical_instrument_id: str
    provider_symbol: str
    provider: str
    interval_minutes: int
    requested_start: datetime
    requested_end: datetime
    classification: str
    raw_custody_dir: Path
    chunk_minutes: int = 1440
    refresh_reason: str | None = None
    refresh_id: str | None = None


@dataclass(frozen=True, slots=True)
class ChunkSpec:
    """One deterministic half-open UTC chunk in an acquisition plan."""

    index: int
    start: datetime
    end: datetime
    identity: str


@dataclass(frozen=True, slots=True)
class AcquisitionPlan:
    """Deterministic, immutable chunk plan bound to an acquisition_plan_id."""

    acquisition_plan_id: str
    chunk_plan_version: str
    logical_instrument_id: str
    provider_symbol: str
    provider: str
    adapter: str
    classification: str
    interval_minutes: int
    requested_start: datetime
    requested_end: datetime
    chunks: tuple[ChunkSpec, ...]

    def to_payload(self) -> dict[str, object]:
        return {
            "acquisition_plan_id": self.acquisition_plan_id,
            "chunk_plan_version": self.chunk_plan_version,
            "logical_instrument_id": self.logical_instrument_id,
            "provider_symbol": self.provider_symbol,
            "provider": self.provider,
            "adapter": self.adapter,
            "classification": self.classification,
            "interval_minutes": self.interval_minutes,
            "requested_start": self.requested_start.isoformat(),
            "requested_end": self.requested_end.isoformat(),
            "chunk_identities": [chunk.identity for chunk in self.chunks],
            "chunk_count": len(self.chunks),
        }


@dataclass(frozen=True, slots=True)
class AcquisitionResult:
    """Sanitised acquisition result with stage-level timings."""

    status: AcquisitionStatus
    acquisition_plan_id: str | None
    custody_dir: Path | None
    classification: str
    provider: str
    adapter: str
    chunks_total: int
    chunks_acquired: int
    chunks_reused: int
    retries_performed: int
    timings_ms: dict[str, float]
    error_code: str | None = None
    error_detail: str | None = None


class _PreflightDenied(ValueError):
    def __init__(
        self, status: AcquisitionStatus, code: str, detail: str, *, retries: int = 0
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.retries = retries


def _canonical_json_bytes(payload: object) -> bytes:
    return (
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
    ).encode("utf-8")


def _sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _write_once(path: Path, content: bytes) -> None:
    with path.open("xb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())


def _windows_overlap(
    start_a: datetime, end_a: datetime, start_b: datetime, end_b: datetime
) -> bool:
    return max(start_a, start_b) < min(end_a, end_b)


class DeltaIndiaHistoricalAdapter:
    """Parameterised fictional Delta India historical acquisition adapter."""

    def __init__(
        self,
        *,
        transport: HttpTransport,
        policy: TrustedAcquisitionPolicy | None = None,
        api_base_url: str = "https://api.india.delta.exchange",
        clock: Callable[[], datetime] | None = None,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> None:
        self._transport = transport
        self._policy = policy or TrustedAcquisitionPolicy()
        self._api_base_url = api_base_url.rstrip("/")
        self._clock = clock or (lambda: datetime.now(UTC))
        self._sleep = sleep_fn or (lambda _seconds: None)

    def preflight_and_plan(self, request: HistoricalAcquisitionRequest) -> AcquisitionPlan:
        """Pure in-memory preflight and deterministic chunk planning (zero I/O)."""
        policy = self._policy
        if request.classification != policy.allowed_classification:
            raise _PreflightDenied(
                AcquisitionStatus.ACCESS_DENIED,
                "CLASSIFICATION_DENIED",
                f"Only {policy.allowed_classification} classification is permitted in S1",
            )
        if request.provider != policy.allowed_provider:
            raise _PreflightDenied(
                AcquisitionStatus.ACCESS_DENIED,
                "PROVIDER_DENIED",
                f"Provider {request.provider!r} is outside trusted fictional policy",
            )
        if request.logical_instrument_id not in policy.allowed_logical_instruments:
            raise _PreflightDenied(
                AcquisitionStatus.ACCESS_DENIED,
                "INSTRUMENT_DENIED",
                f"Instrument {request.logical_instrument_id!r} is not authorised",
            )
        if request.interval_minutes not in policy.allowed_interval_minutes:
            raise _PreflightDenied(
                AcquisitionStatus.VALIDATION_FAILED,
                "INTERVAL_UNSUPPORTED",
                f"Interval {request.interval_minutes}m is not supported",
            )
        if not request.provider_symbol.strip():
            raise _PreflightDenied(
                AcquisitionStatus.VALIDATION_FAILED,
                "EMPTY_SYMBOL",
                "provider_symbol must be non-empty",
            )
        if ".signalforge-data" in request.raw_custody_dir.parts:
            raise _PreflightDenied(
                AcquisitionStatus.ACCESS_DENIED,
                "PROTECTED_CUSTODY_PATH",
                "Refusing to use .signalforge-data as fictional raw custody",
            )
        if (request.refresh_reason is None) != (request.refresh_id is None):
            raise _PreflightDenied(
                AcquisitionStatus.VALIDATION_FAILED,
                "INVALID_REFRESH_PARAMS",
                "refresh_reason and refresh_id must be provided together",
            )
        if request.refresh_id is not None and (
            not request.refresh_id.strip()
            or "/" in request.refresh_id
            or ".." in request.refresh_id
        ):
            raise _PreflightDenied(
                AcquisitionStatus.VALIDATION_FAILED,
                "INVALID_REFRESH_ID",
                "refresh_id must be a safe non-empty token",
            )
        if not 1 <= request.chunk_minutes <= policy.max_chunk_minutes:
            raise _PreflightDenied(
                AcquisitionStatus.VALIDATION_FAILED,
                "INVALID_CHUNK_SIZE",
                f"chunk_minutes must be within 1..{policy.max_chunk_minutes}",
            )
        try:
            require_aware(request.requested_start)
            require_aware(request.requested_end)
        except ValueError as exc:
            raise _PreflightDenied(
                AcquisitionStatus.VALIDATION_FAILED,
                "NAIVE_TIMESTAMP",
                "requested_start and requested_end must be timezone-aware",
            ) from exc

        start_utc = to_utc(request.requested_start)
        end_utc = to_utc(request.requested_end)
        if any(ts.second or ts.microsecond for ts in (start_utc, end_utc)) or end_utc <= start_utc:
            raise _PreflightDenied(
                AcquisitionStatus.VALIDATION_FAILED,
                "INVALID_WINDOW",
                "Window must be minute-aligned with start < end",
            )
        if start_utc < policy.permitted_start or end_utc > policy.permitted_end:
            raise _PreflightDenied(
                AcquisitionStatus.ACCESS_DENIED,
                "WINDOW_OUTSIDE_PERMITTED_BOUNDS",
                "Requested window lies outside trusted permitted bounds",
            )
        for f_start, f_end in policy.forbidden_windows:
            if _windows_overlap(start_utc, end_utc, f_start, f_end):
                raise _PreflightDenied(
                    AcquisitionStatus.ACCESS_DENIED,
                    "FORBIDDEN_WINDOW_OVERLAP",
                    "Requested window overlaps a forbidden/sealed window",
                )

        step = timedelta(minutes=request.chunk_minutes)
        chunks: list[ChunkSpec] = []
        cursor = start_utc
        index = 0
        while cursor < end_utc:
            chunk_end = min(cursor + step, end_utc)
            if chunk_end > policy.permitted_end or cursor < policy.permitted_start:
                raise _PreflightDenied(
                    AcquisitionStatus.ACCESS_DENIED,
                    "CHUNK_OUTSIDE_PERMITTED_BOUNDS",
                    f"Planned chunk {index} exceeds trusted bounds",
                )
            for f_start, f_end in policy.forbidden_windows:
                if _windows_overlap(cursor, chunk_end, f_start, f_end):
                    raise _PreflightDenied(
                        AcquisitionStatus.ACCESS_DENIED,
                        "CHUNK_STRADDLES_FORBIDDEN_WINDOW",
                        f"Planned chunk {index} overlaps a forbidden window",
                    )
            identity = f"{request.provider_symbol}:{cursor.isoformat()}:{chunk_end.isoformat()}"
            chunks.append(ChunkSpec(index=index, start=cursor, end=chunk_end, identity=identity))
            cursor = chunk_end
            index += 1

        plan_material = {
            "chunk_plan_version": CHUNK_PLAN_VERSION,
            "logical_instrument_id": request.logical_instrument_id,
            "provider_symbol": request.provider_symbol,
            "provider": request.provider,
            "adapter": policy.allowed_adapter,
            "classification": request.classification,
            "interval_minutes": request.interval_minutes,
            "requested_start": start_utc.isoformat(),
            "requested_end": end_utc.isoformat(),
            "chunk_identities": [c.identity for c in chunks],
        }
        plan_id = _sha256_bytes(_canonical_json_bytes(plan_material))
        return AcquisitionPlan(
            acquisition_plan_id=plan_id,
            chunk_plan_version=CHUNK_PLAN_VERSION,
            logical_instrument_id=request.logical_instrument_id,
            provider_symbol=request.provider_symbol,
            provider=request.provider,
            adapter=policy.allowed_adapter,
            classification=request.classification,
            interval_minutes=request.interval_minutes,
            requested_start=start_utc,
            requested_end=end_utc,
            chunks=tuple(chunks),
        )

    def _fetch_with_retry(self, url: str) -> tuple[bytes, int]:
        retries = 0
        for attempt in range(self._policy.max_retries + 1):
            response = self._transport(url)
            code = response.status_code
            if code == 200:
                return response.body, retries
            if code in (401, 403):
                raise _PreflightDenied(
                    AcquisitionStatus.ACCESS_DENIED,
                    f"HTTP_{code}",
                    f"Provider authentication/authorisation failed (HTTP {code})",
                )
            if code == 429 or 500 <= code < 600:
                if attempt < self._policy.max_retries:
                    retries += 1
                    self._sleep(self._policy.retry_base_seconds * (2**attempt))
                    continue
                raise _PreflightDenied(
                    AcquisitionStatus.INCOMPLETE_ACQUISITION,
                    f"HTTP_{code}_RETRIES_EXHAUSTED",
                    f"Bounded retries exhausted after HTTP {code}",
                    retries=retries,
                )
            raise _PreflightDenied(
                AcquisitionStatus.INCOMPLETE_ACQUISITION,
                f"HTTP_{code}",
                f"Non-retryable provider HTTP status {code}",
            )
        raise AssertionError("unreachable")

    def _verify_existing_file(
        self, raw_path: Path, meta_path: Path, expected_plan_id: str, expected_identity: str | None
    ) -> None:
        if not raw_path.exists() or not meta_path.exists():
            raise _PreflightDenied(
                AcquisitionStatus.INTEGRITY_FAILED,
                "INCOMPLETE_SIDECAR_PAIR",
                f"Missing raw or sidecar file for {raw_path.name}",
            )
        try:
            raw_bytes = raw_path.read_bytes()
            meta: dict[str, Any] = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise _PreflightDenied(
                AcquisitionStatus.INTEGRITY_FAILED,
                "UNREADABLE_CUSTODY_FILE",
                f"Corrupt custody file {raw_path.name}",
            ) from exc
        if meta.get("acquisition_plan_id") != expected_plan_id:
            raise _PreflightDenied(
                AcquisitionStatus.CONFLICT_REJECTED,
                "PLAN_ID_MISMATCH",
                f"Existing sidecar {meta_path.name} belongs to a different acquisition plan",
            )
        if expected_identity is not None and meta.get("chunk_identity") != expected_identity:
            raise _PreflightDenied(
                AcquisitionStatus.CONFLICT_REJECTED,
                "CHUNK_IDENTITY_MISMATCH",
                f"Existing sidecar {meta_path.name} has conflicting chunk identity",
            )
        if _sha256_bytes(raw_bytes) != meta.get("raw_sha256"):
            raise _PreflightDenied(
                AcquisitionStatus.INTEGRITY_FAILED,
                "RAW_DIGEST_MISMATCH",
                f"Tampered raw custody bytes detected in {raw_path.name}",
            )

    def acquire(self, request: HistoricalAcquisitionRequest) -> AcquisitionResult:
        """Execute preflight, metadata verification, and resumable mock HTTP acquisition."""
        t0 = time.perf_counter()
        try:
            plan = self.preflight_and_plan(request)
        except _PreflightDenied as denied:
            elapsed = round((time.perf_counter() - t0) * 1000.0, 3)
            return AcquisitionResult(
                status=denied.status,
                acquisition_plan_id=None,
                custody_dir=None,
                classification=request.classification,
                provider=request.provider,
                adapter=self._policy.allowed_adapter,
                chunks_total=0,
                chunks_acquired=0,
                chunks_reused=0,
                retries_performed=0,
                timings_ms={"preflight_ms": elapsed, "total_ms": elapsed},
                error_code=denied.code,
                error_detail=denied.detail,
            )
        t_preflight = time.perf_counter()

        dir_name = (
            f"{plan.acquisition_plan_id}__refresh_{request.refresh_id}"
            if request.refresh_id is not None
            else plan.acquisition_plan_id
        )
        custody_dir = request.raw_custody_dir / dir_name
        chunks_acquired = 0
        chunks_reused = 0
        retries_performed = 0

        try:
            if request.refresh_id is not None and custody_dir.exists():
                raise _PreflightDenied(
                    AcquisitionStatus.CONFLICT_REJECTED,
                    "REFRESH_DIR_EXISTS",
                    "Explicit refresh requires a new custody directory",
                )

            custody_dir.mkdir(parents=True, exist_ok=True)
            plan_path = custody_dir / "plan.json"
            plan_bytes = _canonical_json_bytes(plan.to_payload())
            if plan_path.exists():
                if plan_path.read_bytes() != plan_bytes:
                    raise _PreflightDenied(
                        AcquisitionStatus.CONFLICT_REJECTED,
                        "CONFLICTING_PLAN_FILE",
                        "Existing plan.json disagrees with deterministic acquisition plan",
                    )
            else:
                _write_once(plan_path, plan_bytes)

            # Verify existing product and chunk files (Phase B metadata integrity check).
            prod_raw = custody_dir / "product.json"
            prod_meta = custody_dir / "product.meta.json"
            product_present = prod_raw.exists() or prod_meta.exists()
            if product_present:
                self._verify_existing_file(prod_raw, prod_meta, plan.acquisition_plan_id, None)

            existing_chunks: set[int] = set()
            for chunk in plan.chunks:
                c_raw = custody_dir / f"chunk-{chunk.index:06d}.json"
                c_meta = custody_dir / f"chunk-{chunk.index:06d}.meta.json"
                if c_raw.exists() or c_meta.exists():
                    self._verify_existing_file(
                        c_raw, c_meta, plan.acquisition_plan_id, chunk.identity
                    )
                    existing_chunks.add(chunk.index)
            t_meta = time.perf_counter()

            # Phase C: Fetch missing product / chunks via injected mock HTTP transport.
            if not product_present:
                prod_url = f"{self._api_base_url}/v2/products/{plan.provider_symbol}"
                prod_bytes, r = self._fetch_with_retry(prod_url)
                retries_performed += r
                acquired_at = to_utc(self._clock())
                prod_sha = _sha256_bytes(prod_bytes)
                try:
                    parse_delta_product_response(
                        DeltaRawCapture(
                            request_url=prod_url,
                            acquired_at=acquired_at,
                            content_sha256=prod_sha,
                            content=prod_bytes,
                        ),
                        expected_symbol=plan.provider_symbol,
                    )
                except ValueError as exc:
                    raise _PreflightDenied(
                        AcquisitionStatus.VALIDATION_FAILED,
                        "PRODUCT_SCHEMA_DRIFT",
                        f"Product payload failed validation: {exc}",
                    ) from exc
                _write_once(prod_raw, prod_bytes)
                _write_once(
                    prod_meta,
                    _canonical_json_bytes(
                        {
                            "acquisition_plan_id": plan.acquisition_plan_id,
                            "classification": plan.classification,
                            "provider": plan.provider,
                            "adapter": plan.adapter,
                            "request_url": prod_url,
                            "acquired_at": acquired_at.isoformat(),
                            "raw_sha256": prod_sha,
                            "refresh_reason": request.refresh_reason,
                        }
                    ),
                )

            for chunk in plan.chunks:
                if chunk.index in existing_chunks:
                    chunks_reused += 1
                    continue
                start_epoch = int(chunk.start.timestamp())
                end_epoch = int((chunk.end - _ONE_MINUTE).timestamp())
                url = (
                    f"{self._api_base_url}/v2/history/candles"
                    f"?resolution=1m&symbol={plan.provider_symbol}"
                    f"&start={start_epoch}&end={end_epoch}"
                )
                body, r = self._fetch_with_retry(url)
                retries_performed += r
                acquired_at = to_utc(self._clock())
                raw_sha = _sha256_bytes(body)
                try:
                    parse_delta_candles_response(
                        DeltaRawCapture(
                            request_url=url,
                            acquired_at=acquired_at,
                            content_sha256=raw_sha,
                            content=body,
                        )
                    )
                except ValueError as exc:
                    raise _PreflightDenied(
                        AcquisitionStatus.VALIDATION_FAILED,
                        "CANDLE_SCHEMA_DRIFT",
                        f"Chunk {chunk.index} failed candle schema validation: {exc}",
                    ) from exc
                c_raw = custody_dir / f"chunk-{chunk.index:06d}.json"
                c_meta = custody_dir / f"chunk-{chunk.index:06d}.meta.json"
                _write_once(c_raw, body)
                _write_once(
                    c_meta,
                    _canonical_json_bytes(
                        {
                            "acquisition_plan_id": plan.acquisition_plan_id,
                            "classification": plan.classification,
                            "provider": plan.provider,
                            "adapter": plan.adapter,
                            "chunk_index": chunk.index,
                            "chunk_identity": chunk.identity,
                            "canonical_start": chunk.start.isoformat(),
                            "canonical_end": chunk.end.isoformat(),
                            "request_url": url,
                            "acquired_at": acquired_at.isoformat(),
                            "raw_sha256": raw_sha,
                            "refresh_reason": request.refresh_reason,
                        }
                    ),
                )
                chunks_acquired += 1

            t_end = time.perf_counter()
            status = (
                AcquisitionStatus.ALREADY_ACQUIRED
                if chunks_acquired == 0
                else AcquisitionStatus.ACQUIRED
            )
            return AcquisitionResult(
                status=status,
                acquisition_plan_id=plan.acquisition_plan_id,
                custody_dir=custody_dir,
                classification=plan.classification,
                provider=plan.provider,
                adapter=plan.adapter,
                chunks_total=len(plan.chunks),
                chunks_acquired=chunks_acquired,
                chunks_reused=chunks_reused,
                retries_performed=retries_performed,
                timings_ms={
                    "preflight_ms": round((t_preflight - t0) * 1000.0, 3),
                    "metadata_verify_ms": round((t_meta - t_preflight) * 1000.0, 3),
                    "fetch_ms": round((t_end - t_meta) * 1000.0, 3),
                    "total_ms": round((t_end - t0) * 1000.0, 3),
                },
            )
        except _PreflightDenied as failure:
            t_end = time.perf_counter()
            retries_performed += failure.retries
            return AcquisitionResult(
                status=failure.status,
                acquisition_plan_id=plan.acquisition_plan_id,
                custody_dir=custody_dir,
                classification=plan.classification,
                provider=plan.provider,
                adapter=plan.adapter,
                chunks_total=len(plan.chunks),
                chunks_acquired=chunks_acquired,
                chunks_reused=chunks_reused,
                retries_performed=retries_performed,
                timings_ms={
                    "preflight_ms": round((t_preflight - t0) * 1000.0, 3),
                    "total_ms": round((t_end - t0) * 1000.0, 3),
                },
                error_code=failure.code,
                error_detail=failure.detail,
            )
