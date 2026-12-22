"""Synthetic-only SF367 source admission: no authentic source reads."""

import hashlib
import json
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from signalforge.explorer.boundary_source import (
    BoundaryBinding,
    project_boundary_parent,
)
from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable


def _raw(start: datetime, end: datetime, *, oos: str = "OOS_SENTINEL",
         timestamp_last: bool = False, missing: bool = False) -> bytes:
    rows = []
    for at in range(int(start.timestamp()), int(end.timestamp()), 60):
        inside = int(IS_START.timestamp()) <= at < int(IS_END.timestamp())
        value = "100.000" if inside else oos
        row = {"open": value, "high": value, "low": value,
               "close": value, "volume": "4", "time": at}
        if not timestamp_last:
            row = {"time": at, **{k: v for k, v in row.items() if k != "time"}}
        rows.append(row)
    if missing:
        rows.pop(0)
    return json.dumps({"success": True, "result": rows},
                      separators=(",", ":")).encode()


def _binding(raw: bytes, start: datetime, end: datetime, *,
             pinned: bool = False) -> BoundaryBinding:
    return BoundaryBinding(
        schema="sf367-boundary-is-source-admission-v1",
        study_identity_sha256="1" * 64,
        qualification_sha256="2" * 64,
        authority_sha256="3" * 64,
        evidence_manifest_sha256="4" * 64,
        independent_audit_sha256="5" * 64,
        diagnostic_sha256="6" * 64,
        parent_raw_sha256=hashlib.sha256(raw).hexdigest(),
        chunk_identity="fictional-chunk",
        chunk_start=start, chunk_end=end,
        size_policy="PINNED_HISTORICAL" if pinned else "OBSERVED_RESOURCE_ONLY",
        parent_historical_size=len(raw) if pinned else None,
    )


def _project(raw: bytes, start: datetime, end: datetime, **kwargs):
    return project_boundary_parent(
        raw, _binding(raw, start, end), observed_resource_bytes=len(raw),
        allow_volume=True, authority_check=lambda: None, **kwargs)


def test_quoted_leading_zero_compatibility_with_original_source_contract():
    from signalforge.research.delta_historical_qualification import (
        DeltaRawCapture,
        parse_delta_candles_response,
    )

    start, end = IS_START, IS_START + timedelta(minutes=2)
    raw = _raw(start, end).replace(b'"100.000"', b'"0100.000"')
    capture = DeltaRawCapture("https://example.invalid/fictional", end,
                              hashlib.sha256(raw).hexdigest(), raw)
    # This is the existing source contract, not an invented permissive decoder.
    assert parse_delta_candles_response(capture)
    projected = _project(raw, start, end)
    assert all(c.open == "0100.000" for c in projected.candles)


@pytest.mark.parametrize("start,end", [
    (IS_START - timedelta(minutes=2), IS_START + timedelta(minutes=2)),
    (IS_END - timedelta(minutes=2), IS_END + timedelta(minutes=2)),
])
def test_boundary_exact_and_no_excluded_economic_decoding(start, end):
    raw = _raw(start, end, oos="NON_NUMERIC_OOS", timestamp_last=True)
    calls = []
    result = _project(raw, start, end, on_economic_decode=calls.append)
    assert len(result.candles) == 2
    assert calls == ["open", "high", "low", "close", "volume"] * 2
    assert all(c.open == "100.000" and c.volume == 4 for c in result.candles)
    assert all(datetime.fromisoformat(c.bucket_start) < IS_END for c in result.candles)
    assert "NON_NUMERIC_OOS" not in repr(result)


def test_parent_noninterference_preserves_is_semantics_not_private_ancestry():
    start, end = IS_END - timedelta(minutes=2), IS_END + timedelta(minutes=2)
    raw_a, raw_b = _raw(start, end, oos="OUT_A"), _raw(start, end, oos="OUT_B")
    a, b = _project(raw_a, start, end), _project(raw_b, start, end)
    assert a.candles == b.candles
    assert a.is_semantic_sha256 == b.is_semantic_sha256
    assert a.private_lineage_sha256 != b.private_lineage_sha256


def test_independent_parent_digest_and_historical_length_fail_closed():
    start, end = IS_END - timedelta(minutes=1), IS_END + timedelta(minutes=1)
    original = _raw(start, end)
    altered = original.replace(b"100.000", b"101.000")
    with pytest.raises(AdapterUnavailable):
        project_boundary_parent(
            altered, _binding(original, start, end),
            observed_resource_bytes=len(altered), allow_volume=True,
            authority_check=lambda: None)
    with pytest.raises(AdapterUnavailable):
        project_boundary_parent(
            original, _binding(original, start, end),
            observed_resource_bytes=len(original) + 1, allow_volume=True,
            authority_check=lambda: None)
    result = project_boundary_parent(
        original, _binding(original, start, end, pinned=True),
        observed_resource_bytes=len(original), allow_volume=False,
        authority_check=lambda: None)
    assert all(c.volume is None for c in result.candles)


def test_missing_duplicate_and_malformed_parent_denied():
    start, end = IS_END - timedelta(minutes=2), IS_END + timedelta(minutes=1)
    for raw in (
        _raw(start, end, missing=True),
        _raw(start, end).replace(b'"time":', b'"time":123,"time":', 1),
        _raw(start, end) + b"garbage",
    ):
        with pytest.raises(AdapterUnavailable):
            _project(raw, start, end)
    data = json.loads(_raw(start, end))
    data["result"][1]["time"] = data["result"][0]["time"]
    raw = json.dumps(data).encode()
    with pytest.raises(AdapterUnavailable):
        _project(raw, start, end)


def test_token_record_resource_limits_and_authority_fail_closed():
    start, end = IS_END - timedelta(minutes=1), IS_END + timedelta(minutes=1)
    raw = _raw(start, end)
    with pytest.raises(AdapterUnavailable):
        _project(raw, start, end, max_token_bytes=2)
    with pytest.raises(AdapterUnavailable):
        _project(raw, start, end, max_records=1)
    with pytest.raises(AdapterUnavailable):
        project_boundary_parent(
            raw, _binding(raw, start, end),
            observed_resource_bytes=len(raw), allow_volume=True,
            authority_check=lambda: (_ for _ in ()).throw(RuntimeError("private")))


def test_timestamp_last_excluded_numeric_conversions_never_called():
    start, end = IS_END - timedelta(minutes=1), IS_END + timedelta(minutes=1)
    raw = _raw(start, end, timestamp_last=True, oos="not-a-number")
    calls = []
    result = _project(raw, start, end, on_economic_decode=calls.append)
    assert len(result.candles) == 1
    assert calls == ["open", "high", "low", "close", "volume"]


def test_is_semantic_determinism_and_exact_price_lexeme():
    start, end = IS_END - timedelta(minutes=2), IS_END + timedelta(minutes=1)
    raw = _raw(start, end)
    first = _project(raw, start, end)
    second = _project(raw, start, end)
    assert first == second
    assert first.candles[0].open == "100.000"

def test_actual_economic_decoder_and_candle_constructor_are_is_only(monkeypatch):
    """Instrument the real conversion/construction gates, not just an output hook."""
    from signalforge.explorer import boundary_source as module

    start, end = IS_END - timedelta(minutes=1), IS_END + timedelta(minutes=1)
    raw = _raw(start, end, timestamp_last=True, oos="UNPARSABLE_OUTSIDE_IS")
    conversion_calls = []
    constructor_calls = []
    original_decode = module._decode_is
    original_candle = module.Candle

    def traced_decode(data, span, *, volume):
        conversion_calls.append(volume)
        return original_decode(data, span, volume=volume)

    def traced_candle(**values):
        constructor_calls.append(values["bucket_start"])
        return original_candle(**values)

    monkeypatch.setattr(module, "_decode_is", traced_decode)
    monkeypatch.setattr(module, "Candle", traced_candle)
    projected = _project(raw, start, end)
    assert len(projected.candles) == 1
    assert conversion_calls == [False, False, False, False, True]
    assert len(constructor_calls) == 1
    # Even admitted economics are untouched if a trailing envelope rejects.
    invalid_envelope = b'{"result":' + raw.split(b'"result":', 1)[1].rsplit(b"}", 1)[0]
    invalid_envelope += b',"success":false}'
    conversion_calls.clear()
    constructor_calls.clear()
    with pytest.raises(AdapterUnavailable):
        _project(invalid_envelope, start, end)
    assert conversion_calls == []
    assert constructor_calls == []


def test_unknown_size_policy_and_invalid_utf8_outside_is_denied():
    """Reject unapproved branch names and invalid structural bytes, even outside IS."""
    from dataclasses import replace

    start, end = IS_END - timedelta(minutes=1), IS_END + timedelta(minutes=1)
    raw = _raw(start, end)
    invalid_policy = replace(_binding(raw, start, end), size_policy="OTHER")
    with pytest.raises(AdapterUnavailable):
        project_boundary_parent(
            raw, invalid_policy, observed_resource_bytes=len(raw),
            allow_volume=True, authority_check=lambda: None)
    bad_utf8 = _raw(start, end).replace(b"OOS_SENTINEL", b"\xff")
    with pytest.raises(AdapterUnavailable):
        _project(bad_utf8, start, end)


def test_declared_interval_exceeds_record_limit_before_scanning(monkeypatch):
    from signalforge.explorer import boundary_source as module

    start = IS_END - timedelta(minutes=1)
    end = IS_END + timedelta(days=365)
    raw = b'{"success":true,"result":[]}'
    def forbidden(*args, **kwargs):
        pytest.fail("oversized interval reached scanner")
    monkeypatch.setattr(module._Scanner, "rows", forbidden)
    with pytest.raises(AdapterUnavailable):
        _project(raw, start, end, max_records=10)


@pytest.mark.parametrize("token", [b"true", b"false", b"null", b"[]", b"{}"])
def test_excluded_invalid_token_type_denied_before_economic_conversion(token):
    start, end = IS_END - timedelta(minutes=1), IS_END + timedelta(minutes=1)
    raw = _raw(start, end, timestamp_last=True).replace(b'"OOS_SENTINEL"', token)
    calls = []
    with pytest.raises(AdapterUnavailable):
        _project(raw, start, end, on_economic_decode=calls.append)
    assert calls == []


def test_legacy_whitespace_retained_and_mapped_work_is_bounded(tmp_path):
    """The new structural whitespace limit only applies to sealed LOCAL sources."""
    from signalforge.explorer.boundary_private_io import ApprovedObservedReader, ObservedSizeRef
    from signalforge.explorer.boundary_source import admit_boundary_parent, trusted_local_resources
    from signalforge.explorer.private_io import TrustedLocalReadMeter

    start, end = IS_END - timedelta(minutes=1), IS_END + timedelta(minutes=1)
    valid = _raw(start, end)
    padded = valid.replace(b'{"success"', b'{' + b' ' * 2048 + b'"success"')
    assert len(_project(padded, start, end).candles) == 1
    root = tmp_path / "source"
    root.mkdir(mode=0o700)
    source = root / "chunk.json"
    source.write_bytes(padded)
    source.chmod(0o600)
    meter = TrustedLocalReadMeter()
    reader = ApprovedObservedReader(
        root, (ObservedSizeRef("chunk.json", hashlib.sha256(padded).hexdigest()),),
        meter, check=lambda: None,
    )
    conversions = []
    with trusted_local_resources(meter) as check:
        with pytest.raises(AdapterUnavailable):
            admit_boundary_parent(
                reader, "chunk.json", _binding(padded, start, end),
                authority_check=check, allow_volume=True,
                on_economic_decode=conversions.append,
            )
    assert conversions == []
    assert meter.parent_bytes_read == len(padded)
    assert meter.parent_hash_bytes == len(padded)
    assert meter.verified_snapshot_bytes == len(padded)
    assert meter.completed_structural_bytes == 0

    giant_numeric = valid.replace(b'"time":', b'"time":' + b'9' * 2048, 1)
    with pytest.raises(AdapterUnavailable):
        _project(giant_numeric, start, end)


def test_decode_is_scientific_notation_exact_normalisation():
    from signalforge.explorer import boundary_source as module

    decimal, lexeme = module._decode_is(b"1.23e2", (0, 6), volume=False)
    assert decimal == Decimal("1.23e2") == Decimal("123")
    assert lexeme == "123"

    decimal, lexeme = module._decode_is(b'"1.5E-2"', (0, 8), volume=False)
    assert decimal == Decimal("0.015")
    assert lexeme == "0.015"

    decimal, lexeme = module._decode_is(b"0e85", (0, 4), volume=False)
    assert decimal == Decimal("0")
    assert lexeme == "0"


def test_decode_is_fixed_point_representations_unchanged():
    from signalforge.explorer import boundary_source as module

    for token in (b"100.000", b"0.015", b"4"):
        decimal, lexeme = module._decode_is(
            token, (0, len(token)), volume=(token == b"4"),
        )
        assert lexeme == token.decode("ascii")
        assert decimal == Decimal(token.decode("ascii"))


def test_decode_is_malformed_and_excessive_scientific_notation_rejected():
    from signalforge.explorer import boundary_source as module

    for token in (b"1e", b"e3", b"1.2.3e4", b"1E", b"01e3", b"NaN", b"Infinity"):
        with pytest.raises(AdapterUnavailable):
            module._decode_is(token, (0, len(token)), volume=False)
    for token in (b"1e999999", b"1e-999999", b"1e84"):
        with pytest.raises(AdapterUnavailable):
            module._decode_is(token, (0, len(token)), volume=False)


def test_decode_is_fixed_point_output_length_boundary():
    from signalforge.explorer import boundary_source as module

    token = b"1" + b"0" * 83
    decimal, lexeme = module._decode_is(token, (0, len(token)), volume=False)
    assert len(lexeme) == 84
    assert decimal == Decimal(token.decode("ascii"))


def test_boundary_projection_with_scientific_high_normalises():
    start, end = IS_END - timedelta(minutes=1), IS_END + timedelta(minutes=1)
    rows = []
    for at in range(int(start.timestamp()), int(end.timestamp()), 60):
        inside = int(IS_START.timestamp()) <= at < int(IS_END.timestamp())
        if inside:
            row = {
                "time": at, "open": "100.000", "high": "1.23e2",
                "low": "100.000", "close": "100.000", "volume": "4",
            }
        else:
            row = {
                "time": at, "open": "OOS", "high": "OOS",
                "low": "OOS", "close": "OOS", "volume": "4",
            }
        rows.append(row)
    raw = json.dumps({"success": True, "result": rows}, separators=(",", ":")).encode()
    result = _project(raw, start, end)
    assert len(result.candles) == 1
    assert result.candles[0].high == "123"


def test_scientific_normalisation_matches_fixed_point_digest():
    start, end = IS_END - timedelta(minutes=1), IS_END + timedelta(minutes=1)

    def _make(high: str) -> bytes:
        rows = []
        for at in range(int(start.timestamp()), int(end.timestamp()), 60):
            inside = int(IS_START.timestamp()) <= at < int(IS_END.timestamp())
            if inside:
                row = {
                    "time": at, "open": "100.000", "high": high,
                    "low": "100.000", "close": "100.000", "volume": "4",
                }
            else:
                row = {
                    "time": at, "open": "OOS", "high": "OOS",
                    "low": "OOS", "close": "OOS", "volume": "4",
                }
            rows.append(row)
        return json.dumps({"success": True, "result": rows}, separators=(",", ":")).encode()

    scientific = _project(_make("1.23e2"), start, end)
    fixed = _project(_make("123"), start, end)
    assert scientific.candles == fixed.candles
    assert scientific.is_semantic_sha256 == fixed.is_semantic_sha256


def test_scientific_is_values_do_not_decode_excluded_oos():
    start, end = IS_END - timedelta(minutes=2), IS_END + timedelta(minutes=1)
    raw = _raw(start, end, oos="NON_NUMERIC_OOS").replace(b"100.000", b"1e3")
    calls = []
    result = _project(raw, start, end, on_economic_decode=calls.append)
    assert len(result.candles) == 2
    assert calls == ["open", "high", "low", "close", "volume"] * 2
    assert all(c.open == "1000" for c in result.candles)
