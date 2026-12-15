"""Miniature Gurobi probes for the isolated M3 service counterfactual."""
from dataclasses import replace

import gurobipy as gp
import numpy as np
import pytest

from v70_lcc_v4 import model
from v70_lcc_v4.controlled import Case, make_case
from v70_lcc_v4.service_sensitivity import delay_remote_start, experiments, model_hook, pairs


@pytest.mark.parametrize("mode", ["da", "id"])
def test_one_slot_transfer_keeps_the_energy_and_cost(mode):
    cfg, sc = make_case("main", Case("regular"))
    j = replace(sc.tasks[0], origin_site=0, origin_bus=sc.sites[0]["bus"],
                arrival=0, deadline=1, energy_mwh=0.1, data_gb=1., migratable=True)
    sc.tasks = [j]
    inp = model.SolveInputs(mode=mode, controls=model.DispatchControls(),
                            task_remaining={j.task_id: j.energy_mwh}, horizon=[0, 1],
                            capacity=np.full((sc.n_sites, 2), 1000.), threads=1, time_limit=4)

    def force_migration(m, fields):
        assert fields["batt_ch"][0, 0] is not None
        assert fields["ice_soc"][0, 2] is not None
        assert delay_remote_start(m, fields) == sc.n_sites - 1
        m.addConstr(fields["task_site_vars"][j.task_id][1] == 1)

    with model_hook(force_migration):
        result = model.solve_horizon(cfg, sc, inp)
    assert model.gp is gp
    assert result.feasible
    assert result.task_site[j.task_id] == 1
    np.testing.assert_allclose(result.task_energy[j.task_id][1], [0, 0.1], atol=1e-10)
    idle = sc.sites[1]["p_idle_kw_per_server"] / 1000 * result.server_count[1]
    extra = result.it_load_mw[1] - idle - sc.interactive_mwh[1, :2]
    np.testing.assert_allclose(extra, [cfg["workload"]["migration_energy_mwh_per_gb"], .1], atol=1e-9)
    assert result.terms["migration_cost_cny"] == pytest.approx(cfg["workload"]["migration_cost_cny_per_gb"])


def test_hook_restores_after_exceptions():
    with pytest.raises(RuntimeError, match="nest"):
        with model_hook(delay_remote_start), model_hook(delay_remote_start):
            pass
    assert model.gp is gp


def test_exact_grid_and_no_deltas_on_ineligible_cases():
    grid = list(experiments())
    assert len(grid) == 20
    assert sum(j[4] for j in grid) == 8
    assert {(j[1].name, j[2]) for j in grid if not j[3] and not j[4]} == {
        ("p80_l100", "S2"), ("p80_l80", "S2")}
    rows = [dict(group=g, case=c.name, treatment=m, delay_slots=d,
                 eligible=d == 0, reason="failed" if d else "", input_hash=c.name)
            for g, c, m, d, _, _ in grid]
    reports = pairs(rows)
    assert len(reports) == 10
    assert all(not r["paired"] and r["delta_curtailment_mwh"] is None for r in reports)
    rows[-1]["input_hash"] = "changed"
    with pytest.raises(ValueError, match="unmatched service inputs"):
        pairs(rows)


def test_space_only_fixed_task_cannot_move_if_it_starts_at_release():
    cfg, sc = make_case("main", Case("regular"))
    job = replace(sc.tasks[0], origin_site=0, origin_bus=sc.sites[0]["bus"],
                  arrival=0, deadline=1, energy_mwh=.1, data_gb=1., migratable=True)
    sc.tasks = [job]
    ctrl = model.DispatchControls(fixed_time={job.task_id: np.array([.05, .05])})
    inp = model.SolveInputs(mode="id", horizon=[0, 1], controls=ctrl,
                            capacity=np.full((sc.n_sites, 2), 1000.),
                            task_remaining={job.task_id: .1}, threads=1, time_limit=4)
    with model_hook(delay_remote_start):
        result = model.solve_horizon(cfg, sc, inp)
    assert result.feasible and result.task_site[job.task_id] == 0
    np.testing.assert_allclose(result.task_energy[job.task_id][0], [.05, .05], atol=1e-10)
    assert result.terms["migration_cost_cny"] == 0
