"""Independently authenticate ordered source parents; retain IS candles only."""

from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass

from signalforge.explorer import boundary_source
from signalforge.explorer.artifact import digest, encoded
from signalforge.explorer.boundary_source import BoundaryBinding, admit_boundary_parent
from signalforge.explorer.contracts import AdapterUnavailable, Candle
from signalforge.explorer.scope import utc


@dataclass(frozen=True)
class Parent:
    """One independently pinned manifest parent, not a candidate-sidecar assertion."""

    relative_path: str
    binding: BoundaryBinding


def parent_set_pin(parents: tuple[Parent, ...]) -> str:
    """Hash independently selected manifest bindings; never read candidate bytes."""
    return digest(encoded([_record(p) for p in parents]))


def _record(parent: Parent) -> dict[str, object]:
    value = asdict(parent.binding)
    value["chunk_start"] = parent.binding.chunk_start.isoformat()
    value["chunk_end"] = parent.binding.chunk_end.isoformat()
    return {"relative_path": parent.relative_path, "binding": value}


def prepare_parents(
    reader: object | Mapping[str, object],
    parents: tuple[Parent, ...],
    *,
    expected_bindings_sha256: str,
    check: Callable[[], None],
    allow_volume: bool,
    windows: tuple[tuple[str, str], ...] | None = None,
    resource_check: Callable[[], None] | None = None,
    progress: Callable[[str, int, int], None] = lambda stage, done, total: None,
) -> tuple[tuple[Candle, ...], dict[str, object]]:
    """Admit each complete IS intersection through the existing sealed reader.

    Caller supplies the independently retained ordered parent-set pin and active
    boundary resource context. No sibling, observed size or sidecar authenticates
    another parent's bytes. The returned lineage contains no OOS economics.
    """
    check()
    records = [_record(p) for p in parents]
    if not parents or digest(encoded(records)) != expected_bindings_sha256:
        raise AdapterUnavailable()
    common = None
    previous = None
    candles: list[Candle] = []
    lineage: list[dict[str, object]] = []
    progress("PARENT_PREPARATION", 0, len(parents))
    for index, parent in enumerate(parents, 1):
        binding = parent.binding
        binding.validate()
        pins = (
            binding.study_identity_sha256,
            binding.qualification_sha256,
            binding.authority_sha256,
            binding.evidence_manifest_sha256,
            binding.independent_audit_sha256,
            binding.diagnostic_sha256,
        )
        if common is not None and common != pins:
            raise AdapterUnavailable()
        common = pins
        left, right = (
            max(binding.chunk_start, boundary_source.IS_START),
            min(binding.chunk_end, boundary_source.IS_END),
        )
        if left >= right or previous is not None and left != previous:
            raise AdapterUnavailable()
        # Each raw parent is independently hashed by the existing reader and
        # timestamp-first scanner. Only its wholly-IS projection survives here.
        selected_reader = (
            reader[parent.relative_path] if isinstance(reader, Mapping) else reader
        )
        projected = admit_boundary_parent(
            selected_reader,
            parent.relative_path,
            binding,
            allow_volume=allow_volume,
            authority_check=check,
            resource_check=resource_check or check,
        )
        if (
            utc(projected.candles[0].bucket_start) != left
            or utc(projected.candles[-1].bucket_start).timestamp() + 60 != right.timestamp()
        ):
            raise AdapterUnavailable()
        candles.extend(
            c
            for c in projected.candles
            if windows is None or any(utc(a) <= utc(c.bucket_start) < utc(b) for a, b in windows)
        )
        lineage.append(
            {
                "parent": records[len(lineage)],
                "is_semantic_sha256": projected.is_semantic_sha256,
                "private_lineage_sha256": projected.private_lineage_sha256,
            }
        )
        previous = right
        progress("PARENT_PREPARATION", index, len(parents))
    check()
    proof: dict[str, object] = {
        "schema": "sf367-population-parent-set-v1",
        "bindings_sha256": expected_bindings_sha256,
        "parents": lineage,
        "projection_sha256": digest(encoded([c.model_dump() for c in candles])),
    }
    proof["aggregate_sha256"] = digest(encoded(proof))
    return tuple(candles), proof
