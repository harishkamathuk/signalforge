"""SF-308 Stage 6 protected-v2 operator and verifier deny-by-default tests.

Uses artificial fixture only. No original SF-088 root, source or grants.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import sf296_guarded_v2 as guard
from scripts import sf308_protected_v2_custody as custody
from scripts import sf308_protected_v2_operator as operator
from scripts import sf308_protected_v2_verifier as verifier
from signalforge.research.sf308_protected_v2_authority import VerificationDenied
from signalforge.research.sf308_science_v2 import (
    ScienceEvidenceBlocked,
    verify_protected_science_sources,
)

REVISION = "f" * 40


def test_s6_hard_disabled_original_source_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    tmp_path.chmod(0o700)
    monkeypatch.setattr(guard, "_checkout", lambda: REVISION)
    # This must stay uncalled under an ungranted protected execution.
    monkeypatch.setattr(
        operator, "_request",
        lambda *_args: pytest.fail("No original source can be accessed"),
    )
    assert operator.main([
        "--run-protected", "--root", str(tmp_path),
        "--policy", operator.POLICIES[0], "--profile", operator.PROFILES[0],
    ]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "VALIDATION_BLOCKED"


@pytest.mark.parametrize("mode", ["--verify-protected", "--verify-four"])
def test_s6_verifier_not_activated_by_imp(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mode: str,
) -> None:
    args = [mode, "--root", str(tmp_path)]
    if mode == "--verify-protected":
        args += ["--policy", verifier.POLICIES[0],
                 "--profile", verifier.PROFILES[0]]
    assert verifier.main(args) == 1
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "VALIDATION_BLOCKED"
    assert output["economic_release"] == "WITHHELD"
    assert output["oos_release"] == "SEALED"


def test_s6_protected_science_refuses_fictional_identity() -> None:
    request = guard._fixture_and_request(operator.PROFILES[0], REVISION)
    with pytest.raises(ScienceEvidenceBlocked):
        verify_protected_science_sources(
            request, saved_result=b"{}", source_quality=b"{}",
            strict_reference=b"{}", oracle=b"{}",
        )


def test_s6_guarded_fictional_parent_worker_custody(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    tmp_path.chmod(0o700)
    monkeypatch.setattr(verifier, "_activate", lambda _action: None)
    policy, profile = operator.POLICIES[0], operator.PROFILES[0]
    monkeypatch.setattr(guard, "_checkout", lambda: REVISION)
    monkeypatch.setattr(guard, "_limits", lambda: None)
    monkeypatch.setattr(guard, "_stop", lambda _scope: True)
    monkeypatch.setattr(
        operator, "_command", lambda *_args: ["fictional-only-subprocess"],
    )

    def fictional_subprocess(_cmd: list[str], **_kwargs: object) -> SimpleNamespace:
        operator._worker(tmp_path, policy, profile, operator.FIXTURE_KIND)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(operator.subprocess, "run", fictional_subprocess)
    operator._parent(tmp_path, policy, profile, operator.FIXTURE_KIND)
    operator._verify_fictional(tmp_path, policy, profile)
    request = operator._request(operator.FIXTURE_KIND, policy, profile,
                                REVISION, tmp_path)
    blobs, worker, ack = custody.read_committed_set(
        tmp_path, operator._name(policy, profile),
        revision=REVISION, policy=policy, profile=profile,
        source_identity=request.source.dataset.content_hash,
        matrix_sha256="0" * 64, allow_fictional=True,
    )
    assert len(blobs) == 4 and worker and ack
    # Fictional stand-in exercises the shared protected replay/ledger core.
    # The authentic source admission gate itself is tested separately and
    # remains mandatory in production; this patch never reaches a loader.
    from signalforge.research import sf308_science_v2

    monkeypatch.setattr(sfv2 := sf308_science_v2, "_protected_source", lambda _r: None)
    sfv2.verify_protected_science_sources(
        request, saved_result=blobs["scenario-result.json"],
        source_quality=blobs["source-quality.json"],
        strict_reference=blobs["strict-reference.json"],
        oracle=blobs["actionable-decisions.json"],
    )
    with pytest.raises(VerificationDenied):
        operator._parent(tmp_path, policy, profile, operator.FIXTURE_KIND)
    assert (tmp_path / operator._name(policy, profile)).is_dir()

    # Stage 6 delta: exercise the actual verifier parent -> worker ->
    # source-bound science -> verifier-owned attestation -> independent parent
    # ACK -> detached saved-byte readback, not a second Stage 5 study.
    # Systemd, original-source admission and the owner permit are substituted
    # only at host/authorisation edges; these are tested separately and are
    # never activated for protected history in this fictional test.
    import hashlib

    from scripts import sf308_protected_v2_telemetry as telemetry

    name = operator._name(policy, profile)
    source = request.source.dataset.content_hash
    scope = "sf308-v2-verify-fictional-integration.scope"
    nonce = "e" * 32
    permit_digest = hashlib.sha256(b"fictional-verifier-permit").hexdigest()
    guard._json(tmp_path / (name + "." + verifier.PERMIT), {
        "verifier_scope": scope, "verifier_nonce": nonce,
    })
    monkeypatch.setattr(verifier, "PROTECTED_VERIFY_DECISION", "fictional-only")
    monkeypatch.setattr(verifier, "APPROVED_EXECUTION_REVISION", REVISION)
    monkeypatch.setattr(verifier, "APPROVED_VERIFIER_REVISION", REVISION)
    monkeypatch.setattr(verifier, "APPROVED_MATRIX_SHA256", "0" * 64)
    monkeypatch.setattr(
        verifier, "FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH", source,
    )
    monkeypatch.setattr(
        verifier, "_grant", lambda *_args: (permit_digest, {}),
    )
    monkeypatch.setattr(verifier, "_protected_source", lambda *_args: request)
    monkeypatch.setattr(verifier, "_effective_limits", lambda *_args: None)
    monkeypatch.setattr(
        verifier, "_command", lambda *_args: ["fictional-verifier-subprocess"],
    )
    # The real resource journal still writes and closes; only unavailable
    # GitHub-runner cgroup observations are replaced by fictional samples.
    monkeypatch.setattr(telemetry, "resource_sample", lambda **_kwargs: {
        "cpu_seconds": 0.0, "peak_process_rss_bytes": 1024,
        "cgroup_status": "FICTIONAL_TEST_ONLY",
    })
    original_read = custody.read_committed_set

    def fixture_custody(root: Path, set_name: str, **kwargs: object):
        return original_read(
            root, set_name, revision=REVISION, policy=str(kwargs["policy"]),
            profile=str(kwargs["profile"]), source_identity=source,
            matrix_sha256="0" * 64, allow_fictional=True,
        )

    monkeypatch.setattr(custody, "read_committed_set", fixture_custody)

    def verifier_subprocess(
        _cmd: list[str], **_kwargs: object,
    ) -> SimpleNamespace:
        verifier._verifier_worker(tmp_path, policy, profile)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(verifier.subprocess, "run", verifier_subprocess)
    verifier._parent(tmp_path, policy, profile)
    attested_document, attested_oracle = verifier._read_attested(
        tmp_path, policy, profile,
    )
    assert isinstance(attested_document["manifest"], dict)
    assert isinstance(attested_document["result"], dict)
    assert isinstance(attested_oracle["actionable_5m_decision_ends"], list)
    assert (tmp_path / (name + ".verified") / custody.ATTESTATION).exists()
    assert (tmp_path / (name + "-verifier-resource.jsonl")).exists()
    assert not (tmp_path / verifier.MARKER).exists()
    assert original_read(
        tmp_path, name, revision=REVISION, policy=policy, profile=profile,
        source_identity=source, matrix_sha256="0" * 64, allow_fictional=True,
    ) == (blobs, worker, ack)
    with pytest.raises(VerificationDenied):
        verifier._parent(tmp_path, policy, profile)



def test_s6_verifier_revocation_matches_consumed_permit_digest(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """N01: the real verifier caller must detect the canonical revocation marker."""
    import hashlib

    from scripts import stage6_guarded_launcher
    from signalforge.research.sf308_protected_v2_authority import canonical_bytes

    tmp_path.chmod(0o700)
    monkeypatch.setattr(verifier, "_activate", lambda _action: None)
    policy, profile = verifier.POLICIES[0], verifier.PROFILES[0]
    name = verifier._name(policy, profile)
    permit = {"fictional_only": "revocation-digest-regression"}
    guard._json(tmp_path / (name + "." + verifier.PERMIT), permit)
    digest = hashlib.sha256(canonical_bytes(permit)).hexdigest()
    guard._json(tmp_path / ("verify-revoked-" + digest + ".json"), {
        "revoked": True,
    })
    monkeypatch.setattr(
        stage6_guarded_launcher, "_source_dir",
        lambda: tmp_path / "fictional-source-never-opened",
    )
    monkeypatch.setattr(verifier, "PROTECTED_VERIFY_DECISION", "fictional-only")
    monkeypatch.setattr(verifier, "APPROVED_EXECUTION_REVISION", REVISION)
    monkeypatch.setattr(verifier, "APPROVED_VERIFIER_REVISION", REVISION)
    monkeypatch.setattr(verifier, "APPROVED_MATRIX_SHA256", "d" * 64)

    def assert_revocation(_permit: dict[str, object], **kwargs: object) -> str:
        assert kwargs["revoked"] is True
        raise VerificationDenied("REVOKED")

    monkeypatch.setattr(verifier, "validate_permit", assert_revocation)
    receipt = {
        "source_kind": custody.SOURCE_KIND,
        "source_identity": verifier.FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
        "matrix_sha256": "d" * 64,
        "nonce": "fictional-worker-nonce", "scope": "fictional-worker.scope",
    }
    ack = {"scope_confirmed_inactive": True}
    with pytest.raises(VerificationDenied):
        verifier._grant(
            tmp_path, policy, profile,
            json.dumps(receipt).encode(), json.dumps(ack).encode(),
            verifier.FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
            "sf308-v2-verify-fictional.scope", "e" * 32,
        )

def test_s6_no_verifier_grant_cannot_trigger_source(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    monkeypatch.setattr(
        verifier, "_protected_source",
        lambda *_args: pytest.fail("Protected source must remain inaccessible"),
    )
    with pytest.raises(VerificationDenied):
        verifier._parent(tmp_path, verifier.POLICIES[0], verifier.PROFILES[0])


@pytest.mark.parametrize("failure", ["wall_timeout", "worker_crash", "resource_termination"])
def test_s6_m1_verifier_timeout_consumes_permit_and_preserves_committed_bytes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, failure: str,
) -> None:
    """N07: durable worker output survives verifier timeout; no automatic retry."""
    import subprocess

    from signalforge.research.sf308_protected_v2_authority import (
        PROTECTED_VERIFY_DECISION as initial_decision,
    )

    assert initial_decision is None
    tmp_path.chmod(0o700)
    monkeypatch.setattr(verifier, "_activate", lambda _action: None)
    name = operator._name(operator.POLICIES[0], operator.PROFILES[0])
    original = tmp_path / "original-committed-byte.json"
    original.write_bytes(b"fictional-private-proof")
    original.chmod(0o600)
    nonce = "c" * 32
    scope = "sf308-v2-verify-fictional-123.scope"
    permit_path = tmp_path / (name + "." + verifier.PERMIT)
    guard._json(permit_path, {
        "verifier_scope": scope, "verifier_nonce": nonce,
    })
    monkeypatch.setattr(verifier, "PROTECTED_VERIFY_DECISION", "fictional-owner")
    monkeypatch.setattr(verifier, "APPROVED_EXECUTION_REVISION", REVISION)
    monkeypatch.setattr(verifier, "APPROVED_VERIFIER_REVISION", REVISION)
    monkeypatch.setattr(verifier, "APPROVED_MATRIX_SHA256", "d" * 64)
    monkeypatch.setattr(guard, "_checkout", lambda: REVISION)
    monkeypatch.setattr(
        custody, "read_committed_set", lambda *_a, **_k: (
            {"source-quality.json": b"fictional"}, b"worker", b"parent-ack",
        ),
    )
    monkeypatch.setattr(verifier, "_grant", lambda *_a: (
        "a" * 64, {"verifier_scope": scope, "verifier_nonce": nonce},
    ))
    monkeypatch.setattr(
        verifier, "_command", lambda *_args: ["fictional-timeout"],
    )
    monkeypatch.setattr(guard, "_stop", lambda _scope: True)

    def failed_verifier(_cmd: list[str], **_kw: object):
        if failure == "wall_timeout":
            raise subprocess.TimeoutExpired(_cmd, timeout=1)
        if failure == "worker_crash":
            return SimpleNamespace(returncode=1)
        return SimpleNamespace(returncode=137)

    monkeypatch.setattr(verifier.subprocess, "run", failed_verifier)
    with pytest.raises(VerificationDenied):
        verifier._parent(
            tmp_path, verifier.POLICIES[0], verifier.PROFILES[0],
        )
    assert original.read_bytes() == b"fictional-private-proof"
    assert (tmp_path / ("verify-consumed-" + "a" * 64 + ".json")).exists()
    assert not (tmp_path / (name + ".verify-complete.json")).exists()
    with pytest.raises(VerificationDenied):
        verifier._parent(
            tmp_path, verifier.POLICIES[0], verifier.PROFILES[0],
        )


def test_s6_m1_four_set_source_free_missing_attestation_denied(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """N09: final saved-byte checker cannot quietly read original source."""
    tmp_path.chmod(0o700)
    monkeypatch.setattr(verifier, "_activate", lambda _action: None)
    monkeypatch.setattr(
        verifier, "_protected_source",
        lambda *_args: pytest.fail("Combined verifier opened original source"),
    )
    monkeypatch.setattr(
        verifier, "_read_attested",
        lambda *_args: (_ for _ in ()).throw(
            VerificationDenied("MISSING_INDEPENDENT_ATTESTATION")
        ),
    )
    with pytest.raises(VerificationDenied):
        verifier._verify_four(tmp_path)


def test_s6_four_new_fictional_worker_sets_source_free_combination(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """AC07/N09: changed source-free aggregator reconciles four saved lanes."""
    tmp_path.chmod(0o700)
    monkeypatch.setattr(verifier, "_activate", lambda _action: None)
    monkeypatch.setattr(guard, "_checkout", lambda: REVISION)
    monkeypatch.setattr(guard, "_limits", lambda: None)
    monkeypatch.setattr(guard, "_stop", lambda _scope: True)
    monkeypatch.setattr(
        operator, "_command", lambda _root, policy, profile, _kind, _scope:
        [policy, profile],
    )

    def worker(cmd: list[str], **_kwargs: object) -> SimpleNamespace:
        operator._worker(
            tmp_path, cmd[0], cmd[1], operator.FIXTURE_KIND,
        )
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(operator.subprocess, "run", worker)
    for policy in operator.POLICIES:
        for profile in operator.PROFILES:
            operator._parent(tmp_path, policy, profile, operator.FIXTURE_KIND)
            operator._verify_fictional(tmp_path, policy, profile)

    # Reuse Stage 5's accepted source-bound science proof. This test checks
    # only the NEW Stage 6 saved-byte/attestation admission boundary. Its
    # invented attestations are not evidence of actual protected source replay.
    import hashlib

    source = operator._request(
        operator.FIXTURE_KIND, operator.POLICIES[0], operator.PROFILES[0],
        REVISION, tmp_path,
    ).source.dataset.content_hash
    monkeypatch.setattr(verifier, "APPROVED_EXECUTION_REVISION", REVISION)
    monkeypatch.setattr(verifier, "APPROVED_VERIFIER_REVISION", REVISION)
    monkeypatch.setattr(verifier, "APPROVED_MATRIX_SHA256", "0" * 64)
    monkeypatch.setattr(
        verifier, "FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH", source,
    )
    original_read = custody.read_committed_set

    def fictional_custody(root: Path, name: str, **kwargs: object):
        # Authentic-source admission remains fail-closed in production.
        return original_read(
            root, name, revision=REVISION,
            policy=str(kwargs["policy"]), profile=str(kwargs["profile"]),
            source_identity=source, matrix_sha256="0" * 64,
            allow_fictional=True,
        )

    monkeypatch.setattr(custody, "read_committed_set", fictional_custody)
    for policy in operator.POLICIES:
        for profile in operator.PROFILES:
            name = operator._name(policy, profile)
            blobs, worker_bytes, ack_bytes = original_read(
                tmp_path, name, revision=REVISION, policy=policy,
                profile=profile, source_identity=source,
                matrix_sha256="0" * 64, allow_fictional=True,
            )
            permit_digest = hashlib.sha256(name.encode()).hexdigest()
            nonce = "fictional-verify-" + name
            from signalforge.research.sf308_protected_v2_authority import (
                consume_once,
            )

            consume_once(
                root=tmp_path, permit_sha256=permit_digest,
                verifier_nonce=nonce,
            )
            att = custody.verifier_attestation(
                permit_sha256=permit_digest, revision=REVISION,
                source_identity=source, matrix_sha256="0" * 64,
                policy=policy, profile=profile,
                worker_bytes=worker_bytes, ack_bytes=ack_bytes, blobs=blobs,
            )
            verified = tmp_path / (name + ".verified")
            verified.mkdir(mode=0o700)
            guard._json(verified / custody.ATTESTATION, att)
            att_bytes = (verified / custody.ATTESTATION).read_bytes()
            guard._json(tmp_path / (name + ".verify-complete.json"), {
                "schema": "sf308-verifier-parent-ack-v1",
                "name": name, "scope_confirmed_inactive": True,
                "verifier_revision": REVISION,
                "permit_sha256": permit_digest, "nonce": nonce,
                "attestation_sha256": hashlib.sha256(att_bytes).hexdigest(),
            })

    monkeypatch.setattr(
        verifier, "_protected_source",
        lambda *_args: pytest.fail("Combined verifier must not read source"),
    )
    # Do NOT stub _read_attested: run its real saved-byte, receipt, ACK,
    # consumption and independent-attestation equality checks for four lanes.
    verifier._verify_four(tmp_path)

    missing_name = operator._name(operator.POLICIES[1], operator.PROFILES[1])
    (tmp_path / (missing_name + ".verified") / custody.ATTESTATION).unlink()
    with pytest.raises((VerificationDenied, guard.OperatorBlocked)):
        verifier._verify_four(tmp_path)


def test_s6_frozen_protected_lane_order_requires_previous_qualified_custody(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """Future original study refuses outcome-dependent lane selection/skipping."""
    from signalforge.research import sf308_external_revision_authority as auth

    tmp_path.chmod(0o700)
    monkeypatch.setattr(
        auth, "approved_authority",
        lambda _revision, _action: {"matrix_sha256": "0" * 64},
    )
    assert operator.STUDY_ORDER == (
        (operator.POLICIES[0], operator.PROFILES[0]),
        (operator.POLICIES[1], operator.PROFILES[0]),
        (operator.POLICIES[0], operator.PROFILES[1]),
        (operator.POLICIES[1], operator.PROFILES[1]),
    )
    operator._admit_study_order(
        tmp_path, operator.POLICIES[0], operator.PROFILES[0], REVISION,
    )
    for policy, profile in operator.STUDY_ORDER[1:]:
        with pytest.raises((VerificationDenied, guard.OperatorBlocked)):
            operator._admit_study_order(tmp_path, policy, profile, REVISION)
