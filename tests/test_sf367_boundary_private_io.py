"""Fictional branch-B descriptor checks and unchanged v1 approved-reader tests."""

import errno
import fcntl
import hashlib
import json
import mmap
import os
import resource
import subprocess
import sys
import time
from dataclasses import replace
from datetime import timedelta
from unittest.mock import patch

import pytest

from signalforge.explorer.boundary_private_io import ApprovedObservedReader, ObservedSizeRef
from signalforge.explorer.boundary_source import (
    BoundaryBinding,
    admit_boundary_parent,
    boundary_resources,
    trusted_local_resources,
)
from signalforge.explorer.contracts import IS_END, AdapterUnavailable
from signalforge.explorer.diagnostics import Category, OperationalFailure
from signalforge.explorer.private_io import (
    ApprovedReader,
    PinnedFileRef,
    ReadBudget,
    TrustedLocalReadMeter,
)


def _budget(length: int) -> ReadBudget:
    return ReadBudget(remaining_bytes=length * 2, remaining_reads=2,
                      max_component_bytes=length * 2)


def test_observed_size_not_historical_and_v1_reader_remains_unchanged(tmp_path):
    root = tmp_path / "source"
    root.mkdir(mode=0o700)
    source = root / "fictional.json"
    content = b'{"success":true,"result":[]}'
    source.write_bytes(content)
    source.chmod(0o600)
    digest = hashlib.sha256(content).hexdigest()
    observed = ApprovedObservedReader(
        root, (ObservedSizeRef("fictional.json", digest),),
        _budget(len(content)), check=lambda: None)
    assert observed.read_observed("fictional.json") == (content, len(content))
    original = ApprovedReader(
        root, (PinnedFileRef("fictional.json", digest, len(content)),),
        _budget(len(content)))
    assert original.read("fictional.json") == content


def test_observed_reader_digest_and_limits_fail_closed(tmp_path):
    root = tmp_path / "source"
    root.mkdir(mode=0o700)
    content = b"fictional only"
    source = root / "fictional.json"
    source.write_bytes(content)
    source.chmod(0o600)
    bad = ApprovedObservedReader(
        root, (ObservedSizeRef("fictional.json", "0" * 64),),
        _budget(len(content)), check=lambda: None)
    with pytest.raises(AdapterUnavailable):
        bad.read_observed("fictional.json")
    good = ApprovedObservedReader(
        root, (ObservedSizeRef("fictional.json", hashlib.sha256(content).hexdigest()),),
        ReadBudget(1, 1, len(content) * 2), check=lambda: None)
    with pytest.raises(OperationalFailure):
        good.read_observed("fictional.json")


def test_symlink_unlisted_path_and_invalid_digest_reference_denied(tmp_path):
    root = tmp_path / "source"
    root.mkdir(mode=0o700)
    real = root / "real"
    real.write_bytes(b"fictional")
    real.chmod(0o600)
    (root / "alias").symlink_to("real")
    digest = hashlib.sha256(b"fictional").hexdigest()
    observed = ApprovedObservedReader(
        root, (ObservedSizeRef("alias", digest),), _budget(100),
        check=lambda: None)
    with pytest.raises(AdapterUnavailable):
        observed.read_observed("alias")
    with pytest.raises(AdapterUnavailable):
        observed.read_observed("real")
    with pytest.raises(AdapterUnavailable):
        ApprovedObservedReader(
            root, (ObservedSizeRef("real", "not-a-sha"),),
            _budget(100), check=lambda: None)


def test_fictional_file_to_is_projection_under_both_size_policies(tmp_path):
    """Prove the exact internal reader-to-projector route without authentic data."""
    root = tmp_path / "source"
    root.mkdir(mode=0o700)
    start, end = IS_END - timedelta(minutes=1), IS_END + timedelta(minutes=1)
    rows = [
        {"time": int(at.timestamp()),
         "open": "100.000" if at < IS_END else "NOT_AN_OOS_PRICE",
         "high": "100.000" if at < IS_END else "NOT_AN_OOS_PRICE",
         "low": "100.000" if at < IS_END else "NOT_AN_OOS_PRICE",
         "close": "100.000" if at < IS_END else "NOT_AN_OOS_PRICE",
         "volume": "5"}
        for at in (start, IS_END)
    ]
    raw = json.dumps({"success": True, "result": rows}).encode()
    source = root / "chunk.json"
    source.write_bytes(raw)
    source.chmod(0o600)
    digest = hashlib.sha256(raw).hexdigest()
    binding = BoundaryBinding(
        schema="sf367-boundary-is-source-admission-v1",
        study_identity_sha256="1" * 64, qualification_sha256="2" * 64,
        authority_sha256="3" * 64, evidence_manifest_sha256="4" * 64,
        independent_audit_sha256="5" * 64, diagnostic_sha256="6" * 64,
        parent_raw_sha256=digest, chunk_identity="fictional-chunk",
        chunk_start=start, chunk_end=end, size_policy="OBSERVED_RESOURCE_ONLY",
    )
    observed = ApprovedObservedReader(
        root, (ObservedSizeRef("chunk.json", digest),),
        _budget(len(raw)), check=lambda: None)
    with boundary_resources(observed._budget) as check:
        via_b = admit_boundary_parent(
            observed, "chunk.json", binding, allow_volume=True,
            authority_check=check)
    assert len(via_b.candles) == 1
    assert via_b.candles[0].open == "100.000"
    assert via_b.candles[0].volume == 5

    historical = replace(
        binding, size_policy="PINNED_HISTORICAL", parent_historical_size=len(raw))
    pinned = ApprovedReader(
        root, (PinnedFileRef("chunk.json", digest, len(raw)),),
        _budget(len(raw)))
    with boundary_resources(pinned._budget) as check:
        via_a = admit_boundary_parent(
            pinned, "chunk.json", historical, allow_volume=True,
            authority_check=check)
    assert via_a.candles == via_b.candles
    assert via_a.is_semantic_sha256 == via_b.is_semantic_sha256
    with pytest.raises(AdapterUnavailable):
        admit_boundary_parent(
            observed, "chunk.json", historical, allow_volume=True,
            authority_check=lambda: None)


def test_eof_probe_reserved_before_payload_read(tmp_path):
    root = tmp_path / "source"
    root.mkdir(mode=0o700)
    raw = b"fictional"
    source = root / "chunk"
    source.write_bytes(raw)
    source.chmod(0o600)
    ref = ObservedSizeRef("chunk", hashlib.sha256(raw).hexdigest())
    exhausted = ReadBudget(len(raw), 1, len(raw))
    reader = ApprovedObservedReader(root, (ref,), exhausted, check=lambda: None)
    with pytest.raises(OperationalFailure):
        reader.read_observed("chunk")
    budget = ReadBudget(len(raw) + 1, 1, len(raw))
    reader = ApprovedObservedReader(root, (ref,), budget, check=lambda: None)
    assert reader.read_observed("chunk") == (raw, len(raw))
    assert budget.remaining_bytes == 0


def test_composed_scope_limits_and_restoration():
    before = resource.getrlimit(resource.RLIMIT_AS)
    budget = ReadBudget(100, 2, 100)
    with boundary_resources(budget, address_bytes=4 * 1024**3) as check:
        assert resource.getrlimit(resource.RLIMIT_AS)[0] <= 4 * 1024**3
        budget.debit(60)
        with pytest.raises(OperationalFailure):
            budget.debit(60)
        check()
    assert resource.getrlimit(resource.RLIMIT_AS) == before


def test_wall_timeout_interrupts_operation():
    with pytest.raises(OperationalFailure):
        with boundary_resources(ReadBudget(100, 2, 100), wall_seconds=1):
            time.sleep(2)


def test_cpu_timeout_interrupts_operation():
    with pytest.raises(OperationalFailure):
        with boundary_resources(ReadBudget(100, 2, 100), cpu_seconds=1) as check:
            while True:
                check()


def test_trusted_local_meter_measures_without_legacy_quota():
    meter = TrustedLocalReadMeter()
    meter.debit(2 * 1024**3)
    meter.debit(512 * 1024**2)
    assert meter.bytes_read == 5 * 1024**3 // 2
    assert meter.reads == 2
    original = ReadBudget(2, 1, 2)
    original.debit(2)
    with pytest.raises(OperationalFailure):
        original.debit(1)
    with pytest.raises(AdapterUnavailable):
        meter.debit(0)


def test_trusted_local_mapping_avoids_old_aggregate_limit_and_oos_decoding(tmp_path):
    from signalforge.explorer.diagnostics import Category

    root = tmp_path / "source"
    root.mkdir(mode=0o700)
    start, end = IS_END - timedelta(minutes=1), IS_END + timedelta(minutes=1)
    rows = [
        {"time": int(at.timestamp()),
         "open": "100.000" if at < IS_END else "UNPARSEABLE_OOS",
         "high": "100.000" if at < IS_END else "UNPARSEABLE_OOS",
         "low": "100.000" if at < IS_END else "UNPARSEABLE_OOS",
         "close": "100.000" if at < IS_END else "UNPARSEABLE_OOS",
         "volume": "5"}
        for at in (start, IS_END)
    ]
    raw = json.dumps({"success": True, "result": rows}).encode()
    source = root / "chunk.json"
    source.write_bytes(raw)
    source.chmod(0o600)
    digest = hashlib.sha256(raw).hexdigest()
    binding = BoundaryBinding(
        schema="sf367-boundary-is-source-admission-v1",
        study_identity_sha256="1" * 64, qualification_sha256="2" * 64,
        authority_sha256="3" * 64, evidence_manifest_sha256="4" * 64,
        independent_audit_sha256="5" * 64, diagnostic_sha256="6" * 64,
        parent_raw_sha256=digest, chunk_identity="fictional-chunk",
        chunk_start=start, chunk_end=end, size_policy="OBSERVED_RESOURCE_ONLY",
    )
    meter = TrustedLocalReadMeter()
    meter.debit(2 * 1024**3 + 1)  # synthetic prior reads; no large fixture
    observed = ApprovedObservedReader(
        root, (ObservedSizeRef("chunk.json", digest),), meter,
        check=lambda: None,
    )
    calls = []
    with trusted_local_resources(meter) as check:
        result = admit_boundary_parent(
            observed, "chunk.json", binding, allow_volume=True,
            authority_check=check, on_economic_decode=calls.append,
        )
    assert len(result.candles) == 1
    assert result.candles[0].open == "100.000"
    assert calls == ["open", "high", "low", "close", "volume"]
    assert meter.bytes_read == 2 * 1024**3 + 1 + len(raw)
    assert meter.reads == 2
    assert meter.parent_bytes_read == len(raw)
    assert meter.parent_hash_bytes == len(raw)
    assert meter.verified_snapshot_bytes == len(raw)
    assert meter.completed_structural_bytes == len(raw)

    changed = ApprovedObservedReader(
        root, (ObservedSizeRef("chunk.json", "0" * 64),), meter,
        check=lambda: None,
    )
    with trusted_local_resources(meter) as check:
        with pytest.raises(AdapterUnavailable):
            admit_boundary_parent(
                changed, "chunk.json", binding, allow_volume=True,
                authority_check=check,
            )

    terminal = []
    with pytest.raises(OperationalFailure) as caught:
        with trusted_local_resources(meter, on_exit=lambda: terminal.append(meter.reads)):
            raise KeyboardInterrupt()
    assert caught.value.category == Category.INTERRUPTED
    assert terminal == [meter.reads]
    with trusted_local_resources(meter) as check:
        check()


@pytest.mark.parametrize("action", ["same_length_rewrite", "truncate"])
def test_authenticated_snapshot_survives_original_mutation_before_decoding(
    tmp_path, action,
):
    """Deterministic adversarial replacement AFTER immutable snapshot creation."""
    from signalforge.explorer import boundary_source

    root = tmp_path / "source"
    root.mkdir(mode=0o700)
    start, end = IS_END - timedelta(minutes=1), IS_END + timedelta(minutes=1)
    rows = [
        {"open": "100.000" if at < IS_END else "OOS_INVALID",
         "high": "100.000" if at < IS_END else "OOS_INVALID",
         "low": "100.000" if at < IS_END else "OOS_INVALID",
         "close": "100.000" if at < IS_END else "OOS_INVALID",
         "volume": "5", "time": int(at.timestamp())}
        for at in (start, IS_END)
    ]
    raw = json.dumps({"success": True, "result": rows}).encode()
    source = root / "chunk.json"
    source.write_bytes(raw)
    source.chmod(0o600)
    digest = hashlib.sha256(raw).hexdigest()
    binding = BoundaryBinding(
        schema="sf367-boundary-is-source-admission-v1",
        study_identity_sha256="1" * 64, qualification_sha256="2" * 64,
        authority_sha256="3" * 64, evidence_manifest_sha256="4" * 64,
        independent_audit_sha256="5" * 64, diagnostic_sha256="6" * 64,
        parent_raw_sha256=digest, chunk_identity="fictional-chunk",
        chunk_start=start, chunk_end=end, size_policy="OBSERVED_RESOURCE_ONLY",
    )
    meter = TrustedLocalReadMeter()
    reader = ApprovedObservedReader(
        root, (ObservedSizeRef("chunk.json", digest),), meter, check=lambda: None,
    )
    original = boundary_source.project_boundary_parent
    observed = []

    def disturb(original_snapshot, *args, **kwargs):
        # Simulates another actor rewriting the original after authentication.
        if action == "truncate":
            os.truncate(source, 0)
        else:
            altered = raw.replace(
                str(int(IS_END.timestamp())).encode(),
                str(int(start.timestamp())).encode(), 1,
            )
            assert len(altered) == len(raw) and altered != raw
            source.write_bytes(altered)
        return original(original_snapshot, *args, **kwargs)

    with patch.object(boundary_source, "project_boundary_parent", disturb):
        with trusted_local_resources(meter) as check:
            result = admit_boundary_parent(
                reader, "chunk.json", binding, allow_volume=True,
                authority_check=check, on_economic_decode=observed.append,
            )
    assert len(result.candles) == 1
    assert result.candles[0].open == "100.000"
    assert observed == ["open", "high", "low", "close", "volume"]


@pytest.mark.parametrize("action", ["same_length_rewrite", "truncate"])
def test_source_changed_during_snapshot_copy_fails_without_decoding(tmp_path, action):
    """Adversarial change after first bounded chunk, before digest completion."""
    root = tmp_path / "source"
    root.mkdir(mode=0o700)
    source = root / "chunk.json"
    raw = b"A" * (2 * 1024**2)
    source.write_bytes(raw)
    source.chmod(0o600)
    digest = hashlib.sha256(raw).hexdigest()
    meter = TrustedLocalReadMeter()
    disturbed = [False]

    def check():
        if meter.parent_bytes_read > 0 and not disturbed[0]:
            disturbed[0] = True
            if action == "truncate":
                os.truncate(source, 0)
            else:
                with source.open("r+b") as stream:
                    stream.seek(1024**2 + 100)
                    stream.write(b"B")
                    stream.flush()

    reader = ApprovedObservedReader(
        root, (ObservedSizeRef("chunk.json", digest),), meter, check=check,
    )
    with trusted_local_resources(meter):
        with pytest.raises(AdapterUnavailable):
            with reader.mapped_observed("chunk.json"):
                pytest.fail("changed source reached economic decoding")
    assert disturbed == [True]
    assert meter.reads == 1
    assert meter.parent_bytes_read >= 1024**2


def test_more_than_44_actual_saved_evidence_reads_then_boundary_admission(tmp_path):
    """Combined real pinned-file and boundary readers, not synthetic read counts."""
    root = tmp_path / "root"
    root.mkdir(mode=0o700)
    evidence = root / "saved"
    evidence.write_bytes(b"fictional-saved")
    evidence.chmod(0o600)
    meter = TrustedLocalReadMeter()
    reader = ApprovedReader(
        root, (PinnedFileRef(
            "saved", hashlib.sha256(b"fictional-saved").hexdigest(),
            len(b"fictional-saved"),
        ),), meter,
    )
    start, end = IS_END - timedelta(minutes=1), IS_END + timedelta(minutes=1)
    raw = json.dumps({"success": True, "result": [
        {"time": int(at.timestamp()),
         "open": "100.000" if at < IS_END else "OOS_NOT_PRICE",
         "high": "100.000" if at < IS_END else "OOS_NOT_PRICE",
         "low": "100.000" if at < IS_END else "OOS_NOT_PRICE",
         "close": "100.000" if at < IS_END else "OOS_NOT_PRICE",
         "volume": "5"} for at in (start, IS_END)
    ]}).encode()
    parent = root / "parent"
    parent.write_bytes(raw)
    parent.chmod(0o600)
    digest = hashlib.sha256(raw).hexdigest()
    boundary = BoundaryBinding(
        schema="sf367-boundary-is-source-admission-v1",
        study_identity_sha256="1" * 64, qualification_sha256="2" * 64,
        authority_sha256="3" * 64, evidence_manifest_sha256="4" * 64,
        independent_audit_sha256="5" * 64, diagnostic_sha256="6" * 64,
        parent_raw_sha256=digest, chunk_identity="fictional-chunk",
        chunk_start=start, chunk_end=end, size_policy="OBSERVED_RESOURCE_ONLY",
    )
    observed = ApprovedObservedReader(
        root, (ObservedSizeRef("parent", digest),), meter, check=lambda: None,
    )
    decoded = []
    with trusted_local_resources(meter) as check:
        for _ in range(45):
            assert reader.read("saved") == b"fictional-saved"
        result = admit_boundary_parent(
            observed, "parent", boundary, allow_volume=True,
            authority_check=check, on_economic_decode=decoded.append,
        )
    assert len(result.candles) == 1
    assert decoded == ["open", "high", "low", "close", "volume"]
    assert meter.reads == 46
    assert meter.bytes_read == 45 * len(b"fictional-saved") + len(raw)


def test_sealed_snapshot_survives_truncation_in_isolated_process():
    """A regression to source-backed mmap must fail in a child, never kill pytest."""
    script = r"""
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from signalforge.explorer.boundary_private_io import ApprovedObservedReader, ObservedSizeRef
from signalforge.explorer.private_io import TrustedLocalReadMeter
with TemporaryDirectory() as temp:
    root = Path(temp)
    root.chmod(0o700)
    source = root / 'parent'
    payload = b'PRIVATE_FICTIONAL_ONLY' * 16384
    source.write_bytes(payload)
    source.chmod(0o600)
    digest = hashlib.sha256(payload).hexdigest()
    meter = TrustedLocalReadMeter()
    reader = ApprovedObservedReader(root, (ObservedSizeRef('parent', digest),),
                                    meter, check=lambda: None)
    with reader.mapped_observed('parent') as (frozen, observed):
        os.truncate(source, 0)
        assert observed == len(payload)
        assert hashlib.sha256(frozen).hexdigest() == digest
print('SEALED_SNAPSHOT_OK')
"""
    # Keep the repository cwd so pytest-cov's inherited subprocess startup
    # resolves the same branch-coverage configuration as the parent. The
    # child already creates its own temporary directory for all source I/O.
    result = subprocess.run(
        [sys.executable, "-c", script],
        text=True, capture_output=True, check=False,
    )
    assert result.returncode == 0, "isolated snapshot regression"
    assert result.stdout.strip() == "SEALED_SNAPSHOT_OK"


def test_snapshot_allocation_failure_is_operational_not_scientific(tmp_path):
    from unittest.mock import patch

    from signalforge.explorer.diagnostics import Category

    root = tmp_path / "source"
    root.mkdir(mode=0o700)
    source = root / "parent"
    source.write_bytes(b"fictional")
    source.chmod(0o600)
    raw_sha = hashlib.sha256(b"fictional").hexdigest()
    meter = TrustedLocalReadMeter()
    reader = ApprovedObservedReader(
        root, (ObservedSizeRef("parent", raw_sha),), meter, check=lambda: None,
    )
    with patch(
        "signalforge.explorer.boundary_private_io.os.memfd_create",
        side_effect=OSError(errno.ENOSPC, "fictional pressure"),
    ):
        with trusted_local_resources(meter):
            with pytest.raises(OperationalFailure) as failure:
                with reader.mapped_observed("parent"):
                    pytest.fail("resource failure admitted")
    assert failure.value.category == Category.RESOURCE_EXHAUSTED
    assert meter.reads == 1
    assert meter.parent_bytes_read == 0


@pytest.mark.parametrize("fault", [errno.ENOMEM, errno.EIO])
def test_trusted_saved_evidence_os_failure_category(tmp_path, fault):
    """Only trusted LOCAL capacity failure is resource exhaustion; legacy fails closed."""
    root = tmp_path / "source"
    root.mkdir(mode=0o700)
    raw = b"fictional-saved"
    path = root / "saved"
    path.write_bytes(raw)
    path.chmod(0o600)
    ref = PinnedFileRef("saved", hashlib.sha256(raw).hexdigest(), len(raw))
    meter = TrustedLocalReadMeter()
    reader = ApprovedReader(root, (ref,), meter)
    original = os.fdopen

    def deny_saved_stream(fd, mode, *args, **kwargs):
        if mode == "rb":
            os.close(fd)
            raise OSError(fault, "fictional read fault")
        return original(fd, mode, *args, **kwargs)

    with patch("signalforge.explorer.private_io.os.fdopen", deny_saved_stream):
        with pytest.raises(OperationalFailure if fault == errno.ENOMEM
                           else AdapterUnavailable) as raised:
            reader.read("saved")
    if fault == errno.ENOMEM:
        assert raised.value.category == Category.RESOURCE_EXHAUSTED
    assert meter.reads == 1
    assert meter.bytes_read == 0
    legacy = ApprovedReader(root, (ref,), _budget(len(raw)))
    with patch("signalforge.explorer.private_io.os.fdopen", deny_saved_stream):
        with pytest.raises(AdapterUnavailable):
            legacy.read("saved")


@pytest.mark.parametrize("successful_write", [0, 19])
def test_snapshot_write_failure_reports_only_completed_bytes(tmp_path, successful_write):
    """A read/hash is not a copy; partial OS writes are reported precisely."""
    root = tmp_path / "source"
    root.mkdir(mode=0o700)
    raw = b"S" * 197
    source = root / "parent"
    source.write_bytes(raw)
    source.chmod(0o600)
    meter = TrustedLocalReadMeter()
    reader = ApprovedObservedReader(
        root, (ObservedSizeRef("parent", hashlib.sha256(raw).hexdigest()),),
        meter, check=lambda: None,
    )
    original_write = os.write
    attempts = [0]

    def fail_after_optional_short_write(fd, payload):
        attempts[0] += 1
        if attempts[0] == 1 and successful_write:
            return original_write(fd, payload[:successful_write])
        raise OSError(errno.ENOSPC, "fictional snapshot capacity failure")

    with patch("signalforge.explorer.boundary_private_io.os.write",
               fail_after_optional_short_write):
        with pytest.raises(OperationalFailure) as raised:
            with reader.mapped_observed("parent"):
                pytest.fail("unverified snapshot became available")
    assert raised.value.category == Category.RESOURCE_EXHAUSTED
    assert meter.reads == 1
    assert meter.bytes_read == len(raw)
    assert meter.parent_bytes_read == len(raw)
    assert meter.parent_hash_bytes == len(raw)
    assert meter.parent_copy_bytes == successful_write
    assert meter.verified_snapshot_bytes == 0
    assert meter.completed_structural_bytes == 0


def test_mapped_observed_requests_private_read_only_mapping_after_sealing(tmp_path):
    """Regression: sealed immutable snapshot must be mapped MAP_PRIVATE/PROT_READ."""
    root = tmp_path / "source"
    root.mkdir(mode=0o700)
    raw = b"fictional-private-mapping"
    source = root / "parent"
    source.write_bytes(raw)
    source.chmod(0o600)
    digest = hashlib.sha256(raw).hexdigest()
    meter = TrustedLocalReadMeter()
    reader = ApprovedObservedReader(
        root, (ObservedSizeRef("parent", digest),), meter, check=lambda: None,
    )

    captured = {}
    original_mmap = mmap.mmap

    def spy(fd, size, *args, **kwargs):
        seals = fcntl.fcntl(fd, fcntl.F_GET_SEALS)
        required = (fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW
                    | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL)
        assert seals & required == required, "mapping requested before sealing"
        captured["args"] = (fd, size) + args
        captured["kwargs"] = dict(kwargs)
        return original_mmap(fd, size, *args, **kwargs)

    with patch("signalforge.explorer.boundary_private_io.mmap.mmap", spy):
        with reader.mapped_observed("parent") as (frozen, observed_size):
            assert observed_size == len(raw)
            assert bytes(frozen) == raw

    assert captured["kwargs"].get("flags") == mmap.MAP_PRIVATE
    assert captured["kwargs"].get("prot") == mmap.PROT_READ
    assert "access" not in captured["kwargs"]
    assert captured["kwargs"].get("access") is None
