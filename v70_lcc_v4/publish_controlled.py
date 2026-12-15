"""Build a separate Chinese research draft and English abstract using only verified data."""
import argparse
import hashlib
from pathlib import Path
import shutil
from string import Template

import pandas as pd
import numpy as np

from .analyze_controlled import DATA, build
from .audit_generation import validate
from .audit_controlled import equal, read_json, require
from .controlled import CONFIG, OUT, ROOT
from .figures_controlled import illustrate
from .run_controlled import protocol_hash
from .temporal_match import match_table
from .runner import write_json

PAPER = ROOT / "paper_5dc_controlled"


def extension_table():
    results = pd.read_csv(OUT / "extension39" / "summary.csv")
    require(len(results) == 12 and results.non_grid_hash.nunique() == 1, "invalid 39-bus results")
    cells = []
    for t in results.itertuples():
        label = ("常规 " if t.case == "base" else "收紧 ") + t.treatment
        if t.status != "executed":
            cells.append([label, "—", "—", "—", "—", "—", "—", "日前无解"])
            continue
        cells.append(
            [
                label,
                f"{t.curtailment_mwh:.2f}",
                f"{t.emissions_t:.1f}",
                f"{t.batch_completion_rate:.2%}",
                f"{t.interactive_shed_mwh:.2f}",
                int(t.fallback_count),
                int(t.ac_final_insecure_slots),
                "是" if t.eligible else "否",
            ]
        )
    stress = results[results.case == "stress"]
    base = results[results.case == "base"].set_index("treatment")
    text = table(["工况", "弃电 MWh", "排放 t", "批任务完成率", "交互缺额 MWh", "回退时段", "越限时段", "可配对"], cells)
    text += (
        f"\n\n六站常规工况中，S4 相对 S0 的弃电变化为 "
        f"{base.loc['S4'].curtailment_mwh - base.loc['S0'].curtailment_mwh:+.2f} MWh，"
        f"系统排放变化为 {base.loc['S4'].emissions_t - base.loc['S0'].emissions_t:+.2f} t CO₂。"
        f"线路收紧后，{len(stress)} 个方案中有 {int(stress.eligible.sum())} 个满足可交付条件。"
        "即使最终电压与线路负载率均未越限，也要排除牺牲服务获得的消纳收益。"
    )
    return text


def check_power(data, df):
    checks = pd.read_csv(data / "power_check.csv")
    ids = ["group", "case", "treatment"]
    raw = df[df.status == "executed"]
    joined = raw.merge(checks, on=ids, validate="one_to_one", suffixes=("_raw", ""))
    require(len(joined) == len(checks) == len(raw), "power check missing cases")
    good = joined[joined.eligible].copy()
    equal(good.curtailment_mwh_raw, good.curtailment_mwh, "unchanged renewables")
    factors = read_json(CONFIG / "base_5dc.json")["generation"]["emission_factor_t_per_mwh"]
    equal(
        good[[f"pg_{i}_mwh" for i in range(1, 6)]].values @ np.array(factors),
        good.emissions_t,
        "corrected generator emissions",
    )
    good["ramp_ok"] = good.ramp_excess_mw <= 1e-6
    case_ids = ["group", "case"]
    pairs = good[good.treatment == "S0"].merge(
        good[good.treatment == "S4"], on=case_ids, suffixes=("_0", "_4"), validate="one_to_one"
    )
    results = pairs[case_ids].copy()
    for variable in ("emissions_t", "total_cost_cny", "curtailment_mwh"):
        results[variable] = pairs[variable + "_4"] - pairs[variable + "_0"]
    results["ramp_ok"] = pairs.ramp_ok_0 & pairs.ramp_ok_4
    results.to_csv(data / "power_pairs.csv", index=False, encoding="utf-8-sig")
    weather = results[results.group == "weather"]
    rows = []
    for scope, z in (
        ("常规", results[results.case == "regular"]),
        ("收紧", results[results.case == "congested"]),
        ("气象日", weather),
        ("气象日含爬坡检查", weather[weather.ramp_ok]),
    ):
        rows.append(
            [
                scope,
                len(z),
                *(
                    [
                        f"{z.curtailment_mwh.mean():+.3f}",
                        f"{z.emissions_t.mean():+.2f}",
                        f"{z.total_cost_cny.mean():+.0f}",
                        int((z.emissions_t < -1e-6).sum()),
                    ]
                    if len(z)
                    else ["—"] * 4
                ),
            ]
        )
    policies = good[(good.group == "weather") & good.treatment.isin(["S0", "S1", "S2", "S3", "S4"])]
    baseline = policies[policies.treatment == "S0"]
    pool = policies.merge(baseline, on="case", suffixes=("", "_base"), validate="many_to_one")
    joint = pool[
        (pool.emissions_t <= pool.emissions_t_base + 1e-6)
        & (pool.total_cost_cny <= pool.total_cost_cny_base + 1e-6)
        & (pool.curtailment_mwh < pool.curtailment_mwh_base - 1e-6)
    ]
    prompt = joint[joint.p95_start_wait_h <= 1.0 + 1e-6]
    screens = pd.DataFrame({"case": baseline.case, "ramp_ok": baseline.ramp_ok})
    for key, sub in (
        ("improved", joint),
        ("improved_wait_1h", prompt),
        ("improved_wait_1h_ramp", prompt[prompt.ramp_ok & prompt.ramp_ok_base]),
    ):
        screens[key] = screens.case.isin(sub.case)
    screens.to_csv(data / "power_screen.csv", index=False, encoding="utf-8-sig")
    note = (
        "原交流潮流检查约束线路和电压，平衡机组承担网损偏差后可能发生负出力。"
        f"五站 {len(raw)} 个已执行方案中，{int((joined.bounds_violated_slots > 0).sum())} 个方案的 "
        f"{int(joined.bounds_violated_slots.sum())} 个时段出现机组有功越界。复核冻结各站负荷、任务和风光出力，"
        "优先按其余机组可调余量分摊偏差，必要时改用单台机组调节或改变电压给定值，重新求解交流潮流。"
        "只有收敛且满足各机组有功、支路容量和节点电压约束的结果才用于重算排放与发电成本。"
        "若再分配引起相邻时段爬坡越界，则下调该机组出力较高的时段，由平衡机组补足，并再次校核潮流。"
        "所有时段均找到符合有功限额的出力。"
        "\n\n以下为复核后 S4 减 S0 的日均差。末行还要求两组常规机组相邻小时的出力变化均不超过爬坡限额。"
        "\n\n"
        + table(["范围", "配对数", "弃电 MWh", "排放 t", "成本 元", "减排天数"], rows)
        + f"\n\n按复核后的排放和成本筛选，{len(screens)} 个有基准的气象日中有 "
        f"{int(screens.improved.sum())} 天能同时做到减弃电、排放和成本不增加。"
        f"增加 1 小时的等待时间第 95 百分位上限后剩 {int(screens.improved_wait_1h.sum())} 天，"
        f"再要求双方满足相邻小时爬坡限额后剩 {int(screens.improved_wait_1h_ramp.sum())} 天。"
        "五站的碳责任与绿电占比按复核后潮流重算。六站扩展仍采用原模型口径。逐时再分配没有重新优化全日机组组合。"
    )
    return note


def table(headers, records):
    def line(fields):
        return "| " + " | ".join(map(str, fields)) + " |"

    return "\n".join(
        [line(headers), line(["---"] + ["---:"] * (len(headers) - 1))]
        + [line(row) for row in records]
    )


def fmt(x):
    return f"{x:+.2f}" if abs(x) >= 0.005 else "0.00"


def weather_paths(data, days):
    """Reconcile the daily differences with paired hourly joint dispatch."""
    tracks = []
    for day in days.itertuples():
        root = OUT / "weather" / day.case
        a, b = [pd.read_csv(root / k / "slots.csv").set_index("slot") for k in ("S0", "S4")]
        equal(a.index, b.index, "timestamps")
        equal(a.available_mwh, b.available_mwh, "wind and solar")
        h = pd.DataFrame({"case": day.case, "slot": a.index})
        for name in (
            "curtail_candidate_mwh",
            "curtail_feedback_mwh",
            "curtail_mwh",
            "batch_exec_mwh",
            "dc_load_mw",
            "candidate_violations",
            "iterations",
        ):
            h["S0_" + name], h["S4_" + name] = a[name].values, b[name].values
            h["delta_" + name] = b[name].values - a[name].values
        equal(h.delta_curtail_mwh.sum(), day.spill, "daily difference")
        equal(h.delta_curtail_candidate_mwh.sum(), day.candidate, "daily candidate")
        equal(h.delta_curtail_feedback_mwh.sum(), day.feedback, "daily feedback")
        tracks.append(h)
    trace = pd.concat(tracks, ignore_index=True)
    trace.to_csv(data / "weather_path.csv", index=False, encoding="utf-8-sig")
    left = days[days.spill < -1e-6].sort_values("spill").head(1)
    right = days[days.spill > 1e-6].sort_values("spill").tail(1)
    paragraphs = [
        f"{sum(days.candidate.abs() < 1e-6)} 天的两组首轮候选日弃电量相同，"
        f"{sum(days.execution_change.abs() < 1e-6)} 天的反馈后差值与最终差值相同。"
        "据此可以定位差异出现的阶段，但反馈过程还包括发电、储能和任务的重新调度。"
    ]
    if len(left) and len(right) and len(days) > 2:
        selected = pd.concat([left, right])
        for row in selected.itertuples():
            chosen = trace[trace.case == row.case]
            h = chosen.loc[chosen.delta_curtail_mwh.abs().idxmax()]
            paragraphs.append(
                f"{row.case} 的第 {int(h.slot) + 1} 个时段，S4 相对 S0 的站点总负荷变化 "
                f"{h.delta_dc_load_mw:+.2f} MW，执行弃电变化 {h.delta_curtail_mwh:+.2f} MWh。"
            )
        residual = days[~days.case.isin(selected.case)].spill
        paragraphs.append(
            f"仅作敏感性检验，排除增减幅度最大的两天后，其余 {len(residual)} 天的平均弃电差为 "
            f"{residual.mean():+.3f} MWh。主统计保留全部配对日。"
        )
    return "".join(paragraphs)


def generator_attribution(data, reg, preview):
    rates = read_json(CONFIG / "base_5dc.json")["generation"]["emission_factor_t_per_mwh"]
    output = pd.DataFrame({"generator": np.arange(1, len(rates) + 1), "t_per_mwh": rates})
    for mode in ("S0", "NoPrice", "S4"):
        col = mode + "_mwh"
        if preview:
            slots = pd.read_csv(OUT / "main" / "regular" / mode / "slots.csv")
            output[col] = [slots[f"pg_{g}_mw"].sum() for g in output.generator]
        else:
            power = pd.read_csv(data / "power_check.csv")
            row = power[(power.case == "regular") & (power.treatment == mode)].iloc[0]
            output[col] = [row[f"pg_{g}_mwh"] for g in output.generator]
        equal((output[col] * output.t_per_mwh).sum(), reg.loc[mode].emissions_t, "unit emissions")
    for old in ("S0", "NoPrice"):
        output["vs_" + old + "_t"] = (output.S4_mwh - output[old + "_mwh"]) * output.t_per_mwh
    output.to_csv(data / "generation.csv", index=False, encoding="utf-8-sig")
    return output


def make_text(data, stats, preview):
    df = pd.read_csv(data / "summary.csv")
    checks = check_power(data, df) if not preview else "待复核"
    if not preview:
        df = pd.read_csv(data / "verified_summary.csv")
    pairs = pd.read_csv(data / "paired.csv")
    ab = pairs[(pairs.before == "S0") & (pairs.after == "S4")]
    good = ab[ab.condition == "paired"]
    parts = pd.read_csv(data / "contributions.csv").set_index("case")
    primary = df[df.group == "main"]
    main = primary.set_index(["case", "treatment"])
    reg, stress = (main.loc[c] for c in ("regular", "congested"))
    gap = reg.loc["S0"].curtailment_mwh - reg.loc["S4"].curtailment_mwh
    q = stats["S4-S0"]["spill"]
    e = stats["S4-S0"]["carbon"]
    v = stats["avoided_mwh"]
    days = good[good.group == "weather"]
    main_table, stage_table = [], []
    for case, t in (("常规", reg), ("收紧", stress)):
        for key, row in t.iterrows():
            require(row.status == "executed", "missing main result")
            main_table.append(
                [
                    case + " " + key,
                    f"{row.curtailment_mwh:.2f}",
                    f"{row.emissions_t:.2f}",
                    f"{row.dc_carbon_responsibility_t:.2f}",
                    f"{row.dc_green_matching_rate:.2%}",
                    f"{row.total_cost_cny:.0f}",
                    f"{row.on_time_ratio:.1%}",
                    f"{row.p95_start_wait_h:.2f}",
                    int(row.ac_final_insecure_slots),
                ]
            )
            if key in ("NoAC", "NoPrice", "S4"):
                stage_table.append(
                    [
                        case + " " + key,
                        f"{row.curtail_candidate_mwh:.2f}",
                        f"{row.curtail_feedback_mwh:.2f}",
                        f"{row.curtailment_mwh:.2f}",
                        int(row.fallback_count),
                        f"{row.unserved_mwh:.3f}",
                    ]
                )
    weather_text = (
        f"按日计算 S4 减 S0 的差值，弃电下降 {q['decrease']} 天、上升 {q['increase']} 天、"
        f"持平 {q['tied']} 天。改善日共减少 {-q['negative_sum']:.2f} MWh，增加日共增加 "
        f"{q['positive_sum']:.2f} MWh。弃电差的中位数为 {q['median']:.3f} MWh，"
        f"平均系统排放差为 {e['mean']:+.2f} t CO₂。弃电与排放同时下降的天数为 "
        f"{int(((days.spill < -1e-6)&(days.carbon < -1e-6)).sum())}。"
        "区间估计按日期成对、有放回重抽样 50000 次，使用 2.5% 和 97.5% 分位数，随机种子为 2026。"
        "\n\n"
        f"最大弃电下降出现在 {days.loc[days.spill.idxmin(),'case']}，变化为 {days.spill.min():+.2f} MWh。"
        f"最大弃电增加出现在 {days.loc[days.spill.idxmax(),'case']}，变化为 {days.spill.max():+.2f} MWh。"
        f"在五组均可交付的 {v['total']['n']} 天内，时间、空间、交互、排班的日均贡献依次为 "
        + "、".join(f"{v[k]['mean']:+.3f}" for k in ("time", "space", "interaction", "servers"))
        + " MWh。"
        + "\n\n"
        + weather_paths(data, days)
    )
    risks = pd.read_csv(data / "risk.csv")
    risk_table = []
    for key, sub in risks.groupby("mode", sort=False):
        z = sub.set_index("metric")
        risk_table.append(
            [
                key,
                int(z.iloc[0].eligible),
                int(z.iloc[0].n),
                f"{z.loc['spill','mean']:.2f}",
                f"{z.loc['spill','cvar95']:.2f}",
                f"{z.loc['carbon','mean']:.1f}",
                f"{z.loc['carbon','cvar95']:.1f}",
                f"{z.loc['cost','mean']:.0f}",
            ]
        )
    diag = df[df.case == "2023-04-10"].set_index("treatment")
    april_table = []
    for key in ("S0", "Uncapped", "Cost100", "S4"):
        t = diag.loc[key]
        april_table.append(
            [
                key,
                int(round(t.da_capacity_total_server_h)),
                f"{t.batch_executed_mwh:.2f}",
                f"{t.dc_energy_mwh:.2f}",
                f"{t.da_curtailment_mwh:.2f}",
                f"{t.curtailment_mwh:.2f}",
                f"{t.emissions_t:.2f}",
                f"{t.total_cost_cny:.0f}",
            ]
        )
    potential = read_json(OUT / "frontier/potential.json")
    require(len(potential) == 4, "frontier incomplete")
    ftab = []
    for p, name in zip(potential, ("常规", "线路收紧", "风光 80%", "4 月 10 日")):
        fc = pd.read_csv(OUT / "frontier" / (p["case"] + ".csv"))
        require(
            len(fc) == p["probes"] + 4 and fc.iloc[4:].cost.count() == p["feasible"],
            "frontier rows",
        )
        ftab.append(
            [
                name,
                f"{p['fixed_mwh']:.2f}",
                f"{p['flex_mwh']:.2f}",
                f"{p['estimated_potential_mwh']:.2f}",
                f"{p['feasible']}/{p['probes']}",
                p["limited"],
            ]
        )
    conditions = []
    for k, label in (
        ("line", "风光与走廊"),
        ("scale", "风光与算力规模"),
        ("window", "时窗与迁移比例"),
        ("price", "碳价"),
    ):
        block = ab[ab.group == k]
        if block.empty and preview:
            continue
        z = block[block.condition == "paired"]
        require(len(z) > 0, k + " has no valid comparisons")
        conditions.append(
            [
                label,
                len(block),
                sum(block.condition == "no_fixed_reference"),
                len(z),
                sum(z.spill < -1e-6),
                sum(z.spill > 1e-6),
                sum((z.spill > 1e-6) & (z.carbon < -1e-6)),
            ]
        )
    conditions_text = table(["扫描", "点数", "无固定基准", "可配对", "减弃电", "增弃电", "增弃电且减排"], conditions)
    t = good[(good.group == "line") & (good.corridor == 1.0)].sort_values("penetration")
    if len(t):
        conditions_text += "\n\n保持走廊容量为常规值，" + "，".join(
            f"风光占比 {int(r.penetration)}% 时弃电变化 {fmt(r.spill)} MWh" for r in t.itertuples()
        )
        conditions_text += "。离散网格只反映各采样点上的方向，不确定连续临界值。"
    if not preview:
        deficits = pd.read_csv(data / "reference_deficits.csv")
        require(len(deficits) == sum(ab.condition == "no_fixed_reference"), "missing deficit records")
        sample = deficits[deficits.case == "p20_k4"].iloc[0]
        corridors = good[(good.group == "line") & (good.penetration == 80)].set_index("corridor")
        if {0.8, 1.0}.issubset(corridors.index):
            normal, tight = corridors.loc[1.0], corridors.loc[0.8]
            conditions_text += (
                f"\n\n风光渗透率为 80% 时，走廊容量由常规值降至其 80%，"
                f"联合调度相对同一容量下固定基准的弃电差由 {normal.spill:+.2f} MWh 变为 {tight.spill:+.2f} MWh，"
                f"系统排放差依次为 {normal.carbon:+.2f} 和 {tight.carbon:+.2f} t CO₂。"
                "这说明在给定风光曲线下，线路约束可以改变消纳收益的方向。"
            )
        conditions_text += (
            f"\n\n{len(deficits)} 个无固定基准点均存在原站算力缺口。例如在公开作业扩大至 4 倍时，"
            f"{sample.site} 站第 {sample.first_slot + 1} 至 {sample.last_slot + 1} 个时段内必须完成 "
            f"{sample.compulsory_mwh:.2f} MWh，扣除交互负荷后最多可执行 {sample.max_batch_mwh:.2f} MWh。"
            "这只能判定原站调度不可行，尚不能判定允许迁移后的交付能力。"
        )
    ex = pd.read_csv(data / "execution_limits.csv")
    ex = ex[(ex.group == "weather") & (ex.premium == 0)]
    expost = (
        f"在有合格基准的 {ex['case'].nunique()} 天中，逐日筛选 S0–S4 已执行方案，要求通过交流校核、"
        "服务完整且成本不高于 S0。第二列统计达到减排要求的天数，第三列再要求弃电严格减少，"
        "后四列进一步限制首次执行等待时间的第 95 百分位数。每天只要有一种方案满足整组条件就记一次。\n\n"
        + table(
            ["减排要求", "达标", "减弃电", "≤0 h", "≤1 h", "≤2 h", "≤3 h"],
            [
                [f"{r:.0%}", sum(d.available > 0), sum(d.improved > 0)]
                + [sum(d[f"improved_wait_{h}h"] > 0) for h in (0, 1, 2, 3)]
                for r, d in ex.groupby("reduction")
            ],
        )
    )
    zero = ex[ex.reduction == 0]
    ex1 = ex[ex.reduction == 0.01]
    expost += (
        f"\n\n成本和排放均不增加时，{sum(zero.improved > 0)} 天存在减弃电方案。"
        f"若再要求等待时间的第 95 百分位数不超过 1 小时，则余下 {sum(zero.improved_wait_1h > 0)} 天。"
        f"若同时要求减排至少 1%，满足全部条件的日期为 {sum(ex1.improved_wait_1h > 0)} 天。"
        "该筛选只覆盖已执行方案。"
    )
    overlap = pd.read_csv(data / "temporal_match.csv")
    regular = overlap[overlap.case == "regular"].iloc[0]
    sample = overlap[overlap.group == "weather"]
    matching = (
        "为衡量时间匹配潜力，固定原站和 S0 的可用服务器容量，重新分配所有作业的执行电量。"
        "逐小时取有效计算电量净增量的正部与 S0 弃电量二者的较小值，最大化其全天之和。"
        "所有时段共享同一套作业守恒约束。该和占 S0 弃电的比例为时间匹配率。"
        f"常规日最大可重合电量为 {regular.overlap_mwh:.2f} MWh，匹配率为 {regular.eta_time:.2%}，"
        f"S1 的实际重合量为 {regular.observed_overlap_mwh:.2f} MWh，执行弃电减少量为 {regular.realized_avoided_mwh:+.2f} MWh。"
        f"气象样本中，{sample.eta_time.count()} 个有弃电且可配对日的时间匹配率中位数为 {sample.eta_time.median():.2%}。"
        "时间匹配只考察作业是否能进入相应小时，未假设每增加一单位计算电量都能消纳同量的新能源。"
    )
    discussion = (
        f"常规日 S3 比 S0 多弃电 {reg.loc['S3'].curtailment_mwh-reg.loc['S0'].curtailment_mwh:.2f} MWh，"
        f"S4 比 S3 少弃电 {parts.loc['regular','servers']:.2f} MWh。因而，常规日的净收益主要来自开放排班后的联合调整。"
        "该比较保留了储能和发电侧重新调度的作用，无法把全部收益归于某一台设备。"
        + ("日均差的区间包含零，样本不足以确认稳定的平均减弃电效应。" if q["low95"] <= 0 <= q["high95"] else "日均差的区间在本组气象样本内未跨零。")
        + f"在 {e['decrease']} 个减排日中，有 {int(((days.carbon < -1e-6) & (days.spill > 1e-6)).sum())} 天弃电反而增加。"
        + "\n\n判断调度能否带来消纳收益，需要先找到可按期转移的有效计算量，再检查目标时段的负荷变化"
        "是否有助于解除风光出力受到的网络约束。走廊容量扫描表明，相同的风光占比可以对应方向相反的消纳变化。"
        "若已有排班允许任务平移，却无法在受限位置调整用电，单纯延长时窗也无法保证降低弃电。"
        "因此，实际选择方案时可先排除电网越限和服务不足的方案，再在成本、碳排放及等待上限内比较执行弃电量。"
    )
    no_ac, no_price, s4 = (reg.loc[mode] for mode in ("NoAC", "NoPrice", "S4"))
    generation = generator_attribution(data, reg, preview)
    by_factor = generation.sort_values("t_per_mwh", ascending=False).vs_NoPrice_t
    avoid, extra = by_factor.iloc[:2], by_factor.iloc[2:]
    tradeoffs = (
        f"常规日从 NoPrice 切换到 S4，弃电增加 {s4.curtailment_mwh-no_price.curtailment_mwh:.2f} MWh，"
        f"系统排放却下降 {no_price.emissions_t-s4.emissions_t:.2f} t CO₂。弃电衡量未利用的风光，"
        "碳排放还取决于常规机组之间的出力分配。"
        f"其中排放因子最高的两台机组合计减排 {-avoid.sum():.2f} t CO₂，"
        f"其余机组增加 {extra.sum():.2f} t CO₂。"
        f"从 NoAC 切换到 S4，回退时段从 {int(no_ac.fallback_count)} 个降到 {int(s4.fallback_count)} 个，"
        f"弃电减少 {no_ac.curtailment_mwh-s4.curtailment_mwh:.2f} MWh，"
        f"运行成本增加 {s4.total_cost_cny-no_ac.total_cost_cny:.0f} 元。"
    )
    s0 = reg.loc["S0"]
    executed = df[df.status == "executed"]
    limits = (
        f"五站共 {len(executed)} 个已执行方案，其中 {sum(executed.time_limit_solves > 0)} 个方案的 "
        f"{int(executed.time_limit_solves.sum())} 次子问题求解触及时限。保留其可行解，"
        "不据此断言全局最优。常规与收紧工况的 S0–S4 及气象日配对均未触及时限。"
    )
    service = (
        f"常规日 S0 和 S4 均按期完成全部作业。S4 相对 S0 少用 "
        f"{s0.da_capacity_total_server_h - s4.da_capacity_total_server_h:.0f} 台时，"
        f"站点用电减少 {s0.dc_energy_mwh - s4.dc_energy_mwh:.2f} MWh，"
        f"首次执行等待时间的第 95 百分位数由 {s0.p95_start_wait_h:.2f} 小时增至 {s4.p95_start_wait_h:.2f} 小时。"
    )
    c = reg.loc["S0"].emissions_t - reg.loc["S4"].emissions_t
    text = Template(
        Path(__file__).with_name("controlled_manuscript.md").read_text(encoding="utf-8")
    ).substitute(
        d3=fmt(reg.loc["S3"].curtailment_mwh - reg.loc["S0"].curtailment_mwh),
        saved=f"{gap:.2f}",
        carbon=f"{c:.2f}",
        cost=f"{reg.loc['S0'].total_cost_cny-reg.loc['S4'].total_cost_cny:.0f}",
        stress_saved=f"{parts.loc['congested','total']:.2f}",
        n=q["n"],
        mean=f"{q['mean']:+.3f}",
        lo=f"{q['low95']:.3f}",
        hi=f"{q['high95']:.3f}",
        space=fmt(parts.loc["regular", "space"]),
        time=fmt(parts.loc["regular", "time"]),
        servers=fmt(parts.loc["regular", "servers"]),
        interaction=fmt(parts.loc["regular", "interaction"]),
        green=fmt(stress.loc["S4"].dc_green_energy_mwh - stress.loc["S0"].dc_green_energy_mwh),
        match=fmt(
            100 * (stress.loc["S4"].dc_green_matching_rate - stress.loc["S0"].dc_green_matching_rate)
        ),
        main_table=table(
            ["工况", "弃电 MWh", "排放 t", "站点碳责任 t", "绿电占比", "成本 元", "按期率", "P95 等待 h", "越限时段"],
            main_table,
        ),
        stage_table=table(["工况", "候选 MWh", "反馈后 MWh", "执行 MWh", "回退时段", "服务缺额 MWh"], stage_table),
        tradeoffs=tradeoffs,
        service=service,
        limits=limits,
        checks=checks,
        weather_text=weather_text,
        risk_table=table(
            ["方案", "可交付日", "求解日", "日均弃电 MWh", "弃电 CVaR95", "日均排放 t", "排放 CVaR95", "日均成本 元"],
            risk_table,
        ),
        conditions=conditions_text,
        april_table=table(
            ["方案", "台时", "计算 MWh", "用电 MWh", "日前弃电 MWh", "执行弃电 MWh", "排放 t", "运行成本 元"], april_table
        ),
        frontier_table=table(["工况", "固定最小弃电 MWh", "灵活最小弃电 MWh", "潜力 MWh", "有解点", "限时有解次数"], ftab),
        expost=expost,
        discussion=discussion,
        matching=matching,
        extension=extension_table() if not preview else "待扩展试验完成。",
    )
    en = (
        "# Workload mobility, server scheduling and renewable curtailment in a constrained power grid\n\n"
        "We compare five scheduling policies on an IEEE 14-bus system with five data centers. "
        "Paired simulations hold the workload and renewable inputs constant and separately vary "
        "the timing and location of jobs and the number of active servers. Under regular line limits, "
        f"joint scheduling reduced realized curtailment by {gap:.2f} MWh and system emissions by {c:.2f} t CO₂ "
        "relative to the fixed schedule. Allowing job rescheduling and migration alone increased curtailment "
        f"by {-parts.loc['regular','total']+parts.loc['regular','servers']:.2f} MWh. "
        f"Across {q['n']} matched weather days, the mean difference in curtailment was {q['mean']:+.3f} MWh "
        f"(paired bootstrap 95% interval {q['low95']:.3f} to {q['high95']:.3f} MWh). "
        "These estimates apply to the sampled weather inputs and the specified workload. "
        "The intraday simulations use realized remaining-day profiles.\n"
    )
    return text, en


def publish(preview=False):
    data = OUT / "preview" if preview else DATA
    folder = data / "draft" if preview else PAPER
    folder.mkdir(parents=True, exist_ok=True)
    if not preview:
        require(read_json(data / "audit.json")["protocol"] == protocol_hash(), "rerun audit first")
    _, _, stats = build(data, preview)
    if not preview:
        validate(data)
    match_table(data)
    zh, en = make_text(data, stats, preview)
    if not preview:
        illustrate(data, folder / "figures")
        (folder / "tables").mkdir(exist_ok=True)
        shutil.copyfile(OUT / "extension39" / "summary.csv", folder / "tables" / "ieee39.csv")
        shutil.copyfile(data / "summary.csv", folder / "tables" / "raw_summary.csv")
        shutil.copyfile(data / "verified_summary.csv", folder / "tables" / "summary.csv")
        for name in (
            "contributions.csv",
            "paired.csv",
            "risk.csv",
            "execution_limits.csv",
            "temporal_match.csv",
            "weather_path.csv",
            "generation.csv",
            "power_check.csv",
            "power_corrections.csv",
            "power_pairs.csv",
            "power_screen.csv",
            "power_audit.json",
            "reference_deficits.csv",
            "statistics.json",
            "audit.json",
        ):
            (folder / "tables").mkdir(exist_ok=True)
            shutil.copyfile(data / name, folder / "tables" / name)
        for name in ("fig1_contribution", "fig2_weather", "fig3_conditions", "fig4_frontier"):
            require("figures/" + name + ".png" in zh, "figure not cited")
    (folder / "manuscript_zh.md").write_text(zh, encoding="utf-8")
    (folder / "abstract_en.md").write_text(en, encoding="utf-8")
    files = {
        str(f.relative_to(folder)): hashlib.sha256(f.read_bytes()).hexdigest()
        for f in sorted(folder.rglob("*"))
        if f.is_file()
        and f.name not in ("manifest.json", "manuscript_zh.docx")
        and not f.name.startswith("~$")
    }
    write_json(folder / "manifest.json", files)
    print(folder, len(files), "files")


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--preview", action="store_true")
    publish(args.parse_args().preview)
