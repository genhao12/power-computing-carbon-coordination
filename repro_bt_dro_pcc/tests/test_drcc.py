"""Wasserstein DR-CVaR and out-of-sample reliability tests (4 items)."""

import numpy as np

from bt_dro import config as C, model


def _cvar_upper(z: np.ndarray, eps: float) -> float:
    """Empirical CVaR of the upper tail at level eps (Rockafellar-Uryasev)."""
    z = np.sort(np.asarray(z))[::-1]
    k = max(1, int(np.ceil(eps * len(z))))
    return float(z[:k].mean())


def _pair_lhs(kind, idx, t, sol, ds, rho=C.RHO):
    a = sol.arrays
    if kind == "bal":
        m = idx
        dc = [d for d, dcs in enumerate(C.DCS) if dcs.mg == m]
        g = (sum(a["P_DC"][d, t] for d in dc)
             - (a["Pgen"][m, t] + a["Pdis"][m, t] + a["Pbuy"][m, t] + a["Pin"][m, t]
                - a["Pch"][m, t] - a["Psell"][m, t] - a["Pout"][m, t])
             - a["res_bal"][m, t])
        center = ds["load_nom"][m, t] - ds["ren_nom"][m, t]
        z = (ds["load_train"][:, m, t] - ds["load_nom"][m, t]) \
            + (ds["ren_train"][:, m, t] - ds["ren_nom"][m, t]) * (-1.0)
        ninf = max(ds["load_std"][m, t], ds["ren_std"][m, t])
        eps = C.EPS_BAL
    else:
        d = idx
        dests = model.allowed_destinations(d, sol.case.spatial)
        g = -a["nu"][d, dests, t].sum() - a["reserve"][d, t]
        center = float(ds["arr_int_nom"][d, t])
        z = ds["arr_int_train"][:, d, t] - ds["arr_int_nom"][d, t]
        ninf = ds["arr_int_std"][d, t]
        eps = C.EPS_SLA
    return float(g + center + _cvar_upper(z, eps) + rho * ninf / eps)


def test_drcc_satisfied(case6, ds):
    worst = -np.inf
    for (kind, idx, t) in case6.active_pairs:
        worst = max(worst, _pair_lhs(kind, idx, t, case6, ds))
    assert worst <= 1e-4
    assert len(case6.active_pairs) > 0


def test_deterministic_violates_more(sol1, case6, ds, servers):
    o_det = model.out_of_sample(sol1, ds, servers=servers)
    o_rob = model.out_of_sample(case6, ds, servers=servers)
    assert o_det["p_bal"] > o_rob["p_bal"]
    assert o_det["p_sla"] > o_rob["p_sla"]


def test_larger_rho_less_violation(ds, servers, quotas, active6):
    out = []
    for rho in (0.0, 0.20):
        m = model.FastModel(C.CASES[5], servers, ds, quotas, rho=rho,
                            active_pairs=active6)
        s = m.solve()
        out.append(model.out_of_sample(s, ds, n_samples=100, servers=servers))
    assert out[1]["p_bal"] <= out[0]["p_bal"] + 1e-9
    assert out[1]["sla_penalty"] <= out[0]["sla_penalty"] + 1e-6


def test_oos_metrics_well_formed(sol1, ds):
    o = model.out_of_sample(sol1, ds, n_samples=50)
    for key in ("p_bal", "p_sla", "p_joint"):
        assert 0.0 <= o[key] <= 1.0
    assert o["max_bal_violation"] >= 0.0
    assert o["n_test"] == 50
