"""Batch execution of the eight cases + metric extraction (Tab. 6 / Tab. 7)."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import complementarity as comp_mod
from . import config as C, profiles, twostage
from .ieee14 import DcNetwork

ROOT = Path(__file__).resolve().parents[2]
TABLES = ROOT / "results" / "tables"
RUNS = ROOT / "results" / "runs"


@dataclass
class CaseMetrics:
    case: int
    operating_cost: float
    purchased_cost: float
    maintenance_cost: float
    startstop_cost: float
    carbon_cost: float
    carbon_responsibility: float
    curtailment_rate: float          # system-wide (grid + behind-the-meter PV)
    curtailment_grid: float          # grid units only (literal reading)
    complementarity: float
    # extras for the report
    energy_purchased: float = 0.0
    energy_it: float = 0.0
    avg_intensity: float = 0.0
    peak_idc_load: float = 0.0
    servers_mean: float = 0.0
    servers_peak: float = 0.0
    cef_error: float = 0.0
    iterations: int = 0
    converged: bool = False
    residual: float = 0.0
    cost_spread: float = 0.0         # max-min operating cost over the iteration cycle
    runtime: float = 0.0


def renewable_curtailment(grid, idc, scope: str = "system") -> float:
    """Rate of unused renewable generation.

    Counted over every renewable source on the IEEE 14-bus system: the 20 MW PV
    station, the 15 MW wind farm *and* the behind-the-meter PV of the five
    IDCs.  Restricting it to the two grid units alone would ignore ~7.5 MW of
    installed PV that the model can also spill (see docs/02_assumptions.md).
    """
    ren = [2, 4]                       # index of PV and wind in sorted(_GENS)
    if scope == "grid":
        avail = grid.avail[:, ren].sum()
        used = grid.gen[:, ren].sum()
    else:
        avail = grid.avail[:, ren].sum() + idc.p_pv.sum()
        used = grid.gen[:, ren].sum() + (idc.p_pv - idc.p_pv_curt).sum()
    if avail <= 0:
        return 0.0
    return float((avail - used) / avail * 100.0)


def evaluate(net, case_id: int, *, x, y, pv_avail, exogenous,
             verbose: bool = False) -> tuple[CaseMetrics, twostage.TwoStageResult]:
    t0 = time.perf_counter()
    case = C.CASES[case_id]
    res = twostage.run(net, case, exogenous=exogenous, x=x, y=y,
                       pv_avail=pv_avail, verbose=verbose)
    idc, grid = res.idc, res.grid
    resp = float((idc.p_grid * grid.idc_intensity()).sum())
    carbon_cost = C.CARBON_PRICE * resp
    purchase = idc.c_grid
    operating = purchase + idc.c_main + idc.c_startstop + carbon_cost
    sig = comp_mod.daily_metric(grid.gen, C.GENERATORS[8]["cap"],
                               C.GENERATORS[3]["cap"])["sigma"]
    m = CaseMetrics(
        case=case_id,
        operating_cost=operating,
        purchased_cost=purchase,
        maintenance_cost=idc.c_main,
        startstop_cost=idc.c_startstop,
        carbon_cost=carbon_cost,
        carbon_responsibility=resp,
        curtailment_rate=renewable_curtailment(grid, idc, "system"),
        curtailment_grid=renewable_curtailment(grid, idc, "grid"),
        complementarity=sig,
        energy_purchased=float(idc.p_grid.sum()),
        energy_it=float(idc.p_dc.sum()),
        avg_intensity=float(resp / idc.p_grid.sum()) if idc.p_grid.sum() > 0 else 0.0,
        peak_idc_load=float((idc.p_dc + idc.p_ac + idc.p_char - idc.p_disc).sum(1).max()),
        servers_mean=float(idc.n_srv.sum(1).mean()),
        servers_peak=float(idc.n_srv.sum(1).max()),
        cef_error=float(grid.conservation_error),
        iterations=res.iterations,
        converged=res.converged,
        residual=res.residual,
        cost_spread=(max(h["cost"] for h in res.history)
                     - min(h["cost"] for h in res.history)) if len(res.history) > 1 else 0.0,
        runtime=time.perf_counter() - t0,
    )
    return m, res


def run_all(*, save: bool = True, verbose: bool = False) -> dict:
    x, y = profiles.arrivals()
    pv = profiles.idc_pv_availability()
    exo = profiles.bus_demand_mw()
    net = DcNetwork.build()

    metrics: dict[int, CaseMetrics] = {}
    details: dict[int, twostage.TwoStageResult] = {}
    for cid in sorted(C.CASES):
        if verbose:
            print(f"  running Case {cid} ...", flush=True)
        m, res = evaluate(net, cid, x=x, y=y, pv_avail=pv, exogenous=exo,
                          verbose=False)
        metrics[cid] = m
        details[cid] = res
        if verbose:
            print(f"    cost={m.operating_cost:,.2f}  carbon={m.carbon_responsibility:.3f} "
                  f"t  curt={m.curtailment_rate:.3f} %  comp={m.complementarity:.4f} "
                  f"({m.runtime:.1f}s)")

    if save:
        TABLES.mkdir(parents=True, exist_ok=True)
        RUNS.mkdir(parents=True, exist_ok=True)
        rows = [asdict(m) for m in metrics.values()]
        pd.DataFrame(rows).to_csv(TABLES / "reproduced_cases.csv", index=False)
        payload = {str(cid): dict(metrics=asdict(m), history=details[cid].history)
                   for cid, m in metrics.items()}
        (RUNS / "cases.json").write_text(json.dumps(payload, indent=1),
                                         encoding="utf-8")
        np.savez_compressed(
            RUNS / "case_arrays.npz",
            **{f"gen_{cid}": details[cid].grid.gen for cid in details},
            **{f"flow_{cid}": details[cid].grid.flow for cid in details},
            **{f"e_{cid}": details[cid].grid.e_bus for cid in details},
            **{f"curt_{cid}": details[cid].grid.curtailed for cid in details},
            **{f"avail_{cid}": details[cid].grid.avail for cid in details},
            **{f"load_{cid}": details[cid].grid.load for cid in details},
            **{f"p_grid_{cid}": details[cid].idc.p_grid for cid in details},
            **{f"p_dc_{cid}": details[cid].idc.p_dc for cid in details},
            **{f"p_ac_{cid}": details[cid].idc.p_ac for cid in details},
            **{f"p_char_{cid}": details[cid].idc.p_char for cid in details},
            **{f"p_disc_{cid}": details[cid].idc.p_disc for cid in details},
            **{f"p_pv_{cid}": details[cid].idc.p_pv for cid in details},
            **{f"p_pv_curt_{cid}": details[cid].idc.p_pv_curt for cid in details},
            **{f"r_ac_{cid}": details[cid].idc.r_ac for cid in details},
            **{f"r_make_{cid}": details[cid].idc.r_make for cid in details},
            **{f"r_melt_{cid}": details[cid].idc.r_melt for cid in details},
            **{f"n_srv_{cid}": details[cid].idc.n_srv for cid in details},
            **{f"u_in_{cid}": details[cid].idc.u_in for cid in details},
            **{f"u_out_{cid}": details[cid].idc.u_out for cid in details},
            **{f"w_out_{cid}": details[cid].idc.w_out for cid in details},
            **{f"z_p_{cid}": details[cid].idc.z_p for cid in details},
        )
    return dict(metrics=metrics, details=details)


def comparison_table(metrics: dict[int, CaseMetrics]) -> pd.DataFrame:
    """Reproduced vs. published values, with the deviation in percent."""
    rows = []
    for cid, m in metrics.items():
        p6 = C.PAPER_TABLE6[cid]
        p7 = C.PAPER_TABLE7[cid]
        rows.append(dict(
            case=cid,
            cost_repro=m.operating_cost, cost_paper=p6[0],
            cost_err=100 * (m.operating_cost - p6[0]) / p6[0],
            purch_repro=m.purchased_cost, purch_paper=p6[1],
            purch_err=100 * (m.purchased_cost - p6[1]) / p6[1],
            main_repro=m.maintenance_cost, main_paper=p6[2],
            main_err=100 * (m.maintenance_cost - p6[2]) / p6[2],
            ss_repro=m.startstop_cost, ss_paper=p6[3],
            ss_err=100 * (m.startstop_cost - p6[3]) / p6[3],
            carb_repro=m.carbon_cost, carb_paper=p6[4],
            carb_err=100 * (m.carbon_cost - p6[4]) / p6[4],
            curt_repro=m.curtailment_rate, curt_paper=p7[0],
            curt_grid_repro=m.curtailment_grid,
            resp_repro=m.carbon_responsibility, resp_paper=p7[1],
            resp_err=100 * (m.carbon_responsibility - p7[1]) / p7[1],
            comp_repro=m.complementarity, comp_paper=p7[2],
        ))
    return pd.DataFrame(rows)
