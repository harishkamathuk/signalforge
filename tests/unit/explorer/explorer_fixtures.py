"""Invented data only; no original source, hashes or local owner configuration."""

import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from signalforge.explorer.contracts import IS_END, IS_START, Candle
from signalforge.explorer.projection import project_approved_decision
from signalforge.explorer.scope import LANES, ApprovedScope
from signalforge.research.delta_historical_dataset_acquisition import (
    SF088_ACQUISITION_VERSION,
    _candle_semantic_sha256,
    build_sf088_chunk_plan,
)
from signalforge.research.delta_historical_qualification import (
    DeltaRawCapture,
    parse_delta_candles_response,
)
from signalforge.research.sf308_science_v2 import cross_lane_decision_causes

CHUNK = build_sf088_chunk_plan()[1]
CONTEXT = CHUNK.start + timedelta(minutes=5)
DECISION = CONTEXT + timedelta(minutes=5)
EARLIER = DECISION - timedelta(minutes=5)


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def pin(role: str, path: str, raw: bytes = b"fictional") -> dict[str, object]:
    return {"role": role, "relative_path": path, "size_bytes": len(raw), "sha256": digest(raw)}


def chunk_fixture(
    overrides: dict[int, tuple[str, str, str, str]] | None = None,
) -> tuple[dict[str, Any], bytes, bytes]:
    stem = f"pass-1/chunk-{CHUNK.index:06d}"
    url = ("https://api.india.delta.exchange/v2/history/candles?"
           f"resolution=1m&symbol=BTCUSD&start={CHUNK.provider_start}&end={CHUNK.provider_end}")
    rows = [
        {"time": t, "open": "100.00", "high": "103.00", "low": "98.00",
         "close": "101.00", "volume": 7}
        for t in range(int(CHUNK.start.timestamp()), int(CHUNK.end.timestamp()), 60)
    ]
    for item in rows:
        if overrides and item["time"] in overrides:
            item.update(zip(("open", "high", "low", "close"),
                            overrides[item["time"]], strict=True))
    raw = json.dumps({"success": True, "result": rows}).encode()
    acquired = datetime(2026, 11, 1, tzinfo=UTC)
    capture = DeltaRawCapture(url, acquired, digest(raw), raw)
    semantic = _candle_semantic_sha256(parse_delta_candles_response(capture))
    meta = json.dumps({
        "acquisition_version": SF088_ACQUISITION_VERSION,
        "canonical_start": CHUNK.start.isoformat(), "canonical_end": CHUNK.end.isoformat(),
        "provider_start": CHUNK.provider_start, "provider_end": CHUNK.provider_end,
        "chunk_identity": CHUNK.identity, "raw_sha256": digest(raw),
        "semantic_sha256": semantic, "row_count": CHUNK.expected_minutes,
        "duplicate_count": 0, "missing_count": 0, "request_url": url,
        "acquired_at": acquired.isoformat(),
    }).encode()
    return ({
        "index": CHUNK.index, "canonical_start": CHUNK.start.isoformat(),
        "canonical_end": CHUNK.end.isoformat(), "raw": pin("raw", stem + ".json", raw),
        "sidecar": pin("sidecar", stem + ".meta.json", meta), "semantic_sha256": semantic,
    }, raw, meta)


def scope_dict(now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    sets, permissions = [], []
    for i, (policy, profile) in enumerate(sorted(LANES)):
        name = f"science-{policy.lower()}-{profile.lower()}"
        roles = {
            "source_quality": f"{name}/source-quality.json",
            "strict_reference": f"{name}/strict-reference.json",
            "scenario_result": f"{name}/scenario-result.json",
            "actionable_decisions": f"{name}/actionable-decisions.json",
        }
        records = {
            "worker_receipt": f"{name}/science-worker-receipt.json",
            "producer_ack": f"{name}.complete.json",
            "source_replay_attestation": f"{name}.verified/source-replay-attestation.json",
            "verifier_ack": f"{name}.verify-complete.json",
            "execution_consumed": f"execution-consumed-{i:064x}.json",
            "verification_consumed": f"verify-consumed-{i+4:064x}.json",
        }
        sets.append({
            "policy": policy, "profile": profile, "name": name,
            "components": {key: pin(key, path) for key, path in roles.items()},
            "records": {key: pin(key, path) for key, path in records.items()},
        })
        fields = ["membership", "state", "reason", "blocking_state", "terminal_event_bucket",
                  "entry_bucket", "exit_bucket", "valid_until_boundary",
                  "strategy_cutoff_boundary"]
        if profile == "REFERENCE_RAW":
            fields += [
                "entry_price", "modeled_stop_price", "modeled_target_price", "exit_price", "r",
            ]
        permissions.append({"policy": policy, "profile": profile, "fields": fields})
    return {
        "schema": "sf335-is-single-decision-read-only-v1", "approval_slot": "fictional-slot-0001",
        "owner_uid": os.getuid() or 1000, "owner_login": "harishkamathuk",
        "recipient": "harishkamathuk", "software_revision": "a" * 40,
        "commitment_nonce": "9" * 64, "runtime_sha256": "a" * 64,
        "config_sha256": "a" * 64,
        "implementation_pr_number": 99999,
        "not_before": (now - timedelta(minutes=1)).isoformat(),
        "expires_at": (now + timedelta(minutes=30)).isoformat(), "revoked": False,
        "selected_decision_end": DECISION.isoformat(), "is_start": IS_START.isoformat(),
        "is_end": IS_END.isoformat(), "context_start": CONTEXT.isoformat(),
        "context_end": (CONTEXT + timedelta(minutes=12)).isoformat(),
        "source_binding": {
            "source_kind": "SF095_ORIGINAL_AUDITED", "dataset_id": "fictional-dataset",
            "content_hash": "b" * 64, "diagnostic_id": "c" * 64,
            "independent_audit_sha256": "d" * 64,
            "historical_admission_contract": "SF308_HISTORICAL_V1",
            "science_contract": "sf308-scenario-conditioned-science-v2",
            "result_schema": "scenario-result-v2", "report_contract": "sf283-contained-gross-r-v1",
            "producer_revision": "e" * 40, "verifier_revision": "e" * 40,
            "matrix_sha256": "f" * 64,
        },
        "sets": sets,
        "candle_binding": {
            "source_dataset_id": "fictional-dataset", "source_content_hash": "b" * 64,
            "source_diagnostic_id": "c" * 64, "independent_audit_sha256": "d" * 64,
            "audit_binding": {"basis": "OWNER_RETAINED_ACCEPTED_ORIGINAL_AUDIT",
                              "owner_scope_slot": "fictional-slot-0001",
                              "qualification_record_sha256": "1" * 64},
            "price_unit": "SOURCE_QUOTE_UNITS", "price_basis": "RAW_TRADED_SOURCE",
            "volume_unit": "UNAVAILABLE", "timestamp_unit": "seconds",
            "timestamp_label": "candle_open", "chunks": [chunk_fixture()[0]],
        },
        "disclosure": {"allow_decision_times": True, "allow_context_ohlc": True,
                       "allow_context_volume": False, "lanes": permissions},
        "limits": {
            "max_component_bytes": 1024**2, "max_total_read_bytes": 8 * 1024**2,
            "max_original_file_count": 42, "max_decoded_memory_bytes": 512 * 1024**2,
            "max_startup_seconds": 30, "max_cpu_seconds": 30, "max_view_bytes": 256 * 1024,
            "max_candle_rows": 120, "accepted_raw_modes": [384],
        },
        "allow_mixed_saved_authentication": True, "allow_full_saved_structure_checks": True,
        "public_approval_lease_seconds": 120, "allow_manual_same_scope_restart": False,
    }


def scope() -> ApprovedScope:
    return ApprovedScope.model_validate(scope_dict())


def row(oid: str, at: datetime, terminal: datetime, reason: str = "TARGET") -> dict[str, Any]:
    return {
        "opportunity_id": oid, "signal_interval_start": (at - timedelta(minutes=5)).isoformat(),
        "signal_interval_end": at.isoformat(), "state": "CLOSED", "reason": reason,
        "terminal_event_bucket": terminal.isoformat(), "entry_bucket": at.isoformat(),
        "valid_until_boundary": (at + timedelta(minutes=5)).isoformat(),
        "strategy_cutoff_boundary": None,
        "exit_bucket": terminal.isoformat(), "entry_price": Decimal("100.0000"),
        "modeled_stop_price": Decimal("99"), "modeled_target_price": Decimal("101.5"),
        "exit_price": Decimal("102.2500"), "r": Decimal("2.2500"),
    }


def lanes() -> dict[tuple[str, str], dict[str, object]]:
    result = {}
    for path, profile in LANES:
        earlier = row("private-earlier", EARLIER, EARLIER + timedelta(minutes=1))
        later = row("private-selected", DECISION, DECISION + timedelta(minutes=2))
        if path == "BTC_OLHC_PATH_V1" and profile == "ADVERSE_RAW":
            earlier = row("private-earlier", EARLIER, DECISION + timedelta(minutes=1))
            result[(path, profile)] = {
                "outcomes": [earlier], "blocked_decisions": [{
                    "interval_start": EARLIER.isoformat(), "interval_end": DECISION.isoformat(),
                    "blocking_opportunity_id": "private-earlier", "blocking_state": "OPEN",
                }],
            }
        elif path == "BTC_OLHC_PATH_V1":
            later.update(state="EXPIRED", reason="VALIDITY_WINDOW_END",
                         terminal_event_bucket=(DECISION + timedelta(minutes=5)).isoformat(),
                         entry_bucket=None, exit_bucket=None, entry_price=None, exit_price=None,
                         r=None, modeled_target_price=None)
            result[(path, profile)] = {"outcomes": [earlier, later], "blocked_decisions": []}
        else:
            result[(path, profile)] = {"outcomes": [earlier, later], "blocked_decisions": []}
    return result


def chart() -> list[Candle]:
    return [Candle(
        bucket_start=(CONTEXT + timedelta(minutes=i)).isoformat(),
        open="100", high="103", low="98", close="101", volume=None,
    ) for i in range(12)]


def view_bytes() -> bytes:
    saved = lanes()
    causes = cross_lane_decision_causes(
        saved, {EARLIER.isoformat(), DECISION.isoformat()}, is_start=IS_START, oos_start=IS_END,
    )
    return project_approved_decision(
        saved, causes[DECISION.isoformat()], chart(), scope(),
    ).wire_bytes()
