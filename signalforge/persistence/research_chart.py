"""Bounded chart projection for one existing study/decision, not research execution."""

from datetime import UTC, timedelta
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from signalforge.explorer.artifact import digest, encoded
from signalforge.explorer.contracts import IS_END, AdapterUnavailable, AuthenticView
from signalforge.explorer.scope import LANES, utc
from signalforge.persistence.research_inventory import Projection, _load
from signalforge.persistence.research_models import (
    chart_candles,
    chart_lanes,
    charts,
    qualifications,
    studies,
)

WITHHELD_R = {"status": "WITHHELD", "reason_code": "NOT_APPROVED"}
SCHEMA = "sf-research-chart-v1"


def checked_view(view: object, *, population: bool = False) -> dict[str, Any]:
    """Reuse the existing strict lifecycle/context schema without admitting evidence."""
    if not isinstance(view, dict) or set(view) != {"decision", "units", "candles", "lanes"}:
        raise AdapterUnavailable()
    from signalforge.explorer.population_context import PopulationView

    model = PopulationView if population else AuthenticView
    parsed = model.model_validate({
        **view, "schema": "signalforge-explorer-authentic-is-v1",
        "provenance": "AUTHENTIC_SAVED_IS", "view_id": "APPROVED_SINGLE_DECISION",
        "certainty": "SCENARIO_CONDITIONED", "execution_valid": False, "window": "IS",
    })
    result = parsed.model_dump(exclude={"schema_id", "provenance", "view_id",
                                        "certainty", "execution_valid", "window"})
    for path, profile in LANES:
        lane = result["lanes"][profile][path]
        if lane["membership"] == "CREATED" and lane["r"] != WITHHELD_R:
            raise AdapterUnavailable()
    return result


def chart_categories(view: dict[str, Any]) -> dict[tuple[str, str], str]:
    """Map a validated saved view to the four existing categorical outcomes."""
    return {
        (path, profile): (
            "BLOCKED" if lane["membership"] == "BLOCKED"
            else "EXPIRED" if lane["state"] == "EXPIRED" else lane["reason"]
        )
        for path, profile in LANES for lane in [view["lanes"][profile][path]]
    }


def _expected_categories(rows: Projection, key: str) -> dict[tuple[str, str], str]:
    result = {(path, profile): category for stamp, path, profile, category in rows if stamp == key}
    if set(result) != LANES:
        raise AdapterUnavailable()
    return result


def projection(study_id: str, classification: str, source_key: str,
               binding: dict[str, Any], view: object) -> dict[str, Any]:
    """Construct a canonical, bounded projection for hashing and exact comparison."""
    population = binding.get("schema") in (
        "sf367-population-chart-fixture-v1", "sf367-population-chart-authentic-v1",
    )
    if population:
        from signalforge.explorer.population_context import population_assurance

        expected_schema = (
            "sf367-population-chart-authentic-v1"
            if classification == "AUTHENTIC"
            else "sf367-population-chart-fixture-v1"
        )
        if (classification not in ("FICTIONAL", "AUTHENTIC")
                or binding["schema"] != expected_schema
                or binding.get("assurance") != population_assurance(classification)
                or set(binding) != {"schema", "manifest_sha256", "registration_sha256",
                                    "receipt_sha256", "qualification_id", "parent_set_sha256",
                                    "assurance"}
                or any(not isinstance(binding[k], str) or len(binding[k]) != 64
                       or any(c not in "0123456789abcdef" for c in binding[k])
                       for k in set(binding) - {"schema", "assurance"})):
            raise AdapterUnavailable()
    checked = checked_view(view, population=population)
    candles = checked["candles"]
    return {
        "domain": "sf367-chart-projection-v1", "study_id": study_id,
        "decision_end": checked["decision"]["signal_interval_end"],
        "classification": classification, "source_key": source_key,
        "context_start": candles[0]["bucket_start"],
        "context_end": (utc(candles[-1]["bucket_start"]) + timedelta(minutes=1)).isoformat(),
        "candle_count": len(candles), "decision": checked["decision"], "units": checked["units"],
        "binding": binding, "candles": candles,
        "lanes": [{"path": path, "profile": profile, "category": category,
                   "lane": checked["lanes"][profile][path]}
                  for (path, profile), category in sorted(chart_categories(checked).items())],
    }


def fictional_projection(study_id: str, view: object) -> dict[str, Any]:
    """Bind an invented view to its isolated fictional study, not authentic authority."""
    key = digest(encoded({"domain": "sf367-chart-source-v1", "classification": "FICTIONAL",
                          "study_id": study_id}))
    return projection(study_id, "FICTIONAL", key, {"schema": "sf367-chart-fixture-v1"}, view)


def _candle_row(proj: dict[str, Any], candle: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_key": proj["source_key"], "classification": proj["classification"],
        "bucket_start": utc(candle["bucket_start"]), **proj["units"],
        **{name: Decimal(candle[name]) for name in ("open", "high", "low", "close")},
        **{name + "_text": candle[name] for name in ("open", "high", "low", "close")},
        "volume": candle["volume"],
    }


def _chart_row(proj: dict[str, Any]) -> dict[str, Any]:
    row = {k: proj[k] for k in ("study_id", "source_key", "classification", "candle_count",
                                "units", "decision", "binding")}
    row.update({k: utc(proj[k]) for k in ("decision_end", "context_start", "context_end")})
    row["chart_sha256"] = digest(encoded(proj))
    return row


def read_chart(connection: Connection, study_id: str, key: str, rows: Projection,
               classification: str, expected: dict[str, Any] | None) -> dict[str, Any]:
    """Read bounded rows and reconcile digest, exact stored values and authority."""
    categories = _expected_categories(rows, key)
    where = sa.and_(charts.c.study_id == study_id, charts.c.decision_end == utc(key))
    lane_where = sa.and_(chart_lanes.c.study_id == study_id, chart_lanes.c.decision_end == utc(key))
    row = connection.execute(sa.select(charts).where(where)).mappings().one_or_none()
    lanes = connection.execute(
        sa.select(chart_lanes).where(lane_where)
        .order_by(chart_lanes.c.path, chart_lanes.c.profile)
    ).mappings().all()
    unsupported = utc(key) == IS_END or bool(set(categories.values()) & {"CENSORED", "UNSUPPORTED"})
    if row is None:
        if lanes:
            raise AdapterUnavailable()
        return {"status": "UNAVAILABLE",
                "reason_code": "UNSUPPORTED" if unsupported else "NOT_PERSISTED"}
    population = row["binding"].get("schema") in (
        "sf367-population-chart-fixture-v1", "sf367-population-chart-authentic-v1",
    )
    if population and expected is None:
        raise AdapterUnavailable()
    if (unsupported or row["classification"] != classification or len(lanes) != 4
            or (classification == "AUTHENTIC" and expected is None)):
        raise AdapterUnavailable()
    candles = connection.execute(sa.select(chart_candles).where(
        chart_candles.c.source_key == row["source_key"],
        chart_candles.c.bucket_start >= row["context_start"],
        chart_candles.c.bucket_start < row["context_end"],
    ).order_by(chart_candles.c.bucket_start).limit(121)).mappings().all()
    if len(candles) != row["candle_count"]:
        raise AdapterUnavailable()
    view: dict[str, Any] = {"units": row["units"], "decision": row["decision"], "candles": [],
                            "lanes": {"REFERENCE_RAW": {}, "ADVERSE_RAW": {}}}
    for c in candles:
        if (c["classification"] != classification
                or any(c[u] != row["units"][u]
                       for u in ("price_unit", "price_basis", "volume_unit"))):
            raise AdapterUnavailable()
        item = {"bucket_start": c["bucket_start"].astimezone(UTC).isoformat(),
                "volume": c["volume"]}
        for name in ("open", "high", "low", "close"):
            if Decimal(c[name + "_text"]) != c[name]:
                raise AdapterUnavailable()
            item[name] = c[name + "_text"]
        view["candles"].append(item)
    for lane in lanes:
        if lane["category"] != categories.get((lane["path"], lane["profile"])):
            raise AdapterUnavailable()
        view["lanes"][lane["profile"]][lane["path"]] = lane["lane"]
    view = checked_view(view, population=population)
    actual = projection(study_id, classification, row["source_key"], row["binding"], view)
    if (_chart_row(actual) != dict(row) or actual["decision_end"] != key
            or chart_categories(view) != categories):
        raise AdapterUnavailable()
    if classification == "FICTIONAL" and not population:
        if actual != fictional_projection(study_id, view):
            raise AdapterUnavailable()
    elif expected != actual:
        raise AdapterUnavailable()
    return {"status": "AVAILABLE", "view": view}


def publish_chart(connection: Connection, study_id: str, proj: dict[str, Any]) -> bool:
    """Internal publication primitive. Authentic caller must independently bind authority."""
    if connection.dialect.name != "postgresql" or not connection.in_transaction():
        raise AdapterUnavailable()
    key = proj["decision_end"]
    with connection.begin_nested():
        qid = connection.scalar(sa.select(studies.c.qualification_id).where(
            studies.c.study_id == study_id,
        ))
        if qid is None or connection.scalar(sa.select(qualifications.c.valid).where(
            qualifications.c.qualification_id == qid,
        ).with_for_update()) is not True:
            raise AdapterUnavailable()
        # The restricted importer deliberately cannot UPDATE study rows, so a
        # second FOR UPDATE lock would make valid publication impossible.
        # SF365 study creation and qualification invalidation already serialise
        # on the qualification row locked above. Read the immutable binding
        # under that lock, then reverify the complete projection via _load.
        bound_qid = connection.scalar(sa.select(studies.c.qualification_id).where(
            studies.c.study_id == study_id,
        ))
        if bound_qid != qid:
            raise AdapterUnavailable()
        rows, _, loaded_qid, raw = _load(connection, study_id)
        if loaded_qid != qid:
            raise AdapterUnavailable()
        classification = "AUTHENTIC" if raw is not None else "FICTIONAL"
        if (proj["classification"] != classification or proj["study_id"] != study_id
                or utc(key) == IS_END
                or {(v["path"], v["profile"]): v["category"] for v in proj["lanes"]}
                    != _expected_categories(rows, key)):
            raise AdapterUnavailable()
        expected = (proj if classification == "AUTHENTIC"
                    or proj["binding"].get("schema") == "sf367-population-chart-fixture-v1"
                    else None)
        old = read_chart(connection, study_id, key, rows, classification, expected)
        if old["status"] == "AVAILABLE":
            old_proj = projection(
                study_id, classification, proj["source_key"], proj["binding"], old["view"],
            )
            if old_proj != proj:
                raise AdapterUnavailable()
            return False
        if old["reason_code"] != "NOT_PERSISTED":
            raise AdapterUnavailable()
        expected_rows = [_candle_row(proj, candle) for candle in proj["candles"]]
        # Chunk multi-row inserts well below PostgreSQL's 65,535 parameter limit
        # (~15 params/row -> <= 7,500 params/batch), then verify exact row-by-row
        # equality across the contiguous context window in one range SELECT.
        for offset in range(0, len(expected_rows), 500):
            batch = expected_rows[offset:offset + 500]
            connection.execute(insert(chart_candles).values(batch).on_conflict_do_nothing())
        actual_rows = connection.execute(
            sa.select(chart_candles)
            .where(
                chart_candles.c.source_key == proj["source_key"],
                chart_candles.c.bucket_start >= utc(proj["context_start"]),
                chart_candles.c.bucket_start < utc(proj["context_end"]),
            )
            .order_by(chart_candles.c.bucket_start)
        ).mappings().all()
        if (
            len(actual_rows) != len(expected_rows)
            or any(
                dict(actual) != value
                for actual, value in zip(actual_rows, expected_rows, strict=True)
            )
        ):
            raise AdapterUnavailable()
        connection.execute(charts.insert().values(**_chart_row(proj)))
        connection.execute(chart_lanes.insert(), [
            {"study_id": study_id, "decision_end": utc(key), **lane} for lane in proj["lanes"]
        ])
        result = read_chart(connection, study_id, key, rows, classification, expected)
        if result["status"] != "AVAILABLE":
            raise AdapterUnavailable()
        return True


def publish_fictional_chart(connection: Connection, study_id: str, view: object) -> bool:
    """Stage an invented chart in the caller-owned disposable transaction."""
    return publish_chart(connection, study_id, fictional_projection(study_id, view))
