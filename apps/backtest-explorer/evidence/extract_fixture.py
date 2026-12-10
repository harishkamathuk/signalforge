"""Bounded in-memory extraction harness; fictional inputs only.

This tests the shape of a future post-custody bridge without reading files,
running a verifier/replay, or granting historical access. Receipt pins supplied
by a fixture caller are not owner authority or physical T2 custody proof.
"""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Any

from project_fixture import (
    MAX_DOCUMENT_BYTES,
    PATHS,
    PROFILES,
    FixtureWithheld,
    _bucket,
    _decode,
    _require,
    project_fictional_decision,
)

from scripts import sf308_protected_v2_custody as custody
from signalforge.research.scenario_reportability import _number


@dataclass(frozen=True)
class FictionalPacket:
    """Caller-supplied fictional documents and custody-shaped records.

    All bytes must already be resident in memory. No path or file handle is
    accepted. The four records are worker receipt, producer ACK, existing
    replay attestation and verifier ACK, respectively; none is created here.
    """

    documents: dict[str, bytes]
    worker: bytes
    ack: bytes
    attestation: bytes
    verifier_ack: bytes


def _digest(raw: bytes) -> str:
    return sha256(raw).hexdigest()


def _record(raw: bytes) -> dict[str, Any]:
    _require(type(raw) is bytes and len(raw) <= MAX_DOCUMENT_BYTES)

    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            _require(key not in result)
            result[key] = value
        return result

    value = json.loads(raw, object_pairs_hook=unique)
    _require(type(value) is dict)
    return value


def _packet(
    packet: FictionalPacket, lane: tuple[str, str], pins: tuple[str, ...]
) -> tuple[bytes, bytes, tuple[str, str, str]]:
    records = (packet.worker, packet.ack, packet.attestation, packet.verifier_ack)
    _require(all(type(raw) is bytes and len(raw) <= MAX_DOCUMENT_BYTES for raw in records))
    _require(len(pins) == 4 and tuple(_digest(raw) for raw in records) == pins)
    worker = _record(packet.worker)
    # Deny authentic lineage before decoding any supplied scenario document.
    _require(worker.get("source_kind") == custody.FICTIONAL_KIND)
    _require(set(packet.documents) == set(custody.FILES))
    _require(all(type(raw) is bytes and len(raw) <= MAX_DOCUMENT_BYTES
                 for raw in packet.documents.values()))
    path, profile = lane
    revision, source, matrix = (worker[key] for key in
                                ("revision", "source_identity", "matrix_sha256"))
    nonce, scope = worker["nonce"], worker["scope"]
    _require(all(type(value) is str and value for value in (revision, nonce, scope)))
    expected = custody.worker_receipt(
        revision=revision, policy=path, profile=profile,
        source_kind=custody.FICTIONAL_KIND, nonce=nonce, scope=scope,
        source_identity=source, matrix_sha256=matrix, blobs=packet.documents,
    )
    _require(worker == expected)
    name = f"science-{path.lower()}-{profile.lower()}"
    _require(_record(packet.ack) == custody.parent_ack(
        name=name, worker=packet.worker, revision=revision, nonce=nonce, scope=scope,
    ))
    verifier = _record(packet.verifier_ack)
    _require(
        verifier.get("schema") == "sf308-verifier-parent-ack-v1"
        and verifier.get("name") == name
        and verifier.get("scope_confirmed_inactive") is True
        and verifier.get("verifier_revision") == revision
        and verifier.get("attestation_sha256") == _digest(packet.attestation)
    )
    permit = verifier["permit_sha256"]
    custody.require_attestation(packet.attestation, expected=custody.verifier_attestation(
        permit_sha256=permit, revision=revision, source_identity=source,
        matrix_sha256=matrix, policy=path, profile=profile,
        worker_bytes=packet.worker, ack_bytes=packet.ack, blobs=packet.documents,
    ))
    return (packet.documents["scenario-result.json"],
            packet.documents["actionable-decisions.json"], (revision, source, matrix))


def _candles(raw: bytes, oracle: dict[str, Any], start: datetime,
             end: datetime, decision: datetime) -> dict[str, object]:
    document = _decode(raw)
    _require(set(document) == {"schema", "source_dataset_id", "source_content_hash",
                              "price_basis", "volume_unit", "bars"})
    _require(document["schema"] == "signalforge-explorer-fictional-candles-v1")
    _require(document["source_dataset_id"] == oracle["source_dataset_id"]
             and document["source_content_hash"] == oracle["source_content_hash"])
    _require(document["price_basis"] == "ILLUSTRATIVE"
             and document["volume_unit"] == "FICTIONAL_UNITS")
    start, last = _bucket(start.isoformat()), _bucket((end - timedelta(minutes=1)).isoformat())
    _require(start <= decision - timedelta(minutes=5) <= decision <= last)
    # A fixture ceiling, not an approved historical context allowance.
    count = int((end - start) / timedelta(minutes=1))
    _require(6 <= count <= 120 and end == last + timedelta(minutes=1))
    rows = document["bars"]
    _require(type(rows) is list and len(rows) == count)
    projected = []
    for index, row in enumerate(rows):
        _require(type(row) is dict and set(row) == {
            "bucket_start", "open", "high", "low", "close", "volume", "quality",
        })
        when = _bucket(row["bucket_start"])
        _require(when == start + timedelta(minutes=index) and row["quality"] == "VALID")
        prices = {key: _number(row[key]) for key in ("open", "high", "low", "close")}
        _require(all(value > 0 and len(value.as_tuple().digits) <= 40
                     and abs(value.adjusted()) <= 40 for value in prices.values()))
        _require(prices["low"] <= min(prices["open"], prices["close"])
                 <= max(prices["open"], prices["close"]) <= prices["high"])
        _require(type(row["volume"]) is int and 0 <= row["volume"] <= 2**53 - 1)
        projected.append({"bucket_start": when.isoformat(),
                          **{key: format(value, "f") for key, value in prices.items()},
                          "volume": row["volume"]})
    return {"schema": document["schema"], "price_basis": "ILLUSTRATIVE",
            "volume_unit": "FICTIONAL_UNITS", "bars": projected}


def extract_fictional_window(
    packets: dict[tuple[str, str], FictionalPacket],
    pins: dict[tuple[str, str], tuple[str, ...]],
    decision_end: datetime,
    candle_bytes: bytes,
    *,
    context_start: datetime,
    context_end: datetime,
) -> dict[str, object]:
    """Return one fictional four-lane decision and a separately checked window.

    Args:
        packets: Four bounded, pre-supplied fictional saved document bundles.
        pins: Independently retained fixture digests for the four custody records.
        decision_end: Exact completed-five-minute decision key, never a nearest match.
        candle_bytes: Separate canonical fictional candle document.
        context_start: Inclusive exact UTC minute boundary.
        context_end: Exclusive exact UTC minute boundary, at most 120 rows later.

    Returns:
        JSON-compatible decision and candle allowlists, without custody metadata.
        The decision retains the existing fictional-v2 adverse-withholding policy.

    Raises:
        FixtureWithheld: Any input, identity, custody-shaped or window check fails.

    Notes:
        This is fixture consistency only, not historical admission. Companion
        documents are hash-bound but are not scientifically qualified here.
        No filesystem, replay, economic aggregation or indicator calculation occurs.
    """
    try:
        expected = {(path, profile) for path in PATHS for profile in PROFILES}
        _require(set(packets) == set(pins) == expected)
        saved: dict[tuple[str, str], bytes] = {}
        common_oracle = None
        common_binding = None
        for lane, packet in packets.items():
            result, oracle, binding = _packet(packet, lane, pins[lane])
            _require(common_oracle is None or oracle == common_oracle)
            _require(common_binding is None or binding == common_binding)
            common_oracle, common_binding = oracle, binding
            saved[lane] = result
        assert common_oracle is not None
        oracle_document = _decode(common_oracle)
        _require(common_binding[0] == oracle_document["repository_revision"]
                 and common_binding[1] == oracle_document["source_content_hash"])
        decision = project_fictional_decision(saved, common_oracle, decision_end)
        candles = _candles(candle_bytes, oracle_document, context_start,
                           context_end, decision_end)
        # Every known displayed event must exist in the separately admitted window.
        buckets = {row["bucket_start"] for row in candles["bars"]}
        for profile in decision["lanes"].values():
            for lane in profile.values():
                for field in ("entry_bucket", "exit_bucket", "terminal_bucket"):
                    _require(lane.get(field) is None or lane[field] in buckets)
        return {"decision": decision, "candles": candles}
    except (ValueError, KeyError, TypeError, ArithmeticError, AttributeError,
            RecursionError, AssertionError):
        raise FixtureWithheld("EXPLORER_EXTRACTION_WITHHELD") from None
