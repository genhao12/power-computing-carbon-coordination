"""Frontier accounting tests. No solver or production scenarios are invoked."""
import argparse
import csv
from types import SimpleNamespace

import numpy as np
import pytest

from v70_lcc_v4 import frontier_5dc as frontier


@pytest.mark.parametrize("value", [0, -1, "nan", "inf"])
def test_frontier_limit_rejects_invalid_values(value):
    with pytest.raises(argparse.ArgumentTypeError):
        frontier.positive_seconds(value)


@pytest.mark.parametrize("status,feasible,meaning", [
    ("INFEASIBLE", False, "proven_infeasible"),
    ("NO_SOLUTION_4", False, "no_incumbent_unknown"),
    ("NO_SOLUTION_9", False, "no_incumbent_unknown"),
    ("TIME_LIMIT", True, "incumbent"),
    ("OPTIMAL", True, "optimal"),
])
def test_frontier_keeps_unknown_separate(status, feasible, meaning):
    assert frontier.outcome(status, feasible) == meaning


@pytest.mark.parametrize("limit", [None, 89.5])
def test_frontier_refreshes_caps_and_counts(monkeypatch, tmp_path, limit):
    case = frontier.Case("mock")
    sc = SimpleNamespace(name=case.name, tasks=[], slots=1, dt=1,
                         base_load_forecast_mw=np.zeros((1, 1)))
    seen = []

    def mock_solver(cfg, scenario, inp):
        seen.append(inp)
        k = len(seen)
        raw = {2: "TIME_LIMIT", 5: "NO_SOLUTION_4", 6: "NO_SOLUTION_9",
               7: "INFEASIBLE"}.get(k, "OPTIMAL")
        obj = {2: 100.0, 3: 10.0}.get(k, 1.0)
        return SimpleNamespace(
            status=raw, feasible=k not in (5, 6, 7), objective=obj,
            terms={"lower_bound": obj - (1.0 if k == 2 else 0),
                   "mip_gap": 0.01 if k == 2 else 0},
            server_count=np.ones((1, 1)), curtail_mwh=np.ones(1),
            emissions_t=np.array([20.0 if k == 2 else 10.0]), runtime=1.2, gurobi_runtime=1.1,
        )

    monkeypatch.setattr(frontier, "DEST", tmp_path)
    monkeypatch.setattr(frontier, "SCENARIOS", [("mock", case)])
    monkeypatch.setattr(frontier, "make_case", lambda *_: ({"objective": {}}, sc))
    monkeypatch.setattr(frontier, "fixed_reference", lambda _: ({}, np.ones((1, 1))))
    monkeypatch.setattr(frontier, "fingerprint", lambda _: "abc")
    monkeypatch.setattr(frontier, "operating_cost", lambda *_: 100.0)
    monkeypatch.setattr(frontier, "solve_horizon", mock_solver)
    args = {} if limit is None else {"reference_limit": limit}
    result = frontier.scan(("mock", case), **args)
    assert [i.time_limit for i in seen] == [15, limit or 60, limit or 60] + [15] * 21
    assert seen[4].controls.da_cost_limit == pytest.approx(100.0001)
    assert seen[-1].controls.da_emission_limit == pytest.approx(20.00001)
    assert result["limited"] == 1 and result["feasible"] == 17
    assert result["references"]["least_cost"]["lower_bound"] == 99
    assert result["references"]["least_cost"]["upper_bound"] == 100
    assert result["references"]["least_cost"]["mipgap"] == 0.01
    with (tmp_path / "mock.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert rows[4]["upper_bound"] == "" and rows[4]["status"] == "NO_SOLUTION_4"
    assert rows[5]["outcome"] == "no_incumbent_unknown"
    assert rows[6]["outcome"] == "proven_infeasible"
    summary = frontier.acceptance([result])
    assert summary["coverage_complete"] and not summary["all_references_optimal"]
    assert summary["total"] == 24
    assert summary["probe_counts"]["by_outcome"] == {
        "optimal": 17, "proven_infeasible": 1, "no_incumbent_unknown": 2,
    }
    with pytest.raises(ValueError, match="scenario coverage"):
        frontier.acceptance([result, result])
    result["probe_counts"]["total"] -= 1
    with pytest.raises(ValueError, match="coverage"):
        frontier.acceptance([result])
