"""Fictional branch-B descriptor checks and unchanged v1 approved-reader tests."""

import hashlib

import pytest

from signalforge.explorer.boundary_private_io import ApprovedObservedReader, ObservedSizeRef
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.diagnostics import OperationalFailure
from signalforge.explorer.private_io import ApprovedReader, PinnedFileRef, ReadBudget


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
        ReadBudget(1, 1, 1), check=lambda: None)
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
