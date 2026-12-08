"""Owner-only SF-308 IS disclosure from authenticated, preserved protected-v2 bytes.

This command NEVER loads original market data, launches workers, invokes the
protected verifier, opens OOS metrics, or prints economics. T2 assumes a
trusted owner UID, not adversarial owner-host attestation.
"""
from __future__ import annotations

import hashlib
import json
import os
import pwd
import stat
import urllib.request
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from scripts import sf296_guarded_v2 as guard
from scripts import sf308_protected_v2_custody as custody
from signalforge.research.btc_raw_diagnostic_input import (
    FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
    FROZEN_FIVE_MINUTE_CLOSE_SHA256,
    FROZEN_ORIGINAL_AUDIT_SHA256,
    FROZEN_PROVISIONAL_REPORT_SHA256,
)
from signalforge.research.prospective_saved_verifier import verify_scenario_v2_saved_structure
from signalforge.research.scenario_reportability import (
    _decode_canonical,
    _map,
    _number,
    _source_quality,
    _strict_reference,
    _utc,
)
from signalforge.research.sf308_historical_identity import POLICIES, PROFILES
from signalforge.research.sf308_is_comparison import _population
from signalforge.research.sf308_is_economic_report import (
    _expectancy_difference,
    _is_pair,
    classify_four,
)
from signalforge.research.sf308_protected_v2_authority import (
    SCIENCE_CONTRACT,
    VerificationDenied,
    _hex,
    _time,
    canonical_bytes,
)
from signalforge.research.sf308_science_v2 import cross_lane_decision_causes

APPROVED_HISTORICAL_REVISION = "2f21d2d7995bf901ef184fa23f9be142f245ab5c"
# Source-controlled production constant. Only fictional tests may monkeypatch.
SAVED_SOURCE_KIND = custody.SOURCE_KIND
OWNER_DECISION = (
    "https://github.com/harishkamathuk/signalforge/issues/308"
    "#issuecomment-7497074896"
)
METRICS_DECISION = (
    "https://github.com/harishkamathuk/signalforge/issues/308"
    "#issuecomment-7497269333"
)
REVIEW_ACCEPT = (
    "https://github.com/harishkamathuk/signalforge/issues/308"
    "#issuecomment-7497171995"
)
# SHA-256 of exact UTF-8 GitHub API review comment BODY, independently
# computed from live 04.06 ACCEPT; never selected by a private grant.
REVIEW_ACCEPT_BODY_SHA256 = (
    "c872e72d5fa3829ca4c150e152c83a8030434a533c19c4ed28ce11163d540390"
)
# Independently accepted 04.06 A04 frozen matrix identity.
ACCEPTED_MATRIX_SHA256 = (
    "e9071d96756e2274423550424471b5ac1f6b70d6b83b197ac43675be8515a0a5"
)
STUDY = "SF308_HISTORICAL_IS_GROSS_R_V1"
ATTEMPT = "sf308-protected-v2-365d-20261207-a1"
SCHEMA = "sf308-is-owner-disclosure-authority-v3"
ADMISSION_CONTRACT = "sf308-v2-saved-evidence-admission-v1"
COR_DECISION = ("https://github.com/harishkamathuk/signalforge/issues/308"
                "#issuecomment-7499677953")
RECEIPT_SCHEMA = "sf308-private-is-release-receipt-v3"
REPORT_SCHEMA = "sf308-private-owner-is-gross-r-v3"
FRESH_RELEASE_MARKER = "APPROVE_SF308_PRIVATE_IS_RELEASE_V3"
FRESH_RELEASE_FIELDS = frozenset(("decision", "disclosure_revision", "study_id",
                                  "attempt_id", "scope", "admission_contract"))
ORIGINAL_REPORT_SCHEMA = "scenario-result-v2"
ORIGINAL_REPORT_CONTRACT = "sf283-contained-gross-r-v1"
ORIGINAL_ADMISSION_IDENTITY = "SF308_HISTORICAL_V1"
SCOPE = "RELEASE_FOUR_SCENARIO_IS_GROSS_ONLY"
IS_START = datetime(2025, 10, 31, tzinfo=UTC)
IS_END = datetime(2026, 7, 1, tzinfo=UTC)
OOS_END = datetime(2026, 10, 30, tzinfo=UTC)
NAMES = tuple(
    f"science-{policy.lower()}-{profile.lower()}"
    for policy in POLICIES for profile in PROFILES
)
IDENTITY_FIELDS = frozenset((
    "worker_receipt_sha256", "parent_ack_sha256",
    "source_replay_attestation_sha256", "verifier_parent_ack_sha256",
))
# Original immutable original-evidence identities independently accepted in
# 04.06 A05/A07 and preserved in 04's Google Drive handoff. These are
# non-economic SHA-256 receipt/ACK/attestation digests, NOT current-root claims.
ACCEPTED_ORIGINAL_SET_IDENTITIES: dict[str, dict[str, str]] = {
    "science-btc_ohlc_path_v1-reference_raw": {
        "worker_receipt_sha256": "a897eba85db122d6310cc9e5eebfe74286922631960c98010e560033517c935f",
        "parent_ack_sha256": "1997e8b2bc7ae76313503539c19f278c6262d2613dc35fd5052623f36cb855e1",
        "source_replay_attestation_sha256": (
            "f0ece621c7c8d413fce5b2a64883ef069ac2c858ef46246b3cb10ab8aba4afb5"
        ),
        "verifier_parent_ack_sha256": (
            "7edd69f696f479b97b79efa3521bfaabb7e5bc1275fee18fb2817254aae67509"
        ),
    },
    "science-btc_olhc_path_v1-reference_raw": {
        "worker_receipt_sha256": "c51feb0bfa0b8b9a43d0dec2e89f75c54be72a3e52cf96bde30e1a53eaf84254",
        "parent_ack_sha256": "fdda62a59de07b00d641a80f36760b695d6972bc37bd0ce29d5666c421091b81",
        "source_replay_attestation_sha256": (
            "77b03031103389d55890ffd3015cf1e74b43f31b59b045285152033e358ef526"
        ),
        "verifier_parent_ack_sha256": (
            "ae4132241a4bbd4e2c2d867d0000b34c9d29d6b1bf1444e4e3251bdb11918c9b"
        ),
    },
    "science-btc_ohlc_path_v1-adverse_raw": {
        "worker_receipt_sha256": "f490ca9d6fdcde4a27a94fbbff786037a5f9f93a6245c02281965017c8e7e9d8",
        "parent_ack_sha256": "2a34845bbca68a489e100914ba762773609108fb3520cd85319f60a0bc136247",
        "source_replay_attestation_sha256": (
            "aa07692151b6fcb3d4c7e052f091848ddffec099ddf03541b5fed0457579cb9c"
        ),
        "verifier_parent_ack_sha256": (
            "d59761afac9f157aee328b604cf8bb2f0ed53e6e04356a1459706c4091d09e34"
        ),
    },
    "science-btc_olhc_path_v1-adverse_raw": {
        "worker_receipt_sha256": "54234273dfc0a8bf5139a13c6087ce2e066f681734d43711f46d925c04f7e68d",
        "parent_ack_sha256": "502ae74210dd4769ead126c7440dcf5a3d8c27325bceac70ae4a91bd54db3b11",
        "source_replay_attestation_sha256": (
            "56f16ef1941c8604b5ff308bf8b47bf375839724b34191a23594b06fbfb0eb62"
        ),
        "verifier_parent_ack_sha256": (
            "17891c8a609c3e7776be6e4883d364d6eccc690a5f9e6ccd21fe8cb38a3328c5"
        ),
    },
}

AUTH_FIELDS = frozenset((
    "schema", "owner_decision", "metrics_decision",
    "admission_cor_decision", "fresh_release_decision",
    "fresh_release_body_sha256",
    "review_accept_url", "review_evidence_sha256",
    "owner_uid", "recipient", "study_id", "attempt_id", "source_generation",
    "source_audit_sha256", "source_report_sha256", "source_dataset_sha256",
    "source_five_minute_sha256", "matrix_sha256", "execution_revision",
    "verifier_revision", "disclosure_revision", "scope", "set_identities",
    "not_before", "expires_at", "revoked",
))


def _deny(condition: bool) -> None:
    if not condition:
        raise VerificationDenied("SF308_IS_DISCLOSURE_DENIED")


def _home() -> Path:
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


def authority_path() -> Path:
    """Fixed independent T2 owner trust anchor, no caller-supplied location."""
    return _home() / ".config" / "signalforge" / "sf308-v3-is-disclosure-authority.json"


def evidence_path() -> Path:
    """Fixed original immutable study attempt, not a CLI-selected source."""
    return _home() / "signalforge-private" / ATTEMPT


def report_path() -> Path:
    """A separate owner-private destination, never beneath historic custody."""
    return _home() / ".local" / "share" / "signalforge" / "sf308-is-disclosure"


def _private_owner_dir(path: Path) -> None:
    _deny(not path.is_symlink())
    item = path.lstat()
    _deny(
        stat.S_ISDIR(item.st_mode)
        and stat.S_IMODE(item.st_mode) == 0o700
        and item.st_uid == os.getuid()
    )


def _github_json(url: str) -> dict[str, Any]:
    """Fetch fixed public GitHub authority, never protected market or economic data.

    No supplied URL is fetched directly; hosts and endpoints are hard-coded.
    Outage, incomplete response or network failure denies release.
    """
    req = urllib.request.Request(
        url, headers={"Accept": "application/vnd.github+json",
                      "User-Agent": "signalforge-sf308-owner-release"},
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        raw = response.read(65537)
    _deny(len(raw) <= 65536)
    record = json.loads(raw)
    _deny(type(record) is dict)
    return record


def _authenticated_fresh_release(value: dict[str, Any], revision: str) -> None:
    """Require a *real* later owner comment and merged PR at exact revision.

    Nothing can activate this prior to an independent post-FIN 00 decision.
    All decision fields must appear once in an actual GitHub comment, not
    merely in a caller-controlled local URL or fabricated authority file.
    """
    url = value["fresh_release_decision"]
    prefix = "https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-"
    _deny(type(url) is str and url.startswith(prefix))
    digits = url[len(prefix):]
    _deny(digits.isascii() and digits.isdecimal()
          and str(int(digits)) == digits)
    _deny(url not in (OWNER_DECISION, METRICS_DECISION, COR_DECISION, REVIEW_ACCEPT))
    comment = _github_json(
        "https://api.github.com/repos/harishkamathuk/signalforge/issues/comments/"
        + digits
    )
    _deny(
        comment.get("html_url") == url
        and comment.get("user", {}).get("login") == "harishkamathuk"
        and type(comment.get("body")) is str
    )
    body = comment["body"]
    _deny(
        _hex(value["fresh_release_body_sha256"], 64)
        and hashlib.sha256(body.encode("utf-8")).hexdigest()
            == value["fresh_release_body_sha256"]
    )
    # An unrelated earlier owner comment, STOP, reviewer ACCEPT, fabricated
    # comment or vague GO is never a usable fresh disclosure decision.
    lines = body.splitlines()
    found: dict[str, str] = {}
    for line in lines:
        if ": " not in line:
            continue
        key, item = line.split(": ", 1)
        if key in FRESH_RELEASE_FIELDS:
            _deny(key not in found and bool(item) and item == item.strip())
            found[key] = item
    _deny(set(found) == FRESH_RELEASE_FIELDS)
    _deny(found == {
        "decision": FRESH_RELEASE_MARKER,
        "disclosure_revision": revision,
        "study_id": STUDY,
        "attempt_id": ATTEMPT,
        "scope": SCOPE,
        "admission_contract": ADMISSION_CONTRACT,
    })
    # Future decision is valid only if the corresponding correction was
    # merged. Merely running an unmerged feature checkout is not enough.
    pr = _github_json(
        "https://api.github.com/repos/harishkamathuk/signalforge/pulls/333"
    )
    _deny(
        pr.get("merged") is True
        and pr.get("merge_commit_sha") == revision
        and pr.get("base", {}).get("ref") == "develop"
        and type(comment.get("created_at")) is str
        and type(pr.get("merged_at")) is str
        and _time(comment["created_at"]) > _time(pr["merged_at"])
    )


def _authority(revision: str) -> dict[str, Any]:
    """Read a canonical independent owner record; no authority auto-creation."""
    path = authority_path()
    home = _home()
    _deny(not home.is_symlink() and home.lstat().st_uid == os.getuid())
    config = home / ".config"
    _deny(not config.is_symlink())
    config_stat = config.lstat()
    _deny(
        stat.S_ISDIR(config_stat.st_mode)
        and config_stat.st_uid == os.getuid()
        and not (stat.S_IMODE(config_stat.st_mode) & 0o022)
    )
    _private_owner_dir(path.parent)
    _deny(not path.is_symlink())
    mode = path.lstat()
    _deny(
        stat.S_ISREG(mode.st_mode)
        and stat.S_IMODE(mode.st_mode) == 0o600
        and mode.st_uid == os.getuid()
        and mode.st_nlink == 1
        and 0 < mode.st_size <= 16384
    )
    raw = guard._read(path, root=path.parent)
    _deny(len(raw) <= 16384)
    value = json.loads(raw)
    _deny(type(value) is dict and set(value) == AUTH_FIELDS)
    _deny(raw == canonical_bytes(value))
    _deny(value["schema"] == SCHEMA and value["owner_decision"] == OWNER_DECISION
          and value["metrics_decision"] == METRICS_DECISION
          and value["admission_cor_decision"] == COR_DECISION)
    _deny(
        value["review_accept_url"] == REVIEW_ACCEPT
        and value["review_evidence_sha256"] == REVIEW_ACCEPT_BODY_SHA256
    )
    # Unlike the former prefix-only check, this verifies the real public
    # GitHub owner decision and merge at this exact code revision.
    # No future release comment is supplied or created by this implementation.
    _authenticated_fresh_release(value, revision)
    # The trusted owner must separately read back that actual 04 ACCEPT in
    # GitHub before creating this record. A URL string is not GitHub proof.
    _deny(
        type(value["owner_uid"]) is int and value["owner_uid"] == os.getuid()
        and value["recipient"] == "owner-uid-" + str(os.getuid())
        and value["study_id"] == STUDY
        and value["attempt_id"] == ATTEMPT
        and value["source_generation"] == "generation-0001"
        and value["source_audit_sha256"] == FROZEN_ORIGINAL_AUDIT_SHA256
        and value["source_report_sha256"] == FROZEN_PROVISIONAL_REPORT_SHA256
        and value["source_dataset_sha256"] == FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH
        and value["source_five_minute_sha256"] == FROZEN_FIVE_MINUTE_CLOSE_SHA256
        and value["matrix_sha256"] == ACCEPTED_MATRIX_SHA256
        and value["execution_revision"] == APPROVED_HISTORICAL_REVISION
        and value["verifier_revision"] == APPROVED_HISTORICAL_REVISION
        and value["disclosure_revision"] == revision
        and revision != APPROVED_HISTORICAL_REVISION
        and value["scope"] == SCOPE
        and value["revoked"] is False
    )
    ids = value["set_identities"]
    _deny(type(ids) is dict and set(ids) == set(NAMES))
    for name in NAMES:
        row = ids[name]
        _deny(type(row) is dict and set(row) == IDENTITY_FIELDS)
        _deny(all(_hex(row[key], 64) for key in IDENTITY_FIELDS))
    # Authentic release requires identity values from independent completed
    # A04–A08 reviewer audit, never merely self-supplied current-root hashes.
    if SAVED_SOURCE_KIND == custody.SOURCE_KIND:
        _deny(set(ACCEPTED_ORIGINAL_SET_IDENTITIES) == set(NAMES))
        _deny(ids == ACCEPTED_ORIGINAL_SET_IDENTITIES)
    begin, end, now = _time(value["not_before"]), _time(value["expires_at"]), datetime.now(UTC)
    _deny(begin <= now < end and begin < end and (end - begin).total_seconds() <= 86400)
    _deny(not (path.parent / "sf308-is-disclosure-authority.revoked").exists())
    from signalforge.research.sf308_external_revision_authority import (
        MATRIX_REL,
        REPO_ROOT,
    )
    digest = hashlib.sha256((REPO_ROOT / MATRIX_REL).read_bytes()).hexdigest()
    _deny(digest == value["matrix_sha256"])
    return value


def _read_four(
    root: Path, approval: dict[str, Any],
) -> tuple[
    dict[tuple[str, str], dict[str, Any]],
    dict[tuple[str, str], dict[str, Any]],
    dict[tuple[str, str], dict[str, Any]],
]:
    """Authenticate original files, both parent ACKs and verifier attestations."""
    _private_owner_dir(root)
    _deny(not (root / ".sf308-protected-active.json").exists())
    _deny(not (root / ".sf308-verifier-active.json").exists())
    manifests: dict[tuple[str, str], dict[str, Any]] = {}
    results: dict[tuple[str, str], dict[str, Any]] = {}
    oracles: dict[tuple[str, str], dict[str, Any]] = {}
    used_scopes: set[str] = set()
    used_nonces: set[str] = set()
    used_permits: set[str] = set()
    for policy in POLICIES:
        for profile in PROFILES:
            name = f"science-{policy.lower()}-{profile.lower()}"
            blobs, worker, ack = custody.read_committed_set(
                root, name, revision=APPROVED_HISTORICAL_REVISION,
                policy=policy, profile=profile,
                source_identity=FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
                matrix_sha256=approval["matrix_sha256"],
                allow_fictional=(SAVED_SOURCE_KIND == custody.FICTIONAL_KIND),
            )
            producer = json.loads(worker)
            _deny(type(producer) is dict and producer.get("science_contract") == SCIENCE_CONTRACT)
            verified = guard._private(root / (name + ".verified"), 0o700, root=root)
            _deny({p.name for p in verified.iterdir()} == {custody.ATTESTATION})
            att = guard._read(verified / custody.ATTESTATION, root=root)
            verification_ack = guard._read(root / (name + ".verify-complete.json"), root=root)
            parent = json.loads(verification_ack)
            _deny(
                type(parent) is dict
                and parent.get("schema") == "sf308-verifier-parent-ack-v1"
                and parent.get("name") == name
                and parent.get("scope_confirmed_inactive") is True
                and parent.get("verifier_revision") == APPROVED_HISTORICAL_REVISION
                and parent.get("attestation_sha256") == hashlib.sha256(att).hexdigest()
            )
            # Fictional-only Stage 6 producer has no historical grant.
            # Its unique receipt hash binds a synthetic consumed marker,
            # while authentic original evidence MUST supply real execution grant.
            execution_permit = (
                hashlib.sha256(worker).hexdigest()
                if SAVED_SOURCE_KIND == custody.FICTIONAL_KIND
                else producer.get("execution_grant_sha256")
            )
            if SAVED_SOURCE_KIND == custody.FICTIONAL_KIND:
                execution_consumed = guard._record(
                    root / ("execution-consumed-" + execution_permit + ".json"),
                    root=root,
                )
                _deny(
                    execution_consumed.get("kind") == "execution"
                    and execution_consumed.get("permit_sha256") == execution_permit
                    and execution_consumed.get("verifier_nonce") == "scenario-" + name
                    and execution_consumed.get("schema")
                        == "sf308-protected-permit-consumption-v1"
                )
            identities = (
                (producer.get("scope"), producer.get("nonce"), execution_permit),
                (parent.get("scope"), parent.get("nonce"),
                 parent.get("permit_sha256")),
            )
            for scope, nonce, permit in identities:
                _deny(type(scope) is str and bool(scope))
                _deny(type(nonce) is str and bool(nonce))
                _deny(_hex(permit, 64))
                _deny(scope not in used_scopes and nonce not in used_nonces)
                _deny(permit not in used_permits)
                used_scopes.add(scope)
                used_nonces.add(nonce)
                used_permits.add(permit)
            consumed = guard._record(
                root / ("verify-consumed-" + parent["permit_sha256"] + ".json"),
                root=root,
            )
            _deny(
                consumed.get("schema") == "sf308-protected-permit-consumption-v1"
                and consumed.get("kind") == "verify"
                and consumed.get("permit_sha256") == parent["permit_sha256"]
                and consumed.get("verifier_nonce") == parent.get("nonce")
            )
            expected = custody.verifier_attestation(
                permit_sha256=parent["permit_sha256"],
                revision=APPROVED_HISTORICAL_REVISION,
                source_identity=FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
                matrix_sha256=approval["matrix_sha256"],
                policy=policy, profile=profile, worker_bytes=worker,
                ack_bytes=ack, blobs=blobs,
            )
            custody.require_attestation(att, expected=expected)
            identities = {
                "worker_receipt_sha256": hashlib.sha256(worker).hexdigest(),
                "parent_ack_sha256": hashlib.sha256(ack).hexdigest(),
                "source_replay_attestation_sha256": hashlib.sha256(att).hexdigest(),
                "verifier_parent_ack_sha256": hashlib.sha256(verification_ack).hexdigest(),
            }
            _deny(identities == approval["set_identities"][name])
            # The original detached Stage 6 attestation above independently
            # verified exact source-bound scenario replay and full actionable
            # ledger. Here we revalidate the immutable saved structure under
            # a separately versioned hypothetical-science contract.
            _deny(verify_scenario_v2_saved_structure(
                blobs["scenario-result.json"], blobs["source-quality.json"],
                blobs["strict-reference.json"],
                historical_audit_sha256=(
                    None if SAVED_SOURCE_KIND == custody.FICTIONAL_KIND
                    else FROZEN_ORIGINAL_AUDIT_SHA256
                ),
            ) == "COMPLETE")
            saved = _decode_canonical(blobs["scenario-result.json"])
            manifests[(policy, profile)] = _map(saved["manifest"], "manifest")
            results[(policy, profile)] = _map(saved["result"], "result")
            oracles[(policy, profile)] = _decode_canonical(
                blobs["actionable-decisions.json"]
            )
            window = _map(manifests[(policy, profile)]["session_and_window"], "window")
            begin, split, end = (_utc(window[key])
                                 for key in ("is_start", "oos_start", "measured_end"))
            _deny((begin, split, end) == (IS_START, IS_END, OOS_END))
            bounds = {"IS": (begin, split), "OOS": (split, end)}
            _source_quality(
                _decode_canonical(blobs["source-quality.json"]), bounds,
                qualified_windows=frozenset({"IS"}),
            )
            strict = _strict_reference(
                _decode_canonical(blobs["strict-reference.json"]), bounds,
                manifests[(policy, profile)],
                qualified_windows=frozenset(),
            )
            status = strict["IS"]["assessment"]
            _deny(status in ("COMPLETE", "ASSESSED_ZERO_ELIGIBLE",
                             "ELIGIBLE_UNASSESSED", "ELIGIBILITY_INDETERMINATE"))
            # Only annotate the in-memory working copy; original bytes stay frozen.
            manifests[(policy, profile)]["_strict_reference_status_is"] = status
    _deny(len(used_scopes) == len(used_nonces) == len(used_permits) == 8)
    return manifests, results, oracles


def _project(
    manifests: dict[tuple[str, str], dict[str, Any]],
    results: dict[tuple[str, str], dict[str, Any]],
    oracles: dict[tuple[str, str], dict[str, Any]],
    approval: dict[str, Any],
) -> dict[str, object]:
    """Reuse frozen cohort/math/classification with only an IS allowlist."""
    base: dict[str, Any] | None = None
    common: set[str] | None = None
    lanes: dict[tuple[str, str], dict[str, Any]] = {}
    pairs: dict[tuple[str, str], dict[str, object]] = {}
    rows: dict[str, dict[str, object]] = {}
    strict_statuses: dict[str, str] = {}
    for policy in POLICIES:
        for profile in PROFILES:
            key = (policy, profile)
            manifest, result, oracle = manifests[key], results[key], oracles[key]
            status = manifest["_strict_reference_status_is"]
            _deny(status in ("COMPLETE", "ASSESSED_ZERO_ELIGIBLE",
                             "ELIGIBLE_UNASSESSED", "ELIGIBILITY_INDETERMINATE"))
            strict_statuses[f"science-{policy.lower()}-{profile.lower()}"] = status
            invariant = {k: manifest[k] for k in (
                "source", "strategy", "session_and_window", "resource_policy",
                "resource_policy_semantic_hash",
            )}
            _deny(base is None or invariant == base)
            base = invariant
            strategy = _map(manifest["strategy"], "strategy")
            _deny(
                strategy.get("id") == "btc_momentum_baseline_v0"
                and strategy.get("version") == "0.1.0-experimental"
            )
            independent = oracle.get("actionable_5m_decision_ends")
            _deny(type(independent) is list and all(type(x) is str for x in independent))
            actions = set(independent)
            _deny(len(actions) == len(independent))
            _deny(common is None or actions == common)
            common = actions
            population, signals = _population(result, IS_END, IS_START)
            _deny(signals == actions)
            _deny(
                population["created_opportunities"]
                + population["blocked_actionable_signals"] == len(actions)
            )
            row = _is_pair(manifest, result, population)
            a = row["created_opportunities_a"]
            q = row["qualified_is_contained_closed_q"]
            x = row["excluded_or_censored_x"]
            b = row["blocked_actionable_signals_b"]
            _deny(all(type(k) is int for k in (a, b, q, x)))
            _deny(a + b == len(actions) and a == q + x)
            total = _number(row["total_gross_modeled_r"])
            pairs[key] = row
            lanes[key] = result
            rows[f"science-{policy.lower()}-{profile.lower()}"] = {
                "policy": policy,
                "profile": profile,
                "actionable_d": len(actions),
                "created_a": a,
                "blocked_b": b,
                "qualified_is_closed_q": q,
                "excluded_unresolved_x": x,
                "coverage_q_over_a": {
                    "status": "DEFINED" if a else "UNDEFINED",
                    "numerator": q, "denominator": a,
                    "value": str(Decimal(q) / Decimal(a)) if a else None,
                    "reason": None if a else "NO_CREATED_OPPORTUNITIES",
                },
                "gross_modeled_r_total": row["total_gross_modeled_r"],
                "gross_modeled_r_mean_per_q": row["average_r_expectancy"],
                "win_rate": row["win_rate"],
                "holding_duration_1m_buckets": row["holding_duration_1m_buckets"],
                "profit_factor_r": row["profit_factor_r"],
                "maximum_cumulative_r_drawdown": row["maximum_cumulative_r_drawdown"],
                "frequency_per_1000_expected_5m_decisions": (
                    row["frequency_per_1000_expected_5m_decisions"]
                ),
                "modeled_exit_reason_counts": row["modeled_exit_reason_counts"],
                "cutoff_lifecycle": row["cutoff_lifecycle"],
                "predeclared_screens": {
                    "a_positive": a > 0,
                    "q_at_least_100": q >= 100,
                    "four_x_at_most_a": 4 * x <= a,
                    "signed_positive_0_10_per_q": (
                        total >= Decimal("0.10") * q
                        if a > 0 and q >= 100 and 4 * x <= a else None
                    ),
                    "signed_negative_0_10_per_q": (
                        total <= -Decimal("0.10") * q
                        if a > 0 and q >= 100 and 4 * x <= a else None
                    ),
                },
            }
    _deny(common is not None)
    cross_lane_decision_causes(lanes, common, is_start=IS_START, oos_start=IS_END)
    _deny(base is not None)
    return {
        "schema": REPORT_SCHEMA,
        "science_admission_contract": ADMISSION_CONTRACT,
        "strict_reference": {
            "scope": "IS_ONLY",
            "basis": "INDEPENDENT_OBSERVATIONAL_REFERENCE_NOT_SCENARIO_EXECUTION",
            "status_by_scenario": strict_statuses,
            "execution_eligibility_proven": False,
        },
        "study_id": STUDY,
        "attempt_id": ATTEMPT,
        "is_start_inclusive": "2025-10-31T00:00:00Z",
        "is_end_exclusive": "2026-07-01T00:00:00Z",
        "oos": "SEALED",
        "execution_valid": False,
        "t09b": "UNPROVEN_NOT_PASS",
        "certainty": "SCENARIO_CONDITIONED",
        "economic_basis": "GROSS_MODELED_PRICE_DISTANCE_R_NOT_NET_OR_EXECUTABLE",
        "classification": classify_four(pairs),
        "scenario_sets": rows,
        "assumption_sensitivity": {
            "basis": "INDEPENDENT_NON_POOLED_RESULTS",
            "path_ohlc_minus_olhc_by_profile": {
                profile: _expectancy_difference(
                    pairs[(POLICIES[0], profile)], pairs[(POLICIES[1], profile)],
                )
                for profile in PROFILES
            },
            "raw_reference_minus_adverse_by_path": {
                policy: _expectancy_difference(
                    pairs[(policy, PROFILES[0])], pairs[(policy, PROFILES[1])],
                )
                for policy in POLICIES
            },
        },
        "provenance": {
            "strategy": {"id": "btc_momentum_baseline_v0",
                         "version": "0.1.0-experimental"},
            "instrument": "DELTA:BTCUSD",
            "source_provider": "delta_exchange_india",
            "source_generation": "generation-0001",
            "source_dataset_sha256": FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
            "source_audit_sha256": FROZEN_ORIGINAL_AUDIT_SHA256,
            "source_report_sha256": FROZEN_PROVISIONAL_REPORT_SHA256,
            "source_five_minute_sha256": FROZEN_FIVE_MINUTE_CLOSE_SHA256,
            "matrix_sha256": approval["matrix_sha256"],
            "execution_revision": APPROVED_HISTORICAL_REVISION,
            "verifier_revision": APPROVED_HISTORICAL_REVISION,
            "original_saved_schema": ORIGINAL_REPORT_SCHEMA,
            "original_saved_report_contract": ORIGINAL_REPORT_CONTRACT,
            "original_historical_admission": ORIGINAL_ADMISSION_IDENTITY,
            "new_scientific_admission": ADMISSION_CONTRACT,
            "disclosure_revision": approval["disclosure_revision"],
            "owner_decision": OWNER_DECISION,
            "metrics_decision": METRICS_DECISION,
            "admission_cor_decision": COR_DECISION,
            "fresh_release_decision": approval["fresh_release_decision"],
            "fresh_release_body_sha256": approval["fresh_release_body_sha256"],
            "review_accept_url": approval["review_accept_url"],
            "review_evidence_sha256": approval["review_evidence_sha256"],
        },
        "limitations": [
            "MODEL_CONDITIONED_HYPOTHETICAL_PATHS_NOT_OBSERVED_FILLS",
            "NO_FEES_FUNDING_OR_NET_PROFITABILITY",
            "NOT_EXECUTION_VALID_NOT_PAPER_OR_LIVE",
            "STRICT_REFERENCE_UNKNOWN_NOT_OBSERVATIONAL_PASS",
            "TRUSTED_OWNER_UID_T2_NOT_THIRD_PARTY_HOST_ATTESTATION",
        ],
    }



def reconcile_private_release() -> str:
    """Read-only recovery classification after ambiguous post-promotion failure.

    Never repairs, removes, retries, changes custody or authorises disclosure.
    The operator must inspect this locally, never upload economic bytes.
    """
    final = report_path()
    parent = final.parent
    staging = parent / (final.name + ".staging")
    try:
        _private_owner_dir(parent)
        _deny(parent.absolute() == parent.resolve(strict=True))
        _deny(not final.is_symlink() and not staging.is_symlink())
        if staging.exists():
            return "HOLD_STAGED_ATTEMPT"
        if not final.exists():
            return "NO_COMMITTED_BUNDLE"
        _private_owner_dir(final)
        _deny(final.absolute() == final.resolve(strict=True))
        _deny({p.name for p in final.iterdir()} == {"report.json", "receipt.json"})
        raw = guard._read(final / "report.json", root=final)
        receipt_raw = guard._read(final / "receipt.json", root=final)
        receipt = json.loads(receipt_raw)
        _deny(
            type(receipt) is dict
            and receipt.get("schema") == RECEIPT_SCHEMA
            and receipt.get("report_sha256") == hashlib.sha256(raw).hexdigest()
            and receipt.get("report_bytes") == len(raw)
            and receipt.get("owner_uid") == os.getuid()
            and receipt.get("science_admission_contract") == ADMISSION_CONTRACT
        )
        _deny(canonical_bytes(receipt) == receipt_raw)
        report = json.loads(raw)
        _deny(
            type(report) is dict
            and canonical_bytes(report) == raw
            and report.get("schema") == REPORT_SCHEMA
            and report.get("science_admission_contract") == ADMISSION_CONTRACT
            and type(report.get("strict_reference")) is dict
            and report["strict_reference"].get("scope") == "IS_ONLY"
            and report["strict_reference"].get("execution_eligibility_proven") is False
            and set(report["strict_reference"].get("status_by_scenario", {})) == set(NAMES)
            and all(status in (
                "COMPLETE", "ASSESSED_ZERO_ELIGIBLE",
                "ELIGIBLE_UNASSESSED", "ELIGIBILITY_INDETERMINATE",
            ) for status in report["strict_reference"]["status_by_scenario"].values())
            and report.get("oos") == "SEALED"
            and report.get("execution_valid") is False
            and receipt.get("study_id") == report.get("study_id") == STUDY
            and receipt.get("attempt_id") == report.get("attempt_id") == ATTEMPT
            and receipt.get("disclosure_revision")
                == report.get("provenance", {}).get("disclosure_revision")
            and receipt.get("fresh_release_decision")
                == report.get("provenance", {}).get("fresh_release_decision")
            and receipt.get("fresh_release_body_sha256")
                == report.get("provenance", {}).get("fresh_release_body_sha256")
            and report.get("provenance", {}).get("original_saved_schema")
                == ORIGINAL_REPORT_SCHEMA
            and report.get("provenance", {}).get("original_saved_report_contract")
                == ORIGINAL_REPORT_CONTRACT
            and report.get("provenance", {}).get("original_historical_admission")
                == ORIGINAL_ADMISSION_IDENTITY
            and report.get("provenance", {}).get("new_scientific_admission")
                == ADMISSION_CONTRACT
        )
        # This proves only visible saved-byte consistency. It cannot attest
        # the crashed parent-directory fsync or retroactively approve release.
        return "HOLD_COMMITTED_BUNDLE_FSYNC_UNCONFIRMED"
    except (OSError, ValueError, TypeError, KeyError, VerificationDenied):
        return "HOLD_UNVERIFIED_PRIVATE_BUNDLE"

def _private_release() -> None:
    revision = guard._checkout()
    approval = _authority(revision)
    root = evidence_path()
    final = report_path()
    parent = final.parent
    staging = parent / (final.name + ".staging")
    _private_owner_dir(parent)
    _deny(parent.absolute() == parent.resolve(strict=True))
    _deny(not final.exists() and not final.is_symlink())
    _deny(not staging.exists() and not staging.is_symlink())
    manifests, results, oracles = _read_four(root, approval)
    report = _project(manifests, results, oracles, approval)
    _deny(_authority(guard._checkout()) == approval)
    raw = canonical_bytes(report)
    digest = hashlib.sha256(raw).hexdigest()
    receipt: dict[str, Any] = {
        "schema": RECEIPT_SCHEMA,
        "report_sha256": digest,
        "report_bytes": len(raw),
        "study_id": STUDY,
        "attempt_id": ATTEMPT,
        "disclosure_revision": revision,
        "owner_uid": os.getuid(),
        "authority_sha256": hashlib.sha256(canonical_bytes(approval)).hexdigest(),
        "science_admission_contract": ADMISSION_CONTRACT,
        "fresh_release_decision": approval["fresh_release_decision"],
        "fresh_release_body_sha256": approval["fresh_release_body_sha256"],
    }
    # Private staging is outside the immutable historical root. A failed
    # staged attempt stays quarantined and can never be retried automatically.
    staging.mkdir(mode=0o700)
    _private_owner_dir(staging)
    guard._write(staging / "report.json", raw)
    guard._write(staging / "receipt.json", canonical_bytes(receipt))
    guard._sync_dir(staging)
    _deny(_authority(guard._checkout()) == approval)
    # Linux renameat2 RENAME_NOREPLACE commits report AND receipt atomically;
    # the final owner-only release cannot expose a partial bundle.
    guard._no_replace_directory(staging, final)
    guard._sync_dir(parent)


def main() -> int:
    """No options and no economic output on stdout or error paths."""
    try:
        _private_release()
    except Exception:
        print('{"status":"RELEASE_BLOCKED","oos":"SEALED","execution_valid":false}')
        return 2
    print('{"status":"PRIVATE_IS_RELEASE_RECORDED","oos":"SEALED","execution_valid":false}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
