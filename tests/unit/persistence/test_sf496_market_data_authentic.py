"""Synthetic unit tests for SF496 bounded authentic market-data admission and DB separation."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.engine import make_url

from signalforge.domain.instruments import Instrument
from signalforge.persistence.market_data import (
    MarketDataError,
    authentic_manifest_admitter,
    prepare_authentic_batch,
    require_authentic_manifest,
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

FIXTURE = Path(__file__).resolve().parents[3] / "examples/research/historical-bars-one-session.json"


@pytest.fixture
def synthetic_authentic_source():
    source = load_historical_bar_fixture(FIXTURE)
    manifest = replace(
        source.manifest,
        provider="synthetic-exchange-feed",
        acquisition_adapter="synthetic-csv-adapter",
        limitations=(
            "UNQUALIFIED_HISTORICAL_METADATA",
            "RAW_DIAGNOSTIC_ONLY_NOT_EXECUTION_VALID",
        ),
    )
    bars = tuple(replace(bar, source_provider="synthetic-exchange-feed") for bar in source.bars)
    return replace(source, manifest=manifest, bars=bars)


def test_authentic_batch_preserves_unqualified_and_diagnostic_contract(
    synthetic_authentic_source, tmp_path
):
    store = LocalHistoricalDatasetStore(tmp_path, parquet_min_rows=1)
    key = store.save(synthetic_authentic_source)
    start = synthetic_authentic_source.bars[0].interval.start
    end = start + timedelta(minutes=3)
    loaded, lineage = store.load_with_lineage(
        key, admit_manifest=authentic_manifest_admitter(window=(start, end))
    )
    batch = prepare_authentic_batch(
        loaded,
        Instrument(loaded.manifest.instrument_id, "SYNTH", "TEST"),
        "PERPETUAL",
        lineage,
        metadata_qualification_status="UNQUALIFIED_HISTORICAL_METADATA",
        price_unit="USD",
        volume_unit="CONTRACTS",
        window=(start, end),
    )
    assert batch.parent["classification"] == "AUTHENTIC"
    assert batch.parent["kind"] == "BOUNDED"
    assert batch.parent["canonical_dataset_id"] is None
    assert batch.parent["execution_valid"] is False
    assert batch.parent["qualification_status"] == "UNQUALIFIED_HISTORICAL_METADATA"
    assert batch.parent["price_unit"] == "USD"
    assert batch.parent["volume_unit"] == "CONTRACTS"
    assert batch.parent["manifest"]["admission"] == "AUTHENTIC"
    assert "RAW_DIAGNOSTIC_ONLY_NOT_EXECUTION_VALID" in batch.parent["manifest"]["limitations"]
    assert batch.parent["lineage"]["instrument"]["metadata_qualification_status"] == (
        "UNQUALIFIED_HISTORICAL_METADATA"
    )
    assert len(batch.bars) == 3


def test_authentic_admission_rejects_fixture_and_bad_window_before_parquet_open(
    synthetic_authentic_source, tmp_path, monkeypatch
):
    fixture_source = load_historical_bar_fixture(FIXTURE)
    store = LocalHistoricalDatasetStore(tmp_path, parquet_min_rows=1)
    fixture_key = store.save(fixture_source)
    auth_key = store.save(synthetic_authentic_source)

    opened_paths: list[Path] = []
    original_open = Path.open

    def tracking_open(self: Path, *args: Any, **kwargs: Any):
        opened_paths.append(self)
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", tracking_open)

    # 1. Fixture source rejected before bars.parquet is opened
    start = fixture_source.bars[0].interval.start
    end = start + timedelta(minutes=2)
    with pytest.raises(HistoricalDatasetStoreError) as exc:
        store.load_with_lineage(
            fixture_key, admit_manifest=authentic_manifest_admitter(window=(start, end))
        )
    assert isinstance(exc.value.__cause__, MarketDataError)
    assert (tmp_path / str(fixture_key) / "bars.parquet") not in opened_paths

    # 2. Out-of-coverage window rejected before bars.parquet is opened
    bad_start = synthetic_authentic_source.manifest.requested_start - timedelta(minutes=1)
    bad_end = synthetic_authentic_source.manifest.requested_end
    with pytest.raises(HistoricalDatasetStoreError) as exc:
        store.load_with_lineage(
            auth_key, admit_manifest=authentic_manifest_admitter(window=(bad_start, bad_end))
        )
    assert isinstance(exc.value.__cause__, MarketDataError)
    assert (tmp_path / str(auth_key) / "bars.parquet") not in opened_paths


def test_authentic_batch_rejects_promotion_and_missing_units(synthetic_authentic_source):
    start = synthetic_authentic_source.bars[0].interval.start
    end = start + timedelta(minutes=2)
    instrument = Instrument(synthetic_authentic_source.manifest.instrument_id, "SYNTH", "TEST")
    lineage = {"source_manifest_sha256": "a" * 64}

    with pytest.raises(MarketDataError, match="UNQUALIFIED_HISTORICAL_METADATA"):
        prepare_authentic_batch(
            synthetic_authentic_source,
            instrument,
            "PERPETUAL",
            lineage,
            metadata_qualification_status="QUALIFIED",
            price_unit="USD",
            volume_unit="CONTRACTS",
            window=(start, end),
        )

    with pytest.raises(MarketDataError, match="price_unit and volume_unit"):
        prepare_authentic_batch(
            synthetic_authentic_source,
            instrument,
            "PERPETUAL",
            lineage,
            metadata_qualification_status="UNQUALIFIED_HISTORICAL_METADATA",
            price_unit=" ",
            volume_unit="CONTRACTS",
            window=(start, end),
        )

    with pytest.raises(MarketDataError, match="non-fixture"):
        require_authentic_manifest(
            {"provider": "fixture", "acquisition_adapter": "repository-fixture"}
        )


def test_database_url_and_marker_separation():
    # Authentic rejects signalforge_test and remote hosts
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

    # Fictional requires signalforge_test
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
            "SYNTH",
            "--symbol",
            "TEST",
            "--instrument-kind",
            "PERPETUAL",
            "--price-unit",
            "USD",
            "--volume-unit",
            "CONTRACTS",
            "--metadata-qualification-status",
            "UNQUALIFIED_HISTORICAL_METADATA",
            "--window",
            datetime(2025, 1, 1, tzinfo=UTC).isoformat(),
            datetime(2025, 1, 2, tzinfo=UTC).isoformat(),
        ]
    )
    assert rc == 1
    assert json.loads(capsys.readouterr().out) == {
        "status": "FAILED",
        "error_type": "MarketDataError",
    }
