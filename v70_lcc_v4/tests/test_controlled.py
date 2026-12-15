"""Regression tests for treatment isolation, job identities and feasible reference plans."""
from dataclasses import replace
from unittest.mock import patch

import numpy as np
import pytest

from v70_lcc_v4.controlled import (
    BASIC,
    Case,
    experiment_matrix,
    make_case,
    fingerprint,
    fixed_reference,
    treatment,
)
from v70_lcc_v4.model import DispatchControls, SolveInputs, solve_horizon
from v70_lcc_v4.scenario_public import _load_tasks
from v70_lcc_v4.frontier_5dc import mark_frontier
from v70_lcc_v4.analyze_controlled import decompose, describe, compare


@pytest.fixture
def base():
    return make_case("main", Case("regular"))


def test_public_origins_use_names_not_positions(tmp_path, base):
    names = ["DC-S", "DC-C", "DC-N"]
    sites = base[1].sites
    path = tmp_path / "jobs.csv"
    path.write_text(
        "task_id,origin_site,arrival_slot,deadline_slot,energy_mwh,data_gb\n"
        + "".join("%s,%s,1,3,2,1\n" % (s, s) for s in names)
    )
    for order in (sites, sites[::-1]):
        jobs = _load_tasks(path, sites=order)
        assert {t.task_id: t.origin_bus for t in jobs} == {"DC-N": 4, "DC-C": 9, "DC-S": 13}
        assert all(order[t.origin_site]["name"] == t.task_id for t in jobs)
    with pytest.raises(ValueError, match="unknown origin"):
        _load_tasks(path, sites=sites[:2])
    with pytest.raises(ValueError, match="duplicate site"):
        _load_tasks(path, sites=sites + [sites[0]])


def test_grid_only_pair(base):
    _, a = base
    _, b = make_case("main", Case("congested", stress=True))
    assert fingerprint(a, False) == fingerprint(b, False)
    assert fingerprint(a) != fingerprint(b)
    assert np.all(b.net.rate <= a.net.rate)
    assert len(a.tasks) == len(b.tasks) == 30
    assert sum(t.energy_mwh for t in b.tasks) == pytest.approx(356.4485)


def test_reference_never_loses_work_or_moves_past_deadline(base):
    _, sc = base
    profiles, cap = fixed_reference(sc)
    request = sc.interactive_mwh.copy()
    for job in sc.tasks:
        x = profiles[job.task_id]
        assert x.sum() == pytest.approx(job.energy_mwh)
        assert min(x) >= -1e-8
        assert not x[: job.arrival].any() and not x[job.deadline + 1 :].any()
        request[job.origin_site] += x
    for i, site in enumerate(sc.sites):
        assert np.all(request[i] <= cap[i] * site["p_load_kw_per_server"] / 1000 + 1e-7)
        assert cap[i].max() <= site["s_max"]
    assert np.all(np.ptp(cap.reshape(-1, 6), axis=1) == 0)
    sc.tasks = [replace(sc.tasks[0], energy_mwh=1e5)]
    assert fixed_reference(sc) is None


def test_treatment_isolation(base):
    cfg, sc = base
    ref = fixed_reference(sc)
    h = fingerprint(sc)
    with patch("v70_lcc_v4.controlled.run_arm") as run:
        for arm in BASIC + ("Cost100", "NoAC", "NoPrice", "Risk", "Uncapped"):
            treatment(cfg, sc, ref, arm)
            args, kw = run.call_args
            ctrl = kw["controls"]
            assert (ctrl.capacity is not None) == (arm in BASIC[:4])
            assert (ctrl.fixed_time is not None) == (arm in ("S0", "S2"))
            assert (ctrl.server_hours is None) == (arm in ("Cost100", "Uncapped"))
            assert kw["line_feedback"] == (arm != "NoAC")
            assert kw["risk_reserve"] == (arm == "Risk")
            assert kw["carbon_price_cny_per_t"] == (0 if arm == "NoPrice" else 150)
            assert any(t.migratable for t in args[1].tasks) == (arm not in ("S0", "S1"))
            assert [t.task_id for t in args[1].tasks] == [t.task_id for t in sc.tasks]
    assert fingerprint(sc) == h and cfg["objective"]["w_cost"] == 1e-6


def test_scans_are_nested_and_do_not_redraw_tasks():
    _, a = make_case("window", Case("x", delay=2, share=20))
    _, b = make_case("window", Case("y", delay=8, share=80))
    assert sum(t.migratable for t in a.tasks) == 6
    assert sum(t.migratable for t in b.tasks) == 24
    for x, y in zip(a.tasks, b.tasks):
        assert replace(x, deadline=y.deadline, migratable=y.migratable) == y
        assert x.deadline <= y.deadline
        assert not x.migratable or y.migratable
    _, high = make_case("line", Case("high", penetration=80, corridor=0.8))
    assert high.metadata["total_renewable_available_mwh"] == pytest.approx(
        high.base_load_mw.sum() * 0.8
    )


def test_full_matrix_has_unique_cells():
    rows = [(g, c.name, m) for g, c, arms in experiment_matrix() for m in arms]
    assert len(set(rows)) == len(rows)
    assert sum(g == "weather" and m == "S4" for g, c, m in rows) == 50


def test_integer_server_plan_and_cost_limit(base):
    cfg, sc = base
    profile, cap = fixed_reference(sc)
    ctrl = DispatchControls(capacity=cap.copy(), fixed_time=profile)
    inp = SolveInputs(
        mode="da",
        horizon=list(range(24)),
        controls=ctrl,
        task_remaining={t.task_id: t.energy_mwh for t in sc.tasks},
        use_forecast=True,
        threads=1,
        time_limit=10,
    )
    ctrl.capacity[0, 0] += 1
    with pytest.raises(ValueError, match="slow period"):
        solve_horizon(cfg, sc, inp)
    ctrl.capacity = cap
    ctrl.da_cost_limit = 0
    assert not solve_horizon(cfg, sc, inp).feasible


def test_frontier_excludes_failed_and_dominated():
    trials = [
        dict(label="flex", cost=c, emissions=e, curtailment=q, nondominated=False)
        for c, e, q in [(1, 2, 3), (2, 1, 3), (2, 2, 4), (None, None, None)]
    ]
    mark_frontier(trials)
    assert [bool(t["nondominated"]) for t in trials] == [True, True, False, False]


def test_additive_contributions_include_negative_interaction():
    parts = decompose([10, 9, 8, 8.5, 6])
    assert parts == dict(time=1, space=2, interaction=-1.5, servers=2.5, total=4)


def test_paired_statistics_use_fractional_tail_and_fixed_seed():
    x = list(range(50))
    stats = describe(x)
    assert stats["cvar95"] == pytest.approx((49 + 48 + 47 / 2) / 2.5)
    assert stats["increase"] == 49 and stats["tied"] == 1
    assert describe(x) == stats
    with pytest.raises(ValueError):
        describe([])


def test_comparisons_fail_closed():
    ok = {"eligible": "True", "input_hash": "left"}
    assert compare({"S0": ok}, "S0", "S4") is None
    assert compare({"S0": ok, "S4": {"eligible": "False"}}, "S0", "S4") is None
    with pytest.raises(ValueError, match="mismatched"):
        compare({"S0": ok, "S4": dict(ok, input_hash="right")}, "S0", "S4")


def test_old_shedding_checkpoints_must_be_solved_again(tmp_path, monkeypatch):
    from v70_lcc_v4 import run_controlled

    monkeypatch.setattr(run_controlled, "OUT", tmp_path)
    directory = tmp_path / "provenance"
    directory.mkdir()
    (directory / "fallback_revision.json").write_text('{"before":"original","after":"repaired"}')
    m = dict(
        protocol="original",
        status="executed",
        fallback_shed_batch_mwh=0.0,
        interactive_shed_mwh=0.0,
        total_cost_incl_sla_cny=10.0,
        total_cost_cny=10.0,
        sla_penalty_cny=0.0,
    )
    assert run_controlled.checkpoint_valid(m, "repaired")
    for name in ("fallback_shed_batch_mwh", "interactive_shed_mwh", "sla_penalty_cny"):
        assert not run_controlled.checkpoint_valid(dict(m, **{name: 1.0}), "repaired")
    assert not run_controlled.checkpoint_valid(m, "other")


def test_equivalent_forecast_and_execution_inputs_for_all_modes(base):
    cfg, sc = base
    ref = fixed_reference(sc)
    with patch("v70_lcc_v4.controlled.run_arm") as runner:
        treatment(cfg, sc, ref, "S2")
        _, with_space, _ = runner.call_args.args
        ctrl = runner.call_args.kwargs["controls"]
    result = solve_horizon(
        cfg,
        with_space,
        SolveInputs(
            mode="da",
            horizon=list(range(24)),
            use_forecast=True,
            controls=ctrl,
            task_remaining={j.task_id: j.energy_mwh for j in sc.tasks},
            time_limit=30,
            threads=1,
            mip_gap=1e-3,
        ),
    )
    assert result.feasible
    np.testing.assert_allclose(result.server_count, ref[1], atol=1e-5)
    overhead = 0.0
    for j in sc.tasks:
        a = result.task_energy[j.task_id]
        np.testing.assert_allclose(a.sum(axis=0), ref[0][j.task_id], atol=1e-5)
        if result.task_site[j.task_id] != j.origin_site:
            overhead += j.data_gb * cfg["workload"]["migration_energy_mwh_per_gb"]
    idle = sum(
        site["p_idle_kw_per_server"] / 1000.0 * result.server_count[s].sum()
        for s, site in enumerate(sc.sites)
    )
    assert result.it_load_mw.sum() == pytest.approx(
        idle + sc.interactive_mwh.sum() + sum(j.energy_mwh for j in sc.tasks) + overhead, abs=1e-4
    )


@pytest.mark.parametrize("deadline,expected", [(0, 0.0), (2, 1.0)])
def test_overlap_respects_deadlines_and_does_not_reuse_energy(deadline, expected):
    from v70_lcc_v4.temporal_match import maximize_overlap

    inputs = {
        "slots": 3,
        "tasks": [dict(task_id="job", arrival=0, deadline=deadline, origin_site=0, energy_mwh=1)],
        "sites": [dict(p_load_kw_per_server=1.0)],
        "capacity": [[1000] * 3],
        "interactive": [[0] * 3],
        "profile": {"job": [1, 0, 0]},
    }
    total, trace = maximize_overlap(inputs, [0, 1, 1])
    assert trace.sum() == pytest.approx(1.0)
    assert total == pytest.approx(expected)


def test_wait_screen_checks_all_eligible_arms_and_excludes_equal_spill():
    from v70_lcc_v4.analyze_controlled import service_screen

    fixed = dict(curtailment_mwh="2", p95_start_wait_h="0")
    shortlist = [
        fixed,
        dict(curtailment_mwh="1.5", p95_start_wait_h="1"),
        dict(curtailment_mwh="0.5", p95_start_wait_h="2.55"),
    ]
    assert service_screen(shortlist, fixed) == {
        "improved": 2,
        "improved_wait_0h": 0,
        "improved_wait_1h": 1,
        "improved_wait_2h": 1,
        "improved_wait_3h": 2,
    }
    assert service_screen([], fixed)["improved"] == 0


def test_roundoff_in_equal_minimum_curtailment_bounds():
    from v70_lcc_v4.frontier_5dc import potential_bounds

    same = dict(curtailment=119.86, bound=119.86 + 2e-12)
    assert potential_bounds(same, same) == {"lower_mwh": 0, "upper_mwh": 0}
    with pytest.raises(ValueError, match="dual bound"):
        potential_bounds(dict(same, bound=120.0), same)


def test_infeasibility_witness_only_counts_jobs_trapped_inside_interval():
    from v70_lcc_v4.analyze_controlled import capacity_witness

    tasks = [
        dict(task_id="a", origin_site=0, arrival=1, deadline=1, energy_mwh=2.0),
        dict(task_id="b", origin_site=0, arrival=0, deadline=2, energy_mwh=0.5),
    ]
    data = dict(
        slots=3,
        tasks=tasks,
        interactive=[[0, 0, 0]],
        sites=[dict(s_max=1000, p_load_kw_per_server=1.0, name="dc", bus=1)],
    )
    result = capacity_witness(data)
    assert result["deficit_mwh"] == 1 and result["task_ids"] == "a"
    tasks[0]["deadline"] = 2
    assert capacity_witness(data) is None


def test_negative_slack_is_rebalanced_not_zeroed(base):
    from v70_lcc_v4.verify_generation import rebalance, within

    cfg, sc = base
    pg = np.array([-1.0, 25.0, 20.0, 20.0, 20.0])
    assert not within(pg, sc.net)

    def audit(cfg, scenario, slot, guess, ren, sites, **kwargs):
        actual = guess.copy()
        actual[0] = pg.sum() - actual[1:].sum()
        return dict(pg=actual, converged=True, has_violation=False)

    with patch("v70_lcc_v4.verify_generation.ac_audit", side_effect=audit):
        repaired, _ = rebalance(cfg, sc, 0, pg, None, None)
        assert within(repaired["pg"], sc.net)
        assert repaired["pg"].sum() == pytest.approx(pg.sum())
        assert repaired["pg"][1:].sum() < pg[1:].sum()
        assert pg[0] == -1
    with patch("v70_lcc_v4.verify_generation.ac_audit", return_value={"converged": False}):
        assert rebalance(cfg, sc, 0, pg, None, None) == (None, None)
