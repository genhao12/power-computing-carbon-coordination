"""Rebuild the article from the corrected cohort. Never read a legacy paper or its tables."""
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
import shutil
from string import Template
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from .controlled import ROOT, OUT, BASIC, experiment_matrix
from .network14 import GEN
from .run_controlled import protocol_hash
from .figures_controlled import style, save, BLUE, GREEN, RED, plt

PAPER = ROOT / "paper_5dc_controlled_v2"
CATALOG = ROOT / "data_processed/alibaba_v2020_24h_mwh.csv"
KEY = ["group", "case", "treatment"]
TOL = 1e-6
FRONT = {"regular": "常规", "congested": "收紧", "p80_l100": "风光 80%", "2023-04-10": "4 月 10 日"}
GROUP = {"main": "合成主工况", "weather": "气象日", "scale": "公开作业倍率",
         "line": "走廊容量", "window": "时窗与迁移", "price": "碳价"}
METRICS = dict(spill="curtailment_mwh", carbon="emissions_t", energy="dc_energy_mwh",
               green="dc_green_energy_mwh", match="dc_green_matching_rate",
               dc_carbon="dc_carbon_responsibility_t", cost="total_cost_cny",
               wait="p95_start_wait_h", wait10="p95_ten_h", servers="da_capacity_total_server_h",
               candidate="curtail_candidate_mwh", feedback="curtail_feedback_mwh")


def ensure(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def records(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write(df, path):
    df.to_csv(path, encoding="utf-8-sig", index=False)


def flag(s):
    v = s.astype(str).str.lower().map({"true": True, "false": False, "1": True, "0": False})
    ensure(v.notna().all(), f"invalid boolean in {s.name}")
    return v.astype(bool)


def table(head, values):
    def line(row):
        return "| " + " | ".join(str(v).replace("|", " / ") for v in row) + " |"
    return "\n".join([line(head), line(["---"] + ["---:"] * (len(head)-1)), *map(line, values)])


def number(x, places=3, signed=True):
    if not np.isfinite(x):
        return "缺测"
    if abs(x) < 1e-12:
        return "0"
    if abs(x) < 10**-places:
        return format(x, "+.2g" if signed else ".2g")
    return format(x, f"{'+' if signed else ''}.{places}f")


def check_power(root, d):
    """Check the final pass mask against the full hourly ledger, not only changed rows."""
    check = pd.read_csv(root / "power_check.csv")
    hourly = pd.read_csv(root / "power_hourly.csv")
    e = d[d.status == "executed"].set_index(KEY).sort_index()
    check = check.set_index(KEY).sort_index()
    ensure(check.index.equals(e.index), "missing or duplicated power record")
    ensure(not hourly.duplicated(KEY + ["slot"]).any(), "duplicate project hour")
    ensure(hourly.slot.between(0, 23).all(), "invalid slot")
    count = hourly.groupby(KEY).size()
    ensure(count.index.equals(e.index) and count.eq(24).all(), "incomplete AC ledger")
    ensure((~e.eligible | flag(check.eligible)).all(), "eligible without check")
    ok = hourly.merge(e[e.eligible].reset_index()[KEY], on=KEY, validate="m:1").sort_values(KEY + ["slot"])
    ensure(flag(ok.recovered).all(), "failed rebalancing in accepted cohort")
    pg = ok[[f"new_pg_{i}_mw" for i in range(1, 6)]].to_numpy(float)
    qg = ok[[f"qg_{i}_mvar" for i in range(1, 6)]].to_numpy(float)
    for values, low, high, unit in ((qg, 4, 3, "Q"), (pg, 9, 8, "P")):
        ensure(((values >= GEN[:, low]-TOL) & (values <= GEN[:, high]+TOL)).all(), f"accepted {unit} violation")
    ensure((abs(np.diff(pg.reshape(-1, 24, 5), axis=1)) <= GEN[:, 13]+TOL).all(), "ramp")
    ensure((ok.balance_error_mw.abs() <= 1e-5).all(), "active balance")
    ensure((ok.min_vm >= 0.94-1e-9).all() and (ok.max_vm <= 1.06+1e-9).all()
           and (ok.max_loading <= 1+1e-9).all(), "voltage or branch limit")
    for source, target in (("emissions_t", "emissions_t"), ("green_mwh", "dc_green_energy_mwh"),
                           ("dc_carbon_t", "dc_carbon_responsibility_t"), ("generation_cost_cny", "generation_cost_cny")):
        totals = ok.groupby(KEY)[source].sum()
        ensure(ok[source].notna().all() and np.allclose(totals, e.loc[totals.index, target], atol=1e-5, rtol=1e-9),
               f"hourly {source} disagrees with verified day")
    return check.reset_index(), hourly


def check_inputs(out, d):
    jobs = pd.read_csv(CATALOG).set_index("task_id")
    energy = jobs.gpu_h * jobs.gpu_power_w / 1e6
    ensure(jobs.index.is_unique and np.allclose(jobs.energy_mwh, energy, atol=1e-14, rtol=1e-10),
           "GPU hours and watts do not match energy")
    audit = []
    inputs = {}
    for (g, c), z in d.groupby(["group", "case"]):
        item = read(out / g / c / "S0/input.json")
        inputs[g, c] = item
        if g not in {"weather", "scale"}:
            continue
        factor = float(z.scale.iloc[0]) if g == "scale" else 1.
        actual = {t["task_id"]: t["energy_mwh"] for t in item["tasks"]}
        ensure(set(energy.index) == set(actual) and len(actual) == len(item["tasks"]), f"job identity {g}/{c}")
        gap = max(abs(actual[k]-v*factor) for k, v in energy.items())
        ensure(gap <= 1e-12 and np.allclose(z.requested_mwh, sum(actual.values()), atol=1e-10, rtol=1e-9),
               f"wrong workload scale {g}/{c}")
        audit.append(dict(group=g, case=c, jobs=len(actual), scale=factor, baseline_kwh=1000*energy.sum(),
                          estimated_mwh=sum(actual.values()), max_job_gap_mwh=gap,
                          fixed_reference=item["profile"] is not None))
    return pd.DataFrame(audit), inputs


def service_item(out, key, inp, eligible):
    """10% milestone uses the index of the first hour reaching that fraction, like initial wait."""
    g, c, mode = key
    folder = out / g / c / mode
    by_job = defaultdict(list)
    for e in records(folder / "execution.csv"):
        if float(e["executed_mwh"]) > 0:
            by_job[e["task_id"]].append((int(e["slot"]), int(e["site"]), float(e["executed_mwh"])))
    ten = []
    count_move = same = partial = split = 0
    for job in inp["tasks"]:
        events = sorted(by_job[job["task_id"]])
        if not events:
            continue
        w = job["energy_mwh"]
        partial += events[0][2] < w*.01
        split += (events[-1][0] - events[0][0] + 1 > len(set(t for t, _, _ in events)))
        if events[0][1] != job["origin_site"]:
            count_move += 1
            same += events[0][0] == job["arrival"]
        delivered = 0.
        for t, _, amount in events:
            delivered += amount
            if delivered >= w*.1 - min(1e-12, w*1e-8):
                ten.append(t - job["arrival"])
                break
    if eligible:
        ensure(len(ten) == len(inp["tasks"]), f"missing 10% milestone {key}")
    idle = exchange = gross = 0.
    batt = ice = 0
    dispatch = records(folder / "dispatch.csv")
    for row in dispatch:
        for i, site in enumerate(inp["sites"], 1):
            def col(name):
                return float(row[f"site_{i}_{name}"])
            idle += site["pue"] * col("servers") * site["p_idle_kw_per_server"] / 1000
            gross += col("net_mw")
            exchange += col("batt_ch_mw") - col("batt_dis") + col("ice_ch_mw") - col("ice_dis")
            batt += min(col("batt_ch_mw"), col("batt_dis")) > TOL
            ice += min(col("ice_ch_mw"), col("ice_dis")) > TOL
    return dict(group=g, case=c, treatment=mode, eligible=eligible, jobs=len(inp["tasks"]),
                started=len(by_job), reached_ten=len(ten), migrated=count_move,
                migration_same_slot=same, first_under_1pct=partial, interrupted=split,
                p95_ten_h=np.percentile(ten, 95) if ten else np.nan,
                idle_with_cooling_mwh=idle, active_with_cooling_mwh=gross-idle-exchange,
                storage_mwh=exchange, net_mwh=gross, battery_dual_hours=batt, ice_dual_hours=ice)


def paired(d):
    """Retain every attempted pair and place NaN in all effect columns on failure."""
    rows = []
    for (g, c), cells in d.groupby(["group", "case"]):
        by = cells.set_index("treatment")
        a = by.loc["S0"]
        for arm, b in by.drop("S0").iterrows():
            ensure(a.input_hash == b.input_hash, f"unmatched inputs {c}")
            ok = a.eligible and b.eligible
            r = dict(group=g, case=c, before="S0", after=arm, paired=bool(ok),
                     baseline_status=a.outcome, policy_status=b.outcome,
                     penetration=a.penetration, scale=a.scale, corridor=a.corridor,
                     delay=a.delay, share=a.share, price=a.price)
            for k, name in METRICS.items():
                r[k] = b[name] - a[name] if ok else np.nan
            r["base_spill"] = a.curtailment_mwh if ok else np.nan
            r["policy_spill"] = b.curtailment_mwh if ok else np.nan
            r["feedback_increment"] = r["feedback"] - r["candidate"]
            r["execution_increment"] = r["spill"] - r["feedback"]
            rows.append(r)
    return pd.DataFrame(rows)


def screen(d):
    weather = d[d.group.eq("weather") & d.treatment.isin(BASIC)]
    grouped = [z.set_index("treatment") for _, z in weather.groupby("case")]
    rows = []
    for r in (0., .01, .02, .03):
        for w in (None, 0, 1, 2, 3):
            hits = defaultdict(int)
            for z in grouped:
                a = z.loc["S0"]
                if not a.eligible:
                    continue
                hits["denominator"] += 1
                success = (z.eligible & (z.emissions_t <= a.emissions_t*(1-r)+TOL)
                           & (z.total_cost_cny <= a.total_cost_cny+TOL)
                           & (z.curtailment_mwh < a.curtailment_mwh-TOL))
                if w is not None:
                    success &= z.p95_start_wait_h <= w+TOL
                hits["any_policy"] += success.any()
                for name in BASIC[1:]:
                    hits[name] += bool(success[name])
            rows.append(dict(reduction=r, wait_cap_h="any" if w is None else str(w),
                             **{k: hits[k] for k in ["denominator", *BASIC[1:], "any_policy"]}))
    return pd.DataFrame(rows)


def day_statistics(weather):
    """Days are the resampling unit. Compute both paired-tail loss and separate policy tails."""
    def tail(x):
        weights = np.clip(.05*len(x)-np.arange(len(x)), 0, 1)
        return np.sort(x)[::-1] @ weights / weights.sum()

    labels = [*METRICS, "feedback_increment", "execution_increment"]
    fields = ["metric", "days", "mean", "median", "lower", "upper", "decreased", "increased", "flat",
              "cvar95", "loo_min", "loo_max"]
    good = weather.loc[weather.paired]
    n = len(good)
    if not n:
        return pd.DataFrame(columns=fields)
    draw = np.random.default_rng(2026).integers(0, n, size=(50000, n))
    rows = []
    for k in labels + ["base_spill", "policy_spill"]:
        x = good[k].to_numpy(float)
        ensure(np.isfinite(x).all(), f"incomplete metric {k}")
        lo, hi = np.quantile(x[draw].mean(axis=1), [.025, .975]) if n > 1 else (np.nan, np.nan)
        leave = (x.sum()-x)/(n-1) if n > 1 else np.array([np.nan])
        rows.append([k, n, x.mean(), np.median(x), lo, hi, sum(x < -TOL), sum(x > TOL),
                     sum(abs(x) <= TOL), tail(x), leave.min(), leave.max()])
    return pd.DataFrame(rows, columns=fields)


def figure_set(all_pairs, fx, frontiers, folder):
    from matplotlib.colors import LinearSegmentedColormap
    style()
    plt.rcParams.update({"axes.titlepad": 9, "axes.edgecolor": "#c0cdd2", "axes.labelcolor": "#284352",
                         "text.color": "#1b3747", "axes.titleweight": "bold", "font.size": 9})
    effects = all_pairs[(all_pairs.after == "S4")]
    fig, (a, b) = plt.subplots(1, 2, figsize=(9.5, 3.5), layout="constrained")
    for ax in (a, b):
        ax.axvline(0, lw=.85, color="#5d737e")
        ax.grid(axis="x", color="#d5e0e3", lw=.55)
        ax.set_axisbelow(True)
        ax.set_xlabel("弃电差 (MWh)     负值表示减少")
        ax.margins(x=.14, y=.2)
    for i, (case, lab) in enumerate([("regular", "常规"), ("congested", "收紧")]):
        z = all_pairs[(all_pairs.group == "main") & (all_pairs.case == case)].set_index("after")
        a.barh(np.arange(4)+.34*(i-.5), z.loc[list(BASIC[1:]), "spill"], .30, color=[BLUE, GREEN][i],
               hatch=["", "//"][i], edgecolor="white", linewidth=.4, label=lab)
        for j, arm in enumerate(BASIC[1:]):
            if not z.at[arm, "paired"]:
                a.text(0, j+.34*(i-.5), " 未配对", va="center", fontsize=7, color=RED)
    a.set_yticks(range(4), ["S1  移时", "S2  跨站", "S3  联合迁移", "S4  开放排班"])
    a.set_title("(a) 合成主工况，各策略相对 S0", loc="left")
    a.invert_yaxis()
    a.legend(ncol=2, loc="lower center", bbox_to_anchor=(.5, -0.39), frameon=False)
    metrics = ["candidate", "feedback_increment", "execution_increment", "spill"]
    for i, (case, lab) in enumerate([("p80_l100", "常规容量"), ("p80_l80", "80% 容量")]):
        z = fx.loc[case]
        b.barh(np.arange(4)+.34*(i-.5), np.array(z[metrics], float), .30, color=[BLUE, GREEN][i],
               hatch=["", "//"][i], edgecolor="white", linewidth=.4, label=lab)
        if not z.paired:
            b.text(0, i*.34+1, f" {lab}未配对", va="center", fontsize=7, color=RED)
    b.set_yticks(range(4), ["首轮候选差", "反馈增量", "执行增量", "最终差"])
    b.set_title("(b) 风光 80% 下的运行阶段，S4 相对 S0", loc="left")
    b.invert_yaxis()
    b.legend(ncol=2, loc="lower center", bbox_to_anchor=(.5, -0.39), frameon=False)
    save(fig, folder, "fig1_stages")

    w = effects[(effects.group == "weather") & effects.paired].sort_values("spill")
    fig, axes = plt.subplots(1, 3, figsize=(10.8, 3.25), layout="constrained")
    for ax, title in zip(axes, ("(a) 按弃电差排序", "(b) 零点附近的日期", "(c) 弃电与排放")):
        ax.set_title(title, loc="left")
        ax.axhline(0, lw=.7, color="#7c8d97")
        if w.empty:
            ax.text(.5, .5, "无共同合格气象日", transform=ax.transAxes, ha="center")
    if len(w):
        bound = max(TOL, float(np.quantile(abs(w.spill), .75)))
        for i, (ax, part) in enumerate(zip(axes[:2], (w, w[abs(w.spill) <= bound]))):
            pos = np.arange(1, len(part)+1)
            ax.bar(pos, part.spill, width=.82, color=np.select([part.spill < -TOL, part.spill > TOL], [GREEN, RED], "#9aabb2"))
            neutral = abs(part.spill) <= TOL
            ax.scatter(pos[neutral], part.spill[neutral], s=8, color="#566d7c")
            ax.set_xlabel("共同合格日序号" if not i else f"局部排序  (n = {len(part)})")
            ax.set_ylabel("弃电差 (MWh)")
            ax.margins(y=.25)
        if len(w) > 1 and w.spill.max() - w.spill.min() > TOL:
            for p, k, align in [(1, 0, "left"), (len(w), -1, "right")]:
                z = w.iloc[k]
                axes[0].annotate(z["case"][5:], (p, z.spill), xytext=(0, -12 if z.spill<0 else 5),
                                 textcoords="offset points", fontsize=8, ha=align)
        ax = axes[2]
        ax.axvline(0, color="#7c8d97", lw=.7)
        for mask, symbol, col in [(w.spill<-TOL, "o", GREEN), (w.spill>TOL, "^", RED), (abs(w.spill)<=TOL, "x", "#637987")]:
            z = w[mask]
            ax.scatter(z.spill, z.carbon, s=20, marker=symbol, color=col, alpha=.75)
        ax.margins(.2)
        for x, y in [(-1, -1), (-1, 1), (1, -1), (1, 1)]:
            n = ((w.spill*x>TOL) & (w.carbon*y>TOL)).sum()
            ax.text(.03 if x<0 else .97, .03 if y<0 else .97, f"n={n}", transform=ax.transAxes,
                    ha="left" if x<0 else "right", va="bottom" if y<0 else "top", fontsize=8,
                    bbox={"fc":"white", "ec":"none","alpha":.9,"pad":1})
        for setter, getter in [(ax.set_xlim, ax.get_xlim), (ax.set_ylim, ax.get_ylim)]:
            limit = max(map(abs, getter()))
            setter(-limit, limit)
        ax.set_xlabel("弃电差 (MWh)")
        ax.set_ylabel("系统排放差 (t CO₂)")
    save(fig, folder, "fig2_weather")

    fig = plt.figure(figsize=(10.6, 7.5), layout="constrained")
    grid = fig.add_gridspec(2, 2, hspace=.08, wspace=.05)
    cmap = LinearSegmentedColormap.from_list("signed", [GREEN, "#f4f7f6", "#b23e22"])
    for cell, group, x, y, title, xlabel, ylabel in (
        (grid[0,0], "scale", "scale", "penetration", "(a) 公开作业电量倍率", "电量倍率", "风光渗透率 (%)"),
        (grid[0,1], "line", "corridor", "penetration", "(b) 合成作业与线路", "走廊容量倍率", "风光渗透率 (%)"),
        (grid[1,0], "window", "share", "delay", "(c) 合成作业时窗", "可迁移比例 (%)", "最大延迟 (h)")):
        ax = fig.add_subplot(cell)
        z = effects[effects.group == group]
        vals = z.pivot(index=y, columns=x, values="spill").sort_index(ascending=False)
        reasons = z.pivot(index=y, columns=x, values="baseline_status")
        peak = max(TOL, z.spill.abs().fillna(0).max())
        mat = ax.imshow(vals, cmap=cmap, vmin=-peak, vmax=peak, aspect="auto")
        ax.set_yticks(range(len(vals)), [f"{i:g}" for i in vals.index])
        ax.set_xticks(range(len(vals.columns)), [f"{i:g}" for i in vals.columns])
        ax.set_title(title, loc="left")
        ax.set_facecolor("#e1e6e8")
        ax.set_xlabel(xlabel)
        ax.set_ylabel(ylabel)
        for (i, j), v in np.ndenumerate(vals.to_numpy()):
            txt = number(v, 2) if abs(v)>TOL else "≈0"
            if pd.isna(v):
                txt = "缺" if reasons.at[vals.index[i], vals.columns[j]] == "no_fixed_reference" else "未"
            ax.text(j, i, txt, fontsize=7.7, ha="center", va="center",
                    color="white" if abs(v)/peak>.65 else "#182f41")
        fig.colorbar(mat, ax=ax, shrink=.79, pad=.025, label="弃电差 (MWh)")
    prices = effects[effects.group=="price"].sort_values("price")
    g = grid[1,1].subgridspec(2, 1)
    for i, name in enumerate(["spill", "carbon"]):
        ax = fig.add_subplot(g[i])
        ax.axhline(0, lw=.7, color="#7c8d97")
        ax.scatter(prices.price, prices[name], s=27, color=[BLUE, RED][i], marker=["o","s"][i])
        ax.set_xticks(prices.price)
        ax.set_ylabel(["弃电差 (MWh)", "排放差 (t CO₂)"][i])
        if i:
            ax.set_xlabel("碳价 (元/t CO₂)")
        else:
            ax.set_title("(d) 合成作业碳价对照", loc="left")
    save(fig, folder, "fig3_conditions")

    fig, axes = plt.subplots(2, 2, figsize=(10.4, 6.8), layout="constrained")
    for i, (name, title) in enumerate(FRONT.items()):
        ax = axes.flat[i]
        z = frontiers[name]
        good = z[z.cost.notna() & z.label.ne("fixed")].copy()
        cnt = len(good[good.label.str.startswith("c")])
        limited = int((good.status.eq("TIME_LIMIT") & ~good.label.str.startswith("c")).sum())
        ax.set_title(f"({chr(97+i)}) {title}    有解点 {cnt}/20    限时参考解 {limited}", loc="left")
        ax.set_xlabel("日前排放 (t CO₂)")
        ax.set_ylabel("日前成本 (万元)")
        good["u"] = good.emissions.round(4)
        good["v"] = good.cost.round(2)
        good["nondominated"] = flag(good["nondominated"])
        groups = good.groupby(["u","v"], as_index=False).agg(
            spill=("curtailment", "min"), count=("label", "size"), nd=("nondominated","max"),
            time=("status", lambda t: t.eq("TIME_LIMIT").any()))
        if len(groups):
            r = ax.scatter(groups.u, groups.v/1e4, c=groups.spill, s=56, cmap="viridis",
                           edgecolors=np.where(groups.nd, "black","none"), linewidth=1.1)
            h = groups[groups.time]
            ax.scatter(h.u, h.v/1e4, marker="+", color="white", s=32, lw=1.)
            fig.colorbar(r, ax=ax, pad=.02, label="日前弃电 (MWh)", shrink=.83)
            for t in groups.itertuples():
                if t.count>1:
                    ax.annotate(f"×{t.count}", (t.u,t.v/1e4), xytext=(5,4), textcoords="offset points", fontsize=7.5)
            ax.margins(.15)
    save(fig, folder, "fig4_frontier")


def context(d, unit, inputs, hourly, power, pairs, fx, weather, stats, screens, frontier, ext):
    """Build all prose claims from complete eligible contrasts and explicit denominators."""
    z = {}
    good = weather.loc[weather.paired]
    n = len(good)
    days = len(weather)
    units = unit[unit.group == "weather"].iloc[0]
    syn = inputs["main", "regular"]
    z.update(unit_kwh=f"{units.baseline_kwh:.6f}", unit_mwh=f"{units.estimated_mwh:.9f}",
             workload_count=int(units.jobs), weather_days=days, n=n, checked=len(unit),
             synth=f"{sum(x['energy_mwh'] for x in syn['tasks']):.4f}",
             interactive=f"{np.sum(syn['interactive']):.2f}",
             group_sizes="、".join(f"{v:g}" for v in sorted(unit[unit.group.eq("scale")].scale.unique())),
             solver=", ".join(map(str, d.gurobi.dropna().unique())), gap=syn["solver"]["mip_gap"],
             da=syn["solver"]["da_time_limit"], intraday=syn["solver"]["id_time_limit"])
    catalog = pd.read_csv(CATALOG)
    z["share"] = f"{catalog.energy_mwh.nlargest(3).sum()/catalog.energy_mwh.sum():.2%}"
    lo = fx.loc["p80_l80"]
    hi = fx.loc["p80_l100"]
    if hi.paired and lo.paired:
        reversed_sign = ((lo.spill < -TOL and hi.spill > TOL) or (hi.spill < -TOL and lo.spill > TOL))
        z["corridor"] = (f"风光渗透率为 80% 时，走廊从常规容量变为其 80%，联合调度相对固定基准的弃电差"
                         f"从 {number(hi.spill)} MWh 变为 {number(lo.spill)} MWh。")
        z["sign"] = "两组差值方向相反" if reversed_sign else "这两个采样点未呈现严格的方向反转"
        z["grid_en"] = (f"In the synthetic case with 80% renewable penetration, reducing selected line ratings to 80% of their baseline values "
                        f"changed the curtailment difference between joint and fixed scheduling from {number(hi.spill)} "
                        f"to {number(lo.spill)} MWh.")
        z["stage"] = (f"两组首轮候选差分别为 {number(hi.candidate)} 和 {number(lo.candidate)} MWh，"
                      f"反馈对差值的增量分别为 {number(hi.feedback_increment)} 和 {number(lo.feedback_increment)} MWh。"
                      f"容量调整后，S0 和 S4 的绝对弃电量分别变化 {number(lo.base_spill-hi.base_spill)} 和 "
                      f"{number(lo.policy_spill-hi.policy_spill)} MWh，两组相对差的变化为 {number(lo.spill-hi.spill)} MWh。"
                      f"{z['sign']}。该差额包含任务、发电和储能的同时重调。")
    else:
        z["corridor"] = "风光渗透率 80% 下的两组走廊工况缺少完整配对。"
        z["sign"] = "未形成完整的走廊容量对照"
        z["stage"] = "对未配对工况保留失败状态，无法据此判断收紧容量会否改变收益方向。"
        z["grid_en"] = "The two corridor cases at 80% renewable penetration did not both meet the comparison criteria."
    z["stage_table"] = table(["走廊容量", "S0 弃电", "S4 弃电", "候选差", "反馈增量", "执行增量", "最终差", "排放差 t"],
        [[lab, number(t.base_spill, signed=False), number(t.policy_spill, signed=False)]
         + [number(t[k]) for k in ["candidate", "feedback_increment", "execution_increment", "spill", "carbon"]]
         for t, lab in [(hi, "常规"), (lo, "80%")]])
    z["stage_table"] = z["stage_table"].replace("缺测", "未配对")
    a, b = [np.array(inputs["line", f"p80_l{v}"]["rate"]) for v in (100, 80)]
    z["branches"] = "、".join(str(i+1) for i in np.where(a!=b)[0])
    z["head_stats"] = "没有气象日满足配对条件，无法估计该样本的日均效应。"
    z["weather_en"] = f"No paired day satisfied all constraints across {days} sampled weather days."
    z["stat_table"] = "缺少共同合格日期。"
    z["weather_note"] = "不对不合格日期赋零。"
    z["risk"] = "缺少成对观测，未计算尾部指标。"
    z["fig2"] = "气象样本缺少共同合格日期"
    if n:
        t = stats.set_index("metric")
        r = t.loc["spill"]
        def interval(row):
            return f"[{number(row.lower)}, {number(row.upper)}]" if n>1 else "单日未估计"
        ci = f"，95% 重抽样区间为 {interval(r)} MWh" if n>1 else ""
        z["head_stats"] = (f"在 {days} 个共享同一批公开作业的气象日中，{n} 天可配对，"
                           f"弃电下降 {int(r.decreased)} 天，日均差 {number(r['mean'])} MWh{ci}。")
        en_interval = f" (95% paired bootstrap interval {interval(r)} MWh)" if n>1 else ""
        z["weather_en"] = (f"Across {n} eligible pairs from {days} weather days with the same workload, "
                           f"curtailment decreased on {int(r.decreased)} days. The mean difference was "
                           f"{number(r['mean'])} MWh{en_interval}.")
        z["fig2"] = f"弃电下降 {int(r.decreased)} 天、上升 {int(r.increased)} 天、持平 {int(r.flat)} 天"
        z["stat_table"] = table(["S4 相对 S0", "日均差", "中位差", "均值 95% 区间", "下降 / 上升 / 持平"],
            [[lab, number(t.at[k,"mean"]), number(t.at[k,"median"]), interval(t.loc[k]),
              f"{int(t.at[k,'decreased'])} / {int(t.at[k,'increased'])} / {int(t.at[k,'flat'])}"]
             for k, lab in [("spill","弃电 MWh"),("carbon","系统排放 t"),("energy","站点用电 MWh"),
                            ("green","站点绿电 MWh"),("match","绿电占比差，比例值"),("dc_carbon","站点归属排放 t"),
                            ("cost","成本 元"),("wait","首次等待 P95 h"),("wait10","累计 10% 等待 P95 h")]])
        z["weather_note"] = (f"在这些配对中，{int(((good.carbon < -TOL) & (good.spill > TOL)).sum())} 天出现减排和增弃电，"
            f"{int(((good.green < -TOL) & (good.match > TOL)).sum())} 天站点归属绿电减少但占比上升。"
            f"候选差超过数值容差的日期为 {int((abs(good.candidate)>TOL).sum())} 天。")
        if n > 1:
            z["weather_note"] += (f"逐日留一后，弃电均差在 {number(r.loo_min)} 至 {number(r.loo_max)} MWh 之间。"
                                  f"配对均差的重抽样区间{'包含' if r.lower<=0<=r.upper else '未包含'}零。")
        z["risk"] = (f"弃电配对差的 CVaR95 为 {number(r.cvar95)} MWh。各策略各自取尾部再求差为 "
                     f"{number(t.at['policy_spill','cvar95']-t.at['base_spill','cvar95'])} MWh。"
                     f"两种尾部日期可以不同，样本上端 5% 的质量仅相当于 {n*.05:g} 天。")
    no_wait = screens[(screens.reduction==0) & (screens.wait_cap_h=="any")].iloc[0]
    w1 = screens[(screens.reduction==0) & (screens.wait_cap_h=="1")].iloc[0]
    z["summary_service"]=(f"若要求成本和系统排放不增加，且首次等待的第 95 百分位不超过 1 小时，"
                          f"仅跨站调度在 {w1.S2} 天减少弃电，联合调度在 {w1.S4} 天减少弃电。")
    z["screen_note"] = (f"在 {no_wait.denominator} 个 S0 合格日中，{no_wait.any_policy} 天至少有一种调度方式减弃电且成本与系统排放不增加。"
                        f"再限制首次等待 P95 不超过 1 小时，任一策略满足的日期为 {w1.any_policy} 天，其中 S4 为 {w1.S4} 天。")
    z["service_en"] = ("We also required no increase in cost or system emissions and limited the 95th percentile "
                       "of start delays to one hour. Under these conditions, spatial migration alone reduced "
                       f"curtailment on {w1.S2} days. " + ("Joint scheduling met all three constraints and reduced "
                       f"curtailment on {w1.S4} days." if w1.S4 else "Joint scheduling did so on none."))
    z["service_table"] = table(["最低减排", "首次等待 P95 上限", "S1", "S2", "S3", "S4", "任一策略"],
          [[f"{v.reduction:.0%}", "不限" if v.wait_cap_h=="any" else v.wait_cap_h+" h", v.S1,v.S2,v.S3,v.S4,v.any_policy]
           for v in screens.itertuples() if v.reduction==0 or v.wait_cap_h=="1"])
    m = d[d.group == "main"]
    z["main_table"] = table(["工况", "策略", "弃电 MWh", "排放 t", "站点绿电 MWh", "站点用电 MWh", "运行成本 元", "等待 P95 h", "资格"],
         [[("常规" if t.case=="regular" else "收紧"), t.treatment] +
          ([f"{t.curtailment_mwh:.3f}",f"{t.emissions_t:.2f}",f"{t.dc_green_energy_mwh:.2f}",f"{t.dc_energy_mwh:.2f}",
            f"{t.total_cost_cny:.0f}",f"{t.p95_start_wait_h:.2f}"] if t.eligible else ["缺"]*6) +
          [("合格" if t.eligible else t.outcome)] for t in m.itertuples()])
    main = m[m.case == "regular"].set_index("treatment")
    z["energy_note"] = "常规日 S0 与 S4 未共同通过校核，无法估计用电分项差。"
    if main.loc[["S0","S4"],"eligible"].all():
        z0, z4 = main.loc["S0"], main.loc["S4"]
        def diff(k, q=3):
            return number(z4[k]-z0[k], q)
        z["energy_note"] = (f"在常规日，S4 相对 S0 的服务器工时变化为 {diff('da_capacity_total_server_h',0)} 台时。"
            f"站点总用电变化 {diff('dc_energy_mwh')} MWh，其中空闲服务器及对应制冷、计算与搬运等活动及对应制冷、"
            f"储能净交换分别变化 {diff('idle_with_cooling_mwh')}、{diff('active_with_cooling_mwh')} 和 {diff('storage_mwh')} MWh。"
            f"系统弃电变化 {diff('curtailment_mwh')} MWh。用电分解解释能量来源，不识别单一设备的消纳效应。")
    z["decomposition"] = "常规工况未获得五组共同合格的数据，未报告相互作用。"
    if main.loc[list(BASIC), "eligible"].all():
        q0,q1,q2,q3,q4 = main.loc[list(BASIC), "curtailment_mwh"]
        z["decomposition"] = (f"在常规日，固定排班下移时、跨站、二者交互的弃电变化依次为 "
                              f"{number(q1-q0)}、{number(q2-q0)}、{number(q3-q1-q2+q0)} MWh。"
                              f"S3 相对 S0 变化 {number(q3-q0)} MWh，S4 相对 S3 变化 {number(q4-q3)} MWh。")
    scans = []
    for group in ("scale", "line", "window", "price"):
        r = pairs[(pairs.group==group) & (pairs.after=="S4")]
        miss = r.baseline_status.eq("no_fixed_reference").sum()
        n_ok = r.paired.sum()
        scans.append([GROUP[group],len(r),miss,len(r)-n_ok-miss,n_ok,(r.spill<-TOL).sum(),(r.spill>TOL).sum(),
                      (abs(r.spill)<=TOL).sum(),((r.spill>TOL)&(r.carbon<-TOL)).sum()])
    z["grid_table"] = table(["扫描","点数","无基准","其他未配对","配对","降","升","平","增弃且减排"],scans)
    z["grid_note"] = f"公开作业规模扫描共 {scans[0][1]} 点，其中 {scans[0][4]} 点形成合格对照"
    z["failure_table"] = table(["数据组","计划","有轨迹","无基准","其他未执行","轨迹不合格","合格"],
        [[GROUP.get(g,g),len(v),v.status.eq("executed").sum(),v.status.eq("no_fixed_reference").sum(),
          (~v.status.isin(["executed","no_fixed_reference"])).sum(),(v.status.eq("executed") & ~v.eligible).sum(),v.eligible.sum()]
         for g,v in d.groupby("group")])
    z["power"] = (f"{len(d)} 条计划中，{len(power)} 条有执行轨迹，共校核 {len(hourly)} 个方案时段。"
                  f"再调节前，机组有功、无功越界分别涉及 {int(power.bounds_violated_slots.sum())}、"
                  f"{int(power.q_bounds_violated_slots.sum())} 个时段，两类可以重叠。"
                  f"再调节后仍有 {int(power.unresolved_slots.sum())} 个时段未解决。"
                  f"综合供电、服务和轨迹完整性，共 {int(d.eligible.sum())} 条记录合格。")
    z["limits"] = f"有 {int((d.time_limit_solves>0).sum())} 条执行记录包含限时求解，合计 {int(d.time_limit_solves.sum())} 次"
    jq = d[d.eligible]
    z["job_note"] = (f"全部合格方案累计 {int(jq.jobs.sum())} 个作业实例，其中 {int(jq.interrupted.sum())} 个执行过程有间断，"
                     f"{int(jq.first_under_1pct.sum())} 个首次执行量低于需求的 1%。{int(jq.migrated.sum())} 次跨站执行中，"
                     f"{int(jq.migration_same_slot.sum())} 次在到达当小时开始。电池和蓄冰在同一站同一小时双向充放的记录分别为 "
                     f"{int(jq.battery_dual_hours.sum())} 和 {int(jq.ice_dual_hours.sum())} 个设备时。")
    z["frontier_table"] = table(["工况","固定弃电","灵活弃电","潜力下界","潜力上界","有解扫描点","限时有解次数"],
        [[FRONT[v['case']], *[number(v[k],signed=False) for k in ("fixed_mwh","flex_mwh","lower_mwh","upper_mwh")],
          f"{v['feasible']}/{v['probes']}",v["limited"]] for v in frontier])
    z["frontier_note"] = f"{sum(v['feasible'] for v in frontier)} 个成本与排放限额组合获得日前可行解"
    z["ext_table"] = table(["工况","策略","状态","批任务完成率","按期作业","交互缺额 MWh","执行回退次数","扩展组资格"],
        [[("常规" if t.case=="base" else "收紧"),t.treatment,t.status]+
         ([f"{t.batch_completion_rate:.3%}",f"{int(t.tasks_on_time)}/{int(t.tasks_total)}",
           f"{t.interactive_shed_mwh:.3f}",int(t.fallback_count)] if t.status=="executed" else ["缺"]*4)+
         [("通过" if t.eligible else "未通过")] for t in ext.itertuples()])
    return z


def supplemental(out, d, tables):
    root = out/"sensitivity"
    labels = {"regular":"常规", "congested":"收紧", "p80_l80":"80% / 80%", "p80_l100":"80% / 常规",
              "2023-04-10":"4 月 10 日", "p100_l60":"100% / 60%"}
    parts = []
    def add_title(text):
        parts.append(f"### 4.{8+sum(t.startswith('###') for t in parts)} {text}")

    if (root/"controls.csv").exists():
        ctrl = pd.read_csv(root/"controls.csv")
        ctrl["eligible"] = flag(ctrl.eligible)
        ensure(not ctrl.duplicated(KEY).any(), "duplicate controls")
        joint = pd.concat([d[d.treatment.isin(BASIC)],ctrl], ignore_index=True)
        ensure(not joint.duplicated(["case","treatment"]).any(), "ambiguous control baseline")
        lookup = joint.set_index(["case","treatment"])
        contrasts = []
        def contrast(case, a, b):
            u, v = lookup.loc[(case,a)], lookup.loc[(case,b)]
            ensure(u.input_hash==v.input_hash, f"unequal inputs {case}: {a} / {b}")
            ok = bool(u.eligible and v.eligible)
            r = dict(case=case, before=a, after=b, paired=ok)
            for k in ("curtailment_mwh","emissions_t","total_cost_cny","da_capacity_total_server_h","p95_start_wait_h"):
                r[k] = v[k]-u[k] if ok else np.nan
            contrasts.append(r)
            return number(r["curtailment_mwh"]) if ok else "未配对"

        add_title("排班和台时的附加对照")
        parts.append("将 S3 与 S4 之间的变化再分两步。等台时组允许重排在线服务器与作业，保持总台时等于 S0。再将等式改为不超过 S0，得到 S4。另设固定作业组，锁定执行站点和时刻，只开放受台时上限约束的排班。各列为后者减前者，单位 MWh。斜线前后依次为风光渗透率和走廊容量。")
        rows = []
        for case in sorted(ctrl.loc[ctrl.treatment.eq("EqualHours"),"case"]):
            rows.append([labels.get(case,case),contrast(case,"S3","EqualHours"),contrast(case,"EqualHours","S4"),
                         contrast(case,"S3","S4"),contrast(case,"S0","FixedJobs")])
        parts.append(table(["工况","等台时组减 S3","S4 减等台时组","S4 减 S3","固定作业组减 S0"], rows))
        normal = lookup.loc["regular"]
        if normal.loc[["S3","EqualHours","S4"],"eligible"].all():
            x, y, z = (normal.loc[k] for k in ("S3","EqualHours","S4"))
            first = y.curtailment_mwh - x.curtailment_mwh
            second = z.curtailment_mwh - y.curtailment_mwh
            parts.append(f"常规日，等台时重排相对 S3 的弃电变化为 {number(first)} MWh。"
                         f"将总台时等式放宽为上限后，实际台时变化 {number(z.da_capacity_total_server_h-y.da_capacity_total_server_h,0)}，"
                         f"弃电再变化 {number(second)} MWh，排放变化 {number(z.emissions_t-y.emissions_t)} t CO₂，"
                         f"首次等待 P95 从 {y.p95_start_wait_h:.2f} h 变为 {z.p95_start_wait_h:.2f} h。"
                         "第二步还包含其他决策与工时变化的联动。")
        parts.append("若个别工况未完成全套配对，只解释其有共同合格记录的对照。")
        add_title("储能运行和碳价分项")
        parts.append("同时要求同一设备充放互斥和期末库存回到初值，比较 S4 与 S0 的执行弃电差。两个储能约束共同改变，无法单独归因。")
        rows = []
        for case in sorted(ctrl.loc[ctrl.treatment.eq("StorageS0"),"case"]):
            rows.append([labels.get(case,case),contrast(case,"S0","S4"),contrast(case,"StorageS0","StorageS4")])
        parts.append(table(["工况","主实验差 MWh","储能附加约束差 MWh"],rows))
        parts.append("各计价组均采用相同的信号迭代规则，保留原有系统排放小权重。仅系统计价通过在排放权重中加入碳价与货币项权重的乘积实现。下表以不收取碳价的同工况为基准。")
        rows = []
        for case in sorted(ctrl.loc[ctrl.treatment.eq("NoCharge"),"case"]):
            for arm, title in [("SystemOnly","仅系统"),("NodeOnly","仅节点"),("Both","两者")]:
                delta = contrast(case,"NoCharge",arm)
                r = contrasts[-1]
                rows.append([labels.get(case,case),title,delta,number(r["emissions_t"]),number(r["total_cost_cny"],2)])
        parts.append(table(["工况","计价项","弃电差 MWh","排放差 t","成本差 元"],rows))
        write(pd.DataFrame(contrasts),tables/"mechanism_pairs.csv")
    if (root/"service.csv").exists():
        add_title("跨站搬运的时间约束")
        service = pd.read_csv(root/"service.csv")
        service["paired"] = flag(service.paired)
        parts.append("同一策略下，跨站任务改为到达后一小时才可计算。允许重新择站，留在原站不必等待。下表为增加这一约束后的结果减去原规则下的结果。")
        rows = []
        for t in service.itertuples():
            rows.append([labels.get(t.case,t.case),t.treatment]+
                        ([number(t.delta_migrations,0),number(t.delta_p95_first_wait_h),
                          number(t.delta_p95_ten_wait_h),number(t.delta_curtailment_mwh)]
                         if t.paired else ["未配对"]*4))
        parts.append(table(["工况","策略","迁移数差","首次等待 P95 差 h","累计 10% 等待 P95 差 h","弃电差 MWh"],rows))
    if (root/"forecast_pairs.csv").exists():
        add_title("留出作业与有限预见")
        design = read(root/"forecast_design.json")
        f = pd.read_csv(root/"forecast_pairs.csv")
        f["paired"] = flag(f.paired)
        ensure(design["shared_job_names"]==0 and design["main_protocol"]==protocol_hash(), "stale forecast study")
        ensure(not set(d[d.group.eq("weather")]["case"]) & set(f.date), "date leakage")
        parts.append(f"另取未进入主样本的 {design['n_jobs']} 个作业，估计用电 {design['sample_mwh']:.8f} MWh。"
                     "每组均预先知道作业目录与交互负荷。滚动方案在日内只更新当前小时的观测，后续风光与基础负荷沿用日前预测。"
                     "下表取 S4 减 S0。日期和误差种子交叉重复，共用一个留出作业集。")
        parts.append(table(["日期","种子","日内信息","弃电差 MWh","排放差 t","等待 P95 差 h"],
              [[t.date,t.seed,{"perfect":"完美预见","rolling":"逐时更新"}[t.information]]+
               ([number(t.delta_curtailment_mwh),number(t.delta_emissions_t),number(t.delta_p95_start_wait_h)]
                if t.paired else ["未配对"]*3) for t in f.itertuples()]))
    if (root/"restore_pairs.csv").exists():
        add_title("逐条恢复支路容量")
        b = pd.read_csv(root/"restore_pairs.csv")
        base = d[(d["case"]=="p80_l80") & d.treatment.isin(["S0","S4"])].set_index("treatment")
        raw = pd.read_csv(root/"restore_arms.csv")
        ensure(len(b)==5 and set(b.branch)=={6,9,13,19,20} and len(raw)==10, "branch controls incomplete")
        ensure(raw.non_grid_hash.eq(base.non_grid_hash.iloc[0]).all(),"branch experiment changed exogenous inputs")
        parts.append("在风光渗透率为 80%、五条走廊支路均收紧至常规值 80% 的工况下，每次只将一条支路恢复到常规容量。每一行均重新优化 S0 和 S4。差值为 S4 减 S0。")
        parts.append(table(["支路编号","原容量 MVA","恢复后 MVA","候选差 MWh","执行差 MWh","排放差 t"],
            [[int(t.branch),number(t.before_mva,0,False),number(t.after_mva,0,False)] +
             ([number(t.curtail_candidate_mwh),number(t.curtailment_mwh),number(t.emissions_t)]
             if t.paired else ["未配对"]*3) for t in b.itertuples()]))
        if base.eligible.all() and flag(b.paired).all():
            delta=base.loc["S4","curtailment_mwh"]-base.loc["S0","curtailment_mwh"]
            flip=b.loc[b.curtailment_mwh*delta<0,"branch"].tolist()
            if flip==[19]:
                parts.append(f"五条支路同时收紧时，执行弃电差为 {number(delta)} MWh。仅在恢复第 19 条支路（母线 12–13）时符号发生反转，变为 {number(b.loc[b.branch==19,'curtailment_mwh'].iloc[0])} MWh。这个对照定位了对结果敏感的容量参数。其他限额仍保持收紧，不能据此认定这条支路在所有网架中都起决定作用。")
    for file in ("restore_arms.csv","restore_pairs.csv","controls.csv","service.csv","service_arms.csv","forecast_pairs.csv","forecast.csv",
                 "forecast_design.json","forecast_tasks.csv"):
        if (root/file).exists():
            shutil.copyfile(root/file,tables/file)
    return "\n\n".join(parts)


def assemble(out, paper, stamp, extension="extension39"):
    src = out / "analysis"
    audit = read(src / "audit.json")
    ensure(audit["complete"] and not audit["errors"] and not audit["missing"] and audit["protocol"] == stamp,
           "incomplete or stale controlled audit")
    d = pd.read_csv(src/"verified_summary.csv")
    ensure(d.protocol.eq(stamp).all() and not d.duplicated(KEY).any(), "mixed protocols or duplicate cells")
    expected = {(g, c.name, k) for g,c,arms in experiment_matrix() for k in arms}
    ensure(set(d[KEY].itertuples(index=False, name=None)) == expected, "wrong experiment matrix")
    d["eligible"] = flag(d.eligible)
    ensure((~d.eligible | d.status.eq("executed")).all(), "failed cell marked eligible")
    masks = d.status.eq("executed")
    ensure(flag(d.loc[d.eligible, "final_ac_verified"]).all(), "unverified row in main results")
    checks, hourly = check_power(src, d)
    unit, inputs = check_inputs(out, d)
    ensure(d[d["case"].isin(["p80_l100","p80_l80"])].non_grid_hash.nunique()==1,
           "unmatched corridor experiment")
    d["outcome"] = np.select([d.eligible, ~masks, d.unresolved_slots.fillna(0).gt(0)],
                              ["accepted",d.status, "ac_failed"], "service_or_trace_failed")
    service = pd.DataFrame([service_item(out, (r.group,r.case,r.treatment), inputs[r.group,r.case], r.eligible)
                            for r in d[masks].itertuples()])
    d = d.merge(service, on=KEY+["eligible"], how="left", validate="1:1")
    ensure(np.allclose(d.loc[d.eligible,"net_mwh"], d.loc[d.eligible,"dc_energy_mwh"], atol=1e-5, rtol=0),
           "dispatch ledger vs daily site energy")
    pairs = paired(d)
    weather = pairs[(pairs.group=="weather") & (pairs.after=="S4")].copy()
    weather["carbon_down_spill_up"] = ((weather.carbon<-TOL)&(weather.spill>TOL)).where(weather.paired)
    weather["match_up_green_down"] = ((weather.match>TOL)&(weather.green<-TOL)).where(weather.paired)
    stats = day_statistics(weather)
    fx = pairs[(pairs.group=="line") & (pairs.after=="S4")].set_index("case")
    screens = screen(d)
    potentials = read(out/"frontier/potential.json")
    ensure(set(v["case"] for v in potentials)==set(FRONT) and len(potentials)==len(FRONT), "missing frontier")
    frontiers = {}
    for v in potentials:
        case = v["case"]
        f = pd.read_csv(out/"frontier"/(case+".csv"))
        ensure(len(f)==24 and f.label.is_unique and (f.label.str.startswith("c") & f.cost.notna()).sum()==v["feasible"],
               f"missing frontier references {case}")
        ensure(f[f.label!="fixed"].input_hash.eq(d.loc[d["case"]==case,"input_hash"].iloc[0]).all(),
               f"wrong day-ahead inputs {case}")
        frontiers[case]=f
    ext = pd.read_csv(out/extension/"summary.csv")
    ensure(set(ext[["case","treatment"]].itertuples(index=False, name=None)) ==
           {(g, m) for g in ("base","stress") for m in (*BASIC,"NoAC")} and len(ext)==12,
           "missing IEEE39 experiments")
    ext["eligible"]=flag(ext.eligible)
    z = context(d, unit, inputs, hourly, checks, pairs, fx, weather, stats, screens, potentials, ext)
    paired_days = weather.loc[weather.paired, "case"].tolist()
    if paired_days:
        changes=[]
        for day in paired_days:
            folder=out/"weather"/day
            def counts(arm):
                return pd.read_csv(folder/arm/"dispatch.csv").filter(regex=r"^site_\d+_servers$").to_numpy()
            changes.append(not np.allclose(counts("S0"),counts("S4"),atol=1e-6,rtol=0))
        moved=d[(d.group=="weather") & d["case"].isin(paired_days) & (d.treatment=="S4")].migration_jobs.sum()
        z["weather_note"]+=f"在这 {len(changes)} 对中，S4 的逐站逐时在线台数与 S0 不同的有 {sum(changes)} 天，S4 累计迁移 {int(moved)} 项作业。"
        if sum(changes)==0 and moved==0:
            z["weather_note"]+="该负荷规模下，开放排班与迁移并未改变实际排班和执行站点。组间差异包含时段分配和电力侧重新调度的影响，不能据此估计大规模跨站迁移收益。"
    (paper / "tables").mkdir(parents=True,exist_ok=True)
    z["sensitivity"] = supplemental(out,d,paper/"tables")
    text = Template(Path(__file__).with_name("rectified_manuscript.md").read_text(encoding="utf-8")).substitute(z)
    cn, en = text.split("<!-- abstract_en -->")
    tables = paper / "tables"
    figures = paper / "figures"
    tables.mkdir(parents=True,exist_ok=True)
    figures.mkdir(parents=True,exist_ok=True)
    for filename in ("summary.csv","verified_summary.csv","audit.json","power_check.csv","power_hourly.csv",
                     "power_audit.json","power_corrections.csv","temporal_match.csv","reference_deficits.csv",
                     "paired.csv","contributions.csv","execution_limits.csv","statistics.json","risk.csv",
                     "weather_path.csv","generation.csv"):
        if (src/filename).exists():
            dest = {"summary.csv":"raw_summary.csv","verified_summary.csv":"summary.csv"}.get(filename,filename)
            shutil.copyfile(src/filename,tables/dest)
    shutil.copyfile(CATALOG,tables/"gpu_energy.csv")
    power_pairs = pairs[pairs.paired & pairs.after.eq("S4")][["group","case","carbon","cost","spill"]].copy()
    power_pairs.columns=["group","case","emissions_t","total_cost_cny","curtailment_mwh"]
    power_pairs["ramp_ok"]=True
    write(power_pairs,tables/"power_pairs.csv")
    for name, df in (("capacity_inputs", unit), ("job_service",service), ("policy_pairs",pairs),
                     ("weather_days",weather), ("weather_statistics",stats), ("service_by_policy",screens),
                     ("eligibility", d[KEY+["status","outcome","eligible","ac_recovery_reason","sla_status",
                                            "ac_final_insecure_slots","strict_site_mwh","failure_fallback_slots"]]),
                     ("ieee39",ext), ("potential",pd.DataFrame(potentials)),
                     ("frontier", pd.concat([v.assign(scenario=k) for k,v in frontiers.items()]))):
        write(df,tables/(name+".csv"))
    figure_set(pairs,fx,frontiers,figures)
    for filename, content in (("manuscript_zh.md",cn), ("abstract_en.md",en)):
        ensure("nan" not in content.lower().split() and "None" not in content, f"missing output {filename}")
        (paper/filename).write_text(content.strip()+"\n",encoding="utf-8")
    (paper/"README.md").write_text(
        "# 五站对照实验与交流校核\n\n[中文稿](manuscript_zh.md) · [英文摘要](abstract_en.md)\n\n"
        "实验入口为 [新版实验目录](../results/controlled_5dc_v2)。完成全量求解、审计、出力复核和统计后，在项目根目录运行 "
        + chr(96)+"python -m v70_lcc_v4.publish_rectified"+chr(96)+"。本次实验协议 SHA-256 为 "+stamp+"。\n\n"
        "表格中 group、case、treatment 唯一定位方案，slot 从 0 开始。"
        "[原始记录](tables/raw_summary.csv) 和 [校核结果](tables/summary.csv) 保留全部状态。"
        "若出力恢复失败，原数值仅供诊断。分析以 eligible 为真且双方都有完整轨迹为准。"
        "具体缺失原因见 [资格表](tables/eligibility.csv) 和 [逐时复核](tables/power_hourly.csv)。"
        "AC 恢复失败的出力属于未通过的候选，禁止作为已交付结果引用。\n\n"
        "图 1、3 使用 [固定基准对照](tables/policy_pairs.csv)，图 2 使用 [气象日逐日对照](tables/weather_days.csv)，"
        "图 4 使用 [日前限额扫描](tables/frontier.csv)。[逐项作业电量](tables/gpu_energy.csv)、"
        "[原尺度和各倍率核查](tables/capacity_inputs.csv)、[服务与用电分解](tables/job_service.csv)、"
        "[按策略筛选](tables/service_by_policy.csv)、[统计区间](tables/weather_statistics.csv) 支持独立核对。"
        "首次达到 10% 的等待从作业到达算至累计执行跨过 10% 的那个小时的起点。"
        "双向充放电按站点设备时计，阈值 10⁻⁶ MW。所有图另存同名 PDF。\n\n"
        "policy_pairs.csv 中各效应列均为 after 减 before，match 是比例差。"
        "weather_statistics.csv 的 base_spill 和 policy_spill 是各自绝对量。"
        "其他表若采用避免弃电贡献，则正号代表减弃电。表格空白不表示零。"
        "无基准、未求解与未过校核应分别计数。\n",encoding="utf-8")
    manifest={p.relative_to(paper).as_posix():digest(p) for p in sorted(paper.rglob("*")) if p.is_file()}
    (paper/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    return manifest


def main():
    ensure(OUT == ROOT/"results"/"controlled_5dc_v2", "legacy inputs cannot be published as corrected results")
    with TemporaryDirectory(prefix="article-", dir=OUT) as tmp:
        stage = Path(tmp)
        manifest=assemble(OUT,stage,protocol_hash())
        for filename in [*manifest,"manifest.json"]:
            dest=PAPER/filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(stage/filename,dest)
        ensure(all(digest(PAPER/name)==code for name,code in manifest.items()), "publication copy mismatch")
    print("Verified",len(manifest),"article files in",PAPER,flush=True)


if __name__ == "__main__":
    main()
