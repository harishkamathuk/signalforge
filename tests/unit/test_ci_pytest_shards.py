import json
from copy import deepcopy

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


@pytest.mark.parametrize(("path", "shard"), [
    ("tests/integration/test_example.py", "A"),
    (gate.HEAVY, "A"),
    (gate.RESEARCH + "test_sf308_is_economic_report.py", "B"),
    (gate.RESEARCH + "test_sf308_guarded_diagnostic.py", "B"),
    (gate.RESEARCH + "test_sf308_external_revision_authority.py", "C"),
    (gate.RESEARCH + "test_sf308_protected_v2_authority.py", "C"),
    (gate.RESEARCH + "test_sf308_protected_v2_custody.py", "C"),
    (gate.RESEARCH + "test_sf308_protected_v2_operator.py", "C"),
    (gate.RESEARCH + "test_sf308_science_v2.py", "C"),
    (gate.RESEARCH + "test_sf308_science_v2_custody.py", "C"),
    ("tests/integration/persistence/test_sf365_import.py", "B"),
    ("tests/integration/persistence/test_sf366_api.py", "B"),
    ("tests/integration/persistence/test_migrations.py", "B"),
    ("tests/integration/persistence/test_sf367_chart.py", "B"),
    ("tests/unit/research/test_sf296_prospective_guarded.py", "C"),
    ("tests/unit/explorer/test_artifact.py", "C"),
    ("tests/unit/research/test_sf308_v2_disclosure_e2e.py", "C"),
    (gate.RESEARCH + "test_sf308_is_disclosure_integration.py", "D"),
    ("tests/integration/persistence/test_other.py", "A"),
    ("tests/unit/research/test_new_module.py", "D"),
    ("tests/unit/test_other.py", "D"),
])
def test_four_shard_path_mapping(path, shard):
    assert partition(path + "::test_case[param]") == shard


def test_invalid_test_path_rejected():
    with pytest.raises(ValueError, match="unexpected test path"):
        partition("scripts/test_other.py::test_case")


def test_empty_shard_rejected():
    records = {shard: manifest(shard) for shard in gate.SHARDS}
    for record in records.values():
        record["inventory"].remove(NODES[-1])
        if record["shard"] != "D":
            record["deselected"].remove(NODES[-1])
    records["D"]["selected"] = []
    records["D"]["reports"] = []
    with pytest.raises(ValueError, match="incorrect selection"):
        check_shards(records, IDENTITY)
