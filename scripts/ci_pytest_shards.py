"""Deterministic CI-only pytest partition and fail-closed evidence verification.

Shard assignment is driven by a version-controlled allocation manifest,
``ci_pytest_shard_allocation.json``, produced only by the explicit
``generate`` subcommand from an observed timing-costs document. Generation
never happens during ordinary CI execution: a module missing from the
manifest fails collection closed until the manifest is regenerated and
reviewed. Rollback is reverting the manifest (and this script) to the
previous revision; all integrity gates are independent of the allocation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import re
import subprocess
from collections import Counter
from importlib import metadata
from pathlib import Path

import coverage
import pytest

SHARDS = ("A", "B", "C", "D")
PHASES = ("setup", "call", "teardown")
RULE_NAME = "lpt-1"
RULE_SORT = "cost descending, module path ascending"
RULE_ASSIGN = "least-loaded shard, ties by shard label A<B<C<D"
RULE_MISSING_TIMING_POLICY = (
    "conservative default equals the largest observed cost; "
    "estimates, not guaranteed duration bounds"
)
RULE_FIELDS = {"name", "sort", "assign", "missing_timing_policy", "default_cost"}
PROVENANCE_REQUIRED_FIELDS = {"source", "method", "runs"}
MANIFEST_PATH = Path(__file__).with_name("ci_pytest_shard_allocation.json")
MANIFEST_FIELDS = {"rule", "provenance", "costs", "missing_timing",
                   "allocation", "shard_totals"}
COSTS_FIELDS = {"provenance", "modules"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def require_test_module(path, message):
    require(isinstance(path, str) and path.startswith("tests/")
            and path.endswith(".py") and "::" not in path, message)
    return path


def valid_cost(cost):
    return (cost is None or (isinstance(cost, (int, float))
                             and not isinstance(cost, bool)
                             and math.isfinite(cost) and cost >= 0))


def reject_duplicate_keys(pairs):
    keys = [key for key, _ in pairs]
    require(len(set(keys)) == len(keys), "duplicate key in JSON input")
    return dict(pairs)


def validate_provenance(provenance):
    """Require minimum structured provenance metadata (source, method, runs)."""
    require(isinstance(provenance, dict) and bool(provenance),
            "provenance must be a non-empty object")
    require(PROVENANCE_REQUIRED_FIELDS <= set(provenance),
            "provenance missing required metadata (source, method, runs)")
    for field in ("source", "method"):
        value = provenance[field]
        require(isinstance(value, str) and bool(value.strip()),
                f"provenance.{field} must be a non-empty string")
    runs = provenance["runs"]
    require(
        isinstance(runs, list)
        and bool(runs)
        and all(isinstance(item, str) and bool(item.strip()) for item in runs)
        and len(set(runs)) == len(runs),
        "provenance.runs must be a non-empty list of unique non-empty strings",
    )


def allocate(costs, default_cost):
    """Deterministic longest-first whole-module assignment across four shards.

    Modules sort by (cost descending, module path ascending); each module is
    assigned to the shard with the smallest current load, ties broken by
    shard label order A < B < C < D. Costs are planning estimates derived
    from observed JUnit timings; they are never guaranteed duration bounds.
    A module without observed timing uses ``default_cost``.
    """
    loads = {shard: 0.0 for shard in SHARDS}
    allocation = {}
    for module in sorted(costs, key=lambda name: (
            -(costs[name] if costs[name] is not None else default_cost), name)):
        cost = default_cost if costs[module] is None else costs[module]
        shard = min(SHARDS, key=lambda label: (loads[label], label))
        loads[shard] += cost
        allocation[module] = shard
    return allocation, loads


def read_allocation(path=MANIFEST_PATH):
    """Load and fail-closed validate a generated allocation manifest."""
    record = json.loads(
        Path(path).read_text(encoding="utf-8"),
        object_pairs_hook=reject_duplicate_keys,
    )
    require(isinstance(record, dict) and set(record) == MANIFEST_FIELDS,
            "unexpected allocation manifest fields")
    rule = record["rule"]
    require(isinstance(rule, dict) and set(rule) == RULE_FIELDS,
            "unexpected allocation rule fields")
    require(rule["name"] == RULE_NAME, "unknown allocation rule")
    require(rule["sort"] == RULE_SORT, "unexpected allocation sort rule")
    require(rule["assign"] == RULE_ASSIGN, "unexpected allocation assign rule")
    require(rule["missing_timing_policy"] == RULE_MISSING_TIMING_POLICY,
            "unexpected missing timing policy")
    validate_provenance(record["provenance"])
    costs = record["costs"]
    require(isinstance(costs, dict) and costs, "costs must be a non-empty object")
    for module, cost in costs.items():
        require_test_module(module, f"unexpected cost module {module!r}")
        require(valid_cost(cost), f"invalid cost for {module}")
    observed = [cost for cost in costs.values() if cost is not None]
    require(bool(observed), "no observed timing recorded")
    default_cost = rule.get("default_cost")
    require(not isinstance(default_cost, bool) and default_cost == max(observed),
            "default cost is not the largest observed cost")
    missing = record["missing_timing"]
    require(isinstance(missing, list)
            and missing == sorted(m for m, c in costs.items() if c is None),
            "missing timing inventory inconsistent")
    allocation = record["allocation"]
    require(isinstance(allocation, dict) and bool(allocation),
            "allocation must be a non-empty object")
    require(set(allocation) == set(costs), "allocation and costs disagree")
    occupied = set()
    for module, shard in allocation.items():
        require(shard in SHARDS, f"invalid shard for {module}")
        occupied.add(shard)
    require(occupied == set(SHARDS), "empty shard in allocation")
    # The stored allocation and shard totals must be exactly what the recorded
    # rule produces from the stored costs; any drift fails closed.
    recomputed, loads = allocate(costs, default_cost)
    require(allocation == recomputed, "allocation does not match recorded rule")
    expected_totals = {shard: round(loads[shard], 3) for shard in SHARDS}
    totals = record["shard_totals"]
    require(
        isinstance(totals, dict)
        and all(not isinstance(val, bool) for val in totals.values())
        and totals == expected_totals,
        "shard totals do not match recorded rule",
    )
    return record


_ALLOCATION_CACHE = None


def load_allocation():
    """Cached validated mapping of module path to shard label."""
    global _ALLOCATION_CACHE
    if _ALLOCATION_CACHE is None:
        _ALLOCATION_CACHE = dict(read_allocation()["allocation"])
    return _ALLOCATION_CACHE


def check_inventory_modules(inventory):
    """Require exact equality between collected test modules and the manifest."""
    collected = {
        require_test_module(node.split("::", 1)[0], "unexpected test path")
        for node in inventory
    }
    allocated = set(load_allocation())
    unknown = sorted(collected - allocated)
    require(
        not unknown,
        f"unknown test module(s): {', '.join(unknown)}; "
        "regenerate ci_pytest_shard_allocation.json",
    )
    obsolete = sorted(allocated - collected)
    require(
        not obsolete,
        f"obsolete test module(s) in allocation manifest: {', '.join(obsolete)}; "
        "regenerate ci_pytest_shard_allocation.json",
    )


def partition(nodeid):
    path = nodeid.split("::", 1)[0]
    require(path.startswith("tests/") and path.endswith(".py"), "unexpected test path")
    shard = load_allocation().get(path)
    require(shard is not None, f"unknown test module {path}; "
            "regenerate ci_pytest_shard_allocation.json")
    return shard


def environment_identity():
    """Bind interpreter, platform and the canonical installed distribution inventory."""
    packages = sorted(
        (re.sub(r"[-_.]+", "-", dist.metadata["Name"]).lower(), dist.version)
        for dist in metadata.distributions()
    )
    require(bool(packages), "empty dependency inventory")
    require(len({name for name, _ in packages}) == len(packages),
            "ambiguous installed distribution names")
    require({"pytest", "pytest-cov", "coverage", "signalforge"} <=
            {name for name, _ in packages}, "required distributions missing")
    # Use JSON-native lists so the identity survives artifact serialization exactly.
    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "system": platform.system(),
        "machine": platform.machine(),
        "packages": [list(package) for package in packages],
    }


def identity():
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    require(sha == os.environ["GITHUB_SHA"], "checkout SHA mismatch")
    return {
        "sha": sha,
        "run": os.environ["GITHUB_RUN_ID"],
        "attempt": os.environ["GITHUB_RUN_ATTEMPT"],
        "coverage_version": coverage.__version__,
        "pytest_version": pytest.__version__,
        "environment": environment_identity(),
    }


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Recorder:
    """Capture the real collection and each terminal phase of each selected test."""

    def __init__(self, shard):
        self.shard = shard
        self.inventory = []
        self.selected = []
        self.deselected = []
        self.reports = []
        self.modified = False
        self.finished = False

    @pytest.hookimpl(trylast=True)
    def pytest_collection_modifyitems(self, config, items):
        self.inventory = [item.nodeid for item in items]
        require(len(set(self.inventory)) == len(self.inventory), "duplicate collected nodeid")
        check_inventory_modules(self.inventory)
        chosen = [item for item in items if partition(item.nodeid) == self.shard]
        omitted = [item for item in items if partition(item.nodeid) != self.shard]
        self.selected = [item.nodeid for item in chosen]
        require(bool(chosen), "empty shard")
        config.hook.pytest_deselected(items=omitted)
        items[:] = chosen
        self.modified = True

    def pytest_deselected(self, items):
        self.deselected.extend(item.nodeid for item in items)

    @pytest.hookimpl(trylast=True)
    def pytest_collection_finish(self, session):
        # If pytest_collection_modifyitems failed (e.g. unknown test module),
        # pytest still runs pytest_collection_finish during teardown. Avoid
        # masking the original failure with "selection changed"; self.finished
        # stays False so check_manifest still fails closed.
        if not self.modified:
            return
        require([item.nodeid for item in session.items] == self.selected, "selection changed")
        self.finished = True

    def pytest_runtest_logreport(self, report):
        self.reports.append([
            report.nodeid, report.when, report.outcome, hasattr(report, "wasxfail"),
        ])


def check_manifest(record, shard, expected_identity):
    require(record["identity"] == expected_identity, "stale or incompatible shard evidence")
    require(record["shard"] == shard, "incorrect shard identity")
    require(record["finished"] is True and record["exit"] == 0, "pytest not successful")
    inventory = record["inventory"]
    require(bool(inventory) and len(set(inventory)) == len(inventory), "bad inventory")
    expected = [node for node in inventory if partition(node) == shard]
    require(bool(expected) and record["selected"] == expected, "incorrect selection")
    check_inventory_modules(inventory)
    omitted = [node for node in inventory if partition(node) != shard]
    require(Counter(record["deselected"]) == Counter(omitted), "unexpected deselection")
    # Require exactly one passing setup/call/teardown for every assigned item.
    # Skips, xfails, reruns, missing phases and extra reports are not successful evidence.
    reports = record["reports"]
    wanted = [[node, phase, "passed", False] for node in expected for phase in PHASES]
    require(reports == wanted, "incomplete, duplicate or unsuccessful execution")
    return inventory, set(expected)


def check_shards(records, expected_identity):
    require(set(records) == set(SHARDS), "missing or unexpected shard")
    canonical = None
    executed = set()
    for shard in SHARDS:
        inventory, selected = check_manifest(records[shard], shard, expected_identity)
        if canonical is None:
            canonical = inventory
        require(inventory == canonical, "collection inventories differ")
        require(not executed & selected, "partition overlap")
        executed.update(selected)
    require(canonical is not None and executed == set(canonical),
            "partition not exhaustive and disjoint")
    return len(executed)


def run(shard, output):
    stamp = identity()
    output.mkdir(parents=True, exist_ok=False)
    data = output / "coverage.data"
    os.environ["COVERAGE_FILE"] = str(data.resolve())
    recorder = Recorder(shard)
    status = int(pytest.main([
        "tests", "--cov=signalforge", "--cov-report=",
        "--durations=20", f"--junitxml={output / 'junit.xml'}",
    ], plugins=[recorder]))
    record = {
        "identity": stamp,
        "shard": shard,
        "finished": recorder.finished,
        "exit": status,
        "inventory": recorder.inventory,
        "selected": recorder.selected,
        "deselected": recorder.deselected,
        "reports": recorder.reports,
    }
    check_manifest(record, shard, stamp)
    record["coverage_sha256"] = sha256(data)
    record["junit_sha256"] = sha256(output / "junit.xml")
    (output / "manifest.json").write_text(json.dumps(record), encoding="utf-8")
    print(f"Shard {shard}: {len(recorder.selected)} of {len(recorder.inventory)} tests")


def load_costs(path):
    """Fail-closed load of an observed timing-costs input document.

    Expected shape: {"provenance": {...}, "modules": {module: seconds}}.
    A null cost records a module without observed timing; it is planned at
    the conservative default (the largest observed cost). Duplicate JSON
    keys, malformed paths, negative, boolean or non-finite costs, and any
    document without at least one observed timing are rejected.
    """
    record = json.loads(Path(path).read_text(encoding="utf-8"),
                        object_pairs_hook=reject_duplicate_keys)
    require(isinstance(record, dict) and set(record) == COSTS_FIELDS,
            "unexpected costs input fields")
    validate_provenance(record["provenance"])
    modules = record["modules"]
    require(isinstance(modules, dict) and bool(modules),
            "modules must be a non-empty object")
    for module, cost in modules.items():
        require_test_module(module, f"unexpected cost module {module!r}")
        require(valid_cost(cost), f"invalid cost for {module}")
    observed = [cost for cost in modules.values() if cost is not None]
    require(bool(observed), "no observed timing in costs input")
    return record, max(observed)


def generate(costs_path, output_path):
    """Explicitly regenerate the allocation manifest from observed timings.

    Deterministic: identical costs input produces byte-identical output.
    Reports new, deleted and missing-timing modules relative to any prior
    manifest; the emitted allocation depends only on the costs input.
    """
    record, default_cost = load_costs(costs_path)
    modules = record["modules"]
    allocation, loads = allocate(modules, default_cost)
    for shard in SHARDS:
        require(any(assigned == shard for assigned in allocation.values()),
                f"empty shard {shard}: at least four modules are required")
    manifest = {
        "rule": {
            "name": RULE_NAME,
            "sort": RULE_SORT,
            "assign": RULE_ASSIGN,
            "missing_timing_policy": RULE_MISSING_TIMING_POLICY,
            "default_cost": default_cost,
        },
        "provenance": record["provenance"],
        "costs": dict(sorted(modules.items())),
        "missing_timing": sorted(
            module for module, cost in modules.items() if cost is None),
        "allocation": {module: allocation[module] for module in sorted(allocation)},
        "shard_totals": {shard: round(loads[shard], 3) for shard in SHARDS},
    }
    output = Path(output_path)
    if output.is_file():
        try:
            previous_record = json.loads(
                output.read_text(encoding="utf-8"),
                object_pairs_hook=reject_duplicate_keys,
            )
            previous = previous_record["allocation"]
            if not isinstance(previous, dict):
                raise TypeError("allocation must be an object")
        except (ValueError, KeyError, TypeError):
            require(False, "existing manifest unreadable; move it aside or "
                    "regenerate into a clean path")
        added = sorted(set(allocation) - set(previous))
        removed = sorted(set(previous) - set(allocation))
        print(f"new modules: {len(added)}"
              + (": " + ", ".join(added) if added else ""))
        print(f"deleted modules: {len(removed)}"
              + (": " + ", ".join(removed) if removed else ""))
    print(f"missing timing (conservative default {default_cost}s): "
          f"{len(manifest['missing_timing'])}")
    output.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")
    print(f"Wrote allocation manifest to {output} ({len(allocation)} modules)")


def load_coverage(path):
    require(path.is_file(), "missing coverage data")
    data = coverage.CoverageData(basename=str(path))
    data.read()
    require(data.has_arcs() and bool(data.measured_files()), "missing branch coverage")
    return data


def verify(root, output):
    stamp = identity()
    prefix = f"sf315-{stamp['run']}-{stamp['attempt']}-"
    require({p.name for p in root.iterdir()} == {prefix + s for s in SHARDS},
            "missing or unexpected artifact directory")
    records = {}
    paths = []
    union = {}
    for shard in SHARDS:
        folder = root / (prefix + shard)
        require({p.name for p in folder.iterdir()} ==
                {"manifest.json", "coverage.data", "junit.xml"}, "artifact incomplete")
        record = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        path = folder / "coverage.data"
        require(sha256(path) == record["coverage_sha256"], "coverage hash mismatch")
        require(sha256(folder / "junit.xml") == record["junit_sha256"], "JUnit hash mismatch")
        records[shard] = record
        paths.append(str(path))
        raw = load_coverage(path)
        for filename in raw.measured_files():
            # All runners use the same checkout path. Reject a foreign source
            # path rather than silently merging it as a second source file.
            source = Path(filename)
            require(source.is_absolute() and source.is_relative_to(Path.cwd() / "signalforge"),
                    "coverage source outside checkout")
            require(source.is_file(), "coverage source missing")
            union.setdefault(filename, set()).update(raw.arcs(filename) or [])
    count = check_shards(records, stamp)
    output.mkdir(parents=True, exist_ok=False)
    combined = coverage.Coverage(data_file=str(output / "coverage.data"))
    combined.combine(data_paths=paths, strict=True, keep=True)
    combined.save()
    merged = combined.get_data()
    require(merged.has_arcs() and set(merged.measured_files()) == set(union),
            "combined coverage file inventory differs")
    for filename, arcs in union.items():
        require(set(merged.arcs(filename) or []) == arcs, "combined coverage arcs differ")
    combined.report(show_missing=True)
    combined.json_report(outfile=str(output / "coverage.json"))
    print(f"Verified {count} unique passing tests across {len(SHARDS)} shards")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run")
    run_parser.add_argument("shard", choices=SHARDS)
    run_parser.add_argument("output", type=Path)
    verify_parser = commands.add_parser("verify")
    verify_parser.add_argument("root", type=Path)
    verify_parser.add_argument("output", type=Path)
    generate_parser = commands.add_parser(
        "generate", help="explicitly regenerate the allocation manifest; "
        "never invoked by ordinary CI execution")
    generate_parser.add_argument("costs", type=Path,
                                 help="observed timing-costs JSON document")
    generate_parser.add_argument("output", type=Path,
                                 help="allocation manifest path to write")
    args = parser.parse_args()
    if args.command == "run":
        run(args.shard, args.output)
    elif args.command == "verify":
        verify(args.root, args.output)
    else:
        generate(args.costs, args.output)


if __name__ == "__main__":
    main()
