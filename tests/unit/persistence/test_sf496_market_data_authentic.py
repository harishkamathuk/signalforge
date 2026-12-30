"""Synthetic unit tests for SF496 bounded authentic market-data admission and DB separation."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.engine import make_url

from signalforge.domain.ids import InstrumentId
from signalforge.domain.instruments import Instrument
from signalforge.domain.time import CandleInterval
from signalforge.persistence import market_data
from signalforge.persistence.market_data import (
    MarketDataError,
    authentic_manifest_admitter,
    prepare_authentic_batch,
    require_authentic_manifest,
    verify,
)
from signalforge.persistence.market_data_cli import (
    DISPOSABLE_DB_MARKER,
    LOCAL_MARKET_DATA_DB_MARKER,
    _require_database_marker,
    _require_database_url,
    main,
)
from signalforge.research.historical_bars import load_historical_bar_fixture
from signalforge.research.historical_dataset_store import (
    HistoricalDatasetStoreError,
    LocalHistoricalDatasetStore,
)
from signalforge.research.historical_grid import HistoricalBarGrid

FIXTURE = Path(__file__).resolve().parents[3] / "examples/research/historical-bars-one-session.json"


@pytest.fixture
def synthetic_authentic_source():
    source = load_historical_bar_fixture(FIXTURE)
    start = datetime(2025, 10, 30, 0, 0, tzinfo=UTC)
    inst_id = InstrumentId("DELTA_INDIA:BTCUSD")
    bars = tuple(
        replace(
            bar,
            instrument_id=inst_id,
            interval=CandleInterval(
                start=start + timedelta(minutes=i),
                end=start + timedelta(minutes=i + 1),
            ),
            source_provider="delta-india",
            provider_timestamp_interpreted=start + timedelta(minutes=i),
        )
        for i, bar in enumerate(source.bars)
    )
    end = start + timedelta(minutes=len(bars))
    manifest = replace(
        source.manifest,
        provider="delta-india",
        acquisition_adapter="sf088-evidence-only-offline-staging",
        instrument_id=inst_id,
        requested_instrument="BTCUSD#27",
        resolved_provider_instrument="BTCUSD#27",
        requested_start=start,
        requested_end=end,
        returned_start=bars[0].interval.start,
        returned_end=bars[-1].interval.end,
        expected_session_dates=(),
        grid=HistoricalBarGrid(
            grid_id="sf088-synth",
            version="1",
            coverage=(CandleInterval(start=start, end=end),),
        ),
        limitations=(
            "UNQUALIFIED_HISTORICAL_METADATA",
            "RAW_DIAGNOSTIC",
            "EXECUTION_VALID=FALSE",
            "price_unit=USD",
            "volume_unit=CONTRACT_COUNT",
        ),
        acquisition_evidence=(
            "staging_contract=sf088-bounded-parquet-staging-v1",
            "two_pass_semantic_match=true",
        ),
    )
    return replace(source, manifest=manifest, bars=bars)


def test_authentic_batch_preserves_unqualified_and_diagnostic_contract(
    synthetic_authentic_source, tmp_path
):
    store = LocalHistoricalDatasetStore(tmp_path, parquet_min_rows=1)
    key = store.save(synthetic_authentic_source)
    start = synthetic_authentic_source.bars[0].interval.start
    end = start + timedelta(minutes=3)
    loaded, lineage = store.load_with_lineage(
        key,
        admit_manifest=authentic_manifest_admitter(
            window=(start, end), price_unit="USD", volume_unit="CONTRACT_COUNT"
        ),
    )
    batch = prepare_authentic_batch(
        loaded,
        Instrument(loaded.manifest.instrument_id, "DELTA_INDIA", "BTCUSD"),
        "PERPETUAL",
        lineage,
        metadata_qualification_status="UNQUALIFIED_HISTORICAL_METADATA",
        price_unit="USD",
        volume_unit="CONTRACT_COUNT",
        window=(start, end),
    )
    assert batch.parent["classification"] == "AUTHENTIC"
    assert batch.parent["kind"] == "BOUNDED"
    assert batch.parent["canonical_dataset_id"] is None
    assert batch.parent["execution_valid"] is False
    assert batch.parent["qualification_status"] == "UNQUALIFIED_HISTORICAL_METADATA"
    assert batch.parent["price_unit"] == "USD"
    assert batch.parent["volume_unit"] == "CONTRACT_COUNT"
    assert batch.parent["manifest"]["admission"] == "AUTHENTIC"
    assert "RAW_DIAGNOSTIC" in batch.parent["manifest"]["limitations"]
    assert batch.parent["lineage"]["instrument"]["metadata_qualification_status"] == (
        "UNQUALIFIED_HISTORICAL_METADATA"
    )
    assert len(batch.bars) == 3


def test_rev05_rejects_mixed_or_full_year_container_before_parquet_open(
    synthetic_authentic_source, tmp_path, monkeypatch
):
    # Container covers OOS (requested_end = 2026-10-30), even though caller asks for IS window.
    mixed_grid = HistoricalBarGrid(
        grid_id="sf088-mixed",
        version="1",
        coverage=(
            CandleInterval(
                start=datetime(2025, 10, 30, 0, 0, tzinfo=UTC),
                end=datetime(2026, 10, 30, 0, 0, tzinfo=UTC),
            ),
        ),
    )
    mixed = replace(
        synthetic_authentic_source,
        manifest=replace(
            synthetic_authentic_source.manifest,
            requested_end=datetime(2026, 10, 30, 0, 0, tzinfo=UTC),
            missing_interval_count=(
                mixed_grid.expected_minute_count - len(synthetic_authentic_source.bars)
            ),
            grid=mixed_grid,
        ),
    )
    store = LocalHistoricalDatasetStore(tmp_path, parquet_min_rows=1)
    mixed_key = store.save(mixed)

    opened_paths: list[Path] = []
    original_open = Path.open

    def tracking_open(self: Path, *args: Any, **kwargs: Any):
        opened_paths.append(self)
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", tracking_open)

    start = datetime(2025, 10, 30, 0, 0, tzinfo=UTC)
    end = datetime(2025, 10, 30, 0, 3, tzinfo=UTC)
    with pytest.raises(HistoricalDatasetStoreError) as exc:
        store.load_with_lineage(
            mixed_key,
            admit_manifest=authentic_manifest_admitter(
                window=(start, end), price_unit="USD", volume_unit="CONTRACT_COUNT"
            ),
        )
    assert isinstance(exc.value.__cause__, MarketDataError)
    assert "mixed/OOS" in str(exc.value.__cause__)
    assert (tmp_path / str(mixed_key) / "bars.parquet") not in opened_paths


def test_rev06_rejects_unapproved_source_or_contradictory_units_before_parquet_open(
    synthetic_authentic_source, tmp_path, monkeypatch
):
    store = LocalHistoricalDatasetStore(tmp_path, parquet_min_rows=1)
    auth_key = store.save(synthetic_authentic_source)

    opened_paths: list[Path] = []
    original_open = Path.open

    def tracking_open(self: Path, *args: Any, **kwargs: Any):
        opened_paths.append(self)
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", tracking_open)

    start = synthetic_authentic_source.bars[0].interval.start
    end = start + timedelta(minutes=2)

    # Contradictory caller volume_unit (BTC instead of CONTRACT_COUNT)
    with pytest.raises(HistoricalDatasetStoreError) as exc:
        store.load_with_lineage(
            auth_key,
            admit_manifest=authentic_manifest_admitter(
                window=(start, end), price_unit="USD", volume_unit="BTC"
            ),
        )
    assert isinstance(exc.value.__cause__, MarketDataError)
    assert "volume_unit" in str(exc.value.__cause__)
    assert (tmp_path / str(auth_key) / "bars.parquet") not in opened_paths

    # Unapproved provider/adapter
    with pytest.raises(MarketDataError, match="approved SF-088 source"):
        require_authentic_manifest(
            {"provider": "fixture", "acquisition_adapter": "repository-fixture"}
        )

    # Contradictory caller instrument metadata
    with pytest.raises(MarketDataError, match="Caller instrument metadata"):
        prepare_authentic_batch(
            synthetic_authentic_source,
            Instrument(synthetic_authentic_source.manifest.instrument_id, "NSE", "TEST"),
            "EQUITY",
            {"source_manifest_sha256": "a" * 64},
            metadata_qualification_status="UNQUALIFIED_HISTORICAL_METADATA",
            price_unit="USD",
            volume_unit="CONTRACT_COUNT",
            window=(start, end),
        )


def test_rev07_verify_enforces_classification_before_reading_candles(monkeypatch):
    class _FakeConn:
        def execute(self, _query: str, _params: Any = None) -> Any:
            class _Result:
                def fetchone(self) -> dict[str, Any]:
                    return {
                        "storage_key": "a" * 64,
                        "classification": "FICTIONAL",
                        "execution_valid": False,
                    }

            return _Result()

    def _fail_read_bars(*_args: Any, **_kwargs: Any) -> Any:
        pytest.fail("_read_bars must not be called when classification mismatches")

    monkeypatch.setattr(market_data, "_read_bars", _fail_read_bars)

    with pytest.raises(MarketDataError, match="classification does not match"):
        verify(_FakeConn(), "a" * 64, expected_classification="AUTHENTIC")  # type: ignore[arg-type]


def test_database_url_and_marker_separation():
    with pytest.raises(MarketDataError, match="signalforge_test"):
        _require_database_url(
            make_url("postgresql://localhost/signalforge_test"), authentic=True
        )
    with pytest.raises(MarketDataError, match="local PostgreSQL"):
        _require_database_url(
            make_url("postgresql://db.example.com/signalforge_market_data"), authentic=True
        )
    _require_database_url(
        make_url("postgresql://127.0.0.1/signalforge_market_data"), authentic=True
    )

    with pytest.raises(MarketDataError, match="disposable"):
        _require_database_url(
            make_url("postgresql://localhost/signalforge_market_data"), authentic=False
        )
    _require_database_url(
        make_url("postgresql://localhost/signalforge_test"), authentic=False
    )

    class _FakeConn:
        def __init__(self, marker: str | None) -> None:
            self._marker = marker

        def execute(self, _query: str) -> Any:
            marker = self._marker

            class _Result:
                def fetchone(self) -> dict[str, str] | None:
                    return None if marker is None else {"description": marker}

            return _Result()

    _require_database_marker(_FakeConn(LOCAL_MARKET_DATA_DB_MARKER), authentic=True)  # type: ignore[arg-type]
    _require_database_marker(_FakeConn(DISPOSABLE_DB_MARKER), authentic=False)  # type: ignore[arg-type]

    with pytest.raises(MarketDataError, match="Local market-data database marker"):
        _require_database_marker(_FakeConn(DISPOSABLE_DB_MARKER), authentic=True)  # type: ignore[arg-type]
    with pytest.raises(MarketDataError, match="Disposable database marker"):
        _require_database_marker(_FakeConn(LOCAL_MARKET_DATA_DB_MARKER), authentic=False)  # type: ignore[arg-type]


def test_cli_authentic_rejects_signalforge_test_before_connect(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/signalforge_test")
    rc = main(
        [
            "ingest",
            "--authentic",
            "--store-dir",
            str(tmp_path),
            "--dataset-id",
            "a" * 64,
            "--exchange",
            "DELTA_INDIA",
            "--symbol",
            "BTCUSD",
            "--instrument-kind",
            "PERPETUAL",
            "--price-unit",
            "USD",
            "--volume-unit",
            "CONTRACT_COUNT",
            "--metadata-qualification-status",
            "UNQUALIFIED_HISTORICAL_METADATA",
            "--window",
            datetime(2025, 10, 30, 0, 0, tzinfo=UTC).isoformat(),
            datetime(2025, 10, 30, 0, 5, tzinfo=UTC).isoformat(),
        ]
    )
    assert rc == 1
    assert json.loads(capsys.readouterr().out) == {
        "status": "FAILED",
        "error_type": "MarketDataError",
    }


@pytest.mark.parametrize(
    ("flag", "bad_value"),
    [
        ("--exchange", "NSE"),
        ("--symbol", "ETHUSD"),
        ("--instrument-kind", "EQUITY"),
        ("--metadata-qualification-status", "QUALIFIED"),
        ("--price-unit", "INR"),
        ("--volume-unit", "BTC"),
    ],
)
def test_cli_authentic_rejects_contradictory_caller_metadata_before_parquet_open(
    synthetic_authentic_source, tmp_path, monkeypatch, capsys, flag, bad_value
):
    from signalforge.persistence import market_data_cli

    store = LocalHistoricalDatasetStore(tmp_path, parquet_min_rows=1)
    key = str(store.save(synthetic_authentic_source))
    parquet_path = tmp_path / key / "bars.parquet"

    class _FakeConn:
        def __enter__(self) -> _FakeConn:
            return self

        def __exit__(self, *_args: Any) -> None:
            return None

        def execute(self, _query: str) -> Any:
            class _Result:
                def fetchone(self) -> dict[str, str]:
                    return {"description": LOCAL_MARKET_DATA_DB_MARKER}

            return _Result()

    monkeypatch.setenv("DATABASE_URL", "postgresql://127.0.0.1/signalforge_market_data")
    monkeypatch.setattr(market_data_cli.psycopg, "connect", lambda *_a, **_kw: _FakeConn())

    original_open = Path.open

    def fail_parquet_open(self: Path, *args: Any, **kwargs: Any):
        if self == parquet_path:
            pytest.fail("bars.parquet opened despite contradictory caller metadata")
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_parquet_open)

    argv_map = {
        "--store-dir": str(tmp_path),
        "--dataset-id": key,
        "--exchange": "DELTA_INDIA",
        "--symbol": "BTCUSD",
        "--instrument-kind": "PERPETUAL",
        "--price-unit": "USD",
        "--volume-unit": "CONTRACT_COUNT",
        "--metadata-qualification-status": "UNQUALIFIED_HISTORICAL_METADATA",
    }
    argv_map[flag] = bad_value
    argv = ["ingest", "--authentic"]
    for k, v in argv_map.items():
        argv.extend([k, v])
    argv.extend(
        [
            "--window",
            synthetic_authentic_source.bars[0].interval.start.isoformat(),
            (synthetic_authentic_source.bars[0].interval.start + timedelta(minutes=2)).isoformat(),
        ]
    )

    assert main(argv) == 1
    assert json.loads(capsys.readouterr().out) == {
        "status": "FAILED",
        "error_type": "MarketDataError",
    }
