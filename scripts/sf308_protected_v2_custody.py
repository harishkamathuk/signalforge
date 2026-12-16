"""SF-308 Stage 6 isolated saved-byte custody and detached attestation contract.

No original-source loader, worker launcher, economics or grant creation exists here.
All results are structural, private, non-economic evidence, never an execution permit.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from scripts import sf296_guarded_v2 as guard
from signalforge.research.sf308_protected_v2_authority import (
    ATTESTATION_SCHEMA,
    SCIENCE_CONTRACT,
    VerificationDenied,
)

RECEIPT_SCHEMA = "sf308-protected-science-worker-receipt-v1"
ACK_SCHEMA = "sf308-protected-science-parent-ack-v1"
SOURCE_KIND = "SF095_ORIGINAL_AUDITED"
FICTIONAL_KIND = "SYNTHETIC_TEST_ONLY"
FILES = (
    "source-quality.json", "strict-reference.json", "scenario-result.json",
    "actionable-decisions.json",
)
RECEIPT = "science-worker-receipt.json"
ATTESTATION = "source-replay-attestation.json"


def _require(ok: bool) -> None:
    if not ok:
        raise VerificationDenied("SF308_VERIFICATION_DENIED")


def science_root(path: Path) -> Path:
    """Reject old protected roots/ancestors, even for fictional diagnostics."""
    root = guard._root(path)
    _require(root.name != "signalforge-private")
    legacy = (
        "sf308-historical", "sf308-p2-", "sf308-single-scenario",
        "sf308-stage5-",
    )
    _require(not any(
        segment.startswith(legacy) for segment in root.parts
    ))
    return root


def _digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _record(root: Path, path: Path) -> dict[str, Any]:
    return guard._record(path, root=root)


def evidence_file_ids(blobs: dict[str, bytes]) -> dict[str, dict[str, object]]:
    _require(set(blobs) == set(FILES))
    return {
        name: {"sha256": _digest(blobs[name]), "bytes": len(blobs[name])}
        for name in FILES
    }


def worker_receipt(
    *, revision: str, policy: str, profile: str, source_kind: str,
    nonce: str, scope: str, source_identity: str, matrix_sha256: str,
    blobs: dict[str, bytes],
    source_lineage: dict[str, str] | None = None,
    execution_grant_sha256: str | None = None,
) -> dict[str, object]:
    _require(source_kind in (SOURCE_KIND, FICTIONAL_KIND))
    _require(source_lineage is not None if source_kind == SOURCE_KIND else source_lineage is None)
    _require(
        type(execution_grant_sha256) is str and len(execution_grant_sha256) == 64
        if source_kind == SOURCE_KIND else execution_grant_sha256 is None
    )
    _require(all(len(value) == 64 for value in (source_identity, matrix_sha256)))
    return {
        "schema": RECEIPT_SCHEMA,
        "science_contract": SCIENCE_CONTRACT,
        "source_kind": source_kind,
        "source_lineage": source_lineage,
        "execution_grant_sha256": execution_grant_sha256,
        "source_identity": source_identity,
        "matrix_sha256": matrix_sha256,
        "revision": revision,
        "policy": policy,
        "profile": profile,
        "nonce": nonce,
        "scope": scope,
        "files": evidence_file_ids(blobs),
    }


def parent_ack(
    *, name: str, worker: bytes, revision: str, nonce: str, scope: str,
) -> dict[str, object]:
    return {
        "schema": ACK_SCHEMA,
        "name": name,
        "revision": revision,
        "nonce": nonce,
        "scope": scope,
        "scope_confirmed_inactive": True,
        "receipt_sha256": _digest(worker),
    }


def check_staged_worker(
    root: Path, name: str, *, revision: str, policy: str, profile: str,
    source_kind: str, source_identity: str, matrix_sha256: str,
    nonce: str, scope: str,
) -> bytes:
    """Parent independently checks worker staging before no-replace commit/ACK."""
    try:
        root = science_root(root)
        _require(type(name) is str and name.startswith("science-"))
        _require("/" not in name and "\\" not in name)
        stage = guard._private(root / (name + ".staging"), 0o700, root=root)
        _require({x.name for x in stage.iterdir()} == set(FILES) | {RECEIPT})
        blobs = {key: guard._read(stage / key, root=root) for key in FILES}
        receipt_raw = guard._read(stage / RECEIPT, root=root)
        receipt = _record(root, stage / RECEIPT)
        _require(
            receipt.get("schema") == RECEIPT_SCHEMA
            and receipt.get("science_contract") == SCIENCE_CONTRACT
            and receipt.get("source_kind") == source_kind
            and receipt.get("source_identity") == source_identity
            and receipt.get("matrix_sha256") == matrix_sha256
            and receipt.get("revision") == revision
            and receipt.get("policy") == policy
            and receipt.get("profile") == profile
            and receipt.get("nonce") == nonce
            and receipt.get("scope") == scope
            and receipt.get("files") == evidence_file_ids(blobs)
        )
        if source_kind == SOURCE_KIND:
            execution = receipt.get("execution_grant_sha256")
            _require(type(execution) is str and len(execution) == 64)
            consumption = _record(
                root, root / ("execution-consumed-" + execution + ".json"),
            )
            _require(
                consumption.get("schema") == "sf308-protected-permit-consumption-v1"
                and consumption.get("kind") == "execution"
                and consumption.get("permit_sha256") == execution
                and consumption.get("verifier_nonce") == "scenario-" + name
            )
            from signalforge.research.btc_raw_diagnostic_input import (
                FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
                FROZEN_FIVE_MINUTE_CLOSE_SHA256,
                FROZEN_ORIGINAL_AUDIT_SHA256,
                FROZEN_PROVISIONAL_REPORT_SHA256,
            )
            _require(source_identity == FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH)
            _require(receipt.get("source_lineage") == {
                "source_generation": "generation-0001",
                "independent_audit_sha256": FROZEN_ORIGINAL_AUDIT_SHA256,
                "source_diagnostic_id": FROZEN_PROVISIONAL_REPORT_SHA256,
                "dataset_content_hash": FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
                "five_minute_close_sha256": FROZEN_FIVE_MINUTE_CLOSE_SHA256,
            })
        else:
            _require(source_kind == FICTIONAL_KIND)
            _require(receipt.get("source_lineage") is None)
            _require(receipt.get("execution_grant_sha256") is None)
        return receipt_raw
    except (ValueError, OSError, TypeError, KeyError, guard.OperatorBlocked):
        raise VerificationDenied("SF308_VERIFICATION_DENIED") from None


def read_committed_set(
    root: Path, name: str, *, revision: str, policy: str, profile: str,
    source_identity: str, matrix_sha256: str,
    allow_fictional: bool = False,
) -> tuple[dict[str, bytes], bytes, bytes]:
    """Check exact separately committed evidence, receipt and parent ACK bytes.

    Authentication is within the approved owner-UID T2 custody model; this
    does not claim forensic host attestation or authenticate original source.
    """
    try:
        root = guard._root(root)
        _require(type(name) is str and name.startswith("science-"))
        _require("/" not in name and "\\" not in name and name not in (".", ".."))
        _require(not (root / ".sf308-protected-active.json").exists())
        _require(not (root / (name + ".staging")).exists())
        saved = guard._private(root / name, 0o700, root=root)
        _require({p.name for p in saved.iterdir()} == set(FILES) | {RECEIPT})
        blobs = {k: guard._read(saved / k, root=root) for k in FILES}
        worker_bytes = guard._read(saved / RECEIPT, root=root)
        ack_bytes = guard._read(root / (name + ".complete.json"), root=root)
        worker = _record(root, saved / RECEIPT)
        ack = _record(root, root / (name + ".complete.json"))
        _require(
            worker.get("schema") == RECEIPT_SCHEMA
            and worker.get("science_contract") == SCIENCE_CONTRACT
            and worker.get("source_kind") == (
                FICTIONAL_KIND if allow_fictional else SOURCE_KIND
            )
            and worker.get("source_identity") == source_identity
            and worker.get("matrix_sha256") == matrix_sha256
            and worker.get("policy") == policy
            and worker.get("profile") == profile
            and worker.get("revision") == revision
            and worker.get("files") == evidence_file_ids(blobs)
        )
        if not allow_fictional:
            execution = worker.get("execution_grant_sha256")
            _require(type(execution) is str and len(execution) == 64)
            consumed = _record(
                root, root / ("execution-consumed-" + execution + ".json"),
            )
            _require(
                consumed.get("schema") == "sf308-protected-permit-consumption-v1"
                and consumed.get("kind") == "execution"
                and consumed.get("permit_sha256") == execution
                and consumed.get("verifier_nonce") == "scenario-" + name
            )
            from signalforge.research.btc_raw_diagnostic_input import (
                FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
                FROZEN_FIVE_MINUTE_CLOSE_SHA256,
                FROZEN_ORIGINAL_AUDIT_SHA256,
                FROZEN_PROVISIONAL_REPORT_SHA256,
            )
            _require(source_identity == FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH)
            _require(worker.get("source_lineage") == {
                "source_generation": "generation-0001",
                "independent_audit_sha256": FROZEN_ORIGINAL_AUDIT_SHA256,
                "source_diagnostic_id": FROZEN_PROVISIONAL_REPORT_SHA256,
                "dataset_content_hash": FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
                "five_minute_close_sha256": FROZEN_FIVE_MINUTE_CLOSE_SHA256,
            })
        else:
            _require(worker.get("source_lineage") is None)
            _require(worker.get("execution_grant_sha256") is None)
        _require(
            ack.get("schema") == ACK_SCHEMA
            and ack.get("name") == name
            and ack.get("revision") == revision
            and ack.get("nonce") == worker.get("nonce")
            and ack.get("scope") == worker.get("scope")
            and ack.get("scope_confirmed_inactive") is True
            and ack.get("receipt_sha256") == _digest(worker_bytes)
        )
        return blobs, worker_bytes, ack_bytes
    except (ValueError, OSError, KeyError, TypeError, guard.OperatorBlocked):
        raise VerificationDenied("SF308_VERIFICATION_DENIED") from None


def verifier_attestation(
    *, permit_sha256: str, revision: str, source_identity: str,
    matrix_sha256: str, policy: str, profile: str,
    worker_bytes: bytes, ack_bytes: bytes, blobs: dict[str, bytes],
) -> dict[str, object]:
    """Construct attestation only AFTER separately authorised exact replay."""
    _require(len(permit_sha256) == 64)
    return {
        "schema": ATTESTATION_SCHEMA,
        "disposition": "SOURCE_REPLAY_VERIFIED",
        "science_contract": SCIENCE_CONTRACT,
        "permit_sha256": permit_sha256,
        "verifier_revision": revision,
        "source_identity": source_identity,
        "matrix_sha256": matrix_sha256,
        "policy": policy,
        "profile": profile,
        "worker_receipt_sha256": _digest(worker_bytes),
        "parent_ack_sha256": _digest(ack_bytes),
        "files": evidence_file_ids(blobs),
    }


def require_attestation(
    raw: bytes, *, expected: dict[str, object],
) -> None:
    """Check a verifier-owned attestation, not a self-asserted worker flag."""
    try:
        import json

        actual = json.loads(raw)
        _require(
            type(actual) is dict
            and set(actual) == set(expected)
            and actual == expected
            and actual.get("schema") == ATTESTATION_SCHEMA
            and actual.get("disposition") == "SOURCE_REPLAY_VERIFIED"
        )
    except (ValueError, TypeError):
        raise VerificationDenied("SF308_VERIFICATION_DENIED") from None
