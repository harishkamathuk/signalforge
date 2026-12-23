"""Independently authenticate ordered source parents; retain IS candles only."""

from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import datetime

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


def _merge_windows(
    windows: tuple[tuple[str, str], ...],
) -> tuple[tuple[datetime, datetime], ...]:
    """Parse all window timestamps upfront and merge overlapping/adjacent intervals."""
    parsed = sorted((utc(a), utc(b)) for a, b in windows)
    merged: list[tuple[datetime, datetime]] = []
    for a, b in parsed:
        if a >= b:
            continue
        if merged and a <= merged[-1][1]:
            if b > merged[-1][1]:
                merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return tuple(merged)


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
    merged_windows = None if windows is None else _merge_windows(windows)
    window_index = 0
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
        if merged_windows is None:
            candles.extend(projected.candles)
        elif merged_windows:
            # Verify monotonic candle ordering before advancing the merged-window
            # pointer so selection is exact without silently assuming sorted input.
            prev_candle_at: datetime | None = None
            window_count = len(merged_windows)
            for c in projected.candles:
                candle_at = utc(c.bucket_start)
                if prev_candle_at is not None and candle_at <= prev_candle_at:
                    raise AdapterUnavailable()
                prev_candle_at = candle_at
                while (
                    window_index < window_count
                    and merged_windows[window_index][1] <= candle_at
                ):
                    window_index += 1
                if (
                    window_index < window_count
                    and merged_windows[window_index][0] <= candle_at
                ):
                    candles.append(c)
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
