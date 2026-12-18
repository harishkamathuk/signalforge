"""Deterministic CI-only pytest partition and fail-closed evidence verification."""

from __future__ import annotations

import argparse
import hashlib
import json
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
RESEARCH = "tests/unit/research/"
# Frozen whole-module allocation: recent CI #47874359413 identifies economic
# reporting, guarded diagnostics and v2 custody/operator tests as hot spots.
ECONOMIC = frozenset({
    RESEARCH + "test_sf308_is_economic_report.py",
    RESEARCH + "test_sf308_guarded_diagnostic.py",
})
V2 = frozenset({
    RESEARCH + "test_sf308_external_revision_authority.py",
    RESEARCH + "test_sf308_protected_v2_authority.py",
    RESEARCH + "test_sf308_protected_v2_custody.py",
    RESEARCH + "test_sf308_protected_v2_operator.py",
    RESEARCH + "test_sf308_science_v2.py",
    RESEARCH + "test_sf308_science_v2_custody.py",
})
# SF315 rebalance: complete JUnit module timings from CI 50307042119.
# Move 108.669s A -> B and 103.916s D -> C; retain whole modules.
REBALANCE_B = frozenset({
    "tests/integration/persistence/test_sf365_import.py",
    "tests/integration/persistence/test_sf366_api.py",
    "tests/integration/persistence/test_migrations.py",
    "tests/integration/persistence/test_sf367_chart.py",
})
REBALANCE_C = frozenset({
    "tests/unit/research/test_sf296_prospective_guarded.py",
    "tests/unit/explorer/test_artifact.py",
    "tests/unit/research/test_sf308_v2_disclosure_e2e.py",
})
HEAVY = "tests/unit/research/test_scenario_execution.py"
PHASES = ("setup", "call", "teardown")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def partition(nodeid):
    path = nodeid.split("::", 1)[0]
    require(path.startswith("tests/") and path.endswith(".py"), "unexpected test path")
    if path in REBALANCE_B:
        return "B"
    if path in REBALANCE_C:
        return "C"
    if path.startswith("tests/integration/") or path == HEAVY:
        return "A"
    if path in ECONOMIC:
        return "B"
    if path in V2:
        return "C"
    return "D"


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
        self.finished = False

    @pytest.hookimpl(trylast=True)
    def pytest_collection_modifyitems(self, config, items):
        self.inventory = [item.nodeid for item in items]
        require(len(set(self.inventory)) == len(self.inventory), "duplicate collected nodeid")
        chosen = [item for item in items if partition(item.nodeid) == self.shard]
        omitted = [item for item in items if partition(item.nodeid) != self.shard]
        self.selected = [item.nodeid for item in chosen]
        require(bool(chosen), "empty shard")
        config.hook.pytest_deselected(items=omitted)
        items[:] = chosen

    def pytest_deselected(self, items):
        self.deselected.extend(item.nodeid for item in items)

    @pytest.hookimpl(trylast=True)
    def pytest_collection_finish(self, session):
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
    args = parser.parse_args()
    if args.command == "run":
        run(args.shard, args.output)
    else:
        verify(args.root, args.output)


if __name__ == "__main__":
    main()
