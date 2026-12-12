"""Admit only explicitly pinned, wholly IS first-pass candle chunks."""

from datetime import UTC, datetime, timedelta

from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable, Candle
from signalforge.explorer.inspection_scope import InspectionSelection
from signalforge.explorer.private_io import ApprovedReader
from signalforge.explorer.scope import ApprovedScope, strict_json, utc
from signalforge.research.delta_historical_dataset_acquisition import (
    SF088_ACQUISITION_VERSION,
    SF088_SYMBOL,
    _candle_semantic_sha256,
    _verify_evidence_source_url,
    build_sf088_chunk_plan,
)
from signalforge.research.delta_historical_qualification import (
    DeltaRawCapture,
    parse_delta_candles_response,
)


def read_candle_window(
    scope: ApprovedScope | InspectionSelection, reader: ApprovedReader,
) -> list[Candle]:
    """Validate the approved original chunk identity and return the exact context.

    Audit-to-chunk pins are independently retained by the approved owner, not
    reconstructed by trusting a sidecar. No acquisition, replay or interpolation.
    """
    plan = build_sf088_chunk_plan()
    begin, end = utc(scope.context_start), utc(scope.context_end)
    selected: dict[datetime, Candle] = {}
    seen: set[int] = set()
    volume_allowed = (
        scope.disclosure.allow_context_volume
        and scope.candle_binding.volume_unit == "CONTRACT_COUNT"
    )
    for ref in scope.candle_binding.chunks:
        if ref.index in seen or ref.index >= len(plan):
            raise AdapterUnavailable()
        seen.add(ref.index)
        chunk = plan[ref.index]
        if (not IS_START <= chunk.start < chunk.end <= IS_END
                or ref.canonical_start != chunk.start.isoformat()
                or ref.canonical_end != chunk.end.isoformat()
                or not (chunk.start < end and begin < chunk.end)):
            raise AdapterUnavailable()
        raw = reader.read(ref.raw.relative_path)
        meta = strict_json(reader.read(ref.sidecar.relative_path))
        if not isinstance(meta, dict):
            raise AdapterUnavailable()
        expected = {
            "acquisition_version": SF088_ACQUISITION_VERSION,
            "canonical_start": chunk.start.isoformat(),
            "canonical_end": chunk.end.isoformat(),
            "provider_start": chunk.provider_start,
            "provider_end": chunk.provider_end,
            "chunk_identity": chunk.identity,
            "raw_sha256": ref.raw.sha256,
            "semantic_sha256": ref.semantic_sha256,
            "row_count": chunk.expected_minutes,
            "duplicate_count": 0,
            "missing_count": 0,
        }
        if any(meta.get(k) != v for k, v in expected.items()):
            raise AdapterUnavailable()
        capture = DeltaRawCapture(
            request_url=meta["request_url"],
            acquired_at=datetime.fromisoformat(meta["acquired_at"]),
            content_sha256=ref.raw.sha256, content=raw,
        )
        _verify_evidence_source_url(
            capture.request_url, path="/v2/history/candles",
            params={"resolution": "1m", "symbol": SF088_SYMBOL,
                    "start": chunk.provider_start, "end": chunk.provider_end},
        )
        rows = parse_delta_candles_response(capture)
        if _candle_semantic_sha256(rows) != ref.semantic_sha256:
            raise AdapterUnavailable()
        expected_times = set(range(
            int(chunk.start.timestamp()), int(chunk.end.timestamp()), 60,
        ))
        if len(rows) != len(expected_times) or {row.time for row in rows} != expected_times:
            raise AdapterUnavailable()
        for row in rows:
            if (not 0 < row.low <= min(row.open, row.close)
                    or row.high < max(row.open, row.close)
                    or row.volume < 0 or row.volume != row.volume.to_integral_value()):
                raise AdapterUnavailable()
            at = datetime.fromtimestamp(row.time, UTC)
            if begin <= at < end:
                if at in selected:
                    raise AdapterUnavailable()
                selected[at] = Candle(
                    bucket_start=at.isoformat(), open=format(row.open, "f"),
                    high=format(row.high, "f"), low=format(row.low, "f"),
                    close=format(row.close, "f"),
                    volume=int(row.volume) if volume_allowed else None,
                )
    count = (end - begin) // timedelta(minutes=1)
    times = [begin + timedelta(minutes=i) for i in range(count)]
    if set(selected) != set(times):
        raise AdapterUnavailable()
    return [selected[t] for t in times]
