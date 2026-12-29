"""Offline SF-088 raw-evidence to bounded canonical Parquet staging.

Reads an already-captured, immutable SF-088 ``evidence-only/generation-0001``
directory after independent two-pass audit verification, slices strictly to the
authorised half-open UTC ``[start, end)`` window, and writes a canonical Parquet
dataset via :class:`LocalHistoricalDatasetStore`.

This module never contacts a provider, never runs strict historical product
qualification, never writes inside ``.signalforge-data``, and never sets
``execution_valid`` to true.
"""
from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from signalforge.domain.ids import DatasetId, InstrumentId
from signalforge.domain.market import CandleQuality
from signalforge.domain.money import Price
from signalforge.domain.time import CandleInterval, require_aware, to_utc
from signalforge.research.delta_historical_dataset_acquisition import (
    SF088_ACQUISITION_VERSION,
    SF088_END,
    SF088_EXPECTED_MINUTES,
    SF088_START,
    SF088_SYMBOL,
    _candle_semantic_sha256,
    _sha256_json,
    _verify_evidence_source_url,
    build_sf088_chunk_plan,
)
from signalforge.research.delta_historical_evidence_audit import _load_capture
from signalforge.research.delta_historical_qualification import (
    parse_delta_candles_response,
    parse_delta_product_response,
)
from signalforge.research.historical_bars import (
    CorporateActionPolicy,
    HistoricalBar,
    HistoricalBarDataset,
    HistoricalDatasetManifest,
    HistoricalPriceBasis,
)
from signalforge.research.historical_dataset_store import LocalHistoricalDatasetStore
from signalforge.research.historical_grid import HistoricalBarGrid

STAGING_CONTRACT = "sf088-bounded-parquet-staging-v1"
CANONICALISATION_VERSION = "sf088-bounded-staging-v1"
UNQUALIFIED_STATUS = "UNQUALIFIED_HISTORICAL_METADATA"
EXPECTED_PRICE_UNIT = "USD"
EXPECTED_VOLUME_UNIT = "CONTRACT_COUNT"
SF496_AUTHORISED_START = SF088_START
SF496_AUTHORISED_END = datetime(2026, 7, 1, 0, 0, tzinfo=UTC)
_ONE_MINUTE = timedelta(minutes=1)
_FIVE_MINUTES = timedelta(minutes=5)


def _validate_bounds(start: datetime, end: datetime) -> tuple[datetime, datetime]:
    require_aware(start)
    require_aware(end)
    start_utc, end_utc = to_utc(start), to_utc(end)
    if any(instant.second or instant.microsecond for instant in (start_utc, end_utc)):
        raise ValueError("staging bounds must align to exact UTC minutes")
    if not SF496_AUTHORISED_START <= start_utc < end_utc <= SF496_AUTHORISED_END:
        raise ValueError(
            "staging bounds must lie inside owner-authorised warmup+IS window "
            f"[{SF496_AUTHORISED_START.isoformat()}, {SF496_AUTHORISED_END.isoformat()})"
        )
    if (end_utc - start_utc) % _FIVE_MINUTES != timedelta(0):
        raise ValueError("staging window length must be a multiple of 5 minutes")
    return start_utc, end_utc


def _reject_protected_output(output_dir: Path, generation_root: Path) -> Path:
    resolved = output_dir.expanduser().resolve(strict=False)
    if ".signalforge-data" in resolved.parts:
        raise ValueError("refusing to write staged Parquet inside .signalforge-data")
    if resolved == generation_root or generation_root in resolved.parents:
        raise ValueError("refusing to write staged Parquet inside generation directory")
    return resolved


def _exact_int_volume(value: Decimal, timestamp_utc: datetime) -> int:
    if value < 0 or value != value.to_integral_value():
        raise ValueError(
            f"non-integer or negative volume at {timestamp_utc.isoformat()}: {value}"
        )
    return int(value)


def stage_sf088_bounded_parquet(
    generation_dir: Path,
    output_dir: Path,
    *,
    start: datetime,
    end: datetime,
    price_unit: str,
    volume_unit: str,
) -> dict[str, object]:
    """Audit SF-088 raw evidence and stage only ``[start, end)`` as Parquet.

    Args:
        generation_dir: Existing immutable SF-088 ``generation-0001`` directory.
        output_dir: Target directory for ``LocalHistoricalDatasetStore`` (must be
            outside ``.signalforge-data``).
        start: Inclusive UTC window start (minute-aligned).
        end: Exclusive UTC window end (minute-aligned, 5-minute multiple span).
        price_unit: Explicit owner-confirmed price unit (never inferred).
        volume_unit: Explicit owner-confirmed volume unit (never inferred).

    Returns:
        Summary dictionary including ``dataset_id``, row count, bounds, units,
        and explicit unqualified provenance markers.

    Raises:
        ValueError: If audit verification, bounds, units, volume integrality,
            or consecutive UTC minute coverage fail.
    """
    price_unit_clean = price_unit.strip()
    volume_unit_clean = volume_unit.strip()
    if not price_unit_clean or not volume_unit_clean:
        raise ValueError("explicit non-empty price_unit and volume_unit are required")
    if price_unit_clean != EXPECTED_PRICE_UNIT:
        raise ValueError(f"SF-088 BTCUSD price_unit must be {EXPECTED_PRICE_UNIT}")
    if volume_unit_clean != EXPECTED_VOLUME_UNIT:
        raise ValueError(
            f"SF-088 BTCUSD volume is integer contract quantity; "
            f"volume_unit must be {EXPECTED_VOLUME_UNIT}"
        )

    start_utc, end_utc = _validate_bounds(start, end)
    root = generation_dir.resolve(strict=True)
    out_root = _reject_protected_output(output_dir, root)

    plan = build_sf088_chunk_plan()
    report = json.loads((root / "evidence-only-report.json").read_text(encoding="utf-8"))
    expected_report_hash = _sha256_json(
        {k: v for k, v in report.items() if k != "report_sha256"}
    )
    if (
        root.name != "generation-0001"
        or report.get("report_sha256") != expected_report_hash
        or report.get("mode") != "EVIDENCE_ONLY"
        or report.get("generation_namespace") != root.name
        or report.get("source_product_id") != 27
        or report.get("source_symbol") != SF088_SYMBOL
        or report.get("acquisition_version") != SF088_ACQUISITION_VERSION
        or report.get("frozen_start") != SF088_START.isoformat()
        or report.get("frozen_end") != SF088_END.isoformat()
        or report.get("expected_minutes") != SF088_EXPECTED_MINUTES
        or report.get("chunk_identities") != [chunk.identity for chunk in plan]
        or report.get("chunk_count_per_pass") != len(plan)
    ):
        raise ValueError(
            "bounded staging requires complete, report-verified SF-088 generation-0001"
        )

    products = []
    for pass_num in (1, 2):
        product_capture, product_meta = _load_capture(
            root / f"pass-{pass_num}" / "product.json",
            root / f"pass-{pass_num}" / "product.meta.json",
        )
        _verify_evidence_source_url(
            product_capture.request_url, path=f"/v2/products/{SF088_SYMBOL}"
        )
        if product_meta.get("acquisition_version") != SF088_ACQUISITION_VERSION:
            raise ValueError(f"pass-{pass_num} product acquisition version mismatch")
        parsed_product = parse_delta_product_response(
            product_capture, expected_symbol=SF088_SYMBOL
        )
        if (
            parsed_product.product_id != 27
            or parsed_product.symbol != SF088_SYMBOL
            or parsed_product.semantic_sha256 != report["source_product_semantic_sha256"]
            or parsed_product.api_origin != report["source_api_origin"]
        ):
            raise ValueError(f"pass-{pass_num} product identity contradicts evidence report")
        products.append(parsed_product)
    product = products[0]

    instrument_id = InstrumentId(f"DELTA_INDIA:{SF088_SYMBOL}")
    expected_minutes = int((end_utc - start_utc) / _ONE_MINUTE)
    bars: list[HistoricalBar] = []
    acquired_at: datetime | None = None
    chunks_read = 0

    for chunk in plan:
        # Never open or parse chunks that lie completely outside [start_utc, end_utc).
        if chunk.end <= start_utc or chunk.start >= end_utc:
            continue
        if chunk.end > SF496_AUTHORISED_END:
            raise ValueError(
                f"chunk {chunk.index} straddles authorised OOS boundary "
                f"({chunk.end.isoformat()} > {SF496_AUTHORISED_END.isoformat()})"
            )
        chunks_read += 1
        p1_prefix = root / "pass-1" / f"chunk-{chunk.index:06d}"
        capture, _ = _load_capture(
            p1_prefix.with_suffix(".json"),
            p1_prefix.with_suffix(".meta.json"),
        )
        if capture.content_sha256 != report["first_pass_raw_sha256"][chunk.index]:
            raise ValueError(f"pass-1 chunk {chunk.index}: raw digest changed after report")
        candles = parse_delta_candles_response(capture)
        p1_semantic = _candle_semantic_sha256(candles)
        if p1_semantic != report["first_pass_semantic_sha256"][chunk.index]:
            raise ValueError(f"pass-1 chunk {chunk.index}: semantic digest changed after report")

        p2_prefix = root / "pass-2" / f"chunk-{chunk.index:06d}"
        p2_capture, _ = _load_capture(
            p2_prefix.with_suffix(".json"),
            p2_prefix.with_suffix(".meta.json"),
        )
        if p2_capture.content_sha256 != report["second_pass_raw_sha256"][chunk.index]:
            raise ValueError(f"pass-2 chunk {chunk.index}: raw digest changed after report")
        p2_semantic = _candle_semantic_sha256(parse_delta_candles_response(p2_capture))
        if p2_semantic != report["second_pass_semantic_sha256"][chunk.index] or (
            p2_semantic != p1_semantic
        ):
            raise ValueError(f"pass-2 chunk {chunk.index}: two-pass semantic mismatch")

        if acquired_at is None or capture.acquired_at > acquired_at:
            acquired_at = capture.acquired_at

        for candle in sorted(candles, key=lambda item: item.time):
            candle_start = candle.start_utc
            if not (start_utc <= candle_start < end_utc):
                continue
            bars.append(
                HistoricalBar(
                    instrument_id=instrument_id,
                    interval=CandleInterval(start=candle_start, end=candle_start + _ONE_MINUTE),
                    open=Price(candle.open),
                    high=Price(candle.high),
                    low=Price(candle.low),
                    close=Price(candle.close),
                    volume=_exact_int_volume(candle.volume, candle_start),
                    quality=CandleQuality.VALID,
                    source_provider="delta-india",
                    source_record_count=1,
                    provider_timestamp_raw=str(candle.time),
                    provider_timestamp_interpreted=candle_start,
                    canonicalisation_version=CANONICALISATION_VERSION,
                )
            )

    if len(bars) != expected_minutes:
        raise ValueError(
            f"expected {expected_minutes} bars in window, got {len(bars)}"
        )
    for index, bar in enumerate(bars):
        expected_start = start_utc + index * _ONE_MINUTE
        if bar.interval.start != expected_start:
            raise ValueError(
                f"non-consecutive minute at index {index}: "
                f"expected {expected_start.isoformat()}, got {bar.interval.start.isoformat()}"
            )

    grid = HistoricalBarGrid(
        grid_id=f"sf088-{start_utc.strftime('%Y%m%dT%H%MZ')}-{end_utc.strftime('%Y%m%dT%H%MZ')}",
        version="1",
        coverage=(CandleInterval(start=start_utc, end=end_utc),),
    )
    resolved_instrument = f"{product.symbol}#{product.product_id}"
    limitations = (
        UNQUALIFIED_STATUS,
        "RAW_DIAGNOSTIC",
        "EXECUTION_VALID=FALSE",
        f"price_unit={price_unit_clean}",
        f"volume_unit={volume_unit_clean}",
    )
    evidence = (
        f"staging_contract={STAGING_CONTRACT}",
        f"source_generation={root.name}",
        f"source_report_sha256={report['report_sha256']}",
        f"source_product_semantic_sha256={product.semantic_sha256}",
        "source_audit_status=BOUNDED_TWO_PASS_VERIFIED",
        "two_pass_semantic_match=true",
    )
    manifest = HistoricalDatasetManifest(
        provider="delta-india",
        acquisition_adapter="sf088-evidence-only-offline-staging",
        acquisition_version=SF088_ACQUISITION_VERSION,
        requested_instrument=resolved_instrument,
        resolved_provider_instrument=resolved_instrument,
        instrument_id=instrument_id,
        requested_start=start_utc,
        requested_end=end_utc,
        returned_start=bars[0].interval.start,
        returned_end=bars[-1].interval.end,
        interval_minutes=1,
        acquired_at=acquired_at or datetime.now(UTC),
        provider_timestamp_representation="epoch_seconds_candle_open",
        timezone_interpretation="UTC",
        canonicalisation_version=CANONICALISATION_VERSION,
        expected_session_dates=(),
        raw_row_count=len(bars),
        canonical_row_count=len(bars),
        missing_interval_count=0,
        duplicate_observation_count=0,
        corrupt_rejected_count=0,
        corporate_action_policy=CorporateActionPolicy.NOT_APPLICABLE,
        limitations=limitations,
        grid=grid,
        price_basis=HistoricalPriceBasis.TRADED,
        acquisition_evidence=evidence,
    )
    dataset = HistoricalBarDataset(manifest=manifest, bars=tuple(bars))

    out_root.mkdir(parents=True, exist_ok=True)
    store = LocalHistoricalDatasetStore(out_root, parquet_min_rows=1)
    store.save(dataset)
    dataset_id: DatasetId = dataset.dataset_id
    return {
        "staging_contract": STAGING_CONTRACT,
        "dataset_id": str(dataset_id),
        "output_dir": str(out_root),
        "dataset_dir": str(out_root / str(dataset_id)),
        "instrument": resolved_instrument,
        "start_utc": start_utc.isoformat(),
        "end_utc": end_utc.isoformat(),
        "row_count": len(bars),
        "chunks_read": chunks_read,
        "price_unit": price_unit_clean,
        "volume_unit": volume_unit_clean,
        "classification": "AUTHENTIC",
        "qualification_status": UNQUALIFIED_STATUS,
        "execution_valid": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Stage a bounded UTC window of audited SF-088 raw evidence to Parquet."
    )
    parser.add_argument("--generation-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--start", required=True, help="Inclusive UTC ISO-8601 instant")
    parser.add_argument("--end", required=True, help="Exclusive UTC ISO-8601 instant")
    parser.add_argument("--price-unit", required=True)
    parser.add_argument("--volume-unit", required=True)
    args = parser.parse_args(argv)
    result = stage_sf088_bounded_parquet(
        args.generation_dir,
        args.output_dir,
        start=datetime.fromisoformat(args.start),
        end=datetime.fromisoformat(args.end),
        price_unit=args.price_unit,
        volume_unit=args.volume_unit,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
