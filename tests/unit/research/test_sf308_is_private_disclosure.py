"""Fictional-only admission and confidentiality tests for SF-308 owner IS release."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import sf308_is_private_disclosure as disclosure
from signalforge.research.sf308_historical_identity import POLICIES, PROFILES
from signalforge.research.sf308_protected_v2_authority import (
    VerificationDenied,
    canonical_bytes,
)


@pytest.fixture
def fictional_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> tuple[Path, dict[str, object]]:
    home = tmp_path / "owner"
    home.mkdir(mode=0o700)
    config = home / ".config"
    config.mkdir(mode=0o700)
    private = config / "signalforge"
    private.mkdir(mode=0o700)
    monkeypatch.setattr(
        disclosure.pwd, "getpwuid", lambda _uid: SimpleNamespace(pw_dir=str(home)),
    )
    now = datetime.now(UTC)
    marker = disclosure.FRESH_RELEASE_MARKER
    signed_body = "\n".join((
        "decision: " + marker,
        "disclosure_revision: " + "b" * 40,
        "study_id: " + disclosure.STUDY,
        "attempt_id: " + disclosure.ATTEMPT,
        "scope: " + disclosure.SCOPE,
        "admission_contract: " + disclosure.ADMISSION_CONTRACT,
    ))
    # Only the synthetic fixture supplies a future-owner GitHub response.
    # Production always checks real HTTPS GitHub comment and merged PR.
    monkeypatch.setattr(disclosure, "_github_json", lambda url: (
        {
            "html_url": ("https://github.com/harishkamathuk/signalforge/"
                         "issues/308#issuecomment-9999999999"),
            "user": {"login": "harishkamathuk"}, "body": signed_body,
            "created_at": "2026-12-09T12:00:00Z",
        } if "/issues/comments/" in url else {
            "merged": True, "merge_commit_sha": "b" * 40,
            "base": {"ref": "develop"},
            "merged_at": "2026-12-09T11:00:00Z",
        }
    ))
    auth: dict[str, object] = {
        "schema": disclosure.SCHEMA,
        "owner_decision": disclosure.OWNER_DECISION,
        "metrics_decision": disclosure.METRICS_DECISION,
        "admission_cor_decision": disclosure.COR_DECISION,
        "fresh_release_decision": ("https://github.com/harishkamathuk/signalforge/"
                                   "issues/308#issuecomment-9999999999"),
        "fresh_release_body_sha256": hashlib.sha256(signed_body.encode()).hexdigest(),
        "review_accept_url": disclosure.REVIEW_ACCEPT,
        "review_evidence_sha256": disclosure.REVIEW_ACCEPT_BODY_SHA256,
        "owner_uid": os.getuid(),
        "recipient": "owner-uid-" + str(os.getuid()),
        "study_id": disclosure.STUDY,
        "attempt_id": disclosure.ATTEMPT,
        "source_generation": "generation-0001",
        "source_audit_sha256": disclosure.FROZEN_ORIGINAL_AUDIT_SHA256,
        "source_report_sha256": disclosure.FROZEN_PROVISIONAL_REPORT_SHA256,
        "source_dataset_sha256": disclosure.FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
        "source_five_minute_sha256": disclosure.FROZEN_FIVE_MINUTE_CLOSE_SHA256,
        "matrix_sha256": disclosure.ACCEPTED_MATRIX_SHA256,
        "execution_revision": disclosure.APPROVED_HISTORICAL_REVISION,
        "verifier_revision": disclosure.APPROVED_HISTORICAL_REVISION,
        "disclosure_revision": "b" * 40,
        "scope": disclosure.SCOPE,
        "set_identities": {
            name: dict(disclosure.ACCEPTED_ORIGINAL_SET_IDENTITIES[name])
            for name in disclosure.NAMES
        },
        "not_before": (now - timedelta(minutes=1)).isoformat(),
        "expires_at": (now + timedelta(hours=1)).isoformat(),
        "revoked": False,
    }
    path = disclosure.authority_path()
    path.write_bytes(canonical_bytes(auth))
    path.chmod(0o600)
    return path, auth


def test_separate_trusted_authority_accepts_only_disclosure_revision(
    fictional_owner: tuple[Path, dict[str, object]],
) -> None:
    _path, authority = fictional_owner
    assert disclosure._authority("b" * 40) == authority
    with pytest.raises(VerificationDenied):
        disclosure._authority(disclosure.APPROVED_HISTORICAL_REVISION)
    with pytest.raises(VerificationDenied):
        disclosure._authority("d" * 40)


@pytest.mark.parametrize("mutation", [
    "decision", "metrics_decision", "review_url", "review_digest", "owner_uid", "original_revision",
    "matrix", "missing_lane", "forged_attestation", "scope",
    "expiry", "future", "revoked", "extra", "noncanonical",
    "fake_release_digest", "stale_release",
])
def test_owner_record_fails_closed(
    fictional_owner: tuple[Path, dict[str, object]], mutation: str,
) -> None:
    path, original = fictional_owner
    value = json.loads(canonical_bytes(original))
    if mutation == "decision":
        value["owner_decision"] = "operator-supplied"
    elif mutation == "metrics_decision":
        value["metrics_decision"] = "superseded"
    elif mutation == "review_url":
        value["review_accept_url"] = "https://example.org/fake"
    elif mutation == "review_digest":
        value["review_evidence_sha256"] = "a" * 64
    elif mutation == "owner_uid":
        value["owner_uid"] = os.getuid() + 1
    elif mutation == "original_revision":
        value["execution_revision"] = "1" * 40
    elif mutation == "matrix":
        value["matrix_sha256"] = "1" * 64
    elif mutation == "missing_lane":
        value["set_identities"].pop(disclosure.NAMES[0])
    elif mutation == "forged_attestation":
        value["set_identities"][disclosure.NAMES[0]][
            "source_replay_attestation_sha256"
        ] = "a" * 64  # valid-looking substituted original digest
    elif mutation == "fake_release_digest":
        value["fresh_release_body_sha256"] = "a" * 64
    elif mutation == "stale_release":
        value["fresh_release_decision"] = disclosure.REVIEW_ACCEPT
    elif mutation == "scope":
        value["scope"] = "RELEASE_OOS"
    elif mutation == "expiry":
        value["expires_at"] = (datetime.now(UTC) - timedelta(seconds=2)).isoformat()
    elif mutation == "future":
        value["not_before"] = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    elif mutation == "revoked":
        value["revoked"] = True
    elif mutation == "extra":
        value["source_override"] = "/tmp/operator-supplied"
    path.write_bytes(
        json.dumps(value, indent=2).encode()
        if mutation == "noncanonical" else canonical_bytes(value)
    )
    with pytest.raises(VerificationDenied):
        disclosure._authority("b" * 40)




@pytest.mark.parametrize("failure", [
    "known_review", "owner_stop", "unknown_comment", "wrong_author",
    "wrong_study", "wrong_scope", "wrong_revision", "wrong_body_digest",
    "not_merged", "wrong_merge", "premature_comment",
    "network_unavailable", "malformed_url",
])
def test_fresh_release_requires_independent_real_owner_decision(
    fictional_owner: tuple[Path, dict[str, object]],
    monkeypatch: pytest.MonkeyPatch, failure: str,
) -> None:
    """The release authority itself cannot assert that a URL is genuine."""
    path, original = fictional_owner
    value = json.loads(canonical_bytes(original))
    original_fetch = disclosure._github_json

    if failure == "known_review":
        value["fresh_release_decision"] = disclosure.REVIEW_ACCEPT
    elif failure == "owner_stop":
        value["fresh_release_decision"] = (
            "https://github.com/harishkamathuk/signalforge/"
            "issues/308#issuecomment-7499364493"
        )
    elif failure == "malformed_url":
        value["fresh_release_decision"] = (
            "https://github.com/harishkamathuk/signalforge/"
            "issues/308#issuecomment-not-a-number"
        )
    elif failure == "wrong_body_digest":
        value["fresh_release_body_sha256"] = "e" * 64
    path.write_bytes(canonical_bytes(value))

    def poisoned(url: str) -> dict[str, object]:
        if failure == "network_unavailable":
            raise OSError("fictional public GitHub outage")
        original_result = original_fetch(url)
        result = json.loads(json.dumps(original_result))
        if "/issues/comments/" in url:
            if failure == "unknown_comment":
                result["html_url"] = "https://github.com/other/project/issues/1"
            elif failure == "wrong_author":
                result["user"]["login"] = "unapproved-contributor"
            elif failure in ("wrong_study", "wrong_scope", "wrong_revision"):
                field = {
                    "wrong_study": "study_id",
                    "wrong_scope": "scope",
                    "wrong_revision": "disclosure_revision",
                }[failure]
                body = result["body"]
                lines = body.splitlines()
                lines = [
                    field + ": forged" if line.startswith(field + ": ") else line
                    for line in lines
                ]
                result["body"] = "\n".join(lines)
                # Even a self-adjusted digest cannot bypass the real semantic
                # decision/revision check.
                value["fresh_release_body_sha256"] = hashlib.sha256(
                    result["body"].encode()
                ).hexdigest()
                path.write_bytes(canonical_bytes(value))
        elif failure == "not_merged":
            result["merged"] = False
        elif failure == "wrong_merge":
            result["merge_commit_sha"] = "c" * 40
        elif failure == "premature_comment":
            result["merged_at"] = "2026-12-10T11:00:00Z"
        return result

    monkeypatch.setattr(disclosure, "_github_json", poisoned)
    with pytest.raises((VerificationDenied, OSError)):
        disclosure._authority("b" * 40)


def test_legacy_authority_path_never_activates_v3(
    fictional_owner: tuple[Path, dict[str, object]],
) -> None:
    """A valid-looking old-path record is not silently reused."""
    current, _ = fictional_owner
    legacy = current.with_name("sf308-is-disclosure-authority.json")
    current.rename(legacy)
    with pytest.raises((OSError, VerificationDenied)):
        disclosure._authority("b" * 40)


def test_review_accepted_original_identities_are_not_self_supplied(
    fictional_owner: tuple[Path, dict[str, object]],
) -> None:
    """A fully valid-looking alternate original digest is rejected."""
    path, original = fictional_owner
    value = json.loads(canonical_bytes(original))
    first = disclosure.NAMES[0]
    value["set_identities"][first]["worker_receipt_sha256"] = "e" * 64
    path.write_bytes(canonical_bytes(value))
    with pytest.raises(VerificationDenied):
        disclosure._authority("b" * 40)



def test_symlink_permissions_and_revocation_denied(
    fictional_owner: tuple[Path, dict[str, object]], tmp_path: Path,
) -> None:
    path, original = fictional_owner
    (path.parent / "sf308-is-disclosure-authority.revoked").touch()
    with pytest.raises(VerificationDenied):
        disclosure._authority("b" * 40)
    (path.parent / "sf308-is-disclosure-authority.revoked").unlink()
    path.chmod(0o644)
    with pytest.raises(VerificationDenied):
        disclosure._authority("b" * 40)
    path.unlink()
    alternate = tmp_path / "alternate"
    alternate.write_bytes(canonical_bytes(original))
    path.symlink_to(alternate)
    with pytest.raises(VerificationDenied):
        disclosure._authority("b" * 40)


def test_original_custody_target_cannot_be_selected_by_cli(
    fictional_owner: tuple[Path, dict[str, object]],
) -> None:
    path, _ = fictional_owner
    assert disclosure.evidence_path().name == disclosure.ATTEMPT
    assert disclosure.authority_path() == path
    assert disclosure.report_path() != disclosure.evidence_path()
    assert disclosure.APPROVED_HISTORICAL_REVISION != "b" * 40


def test_no_economics_or_error_details_on_denial(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    def blocked() -> None:
        raise ValueError("sensitive 100000 R and private source path")

    monkeypatch.setattr(disclosure, "_private_release", blocked)
    assert disclosure.main() == 2
    assert json.loads(capsys.readouterr().out) == {
        "status": "RELEASE_BLOCKED",
        "oos": "SEALED",
        "execution_valid": False,
    }


def test_projection_allowlist_and_existing_classification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def pair(*_args: object) -> dict[str, object]:
        return {
            "created_opportunities_a": 120,
            "blocked_actionable_signals_b": 4,
            "qualified_is_contained_closed_q": 110,
            "excluded_or_censored_x": 10,
            "total_gross_modeled_r": "12",
            "average_r_expectancy": {"status": "DEFINED", "value": "0.109090909"},
            "win_rate": {"status": "DEFINED", "value": "0.5"},
            "holding_duration_1m_buckets": {
                "status": "DEFINED", "minimum_1m_buckets": 1,
                "maximum_1m_buckets": 6, "average_1m_buckets": "2.5",
            },
            "profit_factor_r": {"status": "DEFINED", "value": "2.0"},
            "maximum_cumulative_r_drawdown": {
                "value": "1.5", "basis": "MODELED_CLOSE_BUCKET_ORDER",
                "reason": None,
            },
            "frequency_per_1000_expected_5m_decisions": {
                "status": "DEFINED", "value": "1.1",
                "unit": "CLOSED_CONTAINED_PER_1000_EXPECTED_5M_DECISIONS",
            },
            "modeled_exit_reason_counts": {"STOP": 4, "TARGET": 106},
            "cutoff_lifecycle": {
                "CLOSED": 110, "EXPIRED": 5, "REJECTED": 5,
                "right_censored_open": 0, "right_censored_armed": 0,
            },
        }

    # The fixture's oracle is one decision; adapt the fictional cohort below
    # without touching any authentic source or constructing trade rows.
    def fake_population(_result: object, _split: object, _begin: object) -> tuple[
        dict[str, int], set[str],
    ]:
        actions = {f"fictional-{n}" for n in range(124)}
        return {
            "created_opportunities": 120,
            "blocked_actionable_signals": 4,
        }, actions

    monkeypatch.setattr(disclosure, "_population", fake_population)
    monkeypatch.setattr(disclosure, "_is_pair", pair)
    monkeypatch.setattr(disclosure, "cross_lane_decision_causes", lambda *_a, **_k: None)
    monkeypatch.setattr(disclosure, "classify_four", lambda _pairs: "POSITIVE")

    base = {
        "_strict_reference_status_is": "ELIGIBILITY_INDETERMINATE",
        "source": {"dataset": "fictional"},
        "strategy": {"id": "btc_momentum_baseline_v0", "version": "0.1.0-experimental"},
        "session_and_window": {"is_start": "fictional"},
        "resource_policy": {},
        "resource_policy_semantic_hash": "fictional",
    }
    manifests = {key: dict(base) for key in (
        (p, f) for p in POLICIES for f in PROFILES
    )}
    results = {key: {"oos_trade_profit": "DO_NOT_RELEASE"} for key in manifests}
    actionable = sorted(f"fictional-{n}" for n in range(124))
    oracles = {key: {"actionable_5m_decision_ends": actionable} for key in manifests}
    approval = {"matrix_sha256": "c" * 64, "disclosure_revision": "b" * 40,
                "fresh_release_decision": ("https://github.com/harishkamathuk/"
                                           "signalforge/issues/308#issuecomment-9999999999"),
                "fresh_release_body_sha256": "a" * 64,
                "review_accept_url": disclosure.REVIEW_ACCEPT,
                "review_evidence_sha256": "d" * 64}
    report = disclosure._project(manifests, results, oracles, approval)
    assert report["classification"] == "POSITIVE"
    assert set(report["scenario_sets"]) == set(disclosure.NAMES)
    assert all(v["actionable_d"] == 124 for v in report["scenario_sets"].values())
    serialized = json.dumps(report)
    assert "DO_NOT_RELEASE" not in serialized
    assert "oos_trade_profit" not in serialized
    assert report["scenario_sets"][disclosure.NAMES[0]]["win_rate"]["value"] == "0.5"
    assert report["scenario_sets"][disclosure.NAMES[0]][
        "predeclared_screens"
    ]["signed_positive_0_10_per_q"] is True
    assert report["scenario_sets"][disclosure.NAMES[0]]["holding_duration_1m_buckets"][
        "average_1m_buckets"
    ] == "2.5"
    assert report["assumption_sensitivity"]["basis"] == "INDEPENDENT_NON_POOLED_RESULTS"
    assert "gross_r_sorted" not in serialized
    assert "holding_span_1m_buckets_sorted" not in serialized
    assert report["oos"] == "SEALED"
    assert report["execution_valid"] is False


def test_custody_reader_checks_current_attestation_and_consumed_verifier(
    fictional_owner: tuple[Path, dict[str, object]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fictional local bytes exercise eight distinct saved custody chains."""
    from scripts import sf308_protected_v2_custody as custody

    _path, authority = fictional_owner
    root = disclosure.evidence_path()
    root.parent.mkdir(mode=0o700)
    root.mkdir(mode=0o700)
    blobs = {
        "scenario-result.json": b"scenario",
        "source-quality.json": b"source",
        "strict-reference.json": b"strict",
        "actionable-decisions.json": b"oracle",
    }
    att = canonical_bytes({
        "schema": custody.ATTESTATION_SCHEMA,
        "disposition": "SOURCE_REPLAY_VERIFIED",
    })
    workers: dict[str, bytes] = {}
    parents: dict[str, bytes] = {}
    consumptions: dict[str, Path] = {}
    for name in disclosure.NAMES:
        execution_id = hashlib.sha256(("execution-" + name).encode()).hexdigest()
        verification_id = hashlib.sha256(("verification-" + name).encode()).hexdigest()
        workers[name] = canonical_bytes({
            "scope": "execution-scope-" + name,
            "science_contract": custody.SCIENCE_CONTRACT,
            "nonce": "execution-nonce-" + name,
            "execution_grant_sha256": execution_id,
        })
        parents[name] = canonical_bytes({"fictional_parent": name})
        verified = root / (name + ".verified")
        verified.mkdir(mode=0o700)
        (verified / custody.ATTESTATION).write_bytes(att)
        (verified / custody.ATTESTATION).chmod(0o600)
        verifier_ack = {
            "schema": "sf308-verifier-parent-ack-v1",
            "name": name,
            "scope_confirmed_inactive": True,
            "verifier_revision": disclosure.APPROVED_HISTORICAL_REVISION,
            "attestation_sha256": hashlib.sha256(att).hexdigest(),
            "permit_sha256": verification_id,
            "scope": "verification-scope-" + name,
            "nonce": "verification-nonce-" + name,
        }
        ackfile = root / (name + ".verify-complete.json")
        ackfile.write_bytes(canonical_bytes(verifier_ack))
        ackfile.chmod(0o600)
        consumed = {
            "schema": "sf308-protected-permit-consumption-v1",
            "kind": "verify",
            "permit_sha256": verification_id,
            "verifier_nonce": verifier_ack["nonce"],
        }
        consumption = root / ("verify-consumed-" + verification_id + ".json")
        consumption.write_bytes(canonical_bytes(consumed))
        consumption.chmod(0o600)
        consumptions[name] = consumption
        authority["set_identities"][name] = {
            "worker_receipt_sha256": hashlib.sha256(workers[name]).hexdigest(),
            "parent_ack_sha256": hashlib.sha256(parents[name]).hexdigest(),
            "source_replay_attestation_sha256": hashlib.sha256(att).hexdigest(),
            "verifier_parent_ack_sha256": hashlib.sha256(
                ackfile.read_bytes()
            ).hexdigest(),
        }

    def saved(
        _root: Path, name: str, **_kw: object,
    ) -> tuple[dict[str, bytes], bytes, bytes]:
        return blobs, workers[name], parents[name]

    def decoded(raw: bytes) -> dict[str, object]:
        if raw == b"oracle":
            return {"actionable_5m_decision_ends": ["fictional"]}
        if raw in (b"source", b"strict"):
            return {}
        assert raw == b"scenario"
        return {
            "manifest": {
                "session_and_window": {
                    "is_start": disclosure.IS_START.isoformat(),
                    "oos_start": disclosure.IS_END.isoformat(),
                    "measured_end": disclosure.OOS_END.isoformat(),
                },
            },
            "result": {"execution_valid": False},
        }

    monkeypatch.setattr(disclosure.custody, "read_committed_set", saved)
    monkeypatch.setattr(disclosure.custody, "verifier_attestation",
                        lambda **_kw: {
                            "schema": custody.ATTESTATION_SCHEMA,
                            "disposition": "SOURCE_REPLAY_VERIFIED",
                        })
    monkeypatch.setattr(disclosure, "verify_scenario_v2_saved_structure",
                        lambda *_a, **_kw: "COMPLETE")
    monkeypatch.setattr(disclosure, "_decode_canonical", decoded)
    monkeypatch.setattr(disclosure, "_source_quality", lambda *_a, **_kw: None)
    monkeypatch.setattr(disclosure, "_strict_reference",
                        lambda *_a, **_kw: {"IS": {"assessment": "ELIGIBILITY_INDETERMINATE"}})

    manifests, results, oracles = disclosure._read_four(root, authority)
    assert len(manifests) == len(results) == len(oracles) == 4

    # A forged original approved digest blocks even if the file still exists.
    authority["set_identities"][disclosure.NAMES[0]][
        "source_replay_attestation_sha256"
    ] = "f" * 64
    with pytest.raises(VerificationDenied):
        disclosure._read_four(root, authority)
    authority["set_identities"][disclosure.NAMES[0]][
        "source_replay_attestation_sha256"
    ] = hashlib.sha256(att).hexdigest()

    # A false consumed-verification kind blocks a supposedly verified set.
    consumption = consumptions[disclosure.NAMES[0]]
    consumed = json.loads(consumption.read_bytes())
    consumption.write_bytes(canonical_bytes({**consumed, "kind": "execution"}))
    with pytest.raises(VerificationDenied):
        disclosure._read_four(root, authority)


def test_undefined_existing_is_metrics_are_not_fabricated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Existing undefined semantics stay undefined in descriptive IS output."""
    actions = {"fictional-action"}
    monkeypatch.setattr(
        disclosure, "_population",
        lambda *_a: ({
            "created_opportunities": 1, "blocked_actionable_signals": 0,
        }, actions),
    )
    undefined = {"status": "UNDEFINED", "reason": "NO_CLOSED_TRADES"}
    row: dict[str, object] = {
        "created_opportunities_a": 1,
        "blocked_actionable_signals_b": 0,
        "qualified_is_contained_closed_q": 0,
        "excluded_or_censored_x": 1,
        "total_gross_modeled_r": "0",
        "average_r_expectancy": dict(undefined),
        "win_rate": dict(undefined),
        "holding_duration_1m_buckets": dict(undefined),
        "profit_factor_r": dict(undefined),
        "maximum_cumulative_r_drawdown": {
            "value": "0", "basis": "MODELED_CLOSE_BUCKET_ORDER",
            "reason": "EMPTY_COHORT",
        },
        "frequency_per_1000_expected_5m_decisions": {
            "status": "DEFINED", "value": "0", "unit": "FICTIONAL_UNIT",
        },
        "modeled_exit_reason_counts": {},
        "cutoff_lifecycle": {
            "CLOSED": 0, "EXPIRED": 0, "REJECTED": 0,
            "right_censored_open": 1, "right_censored_armed": 0,
        },
    }
    monkeypatch.setattr(disclosure, "_is_pair", lambda *_a: dict(row))
    monkeypatch.setattr(disclosure, "cross_lane_decision_causes", lambda *_a, **_k: None)
    monkeypatch.setattr(disclosure, "classify_four", lambda _pairs: "INCONCLUSIVE")
    base = {
        "_strict_reference_status_is": "ELIGIBILITY_INDETERMINATE",
        "source": {"dataset": "fictional"},
        "strategy": {"id": "btc_momentum_baseline_v0", "version": "0.1.0-experimental"},
        "session_and_window": {"is_start": "fictional"},
        "resource_policy": {},
        "resource_policy_semantic_hash": "fictional",
    }
    keys = tuple((p, f) for p in POLICIES for f in PROFILES)
    result = disclosure._project(
        {k: dict(base) for k in keys},
        {k: {} for k in keys},
        {k: {"actionable_5m_decision_ends": ["fictional-action"]} for k in keys},
        {
            "matrix_sha256": "a" * 64,
            "disclosure_revision": "b" * 40,
            "review_accept_url": disclosure.REVIEW_ACCEPT,
            "review_evidence_sha256": "c" * 64,
            "fresh_release_decision": ("https://github.com/harishkamathuk/"
                                       "signalforge/issues/308#issuecomment-9999999999"),
            "fresh_release_body_sha256": "a" * 64,
        },
    )
    assert result["classification"] == "INCONCLUSIVE"
    for evidence in result["scenario_sets"].values():
        assert evidence["qualified_is_closed_q"] == 0
        assert evidence["predeclared_screens"]["signed_positive_0_10_per_q"] is None
        assert evidence["predeclared_screens"]["signed_negative_0_10_per_q"] is None
        for name in ("win_rate", "profit_factor_r", "gross_modeled_r_mean_per_q",
                     "holding_duration_1m_buckets"):
            assert evidence[name] == undefined
        assert evidence["maximum_cumulative_r_drawdown"]["reason"] == "EMPTY_COHORT"
    sensitivity = result["assumption_sensitivity"]["path_ohlc_minus_olhc_by_profile"]
    assert all(entry == {"status": "UNDEFINED", "reason": "CONSTITUENT_UNDEFINED"}
               for entry in sensitivity.values())


def test_atomic_owner_private_bundle_and_no_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One report and matching receipt appear together outside original custody."""
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    final = private / "sf308-is-disclosure"
    original = tmp_path / "preserved-original"
    original.mkdir(mode=0o700)
    accepted: dict[str, object] = {
        "disclosure_revision": "d" * 40,
        "owner_decision": disclosure.OWNER_DECISION,
        "fresh_release_decision": "fictional-only",
        "fresh_release_body_sha256": "a" * 64,
    }
    report: dict[str, object] = {
        "schema": "fictional-report", "oos": "SEALED",
        "execution_valid": False,
    }
    monkeypatch.setattr(disclosure.guard, "_checkout", lambda: "d" * 40)
    monkeypatch.setattr(disclosure, "_authority", lambda _sha: dict(accepted))
    monkeypatch.setattr(disclosure, "evidence_path", lambda: original)
    monkeypatch.setattr(disclosure, "report_path", lambda: final)
    monkeypatch.setattr(
        disclosure, "_read_four", lambda *_a: ({}, {}, {}),
    )
    monkeypatch.setattr(disclosure, "_project", lambda *_a: dict(report))
    disclosure._private_release()
    assert not (private / "sf308-is-disclosure.staging").exists()
    assert sorted(p.name for p in final.iterdir()) == ["receipt.json", "report.json"]
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in final.iterdir())
    raw = (final / "report.json").read_bytes()
    assert raw == canonical_bytes(report)
    receipt = json.loads((final / "receipt.json").read_bytes())
    assert receipt["report_sha256"] == hashlib.sha256(raw).hexdigest()
    assert receipt["report_bytes"] == len(raw)
    assert receipt["science_admission_contract"] == disclosure.ADMISSION_CONTRACT
    assert receipt["disclosure_revision"] == "d" * 40
    assert list(original.iterdir()) == []
    with pytest.raises(VerificationDenied):
        disclosure._private_release()
    assert raw == (final / "report.json").read_bytes()


def test_interrupted_private_commit_fails_closed_without_auto_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed promotion leaves sealed staging, no apparent completed report."""
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    final = private / "sf308-is-disclosure"
    monkeypatch.setattr(disclosure.guard, "_checkout", lambda: "d" * 40)
    monkeypatch.setattr(disclosure, "_authority", lambda _sha: {
        "disclosure_revision": "d" * 40,
        "fresh_release_decision": "fictional-only",
        "fresh_release_body_sha256": "a" * 64,
    })
    monkeypatch.setattr(disclosure, "report_path", lambda: final)
    monkeypatch.setattr(disclosure, "_read_four", lambda *_a: ({}, {}, {}))
    monkeypatch.setattr(
        disclosure, "_project", lambda *_a: {"schema": "fictional", "oos": "SEALED"},
    )

    def failed_promotion(_staging: Path, _target: Path) -> None:
        raise OSError("simulated no-replace failure")

    monkeypatch.setattr(disclosure.guard, "_no_replace_directory", failed_promotion)
    with pytest.raises(OSError):
        disclosure._private_release()
    staging = private / "sf308-is-disclosure.staging"
    assert not final.exists()
    assert staging.is_dir()
    assert set(p.name for p in staging.iterdir()) == {"report.json", "receipt.json"}
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in staging.iterdir())
    with pytest.raises(VerificationDenied):
        disclosure._private_release()



def test_post_promotion_fsync_failure_reconciliation_is_read_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Real atomic promotion occurs; failed parent fsync never permits retry."""
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    final = private / "sf308-is-disclosure"
    original = tmp_path / "preserved"
    original.mkdir(mode=0o700)
    record = {"disclosure_revision": "d" * 40,
              "fresh_release_decision": "fictional-only",
              "fresh_release_body_sha256": "a" * 64}
    report = {
        "schema": disclosure.REPORT_SCHEMA,
        "science_admission_contract": disclosure.ADMISSION_CONTRACT,
        "strict_reference": {
            "scope": "IS_ONLY", "execution_eligibility_proven": False,
            "status_by_scenario": {name: "ELIGIBILITY_INDETERMINATE"
                                   for name in disclosure.NAMES},
        },
        "study_id": disclosure.STUDY,
        "attempt_id": disclosure.ATTEMPT,
        "provenance": {
            "disclosure_revision": "d" * 40,
            "fresh_release_decision": "fictional-only",
            "fresh_release_body_sha256": "a" * 64,
            "original_saved_schema": disclosure.ORIGINAL_REPORT_SCHEMA,
            "original_saved_report_contract": disclosure.ORIGINAL_REPORT_CONTRACT,
            "original_historical_admission": disclosure.ORIGINAL_ADMISSION_IDENTITY,
            "new_scientific_admission": disclosure.ADMISSION_CONTRACT,
        },
        "oos": "SEALED",
        "execution_valid": False,
    }
    monkeypatch.setattr(disclosure.guard, "_checkout", lambda: "d" * 40)
    monkeypatch.setattr(disclosure, "_authority", lambda _sha: dict(record))
    monkeypatch.setattr(disclosure, "report_path", lambda: final)
    monkeypatch.setattr(disclosure, "evidence_path", lambda: original)
    monkeypatch.setattr(disclosure, "_read_four", lambda *_a: ({}, {}, {}))
    monkeypatch.setattr(disclosure, "_project", lambda *_a: dict(report))
    actual_sync = disclosure.guard._sync_dir

    def fail_only_parent(path: Path) -> None:
        if path == private:
            raise OSError("fictional post-promotion parent fsync failure")
        actual_sync(path)

    monkeypatch.setattr(disclosure.guard, "_sync_dir", fail_only_parent)
    assert disclosure.main() == 2
    denial = json.loads(capsys.readouterr().out)
    assert denial["status"] == "RELEASE_BLOCKED"
    assert final.exists()
    assert disclosure.reconcile_private_release() == (
        "HOLD_COMMITTED_BUNDLE_FSYNC_UNCONFIRMED"
    )
    first = (final / "report.json").read_bytes()
    assert disclosure.main() == 2
    assert (final / "report.json").read_bytes() == first
    assert list(original.iterdir()) == []
    # Partial or tampered custody must not turn into a reconciled PASS.
    (final / "receipt.json").write_bytes(b"{}\n")
    assert disclosure.reconcile_private_release() == "HOLD_UNVERIFIED_PRIVATE_BUNDLE"
