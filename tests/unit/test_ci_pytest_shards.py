import json
from copy import deepcopy
from pathlib import Path

import coverage
import pytest

from scripts import ci_pytest_shards as gate
from scripts.ci_pytest_shards import PHASES, check_shards, partition

IDENTITY = {
    "sha": "test",
    "run": "1",
    "attempt": "1",
    "environment": {
        "python": "3.12.14",
        "packages": [["pytest-cov", "6.3.0"], ["signalforge", "0.0.0"]],
    },
}
NODES = [
    "tests/integration/test_example.py::test_one",
    "tests/unit/research/test_scenario_execution.py::test_two[case]",
    "tests/unit/research/test_sf308_is_economic_report.py::test_three",
    "tests/unit/research/test_sf308_science_v2_custody.py::test_four",
    "tests/unit/test_new.py::test_five",
]
# Minimal stand-in allocation used by the evidence-gate tests below. The
# real checked-in manifest is exercised separately through read_allocation.
STUB_ALLOCATION = {
    "tests/integration/test_example.py": "A",
    "tests/unit/research/test_scenario_execution.py": "A",
    "tests/unit/research/test_sf308_is_economic_report.py": "B",
    "tests/unit/research/test_sf308_science_v2_custody.py": "C",
    "tests/unit/test_new.py": "D",
}


@pytest.fixture(autouse=True)
def stub_allocation(monkeypatch):
    monkeypatch.setattr(gate, "load_allocation", lambda: dict(STUB_ALLOCATION))


def manifest(shard):
    selected = [node for node in NODES if partition(node) == shard]
    return {
        "identity": deepcopy(IDENTITY),
        "shard": shard,
        "finished": True,
        "exit": 0,
        "inventory": NODES.copy(),
        "selected": selected,
        "deselected": [node for node in NODES if partition(node) != shard],
        "reports": [[node, phase, "passed", False] for node in selected for phase in PHASES],
    }


def test_partition_complete():
    assert check_shards({shard: manifest(shard) for shard in gate.SHARDS}, IDENTITY) == len(NODES)


@pytest.mark.parametrize("defect", [
    "missing_shard", "stale", "wrong_shard", "inventory", "duplicate_inventory",
    "missing_test", "duplicate_report", "skip", "xfail", "fail", "cancelled",
    "extra_deselection", "extra_report", "wrong_order", "unfinished",
    "dependency_mismatch", "python_mismatch",
    "missing_shard_c", "missing_shard_d", "unexpected_shard", "cross_shard_report",
])
def test_gate_rejects_invalid_evidence(defect):
    records = {shard: manifest(shard) for shard in gate.SHARDS}
    a = records["A"]
    if defect == "missing_shard":
        del records["B"]
    elif defect == "missing_shard_c":
        del records["C"]
    elif defect == "missing_shard_d":
        del records["D"]
    elif defect == "unexpected_shard":
        records["E"] = deepcopy(a)
    elif defect == "cross_shard_report":
        records["D"]["reports"].append(deepcopy(records["C"]["reports"][0]))
    elif defect == "stale":
        a["identity"]["attempt"] = "0"
    elif defect == "dependency_mismatch":
        a["identity"]["environment"]["packages"][0][1] = "6.2.0"
    elif defect == "python_mismatch":
        a["identity"]["environment"]["python"] = "3.12.13"
    elif defect == "wrong_shard":
        a["shard"] = "B"
    elif defect == "inventory":
        a["inventory"] = list(reversed(a["inventory"]))
    elif defect == "duplicate_inventory":
        a["inventory"].append(NODES[0])
    elif defect == "missing_test":
        a["reports"].pop()
    elif defect == "duplicate_report":
        a["reports"].append(deepcopy(a["reports"][0]))
    elif defect == "skip":
        a["reports"][1][2] = "skipped"
    elif defect == "xfail":
        a["reports"][1][3] = True
    elif defect == "fail":
        a["reports"][1][2] = "failed"
    elif defect == "cancelled":
        a["exit"] = 2
    elif defect == "extra_deselection":
        a["deselected"].append(NODES[0])
    elif defect == "extra_report":
        a["reports"].append([NODES[2], "call", "passed", False])
    elif defect == "wrong_order":
        a["reports"].reverse()
    elif defect == "unfinished":
        a["finished"] = False
    with pytest.raises(ValueError):
        check_shards(records, IDENTITY)


@pytest.fixture
def artifacts(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(gate, "identity", lambda: IDENTITY)
    source = tmp_path / "signalforge" / "example.py"
    source.parent.mkdir()
    source.write_text("def choose(flag):\n    if flag:\n        return 1\n    return 0\n")
    root = tmp_path / "inputs"
    root.mkdir()
    for shard, arcs in (
        ("A", [(-1, 1), (1, -1)]),
        ("B", [(-1, 2), (2, 3)]),
        ("C", [(3, -1)]),
        ("D", [(2, 4), (4, -1)]),
    ):
        folder = root / f"sf315-1-1-{shard}"
        folder.mkdir()
        data = coverage.CoverageData(basename=str(folder / "coverage.data"))
        data.add_arcs({str(source): arcs})
        data.write()
        junit = folder / "junit.xml"
        junit.write_text("<testsuite/>")
        record = manifest(shard)
        record["coverage_sha256"] = gate.sha256(folder / "coverage.data")
        record["junit_sha256"] = gate.sha256(junit)
        (folder / "manifest.json").write_text(json.dumps(record))
    return root, tmp_path / "combined", source


def test_verify_combines_branch_union(artifacts):
    root, output, source = artifacts
    gate.verify(root, output)
    combined = gate.load_coverage(output / "coverage.data")
    assert set(combined.arcs(str(source))) == {
        (-1, 1), (1, -1), (-1, 2), (2, 3), (3, -1), (2, 4), (4, -1),
    }
    assert (output / "coverage.json").is_file()


@pytest.mark.parametrize("defect", [
    "missing_file", "corrupt_data", "line_only", "extra_shard",
    "missing_shard_c", "missing_shard_d", "corrupt_shard_c", "corrupt_shard_d",
])
def test_verify_rejects_bad_artifacts(artifacts, defect):
    root, output, source = artifacts
    folder = root / "sf315-1-1-A"
    path = folder / "coverage.data"
    if defect == "missing_file":
        (folder / "junit.xml").unlink()
    elif defect == "corrupt_data":
        path.write_bytes(b"not coverage")
    elif defect == "line_only":
        path.unlink()
        data = coverage.CoverageData(basename=str(path))
        data.add_lines({str(source): [1, 2, 3]})
        data.write()
        record_path = folder / "manifest.json"
        record = json.loads(record_path.read_text())
        record["coverage_sha256"] = gate.sha256(path)
        record_path.write_text(json.dumps(record))
    elif defect == "extra_shard":
        (root / "sf315-1-1-E").mkdir()
    elif defect in ("missing_shard_c", "missing_shard_d"):
        target = root / f"sf315-1-1-{defect[-1].upper()}"
        for file in target.iterdir():
            file.unlink()
        target.rmdir()
    elif defect in ("corrupt_shard_c", "corrupt_shard_d"):
        (root / f"sf315-1-1-{defect[-1].upper()}" / "coverage.data").write_bytes(b"bad")
    with pytest.raises(ValueError):
        gate.verify(root, output)
    assert not output.exists()


def test_environment_identity_canonical_and_version_sensitive(monkeypatch):
    from types import SimpleNamespace

    distributions = [
        SimpleNamespace(metadata={"Name": name}, version=version)
        for name, version in (
            ("SignalForge", "0.0.0"), ("pytest_cov", "6.3.0"),
            ("pytest", "8.4.2"), ("Coverage", "7.10.0"),
        )
    ]
    monkeypatch.setattr(gate.metadata, "distributions", lambda: iter(distributions))
    original = gate.environment_identity()
    assert original["packages"] == [
        ["coverage", "7.10.0"], ["pytest", "8.4.2"],
        ["pytest-cov", "6.3.0"], ["signalforge", "0.0.0"],
    ]
    distributions.reverse()
    assert gate.environment_identity() == original
    distributions[2].version = "6.2.0"
    assert gate.environment_identity() != original
    distributions.append(distributions[0])
    with pytest.raises(ValueError, match="ambiguous"):
        gate.environment_identity()


def test_aggregation_environment_mismatch(artifacts, monkeypatch):
    root, output, _ = artifacts
    different = deepcopy(IDENTITY)
    different["environment"]["packages"][0][1] = "6.2.0"
    monkeypatch.setattr(gate, "identity", lambda: different)
    with pytest.raises(ValueError, match="incompatible shard evidence"):
        gate.verify(root, output)
    assert not output.exists()


def test_empty_shard_rejected(monkeypatch):
    records = {shard: manifest(shard) for shard in gate.SHARDS}
    for record in records.values():
        record["inventory"].remove(NODES[-1])
        if record["shard"] != "D":
            record["deselected"].remove(NODES[-1])
    records["D"]["selected"] = []
    records["D"]["reports"] = []
    without_d = {k: v for k, v in STUB_ALLOCATION.items() if v != "D"}
    monkeypatch.setattr(gate, "load_allocation", lambda: dict(without_d))
    with pytest.raises(ValueError, match="incorrect selection"):
        check_shards(records, IDENTITY)


# --- checked-in allocation manifest ---------------------------------------

def test_real_manifest_valid_and_self_referential():
    record = gate.read_allocation()
    allocation = record["allocation"]
    # The manifest must allocate the module that verifies it.
    assert "tests/unit/test_ci_pytest_shards.py" in allocation
    assert set(allocation.values()) == set(gate.SHARDS)
    assert record["missing_timing"] == sorted(
        module for module, cost in record["costs"].items() if cost is None)
    assert record["rule"]["default_cost"] == max(
        cost for cost in record["costs"].values() if cost is not None)
    # Provenance must stay portable (no workstation home directory paths).
    assert "/home/" not in json.dumps(record["provenance"])


def test_real_manifest_reproducible_from_embedded_costs(tmp_path):
    record = gate.read_allocation()
    costs = tmp_path / "costs.json"
    costs.write_text(json.dumps(
        {"provenance": record["provenance"], "modules": record["costs"]},
        indent=2, sort_keys=True) + "\n")
    output = tmp_path / "allocation.json"
    gate.generate(costs, output)
    assert output.read_bytes() == Path(gate.MANIFEST_PATH).read_bytes()


def test_partition_uses_allocation():
    assert partition(NODES[0]) == "A"
    assert partition(NODES[1]) == "A"
    assert partition(NODES[2]) == "B"
    assert partition(NODES[3]) == "C"
    assert partition(NODES[4]) == "D"


def test_unknown_module_fails_closed():
    with pytest.raises(ValueError, match="unknown test module"):
        partition("tests/unit/research/test_sf430_synthetic.py::test_new")


def test_invalid_test_path_rejected():
    with pytest.raises(ValueError, match="unexpected test path"):
        partition("scripts/test_other.py::test_case")


# --- explicit allocation generation ---------------------------------------

def write_costs(tmp_path, modules, raw=None):
    path = tmp_path / "costs.json"
    if raw is not None:
        path.write_text(raw)
    else:
        path.write_text(json.dumps(
            {
                "provenance": {
                    "source": "fixture",
                    "method": "per-module median",
                    "runs": ["1"],
                },
                "modules": modules,
            }))
    return path


def test_generate_exact_allocation(tmp_path):
    costs = write_costs(tmp_path, {
        "tests/unit/test_m1.py": 100,
        "tests/unit/test_m2.py": 40,
        "tests/unit/test_m3.py": 35,
        "tests/unit/test_m4.py": 30,
        "tests/unit/test_m5.py": 25,
        "tests/unit/test_m6.py": 20,
    })
    output = tmp_path / "allocation.json"
    gate.generate(costs, output)
    record = json.loads(output.read_text())
    assert record["allocation"] == {
        "tests/unit/test_m1.py": "A",
        "tests/unit/test_m2.py": "B",
        "tests/unit/test_m3.py": "C",
        "tests/unit/test_m6.py": "C",
        "tests/unit/test_m4.py": "D",
        "tests/unit/test_m5.py": "D",
    }
    assert record["shard_totals"] == {"A": 100.0, "B": 40.0, "C": 55.0, "D": 55.0}


def test_generate_deterministic(tmp_path):
    costs = write_costs(tmp_path, {
        "tests/unit/test_m1.py": 100,
        "tests/unit/test_m2.py": 40,
        "tests/unit/test_m3.py": 35,
        "tests/unit/test_m4.py": 30,
    })
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    gate.generate(costs, first)
    gate.generate(costs, second)
    assert first.read_bytes() == second.read_bytes()


def test_generate_tie_breaking(tmp_path):
    costs = write_costs(tmp_path, {
        f"tests/unit/test_k{index}.py": 10 for index in range(1, 6)
    })
    output = tmp_path / "allocation.json"
    gate.generate(costs, output)
    record = json.loads(output.read_text())
    assert record["allocation"] == {
        "tests/unit/test_k1.py": "A",
        "tests/unit/test_k2.py": "B",
        "tests/unit/test_k3.py": "C",
        "tests/unit/test_k4.py": "D",
        "tests/unit/test_k5.py": "A",
    }


def test_generate_missing_timing_default(tmp_path):
    costs = write_costs(tmp_path, {
        "tests/unit/test_a.py": None,
        "tests/unit/test_b.py": 30,
        "tests/unit/test_c.py": 20,
        "tests/unit/test_d.py": 5,
    })
    output = tmp_path / "allocation.json"
    gate.generate(costs, output)
    record = json.loads(output.read_text())
    assert record["rule"]["default_cost"] == 30
    assert record["missing_timing"] == ["tests/unit/test_a.py"]
    assert record["costs"]["tests/unit/test_a.py"] is None
    assert record["allocation"]["tests/unit/test_a.py"] == "A"


@pytest.mark.parametrize("raw", [
    '{"provenance": {"source": "f", "method": "m", "runs": ["1"]},'
    ' "modules": {"tests/unit/test_a.py": -1}}',
    '{"provenance": {"source": "f", "method": "m", "runs": ["1"]},'
    ' "modules": {"tests/unit/test_a.py": "30"}}',
    '{"provenance": {"source": "f", "method": "m", "runs": ["1"]},'
    ' "modules": {"tests/unit/test_a.py": true}}',
    '{"provenance": {"source": "f", "method": "m", "runs": ["1"]},'
    ' "modules": {"scripts/test_a.py": 1}}',
    '{"provenance": {"source": "f", "method": "m", "runs": ["1"]}, "modules": {}}',
    '{"modules": {"tests/unit/test_a.py": 1}}',
    '{"provenance": {"source": "f", "method": "m", "runs": ["1"]},'
    ' "modules": {"tests/unit/test_a.py": 1}, "extra": 1}',
    '{"provenance": {"source": "f", "method": "m", "runs": ["1"]},'
    ' "provenance": {"source": "g", "method": "m", "runs": ["2"]},'
    ' "modules": {"tests/unit/test_a.py": 1}}',
    '{"provenance": {"source": "f", "method": "m", "runs": ["1"]},'
    ' "modules": {"tests/unit/test_a.py": null}}',
    '{"provenance": {"source": "f", "method": "m", "runs": ["1"]},'
    ' "modules": {"tests/unit/test_a.py": NaN}}',
    '{"provenance": {"source": "f", "method": "m", "runs": ["1"]},'
    ' "modules": {"tests/unit/test_a.py": Infinity}}',
])
def test_generate_rejects_malformed_costs(tmp_path, raw):
    costs = write_costs(tmp_path, None, raw=raw)
    with pytest.raises(ValueError):
        gate.load_costs(costs)


@pytest.mark.parametrize("bad_provenance", [
    {},
    {"source": "f"},
    {"source": "f", "method": "m"},
    {"source": "", "method": "m", "runs": ["1"]},
    {"source": "f", "method": "   ", "runs": ["1"]},
    {"source": "f", "method": "m", "runs": []},
    {"source": "f", "method": "m", "runs": "1"},
    {"source": "f", "method": "m", "runs": [1]},
    {"source": "f", "method": "m", "runs": ["1", ""]},
    {"source": "f", "method": "m", "runs": ["1", "1"]},
])
def test_load_costs_and_read_allocation_reject_malformed_provenance(
    tmp_path, bad_provenance,
):
    costs = tmp_path / "bad_prov_costs.json"
    costs.write_text(json.dumps(
        {"provenance": bad_provenance, "modules": {"tests/unit/test_a.py": 1}}))
    with pytest.raises(ValueError, match="provenance"):
        gate.load_costs(costs)

    valid_costs = write_costs(tmp_path, {
        "tests/unit/test_a.py": 10,
        "tests/unit/test_b.py": 5,
        "tests/unit/test_c.py": 1,
        "tests/unit/test_d.py": 1,
    })
    output = tmp_path / "allocation.json"
    gate.generate(valid_costs, output)
    record = json.loads(output.read_text(encoding="utf-8"))
    record["provenance"] = bad_provenance
    bad_manifest = tmp_path / "bad_prov_manifest.json"
    bad_manifest.write_text(json.dumps(record, sort_keys=True), encoding="utf-8")
    with pytest.raises(ValueError, match="provenance"):
        gate.read_allocation(bad_manifest)


def test_generate_rejects_empty_shard(tmp_path):
    costs = write_costs(tmp_path, {
        "tests/unit/test_a.py": 10,
        "tests/unit/test_b.py": 5,
        "tests/unit/test_c.py": 1,
    })
    with pytest.raises(ValueError, match="empty shard"):
        gate.generate(costs, tmp_path / "allocation.json")


@pytest.mark.parametrize("bad_existing", [
    "not json",
    '{"allocation": null}',
    '{"allocation": ["tests/unit/test_a.py"]}',
    '{"allocation": "tests/unit/test_a.py"}',
    '{"allocation": {}, "allocation": {}}',
])
def test_generate_rejects_unreadable_existing_manifest(tmp_path, bad_existing):
    costs = write_costs(tmp_path, {
        "tests/unit/test_a.py": 10,
        "tests/unit/test_b.py": 5,
        "tests/unit/test_c.py": 1,
        "tests/unit/test_d.py": 1,
    })
    output = tmp_path / "allocation.json"
    output.write_text(bad_existing)
    with pytest.raises(ValueError, match="unreadable"):
        gate.generate(costs, output)


def test_generate_reports_new_and_deleted_modules(tmp_path, capsys):
    initial = write_costs(tmp_path, {
        "tests/unit/test_a.py": 10,
        "tests/unit/test_b.py": 5,
        "tests/unit/test_c.py": 1,
        "tests/unit/test_d.py": 1,
    })
    output = tmp_path / "allocation.json"
    gate.generate(initial, output)
    changed = write_costs(tmp_path, {
        "tests/unit/test_a.py": 10,
        "tests/unit/test_b.py": 5,
        "tests/unit/test_c.py": 1,
        "tests/unit/test_e.py": 2,
    })
    gate.generate(changed, output)
    captured = capsys.readouterr().out
    assert "new modules: 1: tests/unit/test_e.py" in captured
    assert "deleted modules: 1: tests/unit/test_d.py" in captured
    # The emitted allocation depends only on the costs input.
    clean = tmp_path / "clean.json"
    gate.generate(changed, clean)
    assert clean.read_bytes() == output.read_bytes()


def test_read_allocation_rejects_drift(tmp_path):
    costs = write_costs(tmp_path, {
        "tests/unit/test_m1.py": 100,
        "tests/unit/test_m2.py": 40,
        "tests/unit/test_m3.py": 35,
        "tests/unit/test_m4.py": 30,
        "tests/unit/test_m5.py": 25,
        "tests/unit/test_m6.py": 20,
    })
    output = tmp_path / "allocation.json"
    gate.generate(costs, output)
    record = json.loads(output.read_text())
    gate.read_allocation(output)

    moved = deepcopy(record)
    current = moved["allocation"]["tests/unit/test_m6.py"]
    moved["allocation"]["tests/unit/test_m6.py"] = "D" if current != "D" else "B"
    drift = tmp_path / "drift.json"
    drift.write_text(json.dumps(moved, sort_keys=True))
    with pytest.raises(ValueError, match="does not match recorded rule"):
        gate.read_allocation(drift)

    mislisted = deepcopy(record)
    mislisted["missing_timing"] = ["tests/unit/test_m1.py"]
    missing = tmp_path / "missing.json"
    missing.write_text(json.dumps(mislisted, sort_keys=True))
    with pytest.raises(ValueError, match="missing timing inventory inconsistent"):
        gate.read_allocation(missing)

    defaulted = deepcopy(record)
    defaulted["rule"]["default_cost"] = 0
    default = tmp_path / "default.json"
    default.write_text(json.dumps(defaulted, sort_keys=True))
    with pytest.raises(ValueError, match="default cost is not the largest observed"):
        gate.read_allocation(default)

    renamed = deepcopy(record)
    renamed["rule"]["name"] = "other"
    rule = tmp_path / "rule.json"
    rule.write_text(json.dumps(renamed, sort_keys=True))
    with pytest.raises(ValueError, match="unknown allocation rule"):
        gate.read_allocation(rule)

    bad_totals = deepcopy(record)
    bad_totals["shard_totals"]["A"] = 999.0
    totals = tmp_path / "totals.json"
    totals.write_text(json.dumps(bad_totals, sort_keys=True))
    with pytest.raises(ValueError, match="shard totals do not match recorded rule"):
        gate.read_allocation(totals)

    bool_totals = deepcopy(record)
    bool_totals["shard_totals"]["A"] = True
    btotals = tmp_path / "btotals.json"
    btotals.write_text(json.dumps(bool_totals, sort_keys=True))
    with pytest.raises(ValueError, match="shard totals do not match recorded rule"):
        gate.read_allocation(btotals)


def test_read_allocation_rejects_duplicate_json_keys(tmp_path):
    costs = write_costs(tmp_path, {
        "tests/unit/test_a.py": 10,
        "tests/unit/test_b.py": 5,
        "tests/unit/test_c.py": 1,
        "tests/unit/test_d.py": 1,
    })
    output = tmp_path / "allocation.json"
    gate.generate(costs, output)
    raw = output.read_text(encoding="utf-8")
    duplicated = raw.replace('"shard_totals": {', '"shard_totals": {}, "shard_totals": {', 1)
    dup_path = tmp_path / "dup.json"
    dup_path.write_text(duplicated, encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate key"):
        gate.read_allocation(dup_path)


def test_read_allocation_rejects_boolean_default_cost(tmp_path):
    costs = write_costs(tmp_path, {
        "tests/unit/test_a.py": 1,
        "tests/unit/test_b.py": 1,
        "tests/unit/test_c.py": 1,
        "tests/unit/test_d.py": 1,
    })
    output = tmp_path / "allocation.json"
    gate.generate(costs, output)
    record = json.loads(output.read_text(encoding="utf-8"))
    record["rule"]["default_cost"] = True
    bool_path = tmp_path / "bool_default.json"
    bool_path.write_text(json.dumps(record, sort_keys=True), encoding="utf-8")
    with pytest.raises(ValueError, match="default cost is not the largest observed"):
        gate.read_allocation(bool_path)


def test_recorder_does_not_mask_modifyitems_failure():
    from types import SimpleNamespace

    recorder = gate.Recorder("A")
    items = [SimpleNamespace(nodeid="tests/unit/test_unlisted_module.py::test_x")]
    config = SimpleNamespace(hook=SimpleNamespace(pytest_deselected=lambda items: None))
    with pytest.raises(ValueError, match="unknown test module"):
        recorder.pytest_collection_modifyitems(config, items)
    # Pytest still invokes pytest_collection_finish during teardown; it must
    # not raise "selection changed" and must leave finished=False.
    recorder.pytest_collection_finish(SimpleNamespace(items=items))
    assert recorder.finished is False


def test_obsolete_deleted_module_rejected_in_recorder_and_check_shards():
    from types import SimpleNamespace

    # Drop tests/integration/test_example.py (shard A still has scenario_execution).
    reduced_nodes = NODES[1:]
    recorder = gate.Recorder("A")
    items = [SimpleNamespace(nodeid=node) for node in reduced_nodes]
    config = SimpleNamespace(hook=SimpleNamespace(pytest_deselected=lambda items: None))
    with pytest.raises(ValueError, match="obsolete test module"):
        recorder.pytest_collection_modifyitems(config, items)
    recorder.pytest_collection_finish(SimpleNamespace(items=items))
    assert recorder.finished is False

    records = {shard: manifest(shard) for shard in gate.SHARDS}
    for shard, record in records.items():
        record["inventory"] = reduced_nodes.copy()
        record["selected"] = [n for n in reduced_nodes if partition(n) == shard]
        record["deselected"] = [n for n in reduced_nodes if partition(n) != shard]
        record["reports"] = [
            [n, phase, "passed", False] for n in record["selected"] for phase in PHASES
        ]
    with pytest.raises(ValueError, match="obsolete test module"):
        check_shards(records, IDENTITY)


def test_renamed_module_rejected_in_recorder():
    from types import SimpleNamespace

    renamed_nodes = [
        "tests/integration/test_renamed_example.py::test_one",
        *NODES[1:],
    ]
    recorder = gate.Recorder("A")
    items = [SimpleNamespace(nodeid=node) for node in renamed_nodes]
    config = SimpleNamespace(hook=SimpleNamespace(pytest_deselected=lambda items: None))
    with pytest.raises(ValueError, match="unknown test module"):
        recorder.pytest_collection_modifyitems(config, items)
    recorder.pytest_collection_finish(SimpleNamespace(items=items))
    assert recorder.finished is False


@pytest.mark.parametrize("field,bad_value,expected_match", [
    ("sort", "cost ascending", "unexpected allocation sort rule"),
    ("assign", "round-robin", "unexpected allocation assign rule"),
    ("missing_timing_policy", "estimates, not guaranteed duration bounds",
     "unexpected missing timing policy"),
    ("extra_key", "unexpected", "unexpected allocation rule fields"),
    ("sort", None, "unexpected allocation sort rule"),
])
def test_read_allocation_rejects_malformed_rule_metadata(
    tmp_path, field, bad_value, expected_match,
):
    costs = write_costs(tmp_path, {
        "tests/unit/test_a.py": 10,
        "tests/unit/test_b.py": 5,
        "tests/unit/test_c.py": 1,
        "tests/unit/test_d.py": 1,
    })
    output = tmp_path / "allocation.json"
    gate.generate(costs, output)
    record = json.loads(output.read_text(encoding="utf-8"))
    record["rule"][field] = bad_value
    bad_path = tmp_path / "bad_rule.json"
    bad_path.write_text(json.dumps(record, sort_keys=True), encoding="utf-8")
    with pytest.raises(ValueError, match=expected_match):
        gate.read_allocation(bad_path)


def test_read_allocation_rejects_missing_rule_field(tmp_path):
    costs = write_costs(tmp_path, {
        "tests/unit/test_a.py": 10,
        "tests/unit/test_b.py": 5,
        "tests/unit/test_c.py": 1,
        "tests/unit/test_d.py": 1,
    })
    output = tmp_path / "allocation.json"
    gate.generate(costs, output)
    record = json.loads(output.read_text(encoding="utf-8"))
    del record["rule"]["assign"]
    bad_path = tmp_path / "missing_rule_field.json"
    bad_path.write_text(json.dumps(record, sort_keys=True), encoding="utf-8")
    with pytest.raises(ValueError, match="unexpected allocation rule fields"):
        gate.read_allocation(bad_path)
