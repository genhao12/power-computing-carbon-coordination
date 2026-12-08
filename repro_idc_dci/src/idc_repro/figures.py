"""Reproduction of the paper's figures 5-19 from the saved case results."""

from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import config as C

FIG = Path(__file__).resolve().parents[2] / "results" / "figures"
TAB = Path(__file__).resolve().parents[2] / "results" / "tables"
HOURS = np.array(C.HOURS)

plt.rcParams.update({
    "figure.dpi": 130,
    "savefig.dpi": 200,
    "font.size": 9,
    "axes.grid": True,
    "grid.alpha": 0.3,
    "axes.axisbelow": True,
})

CASES = list(range(1, 9))


def _load() -> dict[str, np.ndarray]:
    return dict(np.load(FIG.parent / "runs" / "case_arrays.npz"))


def _save(fig, name: str) -> Path:
    FIG.mkdir(parents=True, exist_ok=True)
    for ax in fig.axes:
        lo, hi = ax.get_xlim()
        if -1.0 <= lo <= 2.0 and 22.0 <= hi <= 27.0:
            ax.set_xlim(0.3, 24.7)
    p = FIG / name
    fig.tight_layout()
    fig.savefig(p, bbox_inches="tight")
    plt.close(fig)
    return p


def fig05_energy_balance(A) -> Path:
    fig, axes = plt.subplots(2, 1, figsize=(11, 7), sharex=True)
    for ax, cid, title in zip(axes, (1, 8),
                              ("Case 1 (conventional dispatch)",
                               "Case 8 (proposed co-optimization)")):
        pv = A[f"p_pv_{cid}"].sum(1) - A[f"p_pv_curt_{cid}"].sum(1)
        grid = A[f"p_grid_{cid}"].sum(1)
        ees_d = A[f"p_disc_{cid}"].sum(1)
        ac = A[f"p_ac_{cid}"].sum(1)
        ees_c = A[f"p_char_{cid}"].sum(1)
        load = A[f"p_dc_{cid}"].sum(1) + ac + ees_c - ees_d
        w = 0.6
        ax.bar(HOURS, grid, w, label="Grid", color="#1f77b4")
        ax.bar(HOURS, pv, w, bottom=grid, label="PV", color="#ff7f0e")
        ax.bar(HOURS, ees_d, w, bottom=grid + pv, label="EES discharge",
               color="#2ca02c")
        ax.bar(HOURS, -ac, w, label="AC", color="#d62728")
        ax.bar(HOURS, -ees_c, w, bottom=-ac, label="EES charge", color="#9467bd")
        ax.set_title(title, fontsize=10)
        ax.set_ylabel("Power (MW)")
        ax.set_xlim(0.3, 24.7)
        if cid == 1:
            ax.legend(ncol=5, fontsize=7, loc="upper center",
                      bbox_to_anchor=(0.5, -0.02), frameon=False)
    axes[-1].set_xlabel("Time (h)")
    return _save(fig, "fig05_energy_balance.png")


def fig06_data_servers(A) -> Path:
    fig, ax = plt.subplots(figsize=(11, 4.5))
    w = 0.36
    for cid, off, col in ((1, -w / 2, "#ff7f0e"), (8, w / 2, "#2ca02c")):
        ax.bar(HOURS + off, A[f"z_p_{cid}"].sum(1) * C.REQ_PER_UNIT / 1e7, w,
               color=col, alpha=0.75, label=f"Case {cid} data processed")
    ax.set_ylabel(r"Processed data ($10^7$ requests)")
    ax2 = ax.twinx()
    ax2.plot(HOURS, A["n_srv_1"].sum(1), "o--", color="#d62728", ms=3,
             label="Case 1 active servers")
    ax2.plot(HOURS, A["n_srv_8"].sum(1), "^-", color="#111111", ms=3,
             label="Case 8 active servers")
    ax2.set_ylabel("Active servers")
    ax2.grid(False)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=7, loc="upper left")
    ax.set_xlabel("Time (h)")
    return _save(fig, "fig06_data_servers.png")


def fig07_idc_energy(A) -> Path:
    fig, axes = plt.subplots(2, 2, figsize=(11, 7), sharex=True, sharey=True)
    for ax, cid in zip(axes.ravel(), (2, 4, 6, 8)):
        pv = A[f"p_pv_{cid}"][:, 0] - A[f"p_pv_curt_{cid}"][:, 0]
        grid = A[f"p_grid_{cid}"][:, 0]
        ees_d = A[f"p_disc_{cid}"][:, 0]
        ees_c = A[f"p_char_{cid}"][:, 0]
        ac = A[f"p_ac_{cid}"][:, 0]
        w = 0.65
        ax.bar(HOURS, grid, w, label="Grid", color="#1f77b4")
        ax.bar(HOURS, pv, w, bottom=grid, label="PV", color="#ff7f0e")
        ax.bar(HOURS, ees_d, w, bottom=grid + pv, label="EES discharge",
               color="#2ca02c")
        ax.bar(HOURS, -ac, w, label="AC", color="#d62728")
        ax.bar(HOURS, -ees_c, w, bottom=-ac, label="EES charge", color="#9467bd")
        ax.set_title(f"IDC 1, Case {cid}")
        ax.set_ylabel("Power (MW)")
    for ax in axes[-1]:
        ax.set_xlabel("Time (h)")
    axes[0, 0].legend(ncol=3, fontsize=6)
    return _save(fig, "fig07_idc1_energy.png")


def fig08_servers_dist(A) -> Path:
    data = [A[f"n_srv_{cid}"].sum(1) for cid in CASES]
    fig, ax = plt.subplots(figsize=(9, 4))
    bp = ax.boxplot(data, patch_artist=True, labels=[f"C{c}" for c in CASES])
    for b in bp["boxes"]:
        b.set_facecolor("#a6cee3")
    ax.plot(range(1, 9), [d.mean() for d in data], "r^", ms=6,
            label="daily mean")
    ax.set_ylabel("Active servers")
    ax.set_xlabel("Case")
    ax.legend(fontsize=8)
    return _save(fig, "fig08_servers_dist.png")


def fig09_complementarity(A) -> Path:
    from .complementarity import daily_metric
    df = pd.read_csv(TAB / "reproduced_cases.csv")
    fig, ax = plt.subplots(figsize=(7.5, 4))
    vals = df.sort_values("case")["complementarity"].to_numpy()
    ax.bar([f"C{c}" for c in CASES], vals, color="#4c72b0")
    paper = [C.PAPER_TABLE7[c][2] for c in CASES]
    ax.plot([f"C{c}" for c in CASES], paper, "r^--", ms=6,
            label="paper (Table 7)")
    for i, v in enumerate(vals):
        ax.text(i, v + 0.004, f"{v:.3f}", ha="center", fontsize=7)
    ax.set_ylim(0, max(max(vals), max(paper)) * 1.2)
    ax.set_ylabel(r"Complementarity metric $\sigma$")
    ax.legend(fontsize=8)
    return _save(fig, "fig09_complementarity.png")


def fig10_carbon(A) -> Path:
    fig, ax = plt.subplots(figsize=(9, 4))
    for cid in CASES:
        om = np.array([C.GENERATORS[g]["ci"] for g in sorted(C.GENERATORS)])
        ax.plot(HOURS, A[f"gen_{cid}"] @ om, marker="o", ms=2.5, lw=1.1,
                label=f"C{cid}")
    ax.set_xlabel("Time (h)")
    ax.set_ylabel(r"Grid CO$_2$ emissions (t/h)")
    ax.legend(ncol=4, fontsize=7)
    return _save(fig, "fig10_carbon_emissions.png")


def fig11_curtailment(A) -> Path:
    fig, ax = plt.subplots(figsize=(9, 4))
    for cid in CASES:
        curt = A[f"curt_{cid}"][:, [2, 4]].sum(1)
        avail = A[f"avail_{cid}"][:, [2, 4]].sum(1)
        ax.plot(HOURS, np.where(avail > 0, curt / np.maximum(avail, 1e-9) * 100, 0),
                marker="o", ms=2.5, lw=1.1, label=f"C{cid}")
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Renewable curtailment (%)")
    ax.legend(ncol=4, fontsize=7)
    return _save(fig, "fig11_curtailment.png")


def fig12_two_stage(A) -> Path:
    fig, axes = plt.subplots(3, 2, figsize=(11, 8), sharex=True)
    for r, n in enumerate((2, 3, 4)):
        ax = axes[r, 0]
        ax.bar(HOURS, A["p_grid_8"][:, n - 1], 0.6, color="#1f77b4",
               label="Grid purchase")
        ax.bar(HOURS, A["p_pv_8"][:, n - 1] - A["p_pv_curt_8"][:, n - 1], 0.6,
               bottom=A["p_grid_8"][:, n - 1], color="#ff7f0e", label="PV")
        ax.set_ylabel(f"IDC {n} power (MW)")
        if r == 0:
            ax.legend(fontsize=7)
        ax2 = axes[r, 1]
        ax2.plot(HOURS, A["z_p_8"][:, n - 1] / A["z_p_1"][:, n - 1], "o-",
                 ms=3, label="processed ratio (C8/C1)")
        ax2.plot(HOURS, A["n_srv_8"][:, n - 1], "s--", ms=3,
                 label="active servers C8")
        ax2.set_ylabel("ratio / servers")
        if r == 0:
            ax2.legend(fontsize=7)
    for ax in axes[-1]:
        ax.set_xlabel("Time (h)")
    return _save(fig, "fig12_two_stage_idc234.png")


def fig13_purchase_carbon(A) -> Path:
    fig, axes = plt.subplots(2, 2, figsize=(11, 6), sharex=True)
    for c, cid in enumerate((1, 8)):
        ax = axes[0, c]
        for n in range(5):
            ax.plot(HOURS, A[f"p_grid_{cid}"][:, n], marker="o", ms=2.5,
                    lw=1, label=f"IDC {n+1}")
        ax.set_title(f"Case {cid}: grid purchase")
        ax.set_ylabel("MW")
        if c == 0:
            ax.legend(fontsize=6, ncol=2)
        ax2 = axes[1, c]
        om = None
        e = A[f"e_{cid}"]
        for n, bus in C.IDC_BUS.items():
            ax2.plot(HOURS, e[:, bus - 1], marker="o", ms=2.5, lw=1,
                     label=f"IDC {n}")
        ax2.set_title(f"Case {cid}: nodal carbon intensity")
        ax2.set_ylabel(r"tCO$_2$/MWh")
        ax2.set_xlabel("Time (h)")
    return _save(fig, "fig13_purchase_carbon.png")


def fig14_servers_per_idc(A) -> Path:
    fig, ax = plt.subplots(figsize=(9, 4))
    for n in range(5):
        ax.plot(HOURS, A["n_srv_8"][:, n], marker="o", ms=2.5, lw=1,
                label=f"IDC {n+1}")
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Active servers")
    ax.legend(fontsize=7, ncol=3)
    return _save(fig, "fig14_servers_per_idc.png")


def fig15_power_transfer(A) -> Path:
    fig, axes = plt.subplots(2, 1, figsize=(9, 6))
    e = A["e_8"]
    for ax, n in zip(axes, (2, 3)):
        bus = C.IDC_BUS[n]
        ax.bar(HOURS, A["p_grid_8"][:, n - 1], 0.6, color="#1f77b4",
               label=f"IDC {n} grid purchase (MW)")
        ax.set_ylabel("MW")
        ax2 = ax.twinx()
        ax2.plot(HOURS, e[:, bus - 1], "r-o", ms=3, label="node carbon intensity")
        ax2.set_ylabel(r"tCO$_2$/MWh")
        ax2.grid(False)
        h1, l1 = ax.get_legend_handles_labels()
        h2, l2 = ax2.get_legend_handles_labels()
        ax.legend(h1 + h2, l1 + l2, fontsize=7, loc="upper left")
        ax.set_title(f"IDC {n} (bus {bus})")
    axes[-1].set_xlabel("Time (h)")
    return _save(fig, "fig15_power_transfer.png")


def _sens_single(key: str, xcol: str, xlabel: str, fname: str,
                 title: str) -> Path:
    df = pd.read_csv(TAB / f"sensitivity_{key}.csv")
    fig, axes = plt.subplots(2, 2, figsize=(10, 6))
    ax = axes[0, 0]
    ax.plot(df[xcol], df["cost_new"], "o-", label="proposed")
    ax.plot(df[xcol], df["cost_conv"], "s--", label="conventional")
    ax.set_ylabel("Operating cost (Yuan)")
    ax.legend(fontsize=7)
    ax = axes[0, 1]
    ax.plot(df[xcol], df["carbon_new"], "o-", label="proposed")
    ax.plot(df[xcol], df["carbon_conv"], "s--", label="conventional")
    ax.set_ylabel(r"Carbon responsibility (tCO$_2$)")
    ax.legend(fontsize=7)
    ax = axes[1, 0]
    ax.plot(df[xcol], df["comp_new"], "o-", label="proposed")
    ax.plot(df[xcol], df["comp_conv"], "s--", label="conventional")
    ax.set_ylabel("Complementarity metric")
    ax.set_xlabel(xlabel)
    ax.legend(fontsize=7)
    ax = axes[1, 1]
    ax.plot(df[xcol], df["saving_pct"], "o-")
    ax.set_ylabel("Cost saving vs conventional (%)")
    ax.set_xlabel(xlabel)
    fig.suptitle(title)
    return _save(fig, fname)


def fig16_carbon_price() -> Path:
    return _sens_single("carbon_price", "pct", "Carbon price change (%)",
                        "fig16_carbon_price.png",
                        "Sensitivity to the carbon price")


def fig17_delay() -> Path:
    return _sens_single("delay", "delay", "Maximum delay time (h)",
                        "fig17_delay.png", "Sensitivity to the batch delay window")


def fig18_interactive() -> Path:
    return _sens_single("interactive", "share", "Interactive data share",
                        "fig18_interactive.png",
                        "Sensitivity to the interactive data share")


def fig19_penetration() -> Path:
    return _sens_single("penetration", "penetration",
                        "Renewable penetration (%)", "fig19_penetration.png",
                        "Sensitivity to the renewable penetration")


def make_all() -> list[Path]:
    A = _load()
    out = [
        fig05_energy_balance(A), fig06_data_servers(A), fig07_idc_energy(A),
        fig08_servers_dist(A), fig09_complementarity(A), fig10_carbon(A),
        fig11_curtailment(A), fig12_two_stage(A), fig13_purchase_carbon(A),
        fig14_servers_per_idc(A), fig15_power_transfer(A),
    ]
    for fn in (fig16_carbon_price, fig17_delay, fig18_interactive,
               fig19_penetration):
        try:
            out.append(fn())
        except FileNotFoundError:
            pass
    return out
