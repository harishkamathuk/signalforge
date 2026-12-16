"""SF-308 Stage 6 private T2 saved-byte and attestation contract tests.

Everything uses small invented blobs; no historical dataset or grant is accessed.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import sf296_guarded_v2 as guard
from scripts import sf308_protected_v2_custody as custody
from signalforge.research.sf308_protected_v2_authority import VerificationDenied

REV = "a" * 40
SOURCE = "b" * 64
MATRIX = "c" * 64
POLICY = "BTC_OHLC_PATH_V1"
PROFILE = "REFERENCE_RAW"
NAME = "science-fictional-test"


def _set(tmp_path: Path) -> tuple[Path, dict[str, bytes], bytes, bytes]:
    tmp_path.chmod(0o700)
    name = tmp_path / NAME
    name.mkdir(mode=0o700)
    blobs = {key: (key + "-fictional\n").encode() for key in custody.FILES}
    for key, blob in blobs.items():
        guard._write(name / key, blob)
    receipt = custody.worker_receipt(
        revision=REV, policy=POLICY, profile=PROFILE,
        source_kind=custody.FICTIONAL_KIND, nonce="fictional-nonce",
        scope="fictional.scope", source_identity=SOURCE,
        matrix_sha256=MATRIX, blobs=blobs,
    )
    guard._json(name / custody.RECEIPT, receipt)
    receipt_bytes = (name / custody.RECEIPT).read_bytes()
    guard._json(tmp_path / (NAME + ".complete.json"), custody.parent_ack(
        name=NAME, worker=receipt_bytes, revision=REV,
        nonce="fictional-nonce", scope="fictional.scope",
    ))
    return tmp_path, blobs, receipt_bytes, (
        tmp_path / (NAME + ".complete.json")
    ).read_bytes()


def _read(root: Path, **kwargs):
    return custody.read_committed_set(
        root, NAME, revision=REV, policy=POLICY, profile=PROFILE,
        source_identity=SOURCE, matrix_sha256=MATRIX,
        allow_fictional=True, **kwargs,
    )


def test_s6_fictional_worker_receipt_parent_ack_attestation(tmp_path: Path) -> None:
    root, original, worker, ack = _set(tmp_path)
    blobs, read_worker, read_ack = _read(root)
    assert blobs == original and read_worker == worker and read_ack == ack
    expected = custody.verifier_attestation(
        permit_sha256="d" * 64, revision=REV, source_identity=SOURCE,
        matrix_sha256=MATRIX, policy=POLICY, profile=PROFILE,
        worker_bytes=worker, ack_bytes=ack, blobs=blobs,
    )
    raw = (json.dumps(expected, sort_keys=True) + "\n").encode()
    custody.require_attestation(raw, expected=expected)
    with pytest.raises(VerificationDenied):
        custody.read_committed_set(
            root, NAME, revision=REV, policy=POLICY, profile=PROFILE,
            source_identity=SOURCE, matrix_sha256=MATRIX,
        )


@pytest.mark.parametrize("alter", [
    "missing_ack", "wrong_ack_nonce", "false_inactive", "changed_result",
    "rehashed_worker", "mixed_v1", "missing_strict", "extra_file",
    "wrong_source", "wrong_matrix", "staging", "marker",
])
def test_s6_fictional_custody_tamper_denied(
    tmp_path: Path, alter: str,
) -> None:
    root, _, _, _ = _set(tmp_path)
    saved = root / NAME
    ack_path = root / (NAME + ".complete.json")
    worker_path = saved / custody.RECEIPT
    if alter == "missing_ack":
        ack_path.unlink()
    elif alter in ("wrong_ack_nonce", "false_inactive"):
        ack = json.loads(ack_path.read_text())
        ack["nonce" if alter == "wrong_ack_nonce" else "scope_confirmed_inactive"] = (
            "wrong" if alter == "wrong_ack_nonce" else False
        )
        ack_path.write_text(json.dumps(ack))
    elif alter == "changed_result":
        (saved / "scenario-result.json").write_text("tampered")
    elif alter in ("rehashed_worker", "mixed_v1"):
        worker = json.loads(worker_path.read_text())
        if alter == "rehashed_worker":
            worker["source_identity"] = "d" * 64
        else:
            worker["schema"] = "sf296-worker-receipt-v1"
        worker_path.write_text(json.dumps(worker))
    elif alter == "missing_strict":
        (saved / "strict-reference.json").unlink()
    elif alter == "extra_file":
        (saved / "unexpected").write_text("x")
    elif alter == "wrong_source":
        worker = json.loads(worker_path.read_text())
        worker["source_identity"] = "d" * 64
        worker_path.write_text(json.dumps(worker))
    elif alter == "wrong_matrix":
        worker = json.loads(worker_path.read_text())
        worker["matrix_sha256"] = "d" * 64
        worker_path.write_text(json.dumps(worker))
    elif alter == "staging":
        (root / (NAME + ".staging")).mkdir()
    else:
        (root / ".sf308-protected-active.json").write_text("active")
    with pytest.raises(VerificationDenied):
        _read(root)


@pytest.mark.parametrize("alter", [
    "permit", "receipt", "ack", "file", "disposition", "missing",
])
def test_s6_fictional_detached_attestation_tamper_denied(
    tmp_path: Path, alter: str,
) -> None:
    root, blobs, worker, ack = _set(tmp_path)
    _read(root)
    expected = custody.verifier_attestation(
        permit_sha256="d" * 64, revision=REV, source_identity=SOURCE,
        matrix_sha256=MATRIX, policy=POLICY, profile=PROFILE,
        worker_bytes=worker, ack_bytes=ack, blobs=blobs,
    )
    actual = json.loads(json.dumps(expected))
    if alter == "permit":
        actual["permit_sha256"] = "e" * 64
    elif alter == "receipt":
        actual["worker_receipt_sha256"] = "e" * 64
    elif alter == "ack":
        actual["parent_ack_sha256"] = "e" * 64
    elif alter == "file":
        actual["files"]["source-quality.json"]["sha256"] = "e" * 64
    elif alter == "disposition":
        actual["disposition"] = "SELF_ASSERTED"
    else:
        actual.pop("files")
    with pytest.raises(VerificationDenied):
        custody.require_attestation(json.dumps(actual).encode(), expected=expected)


@pytest.mark.parametrize("legacy", [
    "sf308-historical-is-gross-r-v1", "sf308-historical-is-gross-r-v2",
    "sf308-historical-is-gross-r-v3", "sf308-single-scenario-diagnostic-v4",
    "sf308-stage5-fictional-20261206-a1", "sf308-p2-20261130-a1",
])
def test_s6_rejects_historical_root_or_nested_alias(
    tmp_path: Path, legacy: str,
) -> None:
    ancestor = tmp_path / legacy
    ancestor.mkdir(mode=0o700)
    alias = ancestor / "nested-new-run"
    alias.mkdir(mode=0o700)
    with pytest.raises(VerificationDenied):
        custody.science_root(ancestor)
    with pytest.raises(VerificationDenied):
        custody.science_root(alias)
