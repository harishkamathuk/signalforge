"""Unit tests for offline SF-088 raw-evidence to bounded Parquet staging."""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from signalforge.research.delta_historical_dataset_acquisition import (
    SF088_END,
    SF088_START,
)
from signalforge.research.sf088_bounded_staging import (
    _exact_int_volume,
    _reject_protected_output,
    _validate_bounds,
    stage_sf088_bounded_parquet,
)


def test_validate_bounds_accepts_warmup_plus_is_window() -> None:
    start, end = _validate_bounds(
        datetime(2025, 10, 30, 0, 0, tzinfo=UTC),
        datetime(2026, 7, 1, 0, 0, tzinfo=UTC),
    )
    assert start == SF088_START
    assert end == datetime(2026, 7, 1, 0, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (datetime(2025, 10, 30, 0, 0), datetime(2025, 10, 30, 0, 5, tzinfo=UTC)),
        (datetime(2025, 10, 29, 23, 55, tzinfo=UTC), datetime(2025, 10, 30, 0, 5, tzinfo=UTC)),
        (datetime(2025, 10, 30, 0, 0, tzinfo=UTC), datetime(2026, 7, 1, 0, 5, tzinfo=UTC)),
        (datetime(2026, 7, 1, 0, 0, tzinfo=UTC), SF088_END),
        (datetime(2025, 10, 30, 0, 0, 30, tzinfo=UTC), datetime(2025, 10, 30, 0, 5, tzinfo=UTC)),
        (datetime(2025, 10, 30, 0, 0, tzinfo=UTC), datetime(2025, 10, 30, 0, 3, tzinfo=UTC)),
    ],
)
def test_validate_bounds_rejects_invalid_windows(start: datetime, end: datetime) -> None:
    with pytest.raises(ValueError):
        _validate_bounds(start, end)


def test_reject_protected_output_blocks_signalforge_data_and_generation_dir(tmp_path: Path) -> None:
    gen = tmp_path / "generation-0001"
    with pytest.raises(ValueError, match=r"\.signalforge-data"):
        _reject_protected_output(tmp_path / ".signalforge-data" / "staged", gen)
    with pytest.raises(ValueError, match="generation directory"):
        _reject_protected_output(gen / "sub", gen)
    allowed = _reject_protected_output(tmp_path / "staged", gen)
    assert allowed == (tmp_path / "staged").resolve()


def test_exact_int_volume_rejects_fractional_and_negative() -> None:
    ts = datetime(2025, 10, 30, 0, 0, tzinfo=UTC)
    assert _exact_int_volume(Decimal("0"), ts) == 0
    assert _exact_int_volume(Decimal("42.0"), ts) == 42
    with pytest.raises(ValueError):
        _exact_int_volume(Decimal("1.5"), ts)
    with pytest.raises(ValueError):
        _exact_int_volume(Decimal("-1"), ts)


def test_stage_requires_explicit_units(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="price_unit and volume_unit"):
        stage_sf088_bounded_parquet(
            tmp_path / "generation-0001",
            tmp_path / "out",
            start=SF088_START,
            end=datetime(2025, 10, 30, 0, 5, tzinfo=UTC),
            price_unit=" ",
            volume_unit="CONTRACT_COUNT",
        )


def test_stage_rejects_non_contract_volume_unit(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="CONTRACT_COUNT"):
        stage_sf088_bounded_parquet(
            tmp_path / "generation-0001",
            tmp_path / "out",
            start=SF088_START,
            end=datetime(2025, 10, 30, 0, 5, tzinfo=UTC),
            price_unit="USD",
            volume_unit="BTC",
        )


def test_stage_never_opens_oos_chunks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json
    from hashlib import sha256
    from typing import Any

    from signalforge.research.delta_historical_dataset_acquisition import (
        SF088_ACQUISITION_VERSION,
        SF088_EXPECTED_MINUTES,
        SF088_SYMBOL,
        _candle_semantic_sha256,
        _sha256_json,
        build_sf088_chunk_plan,
    )
    from signalforge.research.delta_historical_qualification import (
        DeltaRawCapture,
        parse_delta_candles_response,
        parse_delta_product_response,
    )

    gen = tmp_path / "generation-0001"
    for p in ("pass-1", "pass-2"):
        (gen / p).mkdir(parents=True)

    product_payload = json.dumps(
        {
            "success": True,
            "result": {
                "id": 27,
                "symbol": SF088_SYMBOL,
                "contract_type": "perpetual_futures",
                "contract_unit_currency": "BTC",
                "quoting_asset": {"symbol": "USD"},
                "settling_asset": {"symbol": "USD"},
                "tick_size": "0.5",
                "contract_value": "0.001",
            },
        }
    ).encode("utf-8")
    product_sha = sha256(product_payload).hexdigest()
    product_url = f"https://api.india.delta.exchange/v2/products/{SF088_SYMBOL}"
    product_meta = {
        "request_url": product_url,
        "acquired_at": "2026-11-01T00:00:00+00:00",
        "raw_sha256": product_sha,
        "acquisition_version": SF088_ACQUISITION_VERSION,
    }
    parsed_product = parse_delta_product_response(
        DeltaRawCapture(
            request_url=product_url,
            acquired_at=datetime(2026, 11, 1, tzinfo=UTC),
            content_sha256=product_sha,
            content=product_payload,
        ),
        expected_symbol=SF088_SYMBOL,
    )

    start_ts = int(SF088_START.timestamp())
    candles_payload = json.dumps(
        {
            "success": True,
            "result": [
                {
                    "time": start_ts + i * 60,
                    "open": 100.0,
                    "high": 101.0,
                    "low": 99.0,
                    "close": 100.5,
                    "volume": 10 + i,
                }
                for i in range(5)
            ],
        }
    ).encode("utf-8")
    chunk0_raw_sha = sha256(candles_payload).hexdigest()
    chunk0_url = "https://api.india.delta.exchange/v2/history/candles?symbol=BTCUSD"
    chunk0_meta = {
        "request_url": chunk0_url,
        "acquired_at": "2026-11-01T00:00:00+00:00",
        "raw_sha256": chunk0_raw_sha,
        "acquisition_version": SF088_ACQUISITION_VERSION,
    }
    chunk0_semantic = _candle_semantic_sha256(
        parse_delta_candles_response(
            DeltaRawCapture(
                request_url=chunk0_url,
                acquired_at=datetime(2026, 11, 1, tzinfo=UTC),
                content_sha256=chunk0_raw_sha,
                content=candles_payload,
            )
        )
    )

    plan = build_sf088_chunk_plan()
    for p in ("pass-1", "pass-2"):
        (gen / p / "product.json").write_bytes(product_payload)
        (gen / p / "product.meta.json").write_text(json.dumps(product_meta), encoding="utf-8")
        (gen / p / "chunk-000000.json").write_bytes(candles_payload)
        (gen / p / "chunk-000000.meta.json").write_text(json.dumps(chunk0_meta), encoding="utf-8")

    raw_hashes = [chunk0_raw_sha] + ["0" * 64] * (len(plan) - 1)
    sem_hashes = [chunk0_semantic] + ["0" * 64] * (len(plan) - 1)
    report: dict[str, Any] = {
        "mode": "EVIDENCE_ONLY",
        "generation_namespace": "generation-0001",
        "source_product_id": 27,
        "source_symbol": SF088_SYMBOL,
        "source_api_origin": parsed_product.api_origin,
        "source_product_semantic_sha256": parsed_product.semantic_sha256,
        "acquisition_version": SF088_ACQUISITION_VERSION,
        "frozen_start": SF088_START.isoformat(),
        "frozen_end": SF088_END.isoformat(),
        "expected_minutes": SF088_EXPECTED_MINUTES,
        "chunk_identities": [c.identity for c in plan],
        "chunk_count_per_pass": len(plan),
        "first_pass_raw_sha256": raw_hashes,
        "second_pass_raw_sha256": raw_hashes,
        "first_pass_semantic_sha256": sem_hashes,
        "second_pass_semantic_sha256": sem_hashes,
    }
    report["report_sha256"] = _sha256_json(report)
    (gen / "evidence-only-report.json").write_text(json.dumps(report), encoding="utf-8")

    opened: list[str] = []
    original_open = Path.open

    def spy_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        if "chunk-" in self.name:
            opened.append(self.name)
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", spy_open)

    result = stage_sf088_bounded_parquet(
        gen,
        tmp_path / "staged",
        start=SF088_START,
        end=datetime(2025, 10, 30, 0, 5, tzinfo=UTC),
        price_unit="USD",
        volume_unit="CONTRACT_COUNT",
    )
    assert result["row_count"] == 5
    assert result["chunks_read"] == 1
    assert result["volume_unit"] == "CONTRACT_COUNT"
    assert all(name.startswith("chunk-000000.") for name in opened)
