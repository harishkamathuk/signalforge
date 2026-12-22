"""SF-296 synthetic-only, non-economic persisted-evidence verification.

Never run a strategy, load historical bars, or calculate/report economic metrics.
A separate guarded-parent custody proof is required before the result may be
labelled verified: a hash-consistent file alone cannot authenticate its producer.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from typing import Any, Literal, Protocol

from signalforge.research.scenario_reportability import (
    EXPIRY,
    FUTURE_FIELDS,
    ReportabilityError,
    _companion,
    _count,
    _decode_canonical,
    _identity,
    _items,
    _map,
    _number,
    _reconcile_saved_actions,
    _require,
    _source_quality,
    _strict_reference,
    _utc,
)

EvidenceDisposition = Literal["COMPLETE", "WITHHELD"]


InternalDisposition = EvidenceDisposition | Literal["FICTIONAL_POPULATION_T1_INTERNAL_V1"]


class _PopulationProof(Protocol):
    """Internal fictional proof hooks; never installed by legacy entry points."""

    def decode(self, raw: bytes) -> dict[str, Any]: ...
    def identity(self, value: dict[str, object]) -> str: ...
    def companion(self, raw: bytes, pin: object, kind: str, run: str,
                  legacy: str) -> dict[str, Any]: ...
    def number(self, value: object) -> Decimal: ...
    def eligible(self, row: dict[str, Any]) -> bool: ...
    def reconcile(self, result: dict[str, Any], outcomes: list[dict[str, Any]],
                  start: datetime, finish: datetime, fills: dict[str, Any]) -> None: ...


class EvidenceBlocked(ValueError):
    """Malformed, inconsistent or unauthenticated evidence; no partial result."""


def verify_scenario_v2_saved_structure(
    result_bytes: bytes, source_bytes: bytes, strict_bytes: bytes, *,
    historical_audit_sha256: str | None = None,
) -> EvidenceDisposition:
    """Validate a stipulated-path saved result without observational strict veto.

    This is ONLY T1 saved-byte structural/science-reference validation. It MUST
    follow independently authenticated Stage 6 source-replay attestation and
    T2 custody checks; it is not a standalone scenario science qualification
    or disclosure authority. Existing FULL/IS v1 paths are untouched.
    """
    return _legacy_disposition(_verify_v2_structure(
        result_bytes, source_bytes, strict_bytes,
        science_scope="SCENARIO_V2_IS",
        historical_audit_sha256=historical_audit_sha256,
    ))


def verify_v2_structure(
    result_bytes: bytes, source_bytes: bytes, strict_bytes: bytes, *,
    science_scope: str = "FULL",
    historical_audit_sha256: str | None = None,
) -> EvidenceDisposition:
    """Legacy v1 scientific qualification; unchanged FULL/IS semantics."""
    if science_scope not in ("FULL", "IS"):
        raise EvidenceBlocked("INVALID_EVIDENCE")
    return _legacy_disposition(_verify_v2_structure(
        result_bytes, source_bytes, strict_bytes,
        science_scope=science_scope,
        historical_audit_sha256=historical_audit_sha256,
    ))


def _legacy_disposition(value: InternalDisposition) -> EvidenceDisposition:
    if value == "COMPLETE":
        return "COMPLETE"
    if value == "WITHHELD":
        return "WITHHELD"
    raise EvidenceBlocked("INVALID_EVIDENCE")


def _verify_v2_structure(
    result_bytes: bytes, source_bytes: bytes, strict_bytes: bytes, *,
    science_scope: str = "FULL",
    historical_audit_sha256: str | None = None,
    _population: _PopulationProof | None = None,
) -> InternalDisposition:
    """Check saved canonical identity, source/strict and lifecycle without economics.

    This only proves T1 structural integrity; T2 is enforced separately by the
    controlled operator's committed-set receipt and verified guarded lineage.
    FULL is the unchanged legacy default. IS retains full structural checks
    but requires scientific source/strict completeness only before the split.
    No supplied bytes are presumed to prove historical B3/source authenticity.
    The historical argument is an independently authenticated parent-bound
    original-source audit digest, NEVER a trust grant from a saved manifest.
    """

    # Experimental population hooks are used only by the fictional review harness.
    # Legacy entry points never supply them and retain all-window verification.
    decode = _decode_canonical if _population is None else _population.decode
    identity = _identity if _population is None else _population.identity
    companion = _companion if _population is None else _population.companion
    number = _number if _population is None else _population.number
    try:
        envelope = decode(result_bytes)
        _require(
            set(envelope) == {"manifest", "result", "scenario_result_id"},
            "UNKNOWN_ENVELOPE",
        )
        manifest = _map(envelope.get("manifest"), "manifest")
        result = _map(envelope.get("result"), "result")
        _require(
            result.get("schema_version") == "scenario-result-v2"
            and result.get("report_contract") == "sf283-contained-gross-r-v1",
            "UNKNOWN_REPORT_CONTRACT",
        )
        _require(
            result.get("mode") == "SCENARIO_RESEARCH"
            and result.get("execution_valid") is False
            and result.get("certainty") == "SCENARIO_CONDITIONED",
            "WRONG_EVIDENCE_TIER",
        )
        strategy = _map(manifest.get("strategy"), "strategy")
        fixture = strategy.get("synthetic_fixture_identity")
        source_manifest = _map(manifest.get("source"), "source")
        source_id = source_manifest.get("source_diagnostic_id")
        if historical_audit_sha256 is None:
            _require(
                type(fixture) is str and fixture.startswith("synthetic-"),
                "SYNTHETIC_IDENTITY_REQUIRED",
            )
            _require(
                type(source_id) is str and source_id.startswith("synthetic-"),
                "SYNTHETIC_SOURCE_REQUIRED",
            )
        else:
            from signalforge.research.btc_raw_diagnostic_input import (
                FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
                FROZEN_ORIGINAL_AUDIT_SHA256,
                FROZEN_PROVISIONAL_REPORT_SHA256,
            )

            lineage = _map(source_manifest.get("historical_lineage"), "original_lineage")
            mode = _map(manifest.get("mode_and_schema"), "mode_and_schema")
            _require(
                historical_audit_sha256 == FROZEN_ORIGINAL_AUDIT_SHA256
                and source_id == FROZEN_PROVISIONAL_REPORT_SHA256
                and fixture is None
                and mode.get("admission_contract") == "SF308_HISTORICAL_V1"
                and lineage.get("source_generation") == "generation-0001"
                and lineage.get("source_diagnostic_id") == source_id
                and lineage.get("independent_audit_sha256")
                    == FROZEN_ORIGINAL_AUDIT_SHA256
                and lineage.get("dataset_content_hash")
                    == source_manifest.get("content_hash")
                    == FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
                "HISTORICAL_ORIGINAL_LINEAGE_MISMATCH",
            )
        run_id = identity({"domain": "scenario-run-v1", "inputs": manifest})
        _require(result.get("scenario_run_id") == run_id, "RUN_ID_MISMATCH")
        _require(
            envelope.get("scenario_result_id")
            == identity({"domain": "scenario-result-v2", "result": result}),
            "RESULT_ID_MISMATCH",
        )
        future = _items(result.get("outcomes"), "outcomes")
        for outcome in future:
            _require(set(FUTURE_FIELDS).issubset(outcome), "INCOMPLETE_V2_LIFECYCLE")
        legacy = dict(result)
        legacy["schema_version"] = "scenario-result-v1"
        del legacy["report_contract"]
        binding = _map(legacy.pop("companion_sha256"), "companion_hashes")
        legacy["outcomes"] = [
            {key: value for key, value in outcome.items() if key not in FUTURE_FIELDS}
            for outcome in future
        ]
        legacy_id = identity({"domain": "scenario-result-v1", "result": legacy})
        _require(
            set(binding) == {"source_quality", "strict_reference"},
            "MISSING_COMPANION",
        )
        source = companion(
            source_bytes, binding["source_quality"], "source-quality", run_id, legacy_id,
        )
        strict = companion(
            strict_bytes, binding["strict_reference"], "strict-reference", run_id, legacy_id,
        )
        _require(
            source.get("producer_id") == "canonical-source-grid-classifier-v1"
            and strict.get("producer_id") == "adr011-fail-closed-independent-strict-v1",
            "UNSUPPORTED_PRODUCER",
        )
        windows = _map(manifest.get("session_and_window"), "windows")
        start = _utc(windows["is_start"])
        split = _utc(windows["oos_start"])
        finish = _utc(windows["measured_end"])
        _require(
            start < split <= finish
            and (split - start) % timedelta(minutes=5) == timedelta(0)
            and (finish - split) % timedelta(minutes=5) == timedelta(0),
            "INVALID_WINDOWS",
        )
        bounds = {"IS": (start, split), "OOS": (split, finish)}
        expected = {
            key: int((high - low) / timedelta(minutes=5))
            for key, (low, high) in bounds.items()
        }
        _require(
            _count(result.get("is_observed")) == expected["IS"]
            and _count(result.get("oos_observed")) == expected["OOS"]
            and result.get("failure") is None
            and _count(result.get("unsupported")) == 0
            and result.get("replay_verified") is True
            and result.get("method_status") in (
                "SCENARIO_METHOD_VALID", "SCENARIO_METHOD_INCONCLUSIVE",
            ),
            "INCOMPLETE_RUN",
        )
        # Strict/source checks are shared with the saved report but return no
        # public data here. They may fail closed on authentic incomplete source.
        _require(
            science_scope in ("FULL", "IS", "SCENARIO_V2_IS"),
            "INVALID_SCIENCE_SCOPE",
        )
        selected = frozenset(bounds) if science_scope == "FULL" else frozenset({"IS"})
        # Structural provenance, all-window proof masks and lifecycle remain
        # mandatory; OOS scientific incompleteness must not affect IS output.
        _source_quality(source, bounds, qualified_windows=selected)
        # V2 verifies the strict companion as an independent E/I/? reference,
        # without promoting strict UNKNOWN to observational eligibility.
        strict_required = (
            frozenset() if science_scope == "SCENARIO_V2_IS" else selected
        )
        _strict_reference(strict, bounds, manifest, qualified_windows=strict_required)
        _require(
            _count(result.get("attempted_outcome_count")) == len(future),
            "OUTCOME_COUNT_MISMATCH",
        )
        seen: set[str] = set()
        signals: set[object] = set()
        by_opportunity: dict[str, dict[str, Any]] = {}
        close_buckets: set[object] = set()
        last_signal = None
        last_terminal = None
        active = []
        for outcome in future:
            oid = outcome.get("opportunity_id")
            state = outcome.get("state")
            _require(
                type(oid) is str and oid not in seen
                and outcome.get("certainty") == "SCENARIO_CONDITIONED"
                and state in ("CLOSED", "OPEN", "ARMED", "EXPIRED", "REJECTED"),
                "INVALID_OUTCOME",
            )
            assert isinstance(oid, str)
            seen.add(oid)
            by_opportunity[oid] = outcome
            signaled = _utc(outcome.get("signal_interval_end"))
            signal_start = _utc(outcome.get("signal_interval_start"))
            terminal = _utc(outcome.get("terminal_event_bucket"))
            valid_until = _utc(outcome.get("valid_until_boundary"))
            cutoff = outcome.get("strategy_cutoff_boundary")
            cutoff_at = None if cutoff is None else _utc(cutoff)
            _require(
                signaled - signal_start == timedelta(minutes=5)
                and signal_start >= start
                and signaled <= finish
                and signaled not in signals
                and valid_until >= signaled
                and signaled <= terminal <= finish
                and (last_signal is None or (
                    last_signal < signaled and last_terminal is not None
                    and last_terminal <= signaled
                )),
                "INVALID_LIFECYCLE_ORDER",
            )
            signals.add(signaled)
            last_signal, last_terminal = signaled, terminal
            entry = outcome.get("entry_bucket")
            exit_bucket = outcome.get("exit_bucket")
            entry_at = None if entry is None else _utc(entry)
            exit_at = None if exit_bucket is None else _utc(exit_bucket)
            if entry_at is not None:
                _require(
                    signaled <= entry_at < valid_until
                    and (cutoff_at is None or entry_at < cutoff_at),
                    "INVALID_ENTRY_BOUNDARY",
                )
            if state == "CLOSED":
                _require(
                    entry_at is not None and exit_at is not None
                    and entry_at <= exit_at
                    and terminal == exit_at
                    and outcome.get("reason") in ("STOP", "TARGET")
                    and outcome.get("attempted_entry_bucket") is None,
                    "INVALID_CLOSED_LIFECYCLE",
                )
                assert entry_at is not None and exit_at is not None
                _require(exit_at not in close_buckets, "DUPLICATE_MODELED_CLOSE_BUCKET")
                close_buckets.add(exit_at)
                if _population is None or _population.eligible(outcome):
                    entry_price = number(outcome.get("entry_price"))
                    exit_price = number(outcome.get("exit_price"))
                    stop = number(outcome.get("modeled_stop_price"))
                    target = number(outcome.get("modeled_target_price"))
                    _require(
                        entry_price > stop > 0 and target > entry_price
                        and exit_price > 0,
                        "INVALID_MODELED_RISK",
                    )
                    with localcontext() as ctx:
                        ctx.prec = 28
                        expected_r = (exit_price - entry_price) / (entry_price - stop)
                    _require(
                        number(outcome.get("r")) == expected_r,
                        "INCONSISTENT_SAVED_R",
                    )
                span = 1 + int((exit_at - entry_at) / timedelta(minutes=1))
                _require(
                    _count(outcome.get("holding_span_1m_buckets")) == span,
                    "INCONSISTENT_HOLDING_SPAN",
                )
            else:
                _require(exit_at is None and outcome.get("r") is None,
                         "INVALID_NONCLOSED_LIFECYCLE")
                if state == "OPEN":
                    _require(
                        entry_at is not None and terminal == finish
                        and outcome.get("reason") == "DATASET_END_CONDITIONAL",
                        "INVALID_TERMINAL_OPEN",
                    )
                    active.append(state)
                elif state == "ARMED":
                    _require(
                        entry_at is None and terminal == finish
                        and outcome.get("reason") == "DATASET_END_CONDITIONAL",
                        "INVALID_TERMINAL_ARMED",
                    )
                    active.append(state)
                elif state == "EXPIRED":
                    reason = outcome.get("reason")
                    _require(entry_at is None and reason in EXPIRY,
                             "INVALID_EXPIRED_OUTCOME")
                    if reason == "VALIDITY_WINDOW_END":
                        _require(terminal >= valid_until,
                                 "EXPIRY_REASON_BOUNDARY_MISMATCH")
                    elif reason == "STRATEGY_CUTOFF":
                        _require(cutoff_at is not None and terminal >= cutoff_at,
                                 "EXPIRY_REASON_BOUNDARY_MISMATCH")
                    else:
                        _require(terminal < valid_until and
                                 (cutoff_at is None or terminal < cutoff_at),
                                 "EXPIRY_REASON_BOUNDARY_MISMATCH")
                elif state == "REJECTED":
                    attempt = outcome.get("attempted_entry_bucket")
                    _require(
                        entry_at is None
                        and outcome.get("reason") == "NON_POSITIVE_OR_UNSUPPORTED_RISK"
                        and attempt is not None
                        and _utc(attempt) == terminal,
                        "INVALID_REJECTED_OUTCOME",
                    )
        _require(
            len(active) <= 1
            and (not active or future[-1]["state"] == active[0])
            and result.get("terminal_active_state")
            == (active[0] if active else None),
            "INVALID_TERMINAL_ACTIVE_STATE",
        )
        blocked = _items(result.get("blocked_decisions"), "blocked_decisions")
        _require(
            _count(result.get("blocked_actionable_count")) == len(blocked),
            "BLOCKED_COUNT_MISMATCH",
        )
        # A counted blocked decision is meaningful only when it corresponds to
        # one completed 5m interval and an actually active prior opportunity.
        blocked_ends: set[object] = set()
        for row in blocked:
            begin = _utc(row.get("interval_start"))
            end = _utc(row.get("interval_end"))
            blocker_id = row.get("blocking_opportunity_id")
            blocker = (
                by_opportunity.get(blocker_id)
                if isinstance(blocker_id, str) else None
            )
            _require(
                end - begin == timedelta(minutes=5)
                and begin >= start
                and (begin - start) % timedelta(minutes=5) == timedelta(0)
                and end <= finish
                and end not in signals
                and end not in blocked_ends
                and blocker is not None,
                "INVALID_BLOCKED_DECISION",
            )
            blocked_ends.add(end)
            assert blocker is not None
            blocker_signal = _utc(blocker.get("signal_interval_end"))
            blocker_terminal = _utc(blocker.get("terminal_event_bucket"))
            # The completed-candle decision precedes the next 1m bucket.
            # VALIDITY_WINDOW_END expires before that decision, unlike a
            # closure/rejection/invalidation at the next bucket start.
            active_at_decision = (
                blocker_signal <= begin
                and (end < blocker_terminal or (
                    end == blocker_terminal
                    and blocker.get("reason") != "VALIDITY_WINDOW_END"
                ))
            )
            entry = blocker.get("entry_bucket")
            entry_at = None if entry is None else _utc(entry)
            expected_state = (
                "OPEN" if entry_at is not None and entry_at < end else "ARMED"
            )
            _require(
                active_at_decision and row.get("blocking_state") == expected_state,
                "INVALID_BLOCKER_LIFECYCLE",
            )
        fills = _map(manifest.get("fills"), "fills")
        _require(
            fills.get("profile_id") in ("REFERENCE_RAW", "ADVERSE_RAW")
            and fills.get("price_mode") == "raw_diagnostic",
            "INVALID_PROFILE",
        )
        if _population is None:
            _reconcile_saved_actions(result, future, start, finish, fills)
        else:
            _population.reconcile(result, future, start, finish, fills)
        return ("COMPLETE" if _population is None
                else "FICTIONAL_POPULATION_T1_INTERNAL_V1")
    except ReportabilityError as exc:
        # Distinguish evidence that is authentic but insufficient. Never send
        # the internal error name or any partial evidence to the operator.
        if str(exc) in (
            "SOURCE_NOT_ASSESSED",
            "UNQUALIFIED_SOURCE",
            "STRICT_COVERAGE_INCOMPLETE_WITHHOLD",
        ):
            return "WITHHELD"
        raise EvidenceBlocked("INVALID_EVIDENCE") from None
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, ArithmeticError):
        raise EvidenceBlocked("INVALID_EVIDENCE") from None
