"""SF-308 opt-in historical diagnostic identity; never an execution grant.

The original SF-088 raw audit is the source of truth; constructed canonical
zero-defect manifest counters are not proof of raw uniqueness or integrity.
Only the separately authorised guarded operator may ever read protected data.
"""

from __future__ import annotations

from datetime import UTC, datetime

from signalforge.config.strategy_registry import StrategySelection
from signalforge.research.btc_raw_diagnostic_input import (
    FROZEN_PROVISIONAL_REPORT_SHA256,
    RawDiagnosticSource,
)
from signalforge.research.historical_execution import (
    HistoricalExecutionAssumptionProfile,
)
from signalforge.research.scenario_execution import (
    ScenarioAssumptionSet,
    ScenarioMode,
    ScenarioResearchRequest,
    ScenarioResourcePolicy,
)

# Independently retained SF-088 generation-0001 original-capture audit digest.
# Verified audit identity is necessary, but does not qualify historical ticks.
FROZEN_ORIGINAL_AUDIT_SHA256 = (
    "cecc741b67e394e93fa73d578c6c710a806c46b8a26712830d508048de8269e7"
)
HISTORICAL_ADMISSION_CONTRACT = "SF308_HISTORICAL_V1"
POLICIES = ("BTC_OHLC_PATH_V1", "BTC_OLHC_PATH_V1")
PROFILES = ("REFERENCE_RAW", "ADVERSE_RAW")


def require_original_lineage(source: RawDiagnosticSource) -> dict[str, str]:
    """Refuse an unaudited, reconstructed or non-frozen historical source."""
    if not isinstance(source, RawDiagnosticSource) or source.execution_valid:
        raise ValueError("SF308 requires non-execution-valid original audited source")
    evidence = source.historical_lineage
    manifest = source.dataset.manifest
    if (
        evidence is None
        or evidence["source_generation"] != "generation-0001"
        or evidence["source_diagnostic_id"] != FROZEN_PROVISIONAL_REPORT_SHA256
        or evidence["independent_audit_sha256"] != FROZEN_ORIGINAL_AUDIT_SHA256
        or evidence["dataset_content_hash"] != source.dataset.content_hash
        or manifest.provider != "delta_exchange_india"
        or manifest.acquisition_adapter != "sf095-protected-first-pass-read-only"
        or manifest.raw_row_count != 525600
        or manifest.canonical_row_count != 525600
        or manifest.duplicate_observation_count != 0
        or manifest.corrupt_rejected_count != 0
        or manifest.missing_interval_count != 0
        or any(token in manifest.limitations for token in (
            "REPAIRED", "SUBSTITUTED", "SOURCE_REPAIRED", "SOURCE_SUBSTITUTED",
        ))
        or "UNQUALIFIED_HISTORICAL_METADATA" not in manifest.limitations
        or str(manifest.instrument_id) != "DELTA:BTCUSD"
    ):
        raise ValueError("SF308 original source lineage NOT PROVEN")
    return dict(evidence)


def frozen_historical_request(
    source: RawDiagnosticSource, *, policy: str, profile: str,
    revision: str,
) -> ScenarioResearchRequest:
    """Create one of four bounded plans, without reading or executing candles."""
    require_original_lineage(source)
    if policy not in POLICIES or profile not in PROFILES:
        raise ValueError("SF308 unknown path or RAW profile")
    if len(revision) != 40 or any(c not in "0123456789abcdef" for c in revision):
        raise ValueError("SF308 requires a frozen exact lowercase Git revision")
    assumptions = (
        ScenarioAssumptionSet.btc_ohlc_path_v1()
        if policy == POLICIES[0] else ScenarioAssumptionSet.btc_olhc_path_v1()
    )
    raw = (
        HistoricalExecutionAssumptionProfile.reference_raw()
        if profile == PROFILES[0]
        else HistoricalExecutionAssumptionProfile.adverse_raw()
    )
    return ScenarioResearchRequest(
        mode=ScenarioMode.SCENARIO_RESEARCH, source=source,
        strategy_selection=StrategySelection(
            "btc_momentum_baseline_v0", "0.1.0-experimental", {},
        ),
        engine_calculation_version="engine-v1",
        assumptions=assumptions,
        profile=raw,
        resources=ScenarioResourcePolicy(
            "FINITE_FAIL_CLOSED", "1.0.0",
            524160, 2096640, 104833, 2096640, 1,
        ),
        is_start=datetime(2025, 10, 31, tzinfo=UTC),
        oos_start=datetime(2026, 7, 1, tzinfo=UTC),
        measured_end=datetime(2026, 10, 30, tzinfo=UTC),
        repository_revision=revision,
        historical_admission=HISTORICAL_ADMISSION_CONTRACT,
    )
