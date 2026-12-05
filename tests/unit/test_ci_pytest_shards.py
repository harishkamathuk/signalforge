import json
from copy import deepcopy

import coverage
import pytest

from scripts import ci_pytest_shards as gate
from scripts.ci_pytest_shards import PHASES, check_pair, partition

IDENTITY = {"sha": "test", "run": "1", "attempt": "1"}
NODES = [
    "tests/integration/test_example.py::test_one",
    "tests/unit/research/test_scenario_execution.py::test_two[case]",
    "tests/unit/test_new.py::test_three",
]


def manifest(shard):
    selected = [node for node in NODES if partition(node) == shard]
    return {
        "identity": IDENTITY.copy(),
        "shard": shard,
        "finished": True,
        "exit": 0,
        "inventory": NODES.copy(),
        "selected": selected,
        "deselected": [node for node in NODES if partition(node) != shard],
        "reports": [[node, phase, "passed", False] for node in selected for phase in PHASES],
    }


def test_partition_complete():
    assert check_pair({shard: manifest(shard) for shard in ("A", "B")}, IDENTITY) == 3


@pytest.mark.parametrize("defect", [
    "missing_shard", "stale", "wrong_shard", "inventory", "duplicate_inventory",
    "missing_test", "duplicate_report", "skip", "xfail", "fail", "cancelled",
    "extra_deselection", "extra_report", "wrong_order", "unfinished",
])
def test_gate_rejects_invalid_evidence(defect):
    records = {shard: manifest(shard) for shard in ("A", "B")}
    a = records["A"]
    if defect == "missing_shard":
        del records["B"]
    elif defect == "stale":
        a["identity"]["attempt"] = "0"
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
        check_pair(records, IDENTITY)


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
        ("A", [(-1, 1), (1, -1), (-1, 2), (2, 3), (3, -1)]),
        ("B", [(-1, 2), (2, 4), (4, -1)]),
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


@pytest.mark.parametrize("defect", ["missing_file", "corrupt_data", "line_only", "extra_shard"])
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
        (root / "sf315-1-1-C").mkdir()
    with pytest.raises(ValueError):
        gate.verify(root, output)
    assert not output.exists()
