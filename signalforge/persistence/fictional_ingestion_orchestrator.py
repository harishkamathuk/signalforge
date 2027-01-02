"""Fictional seamless historical ingestion orchestrator (SF-511 / S2).

Coordinates the full fictional vertical in one command:
  Phase A (pure in-memory admission, zero I/O)
  -> Phase B (permitted metadata I/O only: DB marker + compatibility check)
  -> Phase C (SF-510 mock acquisition -> normalisation -> bounded Parquet staging
              -> SF-495 atomic PostgreSQL publication & uncertain-commit reconciliation).

Reuses DeltaIndiaHistoricalAdapter, delta_historical_qualification.py,
LocalHistoricalDatasetStore, market_data.py, and market_data_cli.py without
introducing competing infrastructure or schema changes. Fictional only.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, localcontext
from enum import StrEnum
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row
from sqlalchemy.engine import make_url

from signalforge.adapters.delta_india.historical_adapter import (
    FICTIONAL_PROVIDER,
    AcquisitionStatus,
    DeltaIndiaHistoricalAdapter,
    HistoricalAcquisitionRequest,
)
from signalforge.domain.ids import DatasetId, InstrumentId
from signalforge.domain.instruments import Instrument
from signalforge.domain.market import CandleQuality
from signalforge.domain.money import Price
from signalforge.domain.time import CandleInterval, to_utc
from signalforge.persistence.market_data import (
    _HASH_CONTEXT,
    MarketDataError,
    prepare_fictional_batch,
    require_fictional_manifest,
)
from signalforge.persistence.market_data_cli import (
    _publish_reconciled,
    _require_database_marker,
    _require_database_url,
)
from signalforge.research.delta_historical_qualification import (
    DeltaRawCapture,
    parse_delta_candles_response,
)
from signalforge.research.historical_bars import (
    CorporateActionPolicy,
    HistoricalBar,
    HistoricalBarDataset,
    HistoricalDatasetManifest,
    HistoricalPriceBasis,
)
from signalforge.research.historical_dataset_store import (
    HistoricalDatasetStoreError,
    LocalHistoricalDatasetStore,
)
from signalforge.research.historical_grid import HistoricalBarGrid

_ONE_MINUTE = timedelta(minutes=1)
_FIVE_MINUTES = timedelta(minutes=5)
_EXPECTED_PRICE_UNIT = "USD"
_EXPECTED_VOLUME_UNIT = "CONTRACT_COUNT"
_EXPECTED_EXCHANGE = "SYNTH_DELTA"
_EXPECTED_SYMBOL = "BTCUSD"
_EXPECTED_INSTRUMENT_KIND = "PERPETUAL"
_CANONICALISATION_VERSION = "fictional-orchestrator-v1"


class OrchestrationStatus(StrEnum):
    """Fail-closed end-to-end orchestration outcomes aligned with SF-505/SF-506."""

    INGESTED = "INGESTED"
    ALREADY_INGESTED = "ALREADY_INGESTED"
    INGESTED_RECONCILED = "INGESTED_RECONCILED"
    CONFLICT_REJECTED = "CONFLICT_REJECTED"
    NOT_COMMITTED_RETRY = "NOT_COMMITTED_RETRY"
    COMMIT_UNKNOWN_RETRY_VERIFY = "COMMIT_UNKNOWN_RETRY_VERIFY"
    INCOMPLETE_ACQUISITION = "INCOMPLETE_ACQUISITION"
    ACCESS_DENIED = "ACCESS_DENIED"
    INTEGRITY_FAILED = "INTEGRITY_FAILED"
    VALIDATION_FAILED = "VALIDATION_FAILED"


@dataclass(frozen=True, slots=True)
class FictionalIngestionRequest:
    """Single-command request for fictional end-to-end historical ingestion."""

    logical_instrument_id: str
    exchange: str
    symbol: str
    instrument_kind: str
    provider_symbol: str
    provider: str
    interval_minutes: int
    requested_start: datetime
    requested_end: datetime
    classification: str
    price_unit: str
    volume_unit: str
    corporate_action_policy: CorporateActionPolicy
    raw_custody_dir: Path
    staging_dir: Path
    database_url: str
    chunk_minutes: int = 1440
    refresh_reason: str | None = None
    refresh_id: str | None = None


@dataclass(frozen=True, slots=True)
class OrchestrationResult:
    """Sanitised end-to-end orchestration result with stage-level timings.

    When ``committed`` is ``False``, ``row_count`` represents prepared rows (if
    normalisation completed) rather than verified committed rows, and
    ``missing_interval_count`` describes the detected chunk or grid gap.
    """

    status: OrchestrationStatus
    committed: bool
    storage_key: str | None
    prepared_storage_key: str | None
    source_dataset_id: str | None
    acquisition_plan_id: str | None
    chunks_acquired: int
    chunks_reused: int
    row_count: int
    missing_interval_count: int
    qualification_status: str
    execution_valid: bool
    timings_ms: dict[str, float]
    error_code: str | None = None
    error_detail: str | None = None


class _OrchestrationFailure(ValueError):
    def __init__(
        self,
        status: OrchestrationStatus,
        code: str,
        detail: str,
        *,
        missing_interval_count: int = 0,
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.missing_interval_count = missing_interval_count


def _exact_int_volume(value: Decimal) -> int:
    if value < 0 or value != value.to_integral_value():
        raise _OrchestrationFailure(
            OrchestrationStatus.VALIDATION_FAILED,
            "NON_INTEGRAL_VOLUME",
            f"Volume must be a non-negative integer contract count: {value}",
        )
    return int(value)


def _verify_staging_containment(authorised_staging_root: Path, staging_dir: Path) -> None:
    for target in (authorised_staging_root, staging_dir):
        for candidate in (target, *target.parents):
            if candidate.is_symlink():
                raise _OrchestrationFailure(
                    OrchestrationStatus.ACCESS_DENIED,
                    "SYMLINK_STAGING_DENIED",
                    "Symbolic link in staging path is prohibited",
                )
    resolved_auth = authorised_staging_root.resolve(strict=False)
    resolved_stage = staging_dir.resolve(strict=False)
    if ".signalforge-data" in resolved_auth.parts or ".signalforge-data" in resolved_stage.parts:
        raise _OrchestrationFailure(
            OrchestrationStatus.ACCESS_DENIED,
            "PROTECTED_STAGING_PATH",
            "Staging path cannot point inside .signalforge-data",
        )
    if not resolved_stage.is_relative_to(resolved_auth):
        raise _OrchestrationFailure(
            OrchestrationStatus.ACCESS_DENIED,
            "STAGING_ESCAPE_DENIED",
            "Staging directory escapes authorised staging root",
        )


def _map_acq_status(status: AcquisitionStatus) -> OrchestrationStatus:
    mapping = {
        AcquisitionStatus.ACCESS_DENIED: OrchestrationStatus.ACCESS_DENIED,
        AcquisitionStatus.CONFLICT_REJECTED: OrchestrationStatus.CONFLICT_REJECTED,
        AcquisitionStatus.INCOMPLETE_ACQUISITION: OrchestrationStatus.INCOMPLETE_ACQUISITION,
        AcquisitionStatus.INTEGRITY_FAILED: OrchestrationStatus.INTEGRITY_FAILED,
        AcquisitionStatus.VALIDATION_FAILED: OrchestrationStatus.VALIDATION_FAILED,
    }
    return mapping.get(status, OrchestrationStatus.INCOMPLETE_ACQUISITION)


class FictionalHistoricalIngestionOrchestrator:
    """Single-command orchestrator from fictional mock acquisition to PostgreSQL publication."""

    def __init__(
        self,
        *,
        adapter: DeltaIndiaHistoricalAdapter,
        authorised_staging_root: Path,
    ) -> None:
        if ".signalforge-data" in authorised_staging_root.parts:
            raise ValueError("authorised_staging_root cannot point inside .signalforge-data")
        self._adapter = adapter
        self._authorised_staging_root = authorised_staging_root

    def _preflight(
        self, request: FictionalIngestionRequest
    ) -> tuple[HistoricalAcquisitionRequest, str, str]:
        """Phase A: pure in-memory admission before any filesystem, HTTP, or DB I/O."""
        if request.classification != "FICTIONAL":
            raise _OrchestrationFailure(
                OrchestrationStatus.ACCESS_DENIED,
                "CLASSIFICATION_DENIED",
                "S2 orchestrator supports FICTIONAL classification only",
            )
        if (
            request.exchange != _EXPECTED_EXCHANGE
            or request.symbol != _EXPECTED_SYMBOL
            or request.instrument_kind != _EXPECTED_INSTRUMENT_KIND
        ):
            raise _OrchestrationFailure(
                OrchestrationStatus.VALIDATION_FAILED,
                "UNAUTHORISED_INSTRUMENT_METADATA",
                "Caller exchange/symbol/instrument_kind contradicts fictional S2 policy",
            )
        if (
            request.price_unit.strip() != _EXPECTED_PRICE_UNIT
            or request.volume_unit.strip() != _EXPECTED_VOLUME_UNIT
        ):
            raise _OrchestrationFailure(
                OrchestrationStatus.VALIDATION_FAILED,
                "INVALID_UNITS",
                f"Expected price_unit={_EXPECTED_PRICE_UNIT}, volume_unit={_EXPECTED_VOLUME_UNIT}",
            )
        if request.corporate_action_policy != CorporateActionPolicy.NOT_APPLICABLE:
            raise _OrchestrationFailure(
                OrchestrationStatus.VALIDATION_FAILED,
                "INVALID_CORPORATE_ACTION_POLICY",
                "Fictional perpetual requires CorporateActionPolicy.NOT_APPLICABLE",
            )
        if ".signalforge-data" in request.staging_dir.parts or ".." in request.staging_dir.parts:
            raise _OrchestrationFailure(
                OrchestrationStatus.ACCESS_DENIED,
                "PROTECTED_STAGING_PATH",
                "Refusing protected or traversal staging path",
            )
        try:
            url = make_url(request.database_url)
            _require_database_url(url, authentic=False)
        except Exception as exc:
            raise _OrchestrationFailure(
                OrchestrationStatus.ACCESS_DENIED,
                "INVALID_DATABASE_TARGET",
                f"Fictional orchestrator requires disposable local signalforge_test: {exc}",
            ) from exc
        dsn = url.set(drivername="postgresql").render_as_string(hide_password=False)

        acq_req = HistoricalAcquisitionRequest(
            logical_instrument_id=request.logical_instrument_id,
            provider_symbol=request.provider_symbol,
            provider=request.provider,
            interval_minutes=request.interval_minutes,
            requested_start=request.requested_start,
            requested_end=request.requested_end,
            classification=request.classification,
            raw_custody_dir=request.raw_custody_dir,
            chunk_minutes=request.chunk_minutes,
            refresh_reason=request.refresh_reason,
            refresh_id=request.refresh_id,
        )
        try:
            plan = self._adapter.preflight_and_plan(acq_req)
        except Exception as exc:
            status = getattr(exc, "status", AcquisitionStatus.ACCESS_DENIED)
            code = getattr(exc, "code", "PREFLIGHT_DENIED")
            raise _OrchestrationFailure(
                _map_acq_status(status), str(code), str(exc)
            ) from exc

        if (plan.requested_end - plan.requested_start) % _FIVE_MINUTES != timedelta(0):
            raise _OrchestrationFailure(
                OrchestrationStatus.VALIDATION_FAILED,
                "WINDOW_NOT_FIVE_MINUTE_MULTIPLE",
                "Canonical HistoricalBarGrid requires window length divisible by 5 minutes",
            )
        return acq_req, dsn, plan.acquisition_plan_id

    def ingest(self, request: FictionalIngestionRequest) -> OrchestrationResult:
        """Run pure preflight, metadata check, acquisition, normalisation, staging & publication."""
        t0 = time.perf_counter()
        plan_id: str | None = None
        chunks_acquired = 0
        chunks_reused = 0
        try:
            acq_req, dsn, expected_plan_id = self._preflight(request)
            plan_id = expected_plan_id
            t_preflight = time.perf_counter()

            # Phase B: Permitted metadata I/O only (staging containment + DB marker/compat).
            _verify_staging_containment(self._authorised_staging_root, request.staging_dir)
            try:
                conn_cm = psycopg.connect(dsn, row_factory=dict_row, autocommit=True)
            except psycopg.Error as exc:
                raise _OrchestrationFailure(
                    OrchestrationStatus.INCOMPLETE_ACQUISITION,
                    "DATABASE_METADATA_UNAVAILABLE",
                    f"Disposable database unavailable before publication: {type(exc).__name__}",
                ) from exc
            with conn_cm as conn:
                try:
                    _require_database_marker(conn, authentic=False)
                    start_utc = to_utc(request.requested_start)
                    end_utc = to_utc(request.requested_end)
                    existing_rows = conn.execute(
                        "SELECT storage_key, classification, qualification_status, price_unit, "
                        "volume_unit, execution_valid, manifest, lineage "
                        "FROM market_datasets "
                        "WHERE instrument_id=%s AND interval_minutes=%s "
                        "AND coverage_start < %s AND coverage_end > %s",
                        (
                            request.logical_instrument_id,
                            request.interval_minutes,
                            end_utc,
                            start_utc,
                        ),
                    ).fetchall()
                except psycopg.Error as exc:
                    raise _OrchestrationFailure(
                        OrchestrationStatus.INCOMPLETE_ACQUISITION,
                        "DATABASE_METADATA_UNAVAILABLE",
                        f"Metadata query failed before publication: {type(exc).__name__}",
                    ) from exc
                expected_resolved = f"{request.provider_symbol}#27"
                for row in existing_rows:
                    manifest_obj = row.get("manifest") or {}
                    lineage_obj = row.get("lineage") or {}
                    if (
                        row["classification"] != "FICTIONAL"
                        or row["qualification_status"] != "FICTIONAL"
                        or row["execution_valid"] is not False
                        or row["price_unit"] != request.price_unit
                        or row["volume_unit"] != request.volume_unit
                        or manifest_obj.get("provider") != "fixture"
                        or manifest_obj.get("acquisition_adapter") != "repository-fixture"
                        or manifest_obj.get("canonicalisation_version")
                        != _CANONICALISATION_VERSION
                        or manifest_obj.get("price_basis") != HistoricalPriceBasis.TRADED.value
                        or manifest_obj.get("corporate_action_policy")
                        != request.corporate_action_policy.value
                        or manifest_obj.get("resolved_provider_instrument") != expected_resolved
                        or lineage_obj.get("acquisition_plan_id") != expected_plan_id
                    ):
                        raise _OrchestrationFailure(
                            OrchestrationStatus.CONFLICT_REJECTED,
                            "INCOMPATIBLE_EXISTING_COVERAGE",
                            "Overlapping dataset has incompatible SF-505 metadata/provenance",
                        )
                t_meta = time.perf_counter()

                # Phase C.1: Acquisition via SF-510 adapter.
                acq_res = self._adapter.acquire(acq_req)
                plan_id = acq_res.acquisition_plan_id
                chunks_acquired = acq_res.chunks_acquired
                chunks_reused = acq_res.chunks_reused
                if acq_res.status not in {
                    AcquisitionStatus.ACQUIRED,
                    AcquisitionStatus.ALREADY_ACQUIRED,
                }:
                    raise _OrchestrationFailure(
                        _map_acq_status(acq_res.status),
                        acq_res.error_code or "ACQUISITION_FAILED",
                        acq_res.error_detail or "Fictional acquisition failed",
                        missing_interval_count=acq_res.missing_interval_count,
                    )
                assert acq_res.custody_dir is not None and plan_id is not None
                t_acq = time.perf_counter()

                # Phase C.2: Normalisation & strict complete-grid validation (zero synthetic fill).
                plan_payload: dict[str, Any] = json.loads(
                    (acq_res.custody_dir / "plan.json").read_text(encoding="utf-8")
                )
                inst_id = InstrumentId(request.logical_instrument_id)
                bars: list[HistoricalBar] = []
                acquired_at: datetime | None = None
                for idx in range(int(plan_payload["chunk_count"])):
                    c_raw = acq_res.custody_dir / f"chunk-{idx:06d}.json"
                    c_meta = acq_res.custody_dir / f"chunk-{idx:06d}.meta.json"
                    meta = json.loads(c_meta.read_text(encoding="utf-8"))
                    cap_at = to_utc(datetime.fromisoformat(meta["acquired_at"]))
                    if acquired_at is None or cap_at > acquired_at:
                        acquired_at = cap_at
                    candles = parse_delta_candles_response(
                        DeltaRawCapture(
                            request_url=meta["request_url"],
                            acquired_at=cap_at,
                            content_sha256=meta["raw_sha256"],
                            content=c_raw.read_bytes(),
                        )
                    )
                    for candle in sorted(candles, key=lambda c: c.time):
                        bars.append(
                            HistoricalBar(
                                instrument_id=inst_id,
                                interval=CandleInterval(
                                    start=candle.start_utc, end=candle.start_utc + _ONE_MINUTE
                                ),
                                open=Price(candle.open),
                                high=Price(candle.high),
                                low=Price(candle.low),
                                close=Price(candle.close),
                                volume=_exact_int_volume(candle.volume),
                                quality=CandleQuality.VALID,
                                source_provider="fixture",
                                source_record_count=1,
                                provider_timestamp_raw=str(candle.time),
                                provider_timestamp_interpreted=candle.start_utc,
                                canonicalisation_version=_CANONICALISATION_VERSION,
                            )
                        )

                expected_minutes = int((end_utc - start_utc) / _ONE_MINUTE)
                observed_starts = {b.interval.start for b in bars}
                missing_count = expected_minutes - len(observed_starts)
                if missing_count != 0 or len(bars) != expected_minutes:
                    raise _OrchestrationFailure(
                        OrchestrationStatus.VALIDATION_FAILED,
                        "INCOMPLETE_CANONICAL_GRID",
                        f"Strict complete grid required; missing_interval_count={missing_count}",
                        missing_interval_count=max(0, missing_count),
                    )
                bars.sort(key=lambda b: b.interval.start)
                grid = HistoricalBarGrid(
                    grid_id=f"fictional-{start_utc.strftime('%Y%m%dT%H%MZ')}-{end_utc.strftime('%Y%m%dT%H%MZ')}",
                    version="1",
                    coverage=(CandleInterval(start=start_utc, end=end_utc),),
                )
                manifest = HistoricalDatasetManifest(
                    provider="fixture",
                    acquisition_adapter="repository-fixture",
                    acquisition_version="fictional-s2-v1",
                    requested_instrument=f"{request.provider_symbol}#27",
                    resolved_provider_instrument=f"{request.provider_symbol}#27",
                    instrument_id=inst_id,
                    requested_start=start_utc,
                    requested_end=end_utc,
                    returned_start=bars[0].interval.start,
                    returned_end=bars[-1].interval.end,
                    interval_minutes=1,
                    acquired_at=acquired_at or datetime.now(UTC),
                    provider_timestamp_representation="epoch_seconds_candle_open",
                    timezone_interpretation="UTC",
                    canonicalisation_version=_CANONICALISATION_VERSION,
                    expected_session_dates=(),
                    raw_row_count=len(bars),
                    canonical_row_count=len(bars),
                    missing_interval_count=0,
                    duplicate_observation_count=0,
                    corrupt_rejected_count=0,
                    corporate_action_policy=request.corporate_action_policy,
                    limitations=(
                        "FICTIONAL_VERTICAL_PROOF",
                        f"price_unit={request.price_unit}",
                        f"volume_unit={request.volume_unit}",
                    ),
                    grid=grid,
                    price_basis=HistoricalPriceBasis.TRADED,
                    acquisition_evidence=(
                        f"fictional_mock_provider={FICTIONAL_PROVIDER}",
                        f"acquisition_plan_id={plan_id}",
                    ),
                )
                dataset = HistoricalBarDataset(manifest=manifest, bars=tuple(bars))
                t_norm = time.perf_counter()

                # Phase C.3: Bounded Parquet staging via LocalHistoricalDatasetStore.
                request.staging_dir.mkdir(parents=True, exist_ok=True)
                store = LocalHistoricalDatasetStore(request.staging_dir, parquet_min_rows=1)
                dataset_id: DatasetId = store.save(dataset)
                with localcontext(_HASH_CONTEXT):
                    loaded, lineage = store.load_with_lineage(
                        dataset_id, admit_manifest=require_fictional_manifest
                    )
                t_stage = time.perf_counter()

                # Phase C.4: Atomic PostgreSQL publication & uncertain-commit reconciliation.
                batch = prepare_fictional_batch(
                    loaded,
                    Instrument(inst_id, request.exchange, request.symbol),
                    request.instrument_kind,
                    {**lineage, "acquisition_plan_id": plan_id},
                    price_unit=request.price_unit,
                    volume_unit=request.volume_unit,
                )
                pub_status = OrchestrationStatus(
                    _publish_reconciled(conn, dsn, batch, authentic=False)
                )
                t_end = time.perf_counter()
                committed = pub_status in {
                    OrchestrationStatus.INGESTED,
                    OrchestrationStatus.ALREADY_INGESTED,
                    OrchestrationStatus.INGESTED_RECONCILED,
                }
                prepared_key = str(batch.parent["storage_key"])

                return OrchestrationResult(
                    status=pub_status,
                    committed=committed,
                    storage_key=prepared_key if committed else None,
                    prepared_storage_key=prepared_key,
                    source_dataset_id=str(dataset_id),
                    acquisition_plan_id=plan_id,
                    chunks_acquired=chunks_acquired,
                    chunks_reused=chunks_reused,
                    row_count=len(bars),
                    missing_interval_count=0,
                    qualification_status=str(batch.parent["qualification_status"]),
                    execution_valid=bool(batch.parent["execution_valid"]),
                    timings_ms={
                        "preflight_ms": round((t_preflight - t0) * 1000.0, 3),
                        "metadata_check_ms": round((t_meta - t_preflight) * 1000.0, 3),
                        "acquisition_ms": round((t_acq - t_meta) * 1000.0, 3),
                        "normalisation_ms": round((t_norm - t_acq) * 1000.0, 3),
                        "staging_ms": round((t_stage - t_norm) * 1000.0, 3),
                        "publication_ms": round((t_end - t_stage) * 1000.0, 3),
                        "total_ms": round((t_end - t0) * 1000.0, 3),
                    },
                )
        except _OrchestrationFailure as failure:
            t_end = time.perf_counter()
            return OrchestrationResult(
                status=failure.status,
                committed=False,
                storage_key=None,
                prepared_storage_key=None,
                source_dataset_id=None,
                acquisition_plan_id=plan_id,
                chunks_acquired=chunks_acquired,
                chunks_reused=chunks_reused,
                row_count=0,
                missing_interval_count=failure.missing_interval_count,
                qualification_status="FICTIONAL",
                execution_valid=False,
                timings_ms={"total_ms": round((t_end - t0) * 1000.0, 3)},
                error_code=failure.code,
                error_detail=failure.detail,
            )
        except HistoricalDatasetStoreError as exc:
            t_end = time.perf_counter()
            return OrchestrationResult(
                status=OrchestrationStatus.INTEGRITY_FAILED,
                committed=False,
                storage_key=None,
                prepared_storage_key=None,
                source_dataset_id=None,
                acquisition_plan_id=plan_id,
                chunks_acquired=chunks_acquired,
                chunks_reused=chunks_reused,
                row_count=0,
                missing_interval_count=0,
                qualification_status="FICTIONAL",
                execution_valid=False,
                timings_ms={"total_ms": round((t_end - t0) * 1000.0, 3)},
                error_code="STAGING_STORE_ERROR",
                error_detail=str(exc),
            )
        except MarketDataError as exc:
            t_end = time.perf_counter()
            msg = str(exc).lower()
            if "conflict" in msg:
                mapped = OrchestrationStatus.CONFLICT_REJECTED
            elif "payload differs" in msg or "digest" in msg:
                mapped = OrchestrationStatus.INTEGRITY_FAILED
            else:
                mapped = OrchestrationStatus.ACCESS_DENIED
            return OrchestrationResult(
                status=mapped,
                committed=False,
                storage_key=None,
                prepared_storage_key=None,
                source_dataset_id=None,
                acquisition_plan_id=plan_id,
                chunks_acquired=chunks_acquired,
                chunks_reused=chunks_reused,
                row_count=0,
                missing_interval_count=0,
                qualification_status="FICTIONAL",
                execution_valid=False,
                timings_ms={"total_ms": round((t_end - t0) * 1000.0, 3)},
                error_code="MARKET_DATA_ERROR",
                error_detail=str(exc),
            )
        except psycopg.Error as exc:
            t_end = time.perf_counter()
            return OrchestrationResult(
                status=OrchestrationStatus.NOT_COMMITTED_RETRY,
                committed=False,
                storage_key=None,
                prepared_storage_key=None,
                source_dataset_id=None,
                acquisition_plan_id=plan_id,
                chunks_acquired=chunks_acquired,
                chunks_reused=chunks_reused,
                row_count=0,
                missing_interval_count=0,
                qualification_status="FICTIONAL",
                execution_valid=False,
                timings_ms={"total_ms": round((t_end - t0) * 1000.0, 3)},
                error_code="DATABASE_ERROR",
                error_detail=type(exc).__name__,
            )
        except OSError as exc:
            t_end = time.perf_counter()
            return OrchestrationResult(
                status=OrchestrationStatus.INTEGRITY_FAILED,
                committed=False,
                storage_key=None,
                prepared_storage_key=None,
                source_dataset_id=None,
                acquisition_plan_id=plan_id,
                chunks_acquired=chunks_acquired,
                chunks_reused=chunks_reused,
                row_count=0,
                missing_interval_count=0,
                qualification_status="FICTIONAL",
                execution_valid=False,
                timings_ms={"total_ms": round((t_end - t0) * 1000.0, 3)},
                error_code="FILESYSTEM_IO_ERROR",
                error_detail=type(exc).__name__,
            )
        except ValueError as exc:
            t_end = time.perf_counter()
            return OrchestrationResult(
                status=OrchestrationStatus.VALIDATION_FAILED,
                committed=False,
                storage_key=None,
                prepared_storage_key=None,
                source_dataset_id=None,
                acquisition_plan_id=plan_id,
                chunks_acquired=chunks_acquired,
                chunks_reused=chunks_reused,
                row_count=0,
                missing_interval_count=0,
                qualification_status="FICTIONAL",
                execution_valid=False,
                timings_ms={"total_ms": round((t_end - t0) * 1000.0, 3)},
                error_code="NORMALISATION_ERROR",
                error_detail=str(exc),
            )
