"""Master experiment driver: reproduces all seven cases and the paper figures.

Usage
-----
    python -m bt_dro.run_all --stage all
    python -m bt_dro.run_all --stage cases
    python -m bt_dro.run_all --stage figures

Artifacts are written to ``repro_bt_dro_pcc/results``.
"""

from __future__ import annotations

import argparse
import json
import pickle
import time
from pathlib import Path

import numpy as np

from . import config as C
from . import data, model, sac, settlement, admm

RESULTS = C.PKG_DIR.parent / "results"
RESULTS.mkdir(parents=True, exist_ok=True)


def _slim(sol) -> dict:
    """Compact export of one solution for the figure module."""
    a = sol.arrays
    q_by_src = {}
    for (d, dd, t, tau), v in a["q"].items():
        q_by_src[(d, t)] = q_by_src.get((d, t), 0.0) + v
    return dict(
        objective=sol.objective,
        costs=sol.costs,
        metrics={k: v for k, v in sol.metrics.items() if k != "admm"},
        oos=getattr(sol, "oos", None),
        prices=(sol.prices.tolist() if sol.prices is not None else None),
        P_DC=a["P_DC"].tolist(),
        Wproc=a["Wproc"].tolist(),
        wdrop_int=a["wdrop_int"].tolist(),
        wdrop_bat=a["wdrop_bat"].tolist(),
        reserve=a["reserve"].tolist(),
        Pgen=a["Pgen"].tolist(),
        Pren=a["Pren"].tolist(),
        Pbuy=a["Pbuy"].tolist(),
        Psell=a["Psell"].tolist(),
        Pdis=a["Pdis"].tolist(),
        Pch=a["Pch"].tolist(),
        SOC=a["SOC"].tolist(),
        B_CER=a["B_CER"].tolist(),
        B_TGC=a["B_TGC"].tolist(),
        nu=a["nu"].tolist(),
        q_src={f"{d},{t}": v for (d, t), v in q_by_src.items()},
        res_bal=a["res_bal"].tolist(),
    )


def main(stage: str = "all"):
    t_start = time.time()
    ds = data.build_dataset(force=False)
    servers_fixed = model.fixed_servers()
    print(f"dataset ready ({time.time() - t_start:.1f}s); "
          f"fixed servers {[int(v[0]) for v in servers_fixed.values()]}")

    # ---- carbon quotas from the Case-1 baseline --------------------------
    case1 = C.CASES[0]
    sol1 = model.FastModel(case1, servers_fixed, ds, quotas=None).solve()
    em1 = np.array(sol1.metrics["emissions_mg"])
    quotas = C.CARBON_QUOTA_FRAC * em1
    print("Case 1:", round(sol1.objective, 2), "CNY, emissions", round(em1.sum(), 2),
          "t; quotas", quotas.round(2))

    results = dict(meta=dict(paper=C.PAPER, seeds=dict(data=C.SEED_DATA, sac=C.SEED_SAC)),
                   quotas=quotas.tolist(), emissions_case1=em1.tolist())

    # ---- seven cases (Case 7 uses the SAC provisioning below) ------------
    sols, records = {}, []
    for case in C.CASES[:6]:
        t0 = time.time()
        if case.uncertainty == "det":
            sol = model.FastModel(case, servers_fixed, ds,
                                  quotas if case.carbon else None).solve()
        else:
            active = model.screening_pairs(
                case, servers_fixed, ds, quotas if case.carbon else None, C.RHO,
                verbose=False)
            sol = model.FastModel(case, servers_fixed, ds,
                                  quotas if case.carbon else None, rho=C.RHO,
                                  active_pairs=active).solve()
        oos = model.out_of_sample(sol, ds, servers=servers_fixed)
        sol.oos = oos
        sols[case.idx] = (sol, oos)
        rec = dict(case=case.label, idx=case.idx, wall=time.time() - t0,
                   objective=sol.objective, costs=sol.costs, metrics=sol.metrics,
                   oos=oos)
        records.append(rec)
        print(f"{case.label}: obj={sol.objective:.1f}  econ={sol.costs['econ']:.1f}  "
              f"carbon={sol.costs['carbon_proc']:.1f}  em={sol.metrics['emissions']:.1f} t  "
              f"OOS p_bal={oos['p_bal']:.3f} p_sla={oos['p_sla']:.3f}  "
              f"pen={oos['sla_penalty']:.0f}  ({time.time() - t0:.1f}s)")

    results["cases"] = records
    results["solutions"] = {C.CASES[c.idx - 1].label: _slim(sols[c.idx][0]) for c in C.CASES[:6]}

    # ---- SAC provisioning (Case 7) --------------------------------------
    if stage in ("all", "sac", "cases"):
        t0 = time.time()
        print("training SAC ...")
        raw = data.simulate_days(C.SAC_TRAIN_DAYS, C.SEED_SAC + 1)
        days = [{k: v[i] for k, v in raw.items()} for i in range(C.SAC_TRAIN_DAYS)]
        agent, curve = sac.train_sac(days, ds, episodes=C.SAC_EPISODES, verbose=True)
        sched = sac.rollout_policy(agent, ds)
        # safe projection of the learned schedule: never go below the capacity
        # that the Case-6 DRCC plan actually needs in each block (prevents the
        # block-model policy from violating the fast-timescale service reserve)
        a6 = sols[6][0].arrays
        need = np.zeros((len(C.DCS), C.SLOW_BLOCKS))
        for d, dc in enumerate(C.DCS):
            req = a6["Wproc"][d] / (3600.0 * C.DT * C.SERVER_MU)
            for h in range(C.SLOW_BLOCKS):
                need[d, h] = req[h * C.BLOCK_LEN:(h + 1) * C.BLOCK_LEN].max()
        sched = np.maximum(sched, np.ceil(need * (1.0 + C.SAC_SAFE_MARGIN)).astype(int))
        results["sac_projection"] = dict(
            need=need.round(2).tolist(),
            raw_schedule=sac.rollout_policy(agent, ds).tolist(),
        )
        servers_sac = {d: np.repeat(sched[d], C.BLOCK_LEN) for d in range(len(C.DCS))}
        case7 = C.CASES[6]
        active7 = model.screening_pairs(case7, servers_sac, ds, quotas, C.RHO)
        sol7 = model.FastModel(case7, servers_sac, ds, quotas, rho=C.RHO,
                               active_pairs=active7).solve()
        oos7 = model.out_of_sample(sol7, ds, servers=servers_sac)
        sol7.oos = oos7
        sols[7] = (sol7, oos7)
        results["cases"].append(dict(case=case7.label, idx=7, wall=time.time() - t0,
                                     objective=sol7.objective, costs=sol7.costs,
                                     metrics=sol7.metrics, oos=oos7))
        results["solutions"]["Case 7"] = _slim(sol7)
        results["sac"] = dict(
            schedule=sched.tolist(),
            servers={C.DCS[d].name: servers_sac[d].tolist() for d in range(len(C.DCS))},
            curve=curve,
            idle_fixed=sac.idle_it_energy(servers_fixed),
            idle_sac=float(np.sum(C.SERVER_P_IDLE * np.array([servers_sac[d].sum()
                                                              for d in range(len(C.DCS))])) * C.DT),
            reduce_pct=100.0 * (1.0 - float(np.sum(
                C.SERVER_P_IDLE * np.array([servers_sac[d].sum() for d in range(len(C.DCS))])))
                / sac.idle_it_energy(servers_fixed)),
            fixed_servers={C.DCS[d].name: int(servers_fixed[d][0]) for d in range(len(C.DCS))},
            sac_servers={C.DCS[d].name: int(servers_sac[d][0]) for d in range(len(C.DCS))},
        )
        print(f"Case 7: obj={sol7.objective:.1f}  idle reduction "
              f"{results['sac']['reduce_pct']:.2f}%  ({time.time() - t0:.1f}s)")

    # ---- Shapley coalition settlement (Case 6 basis) ---------------------
    if stage in ("all", "shapley", "cases"):
        t0 = time.time()
        print("coalition costs / Shapley ...")
        active6 = sols[6][0].active_pairs
        costs = settlement.all_coalition_costs(C.CASES[5], servers_fixed, ds, quotas,
                                               active6, C.RHO, verbose=False)
        savings = settlement.coalition_savings(costs)
        phi = settlement.shapley_values(savings)
        table = settlement.allocation_table(costs, phi)
        results["shapley"] = dict(
            costs={",".join(map(str, sorted(k))): v for k, v in costs.items()},
            savings={",".join(map(str, sorted(k))): v for k, v in savings.items()},
            phi={C.MGS[m].name: phi[m] for m in phi},
            table=table,
            coalition_saving=float(savings[frozenset(range(len(C.MGS)))]),
        )
        print("  Shapley savings:", {C.MGS[m].name: round(phi[m], 1) for m in phi},
              f"({time.time() - t0:.1f}s)")

    # ---- ADMM diagnostics on Case 6 -------------------------------------
    if stage in ("all", "admm", "cases"):
        print("ADMM (warm start at the centralised optimum, Case 6) ...")
        t0 = time.time()
        sol_admm, info = admm.solve_admm(C.CASES[5], servers_fixed, ds, quotas,
                                         sols[6][0].active_pairs, C.RHO,
                                         max_iter=C.ADMM_MAX_ITER, beta0=C.ADMM_BETA_DIAG,
                                         adapt=False, relax=1.0, verbose=False,
                                         warm=sols[6][0])
        gap = 100.0 * (sol_admm.objective - sols[6][0].objective) / abs(sols[6][0].objective)
        results["admm"] = dict(iterations=info["iterations"], converged=info["converged"],
                               r_pri=info["r_pri"], r_dual=info["r_dual"],
                               beta=info["beta"], gap_pct=gap, warm_start=True,
                               history=info["history"],
                               admm_obj=sol_admm.objective,
                               central_obj=sols[6][0].objective,
                               wall=time.time() - t0,
                               note="diagnostic run; consensus residuals reported in docs/05")
        print(f"  ADMM iters={info['iterations']} conv={info['converged']} "
              f"r_pri={info['r_pri']:.2e} r_dual={info['r_dual']:.2e} "
              f"obj gap={gap:.2f}% ({time.time() - t0:.1f}s)")

    # ---- Wasserstein radius sweep (Fig. 13-14) --------------------------
    if stage in ("all", "rho", "cases"):
        print("rho sweep ...")
        sweep = []
        base_pairs = sols[6][0].active_pairs or set(model.FastModel(
            C.CASES[5], servers_fixed, ds, quotas, uncertainty="det").all_pairs())
        for rho in C.RHO_GRID:
            m = model.FastModel(C.CASES[5], servers_fixed, ds, quotas, rho=rho,
                                active_pairs=set(base_pairs))
            s = m.solve()
            o = model.out_of_sample(s, ds, servers=servers_fixed)
            sweep.append(dict(rho=rho, objective=s.objective, costs=s.costs,
                              metrics=s.metrics, oos=o))
            print(f"  rho={rho:.3f} obj={s.objective:.1f} p_bal={o['p_bal']:.3f} "
                  f"p_sla={o['p_sla']:.3f} pen={o['sla_penalty']:.0f}")
        results["rho_sweep"] = sweep

    with open(RESULTS / "results.pkl", "wb") as f:
        pickle.dump(results, f)
    with open(RESULTS / "results.json", "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in results.items() if k != "solutions"}, f,
                  ensure_ascii=False, indent=1, default=float)
    print(f"results written to {RESULTS} ({time.time() - t_start:.1f}s total)")
    return results


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="all",
                    choices=["all", "cases", "sac", "shapley", "admm", "rho", "figures"])
    args = ap.parse_args()
    if args.stage == "figures":
        from . import figures
        figures.make_all()
    else:
        main(args.stage)
