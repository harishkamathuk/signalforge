from copy import deepcopy

import pytest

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
