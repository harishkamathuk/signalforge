"""Versioned owner-local categorical and bounded chart query service."""

import hashlib
import hmac
import json
import os
import re
import secrets
from collections import defaultdict
from collections.abc import Callable
from datetime import date, timedelta
from urllib.parse import parse_qsl, urlsplit

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine

from signalforge.explorer.artifact import ArtifactStore
from signalforge.explorer.chart_import import current_qualification, projection_for_key
from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable
from signalforge.explorer.inventory_import import (
    authority_identity,
    read_admitted_projection,
    reconcile_inventory,
    require_current_qualification,
)
from signalforge.explorer.inventory_projection import CATEGORIES
from signalforge.explorer.scope import LANES, utc
from signalforge.persistence.research_chart import SCHEMA as CHART_SCHEMA
from signalforge.persistence.research_chart import read_chart
from signalforge.persistence.research_economics import read_study_economics
from signalforge.persistence.research_inventory import (
    Projection,
    _decision_lanes_sql,
    _inventory,
    _inventory_sql,
    _load,
    _verify_projection_sql,
)
from signalforge.persistence.research_lane_economics import (
    LaneEconomicsDisclosureAuthority,
    read_decision_lane_economics,
)
from signalforge.persistence.research_models import chart_lanes, studies
from signalforge.persistence.research_provenance import StudyProvenance, parse_provenance

SCHEMA = "sf-research-api-v1"
MAX_PAGE = 100
UNAVAILABLE = {"status": "UNAVAILABLE", "reason_code": "NOT_PERSISTED"}
WITHHELD = {"status": "WITHHELD", "reason_code": "NOT_APPROVED"}


def wire(value: object) -> bytes:
    """Encode only explicitly constructed response data."""
    return json.dumps(value, separators=(",", ":"), allow_nan=False).encode()


class InvalidQuery(ValueError):
    """Malformed or unsupported request, with no reflected inputs."""


def day(value: str) -> str:
    """Accept only a canonical UTC calendar date."""
    try:
        if date.fromisoformat(value).isoformat() != value:
            raise InvalidQuery()
    except ValueError:
        raise InvalidQuery() from None
    return value


def number(value: str, maximum: int) -> int:
    """Parse a bounded non-negative canonical integer."""
    if not re.fullmatch(r"0|[1-9][0-9]{0,8}", value) or int(value) > maximum:
        raise InvalidQuery()
    return int(value)


class ResearchAPI:
    """Serve one explicitly bound study per process; never enumerate raw database IDs."""

    def __init__(
        self, engine: Engine, alias: str, *,
        store: ArtifactStore | None = None, case: str | None = None,
        fictional_id: str | None = None,
        lane_economics_authority: (
            LaneEconomicsDisclosureAuthority
            | Callable[[], LaneEconomicsDisclosureAuthority | None]
            | None
        ) = None,
    ) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", alias):
            raise AdapterUnavailable()
        if engine.dialect.name != "postgresql":
            raise AdapterUnavailable()
        self.engine = engine
        self.alias = alias
        self.store = store
        self.case = case
        self.session_key = secrets.token_bytes(32)
        self._lane_economics_authority = lane_economics_authority
        if store is not None and case is not None and fictional_id is None:
            self.mode = "AUTHENTIC"
            with engine.connect() as connection:
                self.study_id = reconcile_inventory(connection, store, case)
        elif case is None and fictional_id is not None:
            if not re.fullmatch(r"[0-9a-f]{64}", fictional_id):
                raise AdapterUnavailable()
            self.mode = "FICTIONAL"
            self.study_id = fictional_id
        else:
            raise AdapterUnavailable()

    def request(self, target: str) -> tuple[int, bytes]:
        """Dispatch after transport authentication; fail closed on any evidence error."""
        schema = CHART_SCHEMA if target.startswith("/v2/") else SCHEMA
        try:
            if schema == CHART_SCHEMA:
                return 200, self._chart_request(target)
            return 200, self._request(target)
        except (InvalidQuery, UnicodeError):
            return 400, wire({"schema": schema, "code": "INVALID_QUERY"})
        except Exception:
            return 503, wire({"schema": schema, "code": "EVIDENCE_UNAVAILABLE"})

    def _resolve_lane_economics_authority(self) -> LaneEconomicsDisclosureAuthority | None:
        source = self._lane_economics_authority
        if callable(source):
            return source()
        return source

    def _fresh_lane_categories(
        self, connection: Connection, decision_end: str,
    ) -> dict[tuple[str, str], str]:
        end_dt = utc(decision_end)
        return {
            (row.path, row.profile): row.category
            for row in connection.execute(
                sa.select(
                    chart_lanes.c.path,
                    chart_lanes.c.profile,
                    chart_lanes.c.category,
                ).where(
                    chart_lanes.c.study_id == self.study_id,
                    chart_lanes.c.decision_end == end_dt,
                )
            )
            if row.category != "BLOCKED"
        }

    def _fresh_authentic_pins(
        self, connection: Connection,
    ) -> dict[tuple[str, str], str] | None:
        if self.mode != "AUTHENTIC":
            return None
        row = connection.execute(
            sa.select(studies.c.provenance, studies.c.provenance_sha256).where(
                studies.c.study_id == self.study_id
            )
        ).one_or_none()
        if row is None or row.provenance is None or row.provenance_sha256 is None:
            raise AdapterUnavailable()
        prov = parse_provenance(row.provenance, row.provenance_sha256)
        return {(lane.path, lane.profile): lane.result_sha256 for lane in prov.lanes}

    def _chart_request(self, target: str) -> bytes:
        if len(target) > 2048 or any(c in target for c in ("?", "#", "%")):
            raise InvalidQuery()
        key = None
        if target != "/v2/chart/status":
            match = re.fullmatch(
                r"/v2/studies/([a-z][a-z0-9-]{0,63})/decisions/([^/]+)/chart", target,
            )
            if match is None:
                raise InvalidQuery()
            alias, key = match.groups()
            try:
                when = utc(key)
                if not IS_START < when <= IS_END or (when - IS_START) % timedelta(minutes=5):
                    raise InvalidQuery()
            except ValueError:
                raise InvalidQuery() from None
            if alias != self.alias:
                raise AdapterUnavailable()
        result: dict[str, object] = {
            "schema": CHART_SCHEMA, "data_mode": self.mode, "execution_valid": False,
            "certainty": "SCENARIO_CONDITIONED", "window": "IS", "study_id": self.alias,
        }
        # The selected chart and categorical rows must share one read-only
        # snapshot. Enforce read-only at the database, even if a caller
        # accidentally supplies a more privileged role.
        with self.engine.connect().execution_options(
            isolation_level="REPEATABLE READ", postgresql_readonly=True,
        ) as connection:
            with connection.begin():
                rows, _, qid, raw = _load(connection, self.study_id)
                identity = StudyProvenance.model_validate_json(raw) if raw is not None else None
                if (identity is not None) != (self.mode == "AUTHENTIC"):
                    raise AdapterUnavailable()
                expected = None
                population_record = None
                if self.store is not None:
                    from signalforge.explorer.population import (
                        _live_db_guard,
                        _pins_for_study,
                        _rows_sql_sha256,
                        check_population_revocation,
                        population_case,
                        registered_population,
                    )
                    from signalforge.explorer.population_context import (
                        WIRE_SCHEMA,
                        population_assurance,
                    )

                    population_manifest_exists = os.path.lexists(
                        self.store.root / "registrations"
                        / (population_case(self.study_id) + ".json")
                    )
                    outcomes_sha = _rows_sql_sha256(rows) if population_manifest_exists else None
                    if population_manifest_exists:
                        pins = _pins_for_study(self.store, self.study_id)
                        if pins.classification != self.mode:
                            raise AdapterUnavailable()
                        _live_db_guard(
                            connection, self.store, pins,
                            expected_rows=rows,
                            expected_outcomes_sha256=outcomes_sha,
                        )
                    expected, population_record = registered_population(
                        self.store, self.study_id, rows, qid, key,
                        verify_all_children=key is not None,
                    )
                    if (population_record is not None
                            and population_record.disposition != "PRESERVED"):
                        result.update(
                            schema=WIRE_SCHEMA,
                            assurance=population_assurance(self.mode),
                        )
                if identity is not None:
                    if self.store is None or self.case is None:
                        raise AdapterUnavailable()
                    if (population_record is None
                            or population_record.disposition == "PRESERVED"):
                        expected = projection_for_key(self.store, self.case, identity, key)
                overlay_wire: dict[tuple[str, str], dict[str, str]] = {}
                overlay_digests: tuple[tuple[str, str, str], ...] = ()
                expected_lane_categories: dict[tuple[str, str], str] = {}
                expected_authentic_pins: dict[tuple[str, str], str] | None = (
                    {(lane.path, lane.profile): lane.result_sha256 for lane in identity.lanes}
                    if identity is not None
                    else None
                )
                if key is None:
                    result.update(ready=True, chart_supported=True, cache_ttl_ms=0)
                else:
                    chart_resp = read_chart(
                        connection, self.study_id, key, rows, self.mode,
                        expected if expected is not None
                        and expected["decision_end"] == key else None,
                    )
                    if chart_resp.get("status") == "AVAILABLE":
                        view = chart_resp["view"]
                        assert isinstance(view, dict)
                        lanes_map = view["lanes"]
                        for path, profile in LANES:
                            lane_entry = lanes_map[profile][path]
                            if lane_entry["membership"] == "CREATED":
                                lane_cat = (
                                    lane_entry["reason"]
                                    if lane_entry["state"] == "CLOSED"
                                    else lane_entry["state"]
                                )
                                expected_lane_categories[(path, profile)] = lane_cat
                        if expected_lane_categories:
                            snap1_authority = self._resolve_lane_economics_authority()
                            overlay_wire, overlay_digests = read_decision_lane_economics(
                                connection,
                                self.study_id,
                                key,
                                expected_qid=qid,
                                expected_classification=self.mode,
                                expected_lane_categories=expected_lane_categories,
                                expected_authentic_pins=expected_authentic_pins,
                                authority=snap1_authority,
                            )
                            for (path, profile), r_wire in overlay_wire.items():
                                lanes_map[profile][path]["r"] = r_wire
                    result.update(decision_id=key, chart=chart_resp)
                    if (population_record is not None
                            and population_record.disposition in ("UNSUPPORTED", "UNAVAILABLE")):
                        chart = result["chart"]
                        if not isinstance(chart, dict) or chart.get("status") != "UNAVAILABLE":
                            raise AdapterUnavailable()
                        result["chart"] = {"status": "UNAVAILABLE", "reason_code": (
                            "UNSUPPORTED" if population_record.disposition == "UNSUPPORTED"
                            else "NOT_PERSISTED")}
            # Leaving the snapshot starts a fresh transaction for revocation,
            # independent disclosure authority, lane lifecycle, authentic pins,
            # and full second-snapshot payload revalidation (REV01/REV02/REV05).
            with connection.begin():
                current_qualification(connection, self.study_id, qid)
                if key is not None and expected_lane_categories:
                    fresh_lane_categories = self._fresh_lane_categories(connection, key)
                    if fresh_lane_categories != expected_lane_categories:
                        raise AdapterUnavailable()
                    fresh_authentic_pins = self._fresh_authentic_pins(connection)
                    if fresh_authentic_pins != expected_authentic_pins:
                        raise AdapterUnavailable()
                    fresh_authority = self._resolve_lane_economics_authority()
                    fresh_wire, fresh_digests = read_decision_lane_economics(
                        connection,
                        self.study_id,
                        key,
                        expected_qid=qid,
                        expected_classification=self.mode,
                        expected_lane_categories=fresh_lane_categories,
                        expected_authentic_pins=fresh_authentic_pins,
                        authority=fresh_authority,
                    )
                    if fresh_wire != overlay_wire or fresh_digests != overlay_digests:
                        raise AdapterUnavailable()
            if population_record is not None and self.store is not None:
                pins = _pins_for_study(self.store, self.study_id)
                _live_db_guard(
                    connection, self.store, pins,
                    expected_rows=rows,
                    expected_outcomes_sha256=outcomes_sha,
                )
                registered_expected, registered_record = registered_population(
                    self.store, self.study_id, rows, qid, key,
                    verify_all_children=key is not None,
                )
                if (registered_record != population_record
                        or registered_expected != (
                            None if population_record.disposition == "PRESERVED" else expected
                        )):
                    raise AdapterUnavailable()
            if identity is not None:
                if self.store is None or self.case is None:
                    raise AdapterUnavailable()
                if (population_record is None
                        or population_record.disposition == "PRESERVED"):
                    if projection_for_key(self.store, self.case, identity, key) != expected:
                        raise AdapterUnavailable()
        payload = wire(result)
        if len(payload) > 256 * 1024:
            raise AdapterUnavailable()
        # Encoding follows the fresh artifact read; authority must still be
        # current at the final response boundary, including status responses.
        if population_record is not None and self.store is not None:
            check_population_revocation(self.store)
        return payload

    def _request(self, target: str) -> bytes:
        if len(target) > 2048 or "#" in target or not target.startswith("/v1/"):
            raise InvalidQuery()
        parsed = urlsplit(target)
        if parsed.scheme or parsed.netloc or parsed.fragment or "%" in parsed.path:
            raise InvalidQuery()
        try:
            pairs = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True,
                              max_num_fields=11, errors="strict")
        except ValueError:
            raise InvalidQuery() from None
        query = dict(pairs)
        if len(query) != len(pairs):
            raise InvalidQuery()
        prefix = "/v1/studies/" + self.alias
        route = parsed.path
        if route in ("/v1/status", "/v1/studies", prefix + "/inventory", prefix + "/economics"):
            if query:
                raise InvalidQuery()
        elif route == prefix + "/decisions":
            pass
        elif route.startswith(prefix + "/decisions/"):
            if query or "/" in route.removeprefix(prefix + "/decisions/"):
                raise InvalidQuery()
        else:
            raise AdapterUnavailable()

        if route != prefix + "/decisions":
            return self._request_verified_sql(route, prefix)

        def render(rows: Projection, count: int, identity: StudyProvenance | None) -> bytes:
            return wire(self._render(route, prefix, query, rows, count, identity))

        with self.engine.connect() as connection:
            if self.store is not None and self.case is not None:
                return read_admitted_projection(
                    connection, self.study_id, self.store, self.case, render,
                )
            rows, count, _, raw = _load(connection, self.study_id)
            if raw is not None or self.mode != "FICTIONAL":
                raise AdapterUnavailable()
            return render(rows, count, None)

    def _request_verified_sql(self, route: str, prefix: str) -> bytes:
        """Serve metadata/targeted /v1 routes via two-transaction PostgreSQL verification.

        Transaction 1 (REPEATABLE READ, read-only) verifies live canonical
        projection_sha256 and _validate invariants alongside the targeted route
        read, bracketed by filesystem authority/qualification checks.
        Transaction 2 starts a genuinely new post-snapshot DB read to detect
        concurrently committed invalidation or mutation before returning bytes.
        """
        authentic = self.store is not None and self.case is not None
        with self.engine.connect().execution_options(
            isolation_level="REPEATABLE READ", postgresql_readonly=True,
        ) as connection:
            with connection.begin():
                header = _verify_projection_sql(connection, self.study_id)
                if (header.identity is not None) != (self.mode == "AUTHENTIC"):
                    raise AdapterUnavailable()
                if authentic:
                    assert self.store is not None and self.case is not None
                    assert header.identity is not None
                    if header.identity.status_authority_sha256 != authority_identity(
                        self.store, self.case,
                    ):
                        raise AdapterUnavailable()
                    require_current_qualification(self.store, self.case, header.qualification_id)
                result: dict[str, object] = {
                    "schema": SCHEMA, "data_mode": self.mode, "execution_valid": False,
                    "certainty": "SCENARIO_CONDITIONED", "window": "IS",
                }
                economics_payload: dict[str, object] | None = None
                economics_digest: str | None = None
                if route == "/v1/status":
                    body: dict[str, object] = {
                        **result, "ready": True, "chart": False, "economics": False,
                        "max_page_size": MAX_PAGE, "sort": ["newest", "oldest"],
                        "cache_ttl_ms": 0,
                    }
                elif route == "/v1/studies":
                    scenarios = [
                        {"path": path, "profile": profile} for path, profile in sorted(LANES)
                    ]
                    body = {**result, "studies": [{
                        "study_id": self.alias, "is_start": IS_START.isoformat(),
                        "is_end": IS_END.isoformat(), "unique_actionable": header.decision_count,
                        "strategy_id": header.identity.strategy_id if header.identity else None,
                        "strategy_version": (
                            header.identity.strategy_version if header.identity else None
                        ),
                        "scenarios": scenarios, "metadata_availability": UNAVAILABLE,
                    }]}
                elif route == prefix + "/inventory":
                    body = {
                        **result, "study_id": self.alias,
                        "inventory": _inventory_sql(
                            connection, self.study_id, header.decision_count,
                        ),
                    }
                elif route == prefix + "/economics":
                    economics_payload, economics_digest = read_study_economics(
                        connection, self.study_id, expected_classification=self.mode,
                    )
                    body = {
                        **result, "study_id": self.alias,
                        "economics": economics_payload,
                    }
                else:
                    key = route.removeprefix(prefix + "/decisions/")
                    lanes = _decision_lanes_sql(connection, self.study_id, key)
                    body = {
                        **result, "study_id": self.alias,
                        "decision": {
                            "decision_id": key, "decision_end_utc": key, "scenarios": lanes,
                        },
                        "detailed_lifecycle": UNAVAILABLE, "economics": WITHHELD,
                        "chart": {"status": "UNAVAILABLE", "reason_code": "UNSUPPORTED"},
                    }
                payload = wire(body)
            # Leaving Transaction 1 commits/ends the snapshot; Transaction 2
            # opens a genuinely new snapshot for fresh DB integrity verification.
            with connection.begin():
                fresh = _verify_projection_sql(connection, self.study_id)
                if (
                    fresh.qualification_id != header.qualification_id
                    or fresh.projection_sha256 != header.projection_sha256
                    or fresh.decision_count != header.decision_count
                    or fresh.provenance_sha256 != header.provenance_sha256
                    or fresh.classification != header.classification
                ):
                    raise AdapterUnavailable()
                if route == prefix + "/economics":
                    fresh_econ, fresh_digest = read_study_economics(
                        connection, self.study_id, expected_classification=self.mode,
                    )
                    if fresh_digest != economics_digest or fresh_econ != economics_payload:
                        raise AdapterUnavailable()
            if authentic:
                assert self.store is not None and self.case is not None
                assert header.identity is not None
                require_current_qualification(self.store, self.case, header.qualification_id)
                if header.identity.status_authority_sha256 != authority_identity(
                    self.store, self.case,
                ):
                    raise AdapterUnavailable()
        return payload

    def _render(
        self, route: str, prefix: str, query: dict[str, str],
        rows: Projection, count: int, identity: StudyProvenance | None,
    ) -> dict[str, object]:
        result: dict[str, object] = {
            "schema": SCHEMA, "data_mode": self.mode, "execution_valid": False,
            "certainty": "SCENARIO_CONDITIONED", "window": "IS",
        }
        if route == "/v1/status":
            return {**result, "ready": True, "chart": False, "economics": False,
                    "max_page_size": MAX_PAGE, "sort": ["newest", "oldest"],
                    "cache_ttl_ms": 0}
        scenarios = [{"path": path, "profile": profile} for path, profile in sorted(LANES)]
        if route == "/v1/studies":
            return {**result, "studies": [{
                "study_id": self.alias, "is_start": IS_START.isoformat(),
                "is_end": IS_END.isoformat(), "unique_actionable": count,
                "strategy_id": identity.strategy_id if identity else None,
                "strategy_version": identity.strategy_version if identity else None,
                "scenarios": scenarios, "metadata_availability": UNAVAILABLE,
            }]}
        result["study_id"] = self.alias
        if route == prefix + "/inventory":
            return {**result, "inventory": _inventory(rows, count)}
        grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
        for key, path, profile, category in rows:
            grouped[key].append({
                "path": path, "profile": profile, "category": category,
                "membership": "BLOCKED" if category == "BLOCKED" else "CREATED",
            })

        def decision(key: str) -> dict[str, object]:
            return {"decision_id": key, "decision_end_utc": key,
                    "scenarios": grouped[key]}

        if route != prefix + "/decisions":
            key = route.removeprefix(prefix + "/decisions/")
            if key not in grouped:
                raise AdapterUnavailable()
            return {**result, "decision": decision(key),
                    "detailed_lifecycle": UNAVAILABLE, "economics": WITHHELD,
                    "chart": {"status": "UNAVAILABLE", "reason_code": "UNSUPPORTED"}}
        allowed = {"search", "from", "to", "path", "profile", "category",
                   "sort", "limit", "offset", "continuation"}
        if query.keys() - allowed:
            raise InvalidQuery()
        sort = query.get("sort", "newest")
        if sort not in ("newest", "oldest"):
            raise InvalidQuery()
        limit = number(query.get("limit", "50"), MAX_PAGE)
        offset = number(query.get("offset", "0"), 100_000)
        if limit == 0:
            raise InvalidQuery()
        start = day(query["from"]) if "from" in query else ""
        end = day(query["to"]) if "to" in query else "9999-12-31"
        if start > end:
            raise InvalidQuery()
        search = query.get("search", "")
        if not re.fullmatch(r"[0-9T:+-]{0,25}", search):
            raise InvalidQuery()
        lane = (query.get("path", ""), query.get("profile", ""))
        filter_category = query.get("category")
        if filter_category is not None:
            if lane not in LANES or filter_category not in CATEGORIES:
                raise InvalidQuery()
        elif "path" in query or "profile" in query:
            raise InvalidQuery()
        keys = sorted(
            (key for key, lane_rows in grouped.items()
             if start <= key[:10] <= end and search in key
             and (filter_category is None or any(
                 (row["path"], row["profile"]) == lane and row["category"] == filter_category
                 for row in lane_rows))),
            reverse=sort == "newest",
        )
        context = {key: value for key, value in query.items()
                   if key not in ("offset", "continuation")}

        def continuation(position: int) -> str:
            # Session-keyed, IS-only projection and exact query/offset binding.
            # No private provenance or raw projection digest on the wire.
            return hmac.new(self.session_key, wire([
                self.alias, self.mode, rows, sorted(context.items()), position,
            ]), hashlib.sha256).hexdigest()

        supplied = query.get("continuation")
        if supplied is not None and not re.fullmatch(r"[0-9a-f]{64}", supplied):
            raise InvalidQuery()
        if ((offset > 0 or supplied is not None)
                and (supplied is None
                     or not hmac.compare_digest(supplied, continuation(offset)))):
            raise InvalidQuery()
        if offset > len(keys):
            raise InvalidQuery()
        following = offset + limit
        more = following < len(keys)
        return {**result, "decisions": [decision(key) for key in keys[offset:following]],
                "total": len(keys), "offset": offset, "limit": limit, "has_more": more,
                "next_offset": following if more else None,
                "continuation": continuation(following) if more else None}
