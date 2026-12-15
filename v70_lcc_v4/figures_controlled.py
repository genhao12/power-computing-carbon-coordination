"""Paper figures from the audited tables only. No inference from adjacent cells."""
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
from matplotlib import font_manager

from .audit_controlled import require
from .controlled import OUT

BLUE, GREEN, RED = "#255287", "#087e72", "#bb4829"


def style():
    path = Path("C:/Windows/Fonts/msyh.ttc")
    if path.exists():
        font_manager.fontManager.addfont(str(path))
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Microsoft YaHei", "Noto Sans CJK SC", "SimHei", "DejaVu Sans"],
            "font.size": 9,
            "axes.titlesize": 10,
            "axes.unicode_minus": False,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "pdf.fonttype": 42,
            "xtick.major.size": 0,
            "ytick.major.size": 0,
        }
    )


def save(fig, folder, name):
    fig.canvas.draw()
    for ext in ("png", "pdf"):
        f = folder / (name + "." + ext)
        fig.savefig(f, dpi=320, bbox_inches="tight", pad_inches=0.1)
        require(f.stat().st_size > 3000, "empty figure")
    plt.close(fig)


def main_panels(summary, parts, folder):
    fig, axes = plt.subplots(1, 2, figsize=(8, 3.1), layout="constrained")
    a, b = axes
    a.set_title("(a)  固定排班下的迁移与联合排班", loc="left")
    modes = ["S0", "S1", "S2", "S3", "S4"]
    b.set_title("(b)  减少弃电的各项贡献", loc="left")
    for j, (case, label, color) in enumerate((("regular", "常规", BLUE), ("congested", "线路收紧", GREEN))):
        q = summary[summary.case == case].set_index("treatment").loc[modes, "curtailment_mwh"].values
        x = np.arange(5)
        a.plot(x, q, marker=["o", "s"][j], lw=1.7, color=color, label=label)
        y = parts[parts.case == case][["time", "space", "interaction", "servers", "total"]].values[0]
        b.bar(x + (j - 0.5) * 0.36, y, 0.34, color=color, label=label)
    a.set_xticks(x, ["固定", "时间", "空间", "时空", "联合"])
    b.set_xticks(x, ["时间", "空间", "交互", "排班", "总计"])
    b.axhline(0, lw=0.7, color="#464646")
    for ax in axes:
        ax.grid(axis="y", alpha=0.22)
        ax.set_axisbelow(True)
        ax.legend(frameon=False, fontsize=8, ncol=2, loc="lower left", bbox_to_anchor=(0, -0.3))
    a.set_ylabel("执行弃电量 (MWh)")
    b.set_ylabel("弃电减少量 (MWh)")
    save(fig, folder, "fig1_contribution")


def weather_panel(pairs, folder):
    df = pairs[(pairs.group == "weather") & (pairs.condition == "paired")].sort_values("spill")
    fig, (a, b) = plt.subplots(1, 2, figsize=(8.1, 3.45), layout="constrained")
    a.bar(np.arange(len(df)) + 1, df.spill, color=np.where(df.spill > 0, RED, GREEN), width=0.82)
    a.set_title("(a)  逐日弃电差值", loc="left")
    a.set(xlabel="按弃电差值排序的配对日", ylabel="弃电变化 (MWh)")
    b.set_title("(b)  绿电消纳与减排的组合", loc="left")
    for sign, label, c, marker in [(False, "弃电未增加", GREEN, "o"), (True, "弃电增加", RED, "^")]:
        points = df[(df.spill > 0) == sign]
        b.scatter(points.spill, points.carbon, color=c, marker=marker, label=label, s=26, alpha=0.78)
    for ax in a, b:
        ax.axhline(0, color="#777777", lw=0.75, zorder=0)
        ax.grid(axis="y", alpha=0.18)
        ax.set_axisbelow(True)
    b.axvline(0, color="#777777", lw=0.75, zorder=0)
    b.set(xlabel="弃电变化 (MWh)", ylabel="系统排放变化 (t CO$_2$)")
    b.legend(frameon=False, loc="best", fontsize=8)
    save(fig, folder, "fig2_weather")


def sensitivity(pairs, folder):
    fig, axes = plt.subplots(2, 2, figsize=(8.5, 6.5), layout="constrained")
    cm = LinearSegmentedColormap.from_list("difference", ["#06665f", "#f4f6f5", "#b74223"])
    for ax, (group, x, y, xlab, ylab, title) in zip(
        axes.flat,
        [
            ("scale", "scale", "penetration", "任务规模倍数", "风光渗透率 (%)", "(a)  公开任务规模"),
            ("line", "corridor", "penetration", "走廊容量倍数", "风光渗透率 (%)", "(b)  线路容量"),
            ("window", "share", "delay", "可迁移作业比例 (%)", "最大延迟 (h)", "(c)  执行窗口"),
        ],
    ):
        df = (
            pairs[pairs.group == group]
            .pivot(index=y, columns=x, values="spill")
            .sort_index(ascending=False)
        )
        arr = df.values.astype(float)
        bound = max(float(np.nanmax(abs(arr))), 0.001)
        ax.set_facecolor("#e1e3e4")
        ax.imshow(arr, norm=TwoSlopeNorm(0, -bound, bound), cmap=cm, aspect="auto")
        ax.set_xticks(np.arange(df.shape[1]), ["%g" % v for v in df.columns])
        ax.set_yticks(np.arange(df.shape[0]), ["%g" % v for v in df.index])
        ax.set(xlabel=xlab, ylabel=ylab)
        ax.set_title(title + "  ·  ΔQ (MWh)", loc="left")
        for (i, j), v in np.ndenumerate(arr):
            text = "—" if np.isnan(v) else ("≈0" if abs(v) < 0.005 else "%+.2f" % v)
            ax.text(
                j,
                i,
                text,
                ha="center",
                va="center",
                fontsize=7.6,
                color="white" if abs(v) > 0.68 * bound else "#172326",
            )
    ax = axes[1, 1]
    prices = pairs[pairs.group == "price"].sort_values("price")
    ax.set_title("(d)  碳价与执行结果", loc="left")
    ax.plot(prices.price, prices.spill, marker="o", color=BLUE, lw=1.5)
    ax.tick_params(axis="y", labelcolor=BLUE)
    ax.set_xlabel("碳价 (元/t CO$_2$)")
    ax.set_ylabel("ΔQ (MWh)", color=BLUE)
    ax.axhline(0, lw=0.65, color=BLUE, alpha=0.5)
    right = ax.twinx()
    right.plot(prices.price, prices.carbon, marker="s", color=RED, lw=1.5, ls="--")
    right.set_ylabel("ΔE (t CO$_2$)", color=RED)
    right.tick_params(axis="y", labelcolor=RED)
    save(fig, folder, "fig3_conditions")


def frontier(folder):
    fig, axes = plt.subplots(2, 2, figsize=(8.4, 6.2), layout="constrained")
    cases = [
        ("regular", "(a)  常规"),
        ("congested", "(b)  线路收紧"),
        ("p80_l100", "(c)  风光渗透率 80%"),
        ("2023-04-10", "(d)  4 月 10 日"),
    ]
    for a, (name, title) in zip(axes.flat, cases):
        tab = pd.read_csv(OUT / "frontier" / (name + ".csv"))
        df = tab[tab.cost_limit.notna() & tab.cost.notna()]
        a.set_title(title, loc="left")
        a.grid(alpha=0.18)
        a.set_axisbelow(True)
        a.set(xlabel="日前系统排放 (t CO$_2$)", ylabel="日前运行成本 (万元)")
        constant = np.ptp(df.curtailment.to_numpy()) < 1e-4
        if constant:
            a.set_title(f"{title}   弃电约 {df.curtailment.mean():.2f} MWh", loc="left")
            a.scatter(df.emissions, df.cost / 1e4, color=GREEN, s=50)
        else:
            points = a.scatter(df.emissions, df.cost / 1e4, c=df.curtailment, cmap="viridis_r", s=50)
            fig.colorbar(points, ax=a, shrink=0.78, label="弃电 (MWh)")
        selected = df[df.nondominated == True]
        a.scatter(
            selected.emissions, selected.cost / 1e4, s=88, edgecolors="#182b36", facecolors="none"
        )
    save(fig, folder, "fig4_frontier")


def illustrate(data, folder, preview=False):
    style()
    folder.mkdir(exist_ok=True, parents=True)
    rows = pd.read_csv(data / ("summary.csv" if preview else "verified_summary.csv"))
    pairs = pd.read_csv(data / "paired.csv")
    pairs = pairs[(pairs.before == "S0") & (pairs.after == "S4")]
    main_panels(rows, pd.read_csv(data / "contributions.csv"), folder)
    weather_panel(pairs, folder)
    if not preview:
        sensitivity(pairs, folder)
    frontier(folder)
