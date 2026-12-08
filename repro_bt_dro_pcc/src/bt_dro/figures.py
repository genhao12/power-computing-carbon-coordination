"""All paper figures from the stored experiment results.

Each function corresponds to one figure of Song et al. (2026) as noted in the
docstring; ``make_all`` writes PNG (150 dpi) and PDF into ``results/figures``.
"""

from __future__ import annotations

import json
import pickle
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from . import config as C

RESULTS = C.PKG_DIR.parent / "results"
FIGS = RESULTS / "figures"
FIGS.mkdir(parents=True, exist_ok=True)


def _load() -> dict:
    with open(RESULTS / "results.pkl", "rb") as f:
        return pickle.load(f)


def _save(fig, name: str):
    fig.tight_layout()
    fig.savefig(FIGS / f"{name}.png", dpi=150, bbox_inches="tight")
    fig.savefig(FIGS / f"{name}.pdf", bbox_inches="tight")
    plt.close(fig)


def _cases(res):
    return sorted(res["cases"], key=lambda r: r["idx"])


# ---------------------------------------------------------------------------
# Fig. 4-6: daily operating cost, carbon emissions, SLA penalty
# ---------------------------------------------------------------------------
def fig_case_summary(res):
    cases = _cases(res)
    labels = [c["case"] for c in cases]
    econ = [c["costs"]["econ"] + (c["costs"]["carbon_proc"] if c["idx"] >= 4 else 0.0)
            for c in cases]
    emis = [c["metrics"]["emissions"] for c in cases]
    sla = [c["oos"]["sla_penalty"] if c.get("oos") else 0.0 for c in cases]
    x = np.arange(len(cases))
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.2))
    axes[0].bar(x, econ, color="#4C72B0")
    axes[0].set_ylabel("Daily operating cost (CNY)")
    axes[1].bar(x, emis, color="#55A868")
    axes[1].set_ylabel("Carbon emissions (tCO$_2$)")
    axes[2].bar(x, sla, color="#C44E52")
    axes[2].set_ylabel("Out-of-sample SLA penalty (CNY)")
    for ax in axes:
        ax.set_xticks(x)
        ax.set_xticklabels(labels, rotation=30, ha="right")
        ax.grid(axis="y", alpha=0.3)
    axes[0].set_title("(a) Daily operating cost")
    axes[1].set_title("(b) Carbon emissions")
    axes[2].set_title("(c) SLA penalty")
    _save(fig, "fig04_case_summary")


# ---------------------------------------------------------------------------
# Fig. 7: power balance of the cooperative case
# ---------------------------------------------------------------------------
def fig_power_balance(res):
    sol = res["solutions"]["Case 6"]
    T = C.HORIZON
    t = np.arange(T)
    gen = np.array(sol["Pgen"]).sum(axis=0)
    ren = np.array(sol["Pren"]).sum(axis=0)
    buy = np.array(sol["Pbuy"]).sum(axis=0)
    dis = np.array(sol["Pdis"]).sum(axis=0)
    ch = np.array(sol["Pch"]).sum(axis=0)
    sell = np.array(sol["Psell"]).sum(axis=0)
    load = np.array([sum(C.MGS[m].load_peak * C.MGS[m].load_profile[tt]
                         for m in range(len(C.MGS))) for tt in range(T)])
    dc = np.array(sol["P_DC"]).sum(axis=0)
    fig, ax = plt.subplots(figsize=(10, 4.6))
    ax.stackplot(t, gen, ren, buy, dis, labels=["Local generation", "Renewable",
                                                "Grid purchase", "Storage discharge"],
                 colors=["#4C72B0", "#55A868", "#C44E52", "#8172B2"], alpha=0.85)
    ax.plot(t, load + dc + ch + sell, color="k", lw=2, label="Demand + storage charge")
    ax.set_xlabel("Hour")
    ax.set_ylabel("Power (MW)")
    ax.set_title("Fig. 7  Power balance of the cooperative case (Case 6)")
    ax.legend(loc="upper left", fontsize=8, ncol=2)
    ax.grid(alpha=0.3)
    _save(fig, "fig07_power_balance")


# ---------------------------------------------------------------------------
# Fig. 8: spatial workload redistribution
# ---------------------------------------------------------------------------
def fig_spatial(res):
    fig, ax = plt.subplots(figsize=(8, 4.2))
    labels = [C.MGS[m].name for m in range(len(C.MGS))]
    for i, key in enumerate(["Case 1", "Case 3", "Case 6"]):
        sol = res["solutions"][key]
        nu = np.array(sol["nu"])            # d, dd, t
        share = []
        for m in range(len(C.MGS)):
            ids = [d for d, dc in enumerate(C.DCS) if dc.mg == m]
            share.append(nu[ids, :, :].sum())
        share = np.array(share)
        share = 100.0 * share / share.sum()
        ax.bar(np.arange(len(labels)) + (i - 1) * 0.26, share, width=0.24, label=key)
    ax.set_xticks(np.arange(len(labels)))
    ax.set_xticklabels(labels)
    ax.set_ylabel("Share of processed interactive workload (%)")
    ax.set_title("Fig. 8  Spatial redistribution across microgrids")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    _save(fig, "fig08_spatial")


# ---------------------------------------------------------------------------
# Fig. 9: temporal batch scheduling
# ---------------------------------------------------------------------------
def fig_temporal(res):
    sol = res["solutions"]["Case 6"]
    T = C.HORIZON
    arr = np.array(sol["Wproc"]).sum(axis=0)
    fig, ax = plt.subplots(figsize=(9, 4.2))
    ax.bar(np.arange(T), arr, color="#4C72B0", alpha=0.8, label="Processed workload")
    ax2 = ax.twinx()
    ax2.plot(np.arange(T), C.BUY_PRICE, color="#C44E52", marker="o", ms=3, label="Grid price")
    ax.set_xlabel("Hour")
    ax.set_ylabel("Processed workload (Mreq/h)")
    ax2.set_ylabel("Grid price (CNY/MWh)")
    ax.set_title("Fig. 9  Temporal flexibility against the tariff")
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=8)
    ax.grid(alpha=0.3)
    _save(fig, "fig09_temporal")


# ---------------------------------------------------------------------------
# Fig. 10: carbon flows
# ---------------------------------------------------------------------------
def fig_carbon(res):
    sol = res["solutions"]["Case 6"]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    em = np.array(res["solutions"]["Case 1"]["metrics"]["emissions_mg"])
    em6 = np.array(sol["metrics"]["emissions_mg"])
    x = np.arange(len(C.MGS))
    axes[0].bar(x - 0.2, em, width=0.38, label="Case 1", color="#C44E52")
    axes[0].bar(x + 0.2, em6, width=0.38, label="Case 6", color="#55A868")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels([mg.name for mg in C.MGS])
    axes[0].set_ylabel("Emissions (tCO$_2$)")
    axes[0].set_title("(a) Emissions by microgrid")
    axes[0].legend()
    axes[0].grid(axis="y", alpha=0.3)
    cer = np.array(sol["B_CER"]).sum(axis=1)
    tgc = np.array(sol["B_TGC"]).sum(axis=1)
    axes[1].bar(x - 0.2, cer, width=0.38, label="CER purchased", color="#4C72B0")
    axes[1].bar(x + 0.2, tgc, width=0.38, label="TGC purchased", color="#8172B2")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels([mg.name for mg in C.MGS])
    axes[1].set_ylabel("Entitlements")
    axes[1].set_title("(b) Carbon entitlements")
    axes[1].legend()
    axes[1].grid(axis="y", alpha=0.3)
    _save(fig, "fig10_carbon")


# ---------------------------------------------------------------------------
# Fig. 12: out-of-sample reliability
# ---------------------------------------------------------------------------
def fig_reliability(res):
    cases = {c["idx"]: c for c in res["cases"]}
    rows = [(i, cases[i]["oos"]) for i in (4, 5, 6) if i in cases and cases[i].get("oos")]
    labels = [C.CASES[i - 1].label for i, _ in rows]
    pb = [o["p_bal"] for _, o in rows]
    ps = [o["p_sla"] for _, o in rows]
    pj = [o["p_joint"] for _, o in rows]
    x = np.arange(len(rows))
    fig, ax = plt.subplots(figsize=(7, 4.2))
    ax.bar(x - 0.25, pb, width=0.24, label="Power balance", color="#4C72B0")
    ax.bar(x, ps, width=0.24, label="Interactive SLA", color="#C44E52")
    ax.bar(x + 0.25, pj, width=0.24, label="Joint (period)", color="#55A868")
    ax.axhline(C.EPS_BAL, ls="--", c="k", lw=1)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Out-of-sample violation probability")
    ax.set_title("Fig. 12  Reliability across uncertainty-handling cases")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    _save(fig, "fig12_reliability")


# ---------------------------------------------------------------------------
# Fig. 13-14: Wasserstein radius sweep
# ---------------------------------------------------------------------------
def fig_rho(res):
    sweep = res["rho_sweep"]
    rho = [s["rho"] for s in sweep]
    obj = [s["objective"] for s in sweep]
    pen = [s["oos"]["sla_penalty"] for s in sweep]
    pb = [s["oos"]["p_bal"] for s in sweep]
    fig, axes = plt.subplots(1, 3, figsize=(15, 4))
    axes[0].plot(rho, obj, marker="o", color="#4C72B0")
    axes[0].set_ylabel("Daily cost (CNY)")
    axes[0].set_title("(a) Cost vs radius")
    axes[1].plot(rho, pb, marker="o", color="#C44E52")
    axes[1].axhline(C.EPS_BAL, ls="--", c="k")
    axes[1].set_ylabel("Balance violation prob.")
    axes[1].set_title("(b) Reliability vs radius")
    axes[2].plot(rho, pen, marker="o", color="#55A868")
    axes[2].set_ylabel("SLA penalty (CNY)")
    axes[2].set_title("(c) SLA penalty vs radius")
    for ax in axes:
        ax.set_xlabel("Wasserstein radius $\\rho$")
        ax.grid(alpha=0.3)
    _save(fig, "fig13_rho_sweep")


# ---------------------------------------------------------------------------
# Fig. 15: idle IT energy with fixed vs SAC provisioning
# ---------------------------------------------------------------------------
def fig_idle(res):
    s = res["sac"]
    fixed = [s["fixed_servers"][dc.name] for dc in C.DCS]
    adaptive = [s["sac_servers"][dc.name] for dc in C.DCS]
    x = np.arange(len(C.DCS))
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.bar(x - 0.2, fixed, width=0.38, label="Fixed provisioning", color="#C44E52")
    ax.bar(x + 0.2, adaptive, width=0.38, label="SAC provisioning", color="#55A868")
    ax.set_xticks(x)
    ax.set_xticklabels([dc.name for dc in C.DCS])
    ax.set_ylabel("Servers (first slow block)")
    ax.set_title(f"Fig. 15  Server provisioning, idle IT energy -{s['reduce_pct']:.1f}%")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    _save(fig, "fig15_idle")


# ---------------------------------------------------------------------------
# Fig. 16: ADMM convergence
# ---------------------------------------------------------------------------
def fig_admm(res):
    h = res["admm"]["history"]
    it = [r["iter"] for r in h]
    rp = [r["r_pri"] for r in h]
    rd = [r["r_dual"] for r in h]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    axes[0].semilogy(it, rp, label="primal residual")
    axes[0].semilogy(it, rd, label="dual residual")
    axes[0].set_xlabel("Iteration")
    axes[0].set_ylabel("Normalised residual")
    axes[0].set_title("(a) Residuals")
    axes[0].legend()
    axes[0].grid(alpha=0.3)
    obj = [r["obj"] for r in h]
    axes[1].plot(it, obj)
    axes[1].axhline(res["admm"]["central_obj"], ls="--", c="k", label="centralised optimum")
    axes[1].set_xlabel("Iteration")
    axes[1].set_ylabel("Sum of local objectives (CNY)")
    axes[1].set_title(f"(b) Objective (gap {res['admm']['gap_pct']:.2f}%)")
    axes[1].legend()
    axes[1].grid(alpha=0.3)
    _save(fig, "fig16_admm")


# ---------------------------------------------------------------------------
# Shapley allocation
# ---------------------------------------------------------------------------
def fig_shapley(res):
    table = res["shapley"]["table"]
    x = np.arange(len(table))
    stand = [r["stand_alone"] for r in table]
    coop = [r["cooperative"] for r in table]
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.bar(x - 0.2, stand, width=0.38, label="Stand-alone", color="#C44E52")
    ax.bar(x + 0.2, coop, width=0.38, label="Cooperative (Shapley)", color="#55A868")
    ax.set_xticks(x)
    ax.set_xticklabels([r["name"] for r in table])
    ax.set_ylabel("Daily cost (CNY)")
    ax.set_title("Shapley-allocated cooperative cost")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    _save(fig, "fig_shapley")


# ---------------------------------------------------------------------------
# SAC learning curve
# ---------------------------------------------------------------------------
def fig_sac(res):
    curve = res["sac"]["curve"]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(curve, lw=0.8, alpha=0.5, label="episode reward")
    k = max(1, len(curve) // 20)
    smooth = np.convolve(curve, np.ones(k) / k, mode="valid")
    ax.plot(np.arange(len(smooth)) + k, smooth, lw=2, label=f"{k}-episode mean")
    ax.set_xlabel("Episode")
    ax.set_ylabel("Episode reward")
    ax.set_title("SAC training curve")
    ax.legend()
    ax.grid(alpha=0.3)
    _save(fig, "fig_sac_training")


# ---------------------------------------------------------------------------
# Risk-aware price signals
# ---------------------------------------------------------------------------
def fig_prices(res):
    sol = res["solutions"]["Case 6"]
    if not sol.get("prices"):
        return
    p = np.array(sol["prices"])
    fig, ax = plt.subplots(figsize=(9, 4))
    for m, mg in enumerate(C.MGS):
        ax.plot(p[m], label=mg.name, lw=1.2)
    ax.plot(C.BUY_PRICE, "k--", lw=1, label="Grid tariff")
    ax.set_xlabel("Hour")
    ax.set_ylabel("Risk-aware price (CNY/MWh)")
    ax.set_title("Risk-aware day-ahead price signals (balance duals)")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    _save(fig, "fig_price_signals")


# ---------------------------------------------------------------------------
# Carbon / SLA indicator trends
# ---------------------------------------------------------------------------
def fig_trends(res):
    cases = _cases(res)
    labels = [c["case"] for c in cases]
    idx = np.arange(len(cases))
    cost = [c["costs"]["econ"] + c["costs"]["carbon_proc"] for c in cases]
    em = [c["metrics"]["emissions"] for c in cases]
    fig, ax1 = plt.subplots(figsize=(8, 4))
    ax1.plot(idx, cost, marker="o", color="#4C72B0", label="Operating cost")
    ax1.set_ylabel("Operating cost (CNY)", color="#4C72B0")
    ax2 = ax1.twinx()
    ax2.plot(idx, em, marker="s", color="#55A868", label="Emissions")
    ax2.set_ylabel("Emissions (tCO$_2$)", color="#55A868")
    ax1.set_xticks(idx)
    ax1.set_xticklabels(labels, rotation=30, ha="right")
    ax1.set_title("Cost and emission trends across the seven cases")
    ax1.grid(alpha=0.3)
    _save(fig, "fig_trends")


def make_all():
    res = _load()
    made = []
    for fn in (fig_case_summary, fig_power_balance, fig_spatial, fig_temporal,
               fig_carbon, fig_reliability, fig_rho, fig_idle, fig_admm,
               fig_shapley, fig_sac, fig_prices, fig_trends):
        try:
            fn(res)
            made.append(fn.__name__)
        except Exception as exc:  # keep going if one optional figure fails
            print(f"  figure {fn.__name__} skipped: {exc}")
    print(f"figures written to {FIGS}: {len(made)}")
    return made


if __name__ == "__main__":
    make_all()
