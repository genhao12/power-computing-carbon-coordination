"""Controlled IEEE-14 AC execution gate. No solver license or archived runs needed."""
from dataclasses import replace

import numpy as np
import pytest

from v70_lcc_v4.ac_feedback import _prepare_loads, ac_audit
from v70_lcc_v4.ac_recovery import FixedInjectionAC
from v70_lcc_v4.controlled import Case, make_case
from v70_lcc_v4.verify_generation import limits, verify_day


@pytest.fixture
def hour():
    # Controlled regular NoPrice slot 3. P, voltage and thermal limits pass
    # but conventional power flow leaves a negative Q at the reference bus.
    cfg, sc = make_case("main", Case("regular"))
    sc = replace(sc, slots=1, base_load_mw=sc.base_load_mw[3:4].copy(),
                 base_q_mvar=sc.base_q_mvar[3:4].copy())
    ren = np.array([95.83097515531088, 36.541007407460576, 0., 0.])
    load = np.array([15.84, 3.375, 0., 4.225985544954945, 11.326722756606529])
    raw = ac_audit(cfg, sc, 0, [93., 0., 0., 3.0498577580631974, 0.], ren, load)
    assert not raw["has_violation"] and raw["qg"][0] < -10
    slot = dict(slot=0, dc_load_mw=load.sum(), curtail_mwh=0,
                **{f"pg_{i+1}_mw": v for i, v in enumerate(raw["pg"])},
                **{f"ren_{i+1}_mw": v for i, v in enumerate(ren)},
                **{f"ac_{k}_after": raw[k] for k in ("min_vm", "max_vm", "max_loading")})
    dispatch = dict(slot=0, **{f"site_{i+1}_net_mw": v for i, v in enumerate(load)})
    reference = dict(group="main", case="regular", treatment="NoPrice", eligible=True,
                     curtailment_mwh=0., dc_energy_mwh=load.sum(),
                     total_cost_cny=500., generation_cost_cny=100.)
    return (cfg, sc, reference, [slot], [dispatch]), raw, ren, load


def test_recover_and_replay_slack_q(hour):
    args, raw, ren, load = hour
    status, [item] = verify_day(*args)
    assert status["eligible"] and item["recovered"] and item["changed"]
    assert status["bounds_violated_slots"] == 0
    assert status["q_bounds_violated_slots"] == 1
    assert status["q_excess_mvar"] <= 1e-6
    assert item["raw_q_excess_mvar"] == pytest.approx(-raw["qg"][0])
    pg = np.array([item[f"new_pg_{i}_mw"] for i in range(1, 6)])
    qg = np.array([item[f"qg_{i}_mvar"] for i in range(1, 6)])
    voltage = np.array([item[f"vset_{i}_pu"] for i in range(1, 6)])
    cfg, sc = args[:2]
    replay = ac_audit(cfg, sc, 0, pg, ren, load, vset=voltage, violation_tol=1e-9)
    assert replay["converged"] and not replay["has_violation"]
    np.testing.assert_allclose(replay["qg"], qg, atol=1e-7)
    np.testing.assert_allclose(replay["pg"], pg, atol=1e-7)
    assert np.all(qg >= sc.net.gen[:, 4] - 1e-6)
    assert np.all(qg <= sc.net.gen[:, 3] + 1e-6)
    assert abs((pg.sum() + ren.sum()) - (sc.base_load_mw.sum() + load.sum() +
                                          replay["total_loss_mw"])) <= 1e-5
    assert status["emissions_t"] == pytest.approx(pg @ cfg["generation"]["emission_factor_t_per_mwh"])
    assert status["total_cost_cny"] == pytest.approx(400 + item["generation_cost_cny"])


def test_local_search_failure_keeps_row_and_excludes_day(hour, monkeypatch):
    args = hour[0]
    monkeypatch.setattr(FixedInjectionAC, "solve", lambda self: None)
    status, [item] = verify_day(*args)
    assert not status["eligible"] and status["unresolved_slots"] == 1
    assert not item["recovered"] and "reactive_bounds" in item["reason"]
    assert "no_verified_local_recovery" in status["reason"]
    assert "emissions_t" not in status and "dc_carbon_t" not in item


def test_numerical_recovery_failure_does_not_remove_day(hour, monkeypatch):
    def fail(self):
        raise np.linalg.LinAlgError("singular")
    monkeypatch.setattr(FixedInjectionAC, "solve", fail)
    status, [item] = verify_day(*hour[0])
    assert not status["eligible"] and not item["recovered"]
    assert "numerical_LinAlgError" in item["reason"]


def test_unreproducible_source_cannot_pass(hour):
    args = hour[0]
    args[3][0]["ac_min_vm_after"] = 0.2
    status, [item] = verify_day(*args)
    assert not status["eligible"] and not item["recovered"]
    assert "unmatched_original_pf" in item["reason"]


def test_acceptance_gate_checks_both_line_ends_and_ramp(hour):
    args, raw, ren, load = hour
    net = args[1].net
    pd, qd = _prepare_loads(args[1], 0, load, ren)
    prev = raw["pg"].copy()
    prev[1] += net.ramp[1] + 1
    raw["branch_s_to_mva"][0] = net.rate[0] + 1
    values, faults = limits(net, raw, net.vset, pd, qd, prev)
    assert {"thermal", "reactive_bounds", "adjacent_ramp"}.issubset(faults)
    assert values["ramp_excess_mw"] == pytest.approx(1)
    assert values["loading_to"] > 1


def test_projection_derivatives_and_service_gate_independence(hour):
    args, raw, ren, load = hour
    net = args[1].net
    pd, qd = _prepare_loads(args[1], 0, load, ren)
    problem = FixedInjectionAC(net, pd, qd, raw, net.pmin, net.pmax)
    x = problem.x0
    direction = np.linspace(-1., 1., x.size)
    plus = problem.evaluate(x + 1e-6 * direction)
    minus = problem.evaluate(x - 1e-6 * direction)
    center = problem.evaluate(x)
    for i in (0, 2, 4):
        diff = (plus[i] - minus[i]) / 2e-6
        np.testing.assert_allclose(diff, center[i+1] @ direction, atol=1e-6)
    args[2]["eligible"] = "False"
    status, [item] = verify_day(*args)
    assert item["recovered"] and not status["eligible"]
