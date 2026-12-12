"""Private identity contract for an admitted existing study, never a trust grant."""

import hashlib
import json
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable, StrictModel
from signalforge.explorer.scope import LANES

Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Revision = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]


class OriginalLane(StrictModel):
    """Exact original run and custody pins; no outcome values or original paths."""

    path: Literal["BTC_OHLC_PATH_V1", "BTC_OLHC_PATH_V1"]
    profile: Literal["REFERENCE_RAW", "ADVERSE_RAW"]
    run_id: Hex
    result_sha256: Hex
    oracle_sha256: Hex
    custody_sha256: Hex


class StudyProvenance(StrictModel):
    """Closed identity-only publication metadata, private to the trusted owner."""

    schema_id: Literal["sf365-admitted-inventory-v1"] = "sf365-admitted-inventory-v1"
    qualification_id: Hex
    status_authority_sha256: Hex
    dataset_id: Annotated[str, StringConstraints(min_length=1, max_length=512)]
    source_content_hash: Hex
    source_diagnostic_id: Hex
    original_audit_sha256: Hex
    matrix_sha256: Hex
    strategy_id: Literal["btc_momentum_baseline_v0"]
    strategy_version: Literal["0.1.0-experimental"]
    config_hash: Hex
    engine_calculation_version: Literal["engine-v1"]
    producer_revision: Revision
    verifier_revision: Revision
    is_start: str
    is_end: str
    lanes: Annotated[list[OriginalLane], Field(min_length=4, max_length=4)]

    @model_validator(mode="after")
    def validate_identity(self) -> "StudyProvenance":
        """Preserve exact frozen bounds and distinct, canonically ordered lanes."""
        keys = [(lane.path, lane.profile) for lane in self.lanes]
        if (set(keys) != LANES or keys != sorted(keys)
                or len({lane.run_id for lane in self.lanes}) != 4
                or self.is_start != IS_START.isoformat() or self.is_end != IS_END.isoformat()
                or self.producer_revision != self.verifier_revision):
            raise AdapterUnavailable()
        return self

    def canonical(self) -> str:
        """Canonical private metadata bytes, without arbitrary result dictionaries."""
        return json.dumps(self.model_dump(), sort_keys=True, separators=(",", ":"),
                          allow_nan=False)

    def study_id(self) -> str:
        """Identify the exact original study independently of qualification selection.

        Qualification and custody/result pins remain immutable publication metadata;
        changed pins for the same original runs conflict rather than overwrite.
        """
        identity = self.model_dump(exclude={"qualification_id", "status_authority_sha256", "lanes"})
        identity["runs"] = [
            [lane.path, lane.profile, lane.run_id] for lane in self.lanes
        ]
        return hashlib.sha256(json.dumps(
            identity, sort_keys=True, separators=(",", ":"), allow_nan=False,
        ).encode()).hexdigest()


def parse_provenance(raw: str, expected_sha256: str) -> StudyProvenance:
    """Verify closed canonical storage and its integrity pin."""
    if (len(raw.encode()) > 16 * 1024
            or hashlib.sha256(raw.encode()).hexdigest() != expected_sha256):
        raise AdapterUnavailable()
    try:
        result = StudyProvenance.model_validate_json(raw)
        if result.canonical() != raw:
            raise AdapterUnavailable()
        return result
    except (ValueError, TypeError):
        raise AdapterUnavailable() from None
