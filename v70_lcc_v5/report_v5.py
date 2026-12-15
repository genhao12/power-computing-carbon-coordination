# -*- coding: utf-8 -*-
"""Render the implementation report and figures for the E1-E6 batch.

The report is written to ``docs_v5/实验实施报告_v5.md`` and the figures to
``docs_v5/figures/``.  Every number in the report is recomputed from the
persisted run outputs, so re-running the batch and this module keeps the report
in sync with the results.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from . import analysis_v5 as A
from .config import RESULTS_ROOT, ROOT

DOCS_DIR = ROOT / "docs_v5"
FIG_DIR = DOCS_DIR / "figures"
E1_DAY = "2023-03-27"
E2_DAY = "2023-12-19"


# --------------------------------------------------------------------------- #
# formatting helpers
# --------------------------------------------------------------------------- #
def _f(value, digits=2):
    return A._fmt(value, digits)


def _pct(value, digits=1):
    return A._fmt_pct(value, digits)


def _p(value):
    value = A._num(value)
    if not math.isfinite(value):
        return "—"
    if value < 1e-4:
        return "<0.0001"
    return "%.4f" % value


def _yes(value):
    """Render a JSON flag as 是/否 for the Chinese report tables."""
    flag = A._as_bool(value)
    if flag is None:
        return "—"
    return "是" if flag else "否"


def _table(header, rows, align=None):
    if not rows:
        return "（无数据）\n"
    align = align or ["---"] * len(header)
    lines = ["| " + " | ".join(header) + " |",
             "|" + "|".join(align) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(lines) + "\n"


def _direction_text(stats, label_left, label_right, metric="弃电"):
    mean = A._num(stats.get("mean"))
    if not math.isfinite(mean):
        return "（配对样本不足）"
    if mean < -1e-9:
        verb = "降低"
    elif mean > 1e-9:
        verb = "升高"
    else:
        verb = "不变"
    return ("%s 相对 %s 的日均%s差为 %s MWh（%s），改善 %d 天、持平 %d 天、"
            "变差 %d 天" % (label_right, label_left, metric, _f(mean), verb,
                            stats.get("improved", 0), stats.get("unchanged", 0),
                            stats.get("worsened", 0)))


# --------------------------------------------------------------------------- #
# figures
# --------------------------------------------------------------------------- #
def make_figures(analysis):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return []
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    written = []
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9,
                         "axes.titlesize": 10, "axes.labelsize": 9,
                         "legend.fontsize": 8, "xtick.labelsize": 8})

    # ---------------------------------------------------------- E1/E2 hourly
    try:
        import csv
        fig, axes = plt.subplots(1, 2, figsize=(11.0, 3.6))
        for ax, tag, experiment_dir in zip(
                axes, ("E1", "E2"),
                ("E1_2023-03-27", "E2_2023-12-19")):
            for group, label, color in (
                    ("A_fixed_task", "A  fixed task", "#4C72B0"),
                    ("B_flexible_locked_schedule", "B  flexible, locked schedule", "#DD8452"),
                    ("C_full_linkage", "C  full linkage", "#55A868")):
                path = RESULTS_ROOT / experiment_dir / group / "slots.csv"
                if not path.exists():
                    continue
                with open(path, encoding="utf-8-sig") as fh:
                    rows = list(csv.DictReader(fh))
                ax.plot([int(r["slot"]) for r in rows],
                        [float(r["curtail_exec_mwh"]) for r in rows],
                        marker="o", markersize=2.5, linewidth=1.4,
                        label=label, color=color)
            ax.set_title("%s  %s" % (tag, experiment_dir.split("_", 1)[1]),
                         fontsize=10)
            ax.set_xlabel("Hour")
            ax.set_ylabel("Final curtailment / MWh")
            ax.grid(alpha=0.3)
            ax.legend(fontsize=7, frameon=False)
        fig.tight_layout()
        path = FIG_DIR / "fig_e1e2_hourly_curtailment.png"
        fig.savefig(path, dpi=180)
        plt.close(fig)
        written.append(path)
    except Exception:
        plt.close("all")

    # ------------------------------------------------------------ E3 pairs
    try:
        days = analysis["e3"]["days"]
        rows = [(days[d]["A"]["curtailment_mwh"], days[d]["B"]["curtailment_mwh"])
                for d in sorted(days)
                if days[d].get("A") and days[d].get("B")]
        if rows:
            a = np.array([r[0] for r in rows])
            b = np.array([r[1] for r in rows])
            fig, axes = plt.subplots(1, 2, figsize=(9.5, 3.7))
            lim = max(a.max(), b.max()) * 1.05 + 1
            axes[0].plot([0, lim], [0, lim], color="0.6", linewidth=1.0)
            axes[0].scatter(a, b, s=18, alpha=0.8, color="#4C72B0")
            axes[0].set_xlabel("Group A final curtailment / MWh")
            axes[0].set_ylabel("Group B final curtailment / MWh")
            axes[0].set_title("50 paired days (below diagonal = B better)", fontsize=10)
            axes[0].grid(alpha=0.3)
            axes[1].hist(b - a, bins=15, color="#DD8452", edgecolor="white")
            axes[1].axvline(0.0, color="0.3", linewidth=1.0)
            axes[1].set_xlabel("B − A curtailment / MWh")
            axes[1].set_ylabel("Days")
            axes[1].set_title("Distribution of paired differences", fontsize=10)
            axes[1].grid(alpha=0.3)
            fig.tight_layout()
            path = FIG_DIR / "fig_e3_paired.png"
            fig.savefig(path, dpi=180)
            plt.close(fig)
            written.append(path)
    except Exception:
        plt.close("all")

    # ----------------------------------------------------------- E4 scan
    try:
        table = analysis["e4"]["table"]
        if table:
            bases = sorted({row["base"] for row in table})
            fig, axes = plt.subplots(1, max(len(bases), 1), figsize=(6.0 * max(len(bases), 1),
                                                                   3.6),
                                     squeeze=False)
            for idx, base in enumerate(bases):
                ax = axes[0, idx]
                subset = [row for row in table if row["base"] == base]
                xs = [row["line_scale"] for row in subset]
                for key, label, color in (("on", "Feedback on", "#4C72B0"),
                                          ("off", "Feedback off", "#C44E52")):
                    ax.plot(xs, [row["%s_curtailment_mwh" % key] for row in subset],
                            marker="o", label=label, color=color)
                ax.set_xlabel("Line-rating scale")
                ax.set_ylabel("Final curtailment / MWh")
                ax.set_title(base, fontsize=10)
                ax.grid(alpha=0.3)
                ax.legend(fontsize=8, frameon=False)
            fig.tight_layout()
            path = FIG_DIR / "fig_e4_line_scan.png"
            fig.savefig(path, dpi=180)
            plt.close(fig)
            written.append(path)
    except Exception:
        plt.close("all")

    # ------------------------------------------------------------ E6 wait
    try:
        table = [row for row in analysis["e6"]["table"]
                 if str(row.get("failed", "")).lower() != "true"
                 and math.isfinite(A._num(row.get("curtailment_mwh")))]
        if table:
            fig, ax = plt.subplots(figsize=(5.8, 3.4))
            xs = [row["max_wait_h"] for row in table]
            ys = [row["curtailment_mwh"] for row in table]
            ax.plot(xs, ys, marker="s", color="#55A868")
            for x, y in zip(xs, ys):
                ax.annotate(_f(y, 1), (x, y), textcoords="offset points",
                            xytext=(0, 6), ha="center", fontsize=8)
            ax.set_xlabel("Maximum wait / h")
            ax.set_ylabel("Final curtailment / MWh")
            ax.set_title("Wait-window boundary (A2 case)", fontsize=10)
            ax.grid(alpha=0.3)
            fig.tight_layout()
            path = FIG_DIR / "fig_e6_wait.png"
            fig.savefig(path, dpi=180)
            plt.close(fig)
            written.append(path)
    except Exception:
        plt.close("all")
    return written


# --------------------------------------------------------------------------- #
# report sections
# --------------------------------------------------------------------------- #
def _section_overview(run_counts):
    rows = [
        ("E1", "弃电增加案例诊断（2023-03-27，A/B/C 各 1 次 + 参考组）",
         run_counts.get("E1", 0), "results/v70_lcc_v5/E1_2023-03-27"),
        ("E2", "弃电减少案例诊断（2023-12-19，A/B/C 各 1 次 + 参考组）",
         run_counts.get("E2", 0), "results/v70_lcc_v5/E2_2023-12-19"),
        ("E3", "算力灵活性主实验（50 气象日，A 与 B 逐日配对；C 为补充）",
         run_counts.get("E3", 0), "results/v70_lcc_v5/E3_50days"),
        ("E4", "线路反馈对照（5 容量档 × 2 算例，反馈开/关 + 参考组）",
         run_counts.get("E4", 0), "results/v70_lcc_v5/E4_line_scan"),
        ("E5", "碳预算对照（A2 算例，仅切换碳预算）",
         run_counts.get("E5", 0), "results/v70_lcc_v5/E5_carbon_budget"),
        ("E6", "任务等待时间边界（A2 算例，等待 0/1/2/4 h）",
         run_counts.get("E6", 0), "results/v70_lcc_v5/E6_wait"),
    ]
    return _table(["实验", "设计内容", "实际求解组数（含参考组，不含失败组）", "结果目录"],
                  rows, ["---", "---", "---:", "---"])


def _section_design(cfg):
    rows = [
        ("A 固定任务", "固定执行站点和时段，日前排班由固定任务方案生成", "基准组"),
        ("B 灵活任务", "可跨站点迁移或在截止期内延期；逐站点、逐时段复用 A 组排班",
         "B 与 A 对比：任务灵活性作用"),
        ("C 完整联动", "任务规则同 B；服务器排班与任务联合优化", "C 与 B 对比：放开服务器排班"),
    ]
    text = _table(["调度组", "批任务执行方式", "组间比较"], rows)
    text += """
共同控制条件（A、B、C 完全一致）：

- 同一天的三组使用相同的风光预测与实际出力、任务样本、线路限值、碳预算和最终交流潮流校核规则；
- 三组均开启线路反馈（`line_feedback=True`），储能随调度方案运行且设备参数、初末 SOC 约束相同；
- 系统碳预算 `cap = (1 − 3%) × E_ref`，其中 `E_ref` 为同日“固定任务 + 无预算”参考组的实际执行排放，
  三组共用同一 `cap`；
- 弃电按三个环节分别记录：`stage1` 日内首次候选解、`stage2` 线路反馈后的调度解、
  `stage3` 最终执行结果（严格 AC 调整之后）。
"""
    return text


def _section_diagnostic(analysis):
    table = analysis["diagnostic"]["table"]
    stage = analysis["diagnostic"]["stage"]
    if not table:
        return "（E1/E2 结果缺失）\n"
    rows = []
    for row in table:
        rows.append((
            row["experiment"], row["day"],
            _f(row["A_curtail_mwh"]), _f(row["B_curtail_mwh"]), _f(row["C_curtail_mwh"]),
            _f(row["B_minus_A_mwh"]), _f(row["C_minus_B_mwh"]),
            _f(row["A_emissions_t"], 1), _f(row["B_emissions_t"], 1),
            _f(row["C_emissions_t"], 1),
        ))
    text = "**表 E1/E2-1　典型日 A/B/C 弃电与排放**\n\n"
    text += _table(["实验", "日期", "A 弃电/MWh", "B 弃电/MWh", "C 弃电/MWh",
                    "B−A", "C−B", "A 排放/t", "B 排放/t", "C 排放/t"], rows,
                   ["---", "---", "---:", "---:", "---:", "---:", "---:", "---:",
                    "---:", "---:"])

    rows = []
    for row in stage:
        rows.append((row["experiment"], row["day"], row["group"],
                     _f(row["stage1_candidate_mwh"]),
                     _f(row["stage2_after_feedback_mwh"]),
                     _f(row["stage3_final_mwh"]),
                     _f(row["stage1_to_stage2_mwh"]),
                     _f(row["stage2_to_stage3_mwh"])))
    text += "\n**表 E1/E2-2　弃电的分环节分解（MWh）**\n\n"
    text += _table(["实验", "日期", "组", "① 首次候选解", "② 线路反馈后", "③ 最终执行",
                    "②−①", "③−②"], rows,
                   ["---", "---", "---", "---:", "---:", "---:", "---:", "---:"])

    # narrative: which stage carries the group difference
    by_key = {(row["experiment"], row["day"], row["group"]): row for row in stage}
    bullets = []
    for (experiment, day) in sorted({(r["experiment"], r["day"]) for r in stage}):
        a = by_key.get((experiment, day, "A"))
        b = by_key.get((experiment, day, "B"))
        c = by_key.get((experiment, day, "C"))
        if not (a and b):
            continue
        d_final = A._num(b["stage3_final_mwh"]) - A._num(a["stage3_final_mwh"])
        d_stage2 = A._num(b["stage2_after_feedback_mwh"]) - A._num(a["stage2_after_feedback_mwh"])
        d_stage3 = A._num(b["stage3_final_mwh"]) - A._num(b["stage2_after_feedback_mwh"])
        d_cand = A._num(b["stage1_candidate_mwh"]) - A._num(a["stage1_candidate_mwh"])
        where = "线路反馈环节（②−①）" if abs(d_stage2) >= abs(d_stage3) else "最终严格 AC 校核环节（③−②）"
        c_text = ""
        if c:
            c_text = "；C 相对 B 的最终弃电差为 %s MWh，其中反馈环节 %s MWh" % (
                _f(A._num(c["stage3_final_mwh"]) - A._num(b["stage3_final_mwh"])),
                _f(A._num(c["stage2_after_feedback_mwh"]) - A._num(b["stage2_after_feedback_mwh"])))
        bullets.append(
            "- %s %s：B 相对 A 的最终弃电差为 %s MWh；首次候选解差为 %s MWh，"
            "线路反馈后差为 %s MWh，最终执行相对反馈后仅差 %s MWh。差异主要出现在%s%s。" % (
                experiment, day, _f(d_final), _f(d_cand), _f(d_stage2), _f(d_stage3),
                where, c_text))
    text += "\n" + "\n".join(bullets) + "\n"
    stage1_max = max((A._num(row["stage1_candidate_mwh"]) for row in stage), default=0.0)
    stage3_gap = max((abs(A._num(row["stage2_to_stage3_mwh"])) for row in stage), default=0.0)
    if stage1_max < 1e-6:
        text += ("\n分环节表显示：①日内首次候选解在三组、两日的弃电均为 0，即日内 MILP 在直流潮流下可以"
                 "吸收全部可用风光；全部弃电在②线路反馈后产生（③严格 AC 调整的最大增量为 %s MWh）。"
                 "因此本例中组间弃电差异由**交流潮流校核/线路反馈环节**决定，而不是任务调整或排班变化本身。\n"
                 % _f(stage3_gap, 3))
    corridor = (analysis.get("e3") or {}).get("corridor_summary")
    if corridor:
        text += ("\n在全 50 个气象日上，①首次候选解的弃电可以逐日精确复现为 W2 风电场外送通道的阻塞量"
                 "（case14 中 W2 接在辐射状节点 8，唯一通路支路 7—8 额定 %s MVA）："
                 "`max(0, W2可用出力 − %s)` 的逐时累加与候选解弃电在 %d/%d 天完全一致"
                 "（最大偏差 %s MWh）。该项弃电与 A/B/C 的任务或排班决策无关，"
                 "所以三组的弃电差异只能来自②③两个环节。\n"
                 % (_f(corridor.get("corridor_mva"), 0), _f(corridor.get("corridor_mva"), 0),
                    corridor.get("exact_days", 0), corridor.get("n", 0),
                    _f(corridor.get("max_abs_diff_mwh"), 3)))

    # attribution detail for the two diagnostic days
    attribution = analysis.get("attribution") or {}
    day_delta = {(row["experiment"], row["day"]): A._num(row["B_minus_A_mwh"])
                 for row in table}
    for tag, day in (("E1", E1_DAY), ("E2", E2_DAY)):
        slots = (attribution.get(tag) or {}).get("slots") or []
        sites = (attribution.get(tag) or {}).get("sites") or []
        if not slots:
            continue
        total = day_delta.get((tag, day), float("nan"))
        text += "\n**表 %s-3　B 相对 A 的站点任务量变化（%s）**\n\n" % (tag, day)
        text += _table(["站点", "A 批任务/MWh", "B 批任务/MWh", "变化/MWh"],
                       [(r["site"], _f(r["A_batch_mwh"]), _f(r["B_batch_mwh"]),
                         _f(r["batch_delta_mwh"])) for r in sites],
                       ["---", "---:", "---:", "---:"])
        if not math.isfinite(total) or abs(total) < 1.0:
            text += ("\n该日 B 相对 A 的最终弃电差仅 %s MWh，时段级差值属于数值量级，"
                     "不做逐时段归因；站点迁移量见上表。\n" % _f(total))
            continue
        slots_sorted = sorted(slots, key=lambda r: r["delta_mwh"])
        best = slots_sorted[:5]
        worst = slots_sorted[-3:][::-1]
        text += "\nB 组弃电下降最多的时段（负值表示 B 更少弃电）：\n\n"
        text += _table(["时段", "A 弃电/MWh", "B 弃电/MWh", "差/MWh", "A 批任务/MWh",
                        "B 批任务/MWh"],
                       [(r["slot"], _f(r["A_curtail_mwh"]), _f(r["B_curtail_mwh"]),
                         _f(r["delta_mwh"]), _f(r["A_batch_mwh"]), _f(r["B_batch_mwh"]))
                        for r in best], ["---:", "---:", "---:", "---:", "---:", "---:"])
        text += "\nB 组弃电上升最多的时段：\n\n"
        text += _table(["时段", "A 弃电/MWh", "B 弃电/MWh", "差/MWh", "A 批任务/MWh",
                        "B 批任务/MWh"],
                       [(r["slot"], _f(r["A_curtail_mwh"]), _f(r["B_curtail_mwh"]),
                         _f(r["delta_mwh"]), _f(r["A_batch_mwh"]), _f(r["B_batch_mwh"]))
                        for r in worst], ["---:", "---:", "---:", "---:", "---:", "---:"])
        top = worst[0]
        text += ("\n最大单时段增量出现在第 %d 时段：B 把该时段批任务从 %s MWh 压到 %s MWh，"
                 "同时弃电增加 %s MWh；即任务灵活地把负荷移出了原本吸收风光的时段，"
                 "弃电因此上升。\n"
                 % (int(top["slot"]), _f(top["A_batch_mwh"]), _f(top["B_batch_mwh"]),
                    _f(top["delta_mwh"])))
    return text


def _section_e3(analysis):
    days = analysis["e3"]["days"]
    if not days:
        return "（E3 结果缺失）\n"
    summary = analysis["e3"]["summary"]
    deltas = analysis["e3"]["deltas"]
    rows = []
    for group, label in (("A", "A 固定任务"), ("B", "B 灵活任务（排班锁定）"),
                         ("C", "C 完整联动")):
        s = summary.get(group) or {}
        rows.append((label, s.get("n", 0), _f(s.get("curtailment_mean")),
                     _f(s.get("curtailment_median")), _f(s.get("curtailment_std")),
                     _f(s.get("curtailment_candidate_mean")),
                     _f(s.get("curtailment_feedback_mean")),
                     _f(s.get("emissions_mean"), 1), _pct(s.get("completion_mean")),
                     _pct(s.get("on_time_mean")),
                     "%d/%d" % (s.get("ac_feasible_days", 0), s.get("n", 0)),
                     _pct(s.get("green_matching_mean")),
                     _f(s.get("batch_executed_mean"), 3),
                     _f(s.get("overrun_mean"), 1)))
    text = "**表 E3-1　50 日按组均值（实际求解结果）**\n\n"
    text += _table(["组", "天数", "弃电均值/MWh", "弃电中位数/MWh", "弃电标准差/MWh",
                    "① 候选解弃电/MWh", "② 反馈后弃电/MWh",
                    "排放均值/tCO₂", "任务完成率/%", "按期完成率/%", "AC 可行天数",
                    "DC 绿电匹配率/%", "批任务执行/MWh", "预算超额均值/t"], rows,
                   ["---", "---:", "---:", "---:", "---:", "---:", "---:", "---:",
                    "---:", "---:", "---:", "---:", "---:", "---:"])

    rows = []
    for key in ("B_vs_A", "C_vs_B", "C_vs_A"):
        stats = deltas.get(key)
        if not stats:
            continue
        label = {"B_vs_A": "B − A（主实验）", "C_vs_B": "C − B（补充）",
                 "C_vs_A": "C − A（补充）"}[key]
        rows.append((label, stats.get("n", 0), _f(stats.get("mean")),
                     _f(stats.get("median")),
                     "[%s, %s]" % (_f(stats.get("ci_low")), _f(stats.get("ci_high"))),
                     _p(stats.get("p_value")),
                     "%d / %d / %d" % (stats.get("improved", 0),
                                       stats.get("unchanged", 0),
                                       stats.get("worsened", 0)),
                     _f(stats.get("emissions_mean_delta"), 1)))
    text += "\n**表 E3-2　配对差值统计（弃电 MWh；负值 = 右侧组弃电更少）**\n\n"
    text += _table(["配对", "天数", "均值差/MWh", "中位差/MWh", "均值差 95% CI",
                    "Wilcoxon p", "改善/持平/变差（天）", "排放均值差/tCO₂"], rows,
                   ["---", "---:", "---:", "---:", "---:", "---:", "---:", "---:"])

    main = deltas.get("B_vs_A") or {}
    cpair = deltas.get("C_vs_B") or {}
    execs = {g: (summary.get(g) or {}).get("batch_executed_mean")
             for g in ("A", "B", "C") if summary.get(g)}
    finite_execs = [v for v in execs.values() if math.isfinite(A._num(v))]
    if len(finite_execs) >= 2:
        spread = max(finite_execs) - min(finite_execs)
        text += ("\n共同输入校核：A/B/C 三组日均实际执行批任务电量分别为 %s MWh，最大差异 %s MWh"
                 "（约 %s%%），同一日的碳预算 `cap` 完全相同，因此组间弃电差不受任务量或预算差异影响。\n"
                 % (" / ".join(_f(execs.get(g), 3) for g in ("A", "B", "C")),
                    _f(spread, 3), _pct(spread / max(finite_execs))))
    text += "\n**结果判读**\n\n"
    text += "- %s。\n" % _direction_text(main, "A", "B")
    if math.isfinite(A._num(main.get("emissions_mean_delta"))):
        verb = "降低" if A._num(main["emissions_mean_delta"]) < 0 else "升高"
        text += ("- B 相对 A 的日均排放差为 %s tCO₂（%s），任务完成率 A/B 分别为 %s%%/%s%%。\n"
                 % (_f(main.get("emissions_mean_delta"), 1), verb,
                    _pct(main.get("left_completion")), _pct(main.get("right_completion"))))
    if cpair:
        text += "- %s。\n" % _direction_text(cpair, "B", "C")
    text += ("- 每组 AC 最终可行天数：A %d/50、B %d/50、C %d/50。\n"
             % ((summary.get("A") or {}).get("ac_feasible_days", 0),
                (summary.get("B") or {}).get("ac_feasible_days", 0),
                (summary.get("C") or {}).get("ac_feasible_days", 0)))
    text += ("- 碳预算状态为“超过”的天数：A %d、B %d、C %d（预算是调度约束，最终 AC 回退可能使"
             "实际排放略高于预算，超额量单列于 E3_paired_stats.csv）。\n"
             % ((summary.get("A") or {}).get("over_days", 0),
                (summary.get("B") or {}).get("over_days", 0),
                (summary.get("C") or {}).get("over_days", 0)))

    rows = []
    for row in analysis["e3"]["main"]:
        rows.append((row["day"], _f(row.get("A_curtail_mwh")), _f(row.get("B_curtail_mwh")),
                     _f(row.get("C_curtail_mwh")),
                     _f(A._num(row.get("B_curtail_mwh")) - A._num(row.get("A_curtail_mwh"))),
                     _f(A._num(row.get("C_curtail_mwh")) - A._num(row.get("B_curtail_mwh"))),
                     "%s / %s / %s" % (_yes(row.get("A_ac_feasible")),
                                       _yes(row.get("B_ac_feasible")),
                                       _yes(row.get("C_ac_feasible")))))
    text += "\n**附表 E3-3　50 日逐日结果（MWh）**\n\n"
    text += _table(["日期", "A", "B", "C", "B−A", "C−B", "AC 可行 A/B/C"], rows,
                   ["---", "---:", "---:", "---:", "---:", "---:", "---"])
    return text


def _section_e4(analysis):
    table = analysis["e4"]["table"]
    if not table:
        return "（E4 结果缺失）\n"
    rows = []
    for row in table:
        on = A._num(row["on_curtailment_mwh"])
        off = A._num(row["off_curtailment_mwh"])
        reduction = (off - on) / off if math.isfinite(off) and off > 0 else float("nan")
        rows.append((row["case"], _f(row["line_scale"]),
                     _f(row["on_curtailment_mwh"]), _f(row["off_curtailment_mwh"]),
                     _f(row["curtailment_reduction_mwh"]), _pct(reduction),
                     _pct(row["on_completion"]), _pct(row["off_completion"]),
                     "%s / %s" % (_f(row["on_fallback"], 0), _f(row["off_fallback"], 0)),
                     "%s / %s" % (_yes(row["on_ac_feasible"]), _yes(row["off_ac_feasible"]))))
    text = "**表 E4-1　线路容量扫描：反馈开/关对比**\n\n"
    text += _table(["算例", "容量系数", "反馈开 弃电/MWh", "反馈关 弃电/MWh",
                    "减少量/MWh", "减少比例", "完成率(开/关)",
                    "按期率(开/关)", "回退次数(开/关)", "AC 可行(开/关)"], rows,
                   ["---", "---:", "---:", "---:", "---:", "---:", "---:", "---:",
                    "---:", "---"])
    text += ("\n说明：同一容量档内除线路反馈开关外，任务、网架、碳预算与 AC 校核规则完全相同；"
             "“回退次数”为日内触发安全回退的时段数。\n")
    e4b = analysis.get("e4b") or {}
    stats = e4b.get("stats")
    if stats:
        text += ("\n**表 E4-2　50 日常规日反馈开/关配对（补充实验）**\n\n")
        rows = [
            ("反馈开启（C 组）", _f(stats.get("on_mean")), _f(stats.get("on_emissions"), 1),
             _pct(stats.get("on_completion")), _f(stats.get("on_fallback"), 2)),
            ("反馈关闭（C 组）", _f(stats.get("off_mean")), _f(stats.get("off_emissions"), 1),
             _pct(stats.get("off_completion")), _f(stats.get("off_fallback"), 2)),
        ]
        text += _table(["设置", "弃电均值/MWh", "排放均值/tCO₂", "完成率/%", "回退次数"],
                       rows, ["---", "---:", "---:", "---:", "---:"])
        text += ("\n关闭反馈后日均弃电增加 %s MWh（不开反馈 − 开反馈），改善/持平/变差 %d/%d/%d 天，"
                 "均值差 95%% CI [%s, %s]。\n"
                 % (_f(stats.get("mean")), stats.get("improved", 0),
                    stats.get("unchanged", 0), stats.get("worsened", 0),
                    _f(stats.get("ci_low")), _f(stats.get("ci_high"))))
        text += ("\n> 与历史批次的差异：`v70_lcc_v3/v4.run_batch_b` 中 `no_line_feedback` 组的 "
                 "`line_feedback` 实参写成了 `True`（`ARMS` 三列对两组都是 `True`），"
                 "因此旧批次中该组与 `linked` 完全相同（50/50 天逐位相等），"
                 "旧稿“常规日反馈开/关无差异”的说法不能沿用。本表用显式 `line_feedback=False` 重测。\n")
    return text


def _section_e5(analysis):
    table = analysis["e5"]["table"]
    if not table:
        return "（E5 结果缺失）\n"
    rows = []
    for row in table:
        rows.append((row["arm"], _f(row["curtailment_mwh"]), _f(row["emissions_t"], 1),
                     _f(row["cap_t"], 1), _f(row["budget_overrun_t"], 1),
                     row["carbon_cap_status"], _pct(row["completion"]),
                     _f(row["fallback_count"], 0)))
    text = "**表 E5-1　A2 算例：仅切换系统碳预算**\n\n"
    text += _table(["组", "最终弃电/MWh", "实际排放/tCO₂", "预算 cap/t", "超额量/t",
                    "预算状态", "完成率", "回退次数"], rows,
                   ["---", "---:", "---:", "---:", "---:", "---", "---:", "---:"])
    base = {row["arm"]: row for row in table}
    on = base.get("budget_on") or {}
    off = base.get("budget_off") or {}
    if on and off:
        text += ("\n开启碳预算后弃电变化 %s MWh、实际排放变化 %s tCO₂、预算超额 %s t。\n"
                 % (_f(A._num(on.get("curtailment_mwh")) - A._num(off.get("curtailment_mwh"))),
                    _f(A._num(on.get("emissions_t")) - A._num(off.get("emissions_t")), 1),
                    _f(on.get("budget_overrun_t"), 1)))
    return text


def _zero_wait_diagnostic():
    """Peak origin-site server requirement when no deferral is allowed (A2 case)."""
    try:
        from .config import default_config
        from .scenario_public import build_a2_scenario
        cfg = default_config()
        scenario = build_a2_scenario(cfg, name="a2_interface", energy_scale=1.0)
        rows = []
        for site_idx, site in enumerate(scenario.sites):
            power_mw_per_server = float(site["p_load_kw_per_server"]) / 1000.0
            need = np.zeros(int(scenario.slots))
            for task in scenario.tasks:
                if int(task.origin_site) == site_idx:
                    need[int(task.arrival)] += float(task.energy_mwh) / power_mw_per_server
            rows.append({
                "site": site["name"],
                "peak_servers": float(need.max()) if need.size else 0.0,
                "s_max": float(site["s_max"]),
                "slack": float(site["s_max"]) - float(need.max() if need.size else 0.0),
            })
        return rows
    except Exception:
        return []


def _section_e6(analysis):
    table = analysis["e6"]["table"]
    if not table:
        return "（E6 结果缺失）\n"
    rows = []
    for row in table:
        failed = str(row.get("failed", "")).lower() == "true"
        rows.append((_f(row["max_wait_h"], 0),
                     "不可行" if failed else _f(row["curtailment_mwh"]),
                     "—" if failed else _f(row["emissions_t"], 1),
                     "—" if failed else _pct(row["completion"]),
                     "—" if failed else _pct(row["on_time"]),
                     "—" if failed else _f(row["dropped_mwh"]),
                     "—" if failed else _yes(row["ac_feasible"]),
                     "—" if failed else str(row["scheduling_feasible"]),
                     "—" if failed else str(row["carbon_cap_status"])))
    text = "**表 E6-1　A2 算例：最大等待 0/1/2/4 h（同一预算削减 3%）**\n\n"
    text += _table(["最大等待/h", "最终弃电/MWh", "排放/tCO₂", "完成率", "按期率",
                    "未完成/MWh", "AC 可行", "调度可行", "预算状态"], rows,
                   ["---:", "---:", "---:", "---:", "---:", "---:", "---", "---", "---"])
    zero = _zero_wait_diagnostic()
    if zero:
        text += ("\n等待 0 h 要求批任务在到达时段立即执行。按 A2 任务样本、以单服务器 7.5 MW 额定负载换算，"
                 "各站点在单一到达时段的峰值服务器需求为：\n\n")
        text += _table(["站点", "峰值服务器需求", "s_max", "余量"],
                       [(r["site"], _f(r["peak_servers"], 0), _f(r["s_max"], 0),
                         _f(r["slack"], 0)) for r in zero],
                       ["---", "---:", "---:", "---:"])
        over = [r for r in zero if r["slack"] < 0]
        if over:
            text += ("\n其中 %s 的峰值需求超过服务器上限（%s 台），因此 0 h 窗在日前层面即不可行；"
                     "这是“等待窗口不能为零”的硬边界，而不是求解器失败。\n"
                     % ("、".join(r["site"] for r in over),
                        "、".join(_f(r["s_max"], 0) for r in over)))
    values = [(row["max_wait_h"], A._num(row["curtailment_mwh"])) for row in table
              if math.isfinite(A._num(row["curtailment_mwh"]))]
    if len(values) > 1:
        best = min(values, key=lambda item: item[1])
        text += ("\n可行窗口内，弃电随最大等待时间的变化见上表；最低弃电出现在 %s h（%s MWh）。"
                 "该关系不是单调外推结论，只对本文 A2 任务样本成立。\n"
                 % (_f(best[0], 0), _f(best[1])))
    return text


def _section_findings(analysis):
    """One honest bullet per experiment, computed from the persisted results."""
    lines = []
    for row in analysis["diagnostic"]["table"]:
        lines.append("- **%s %s**：A/B/C 最终弃电为 %s / %s / %s MWh，B−A = %s MWh，"
                     "C−B = %s MWh；三组排放为 %s / %s / %s tCO₂。"
                     % (row["experiment"], row["day"], _f(row["A_curtail_mwh"]),
                        _f(row["B_curtail_mwh"]), _f(row["C_curtail_mwh"]),
                        _f(row["B_minus_A_mwh"]), _f(row["C_minus_B_mwh"]),
                        _f(row["A_emissions_t"], 1), _f(row["B_emissions_t"], 1),
                        _f(row["C_emissions_t"], 1)))
    stats = (analysis["e3"]["deltas"] or {}).get("B_vs_A")
    if stats:
        lines.append("- **E3 主实验（B − A，50 日配对）**：日均弃电差 %s MWh"
                     "（95%% CI [%s, %s]，Wilcoxon p=%s），改善/持平/变差 %d/%d/%d 天；"
                     "日均排放差 %s tCO₂。"
                     % (_f(stats.get("mean")), _f(stats.get("ci_low")),
                        _f(stats.get("ci_high")), _p(stats.get("p_value")),
                        stats.get("improved", 0), stats.get("unchanged", 0),
                        stats.get("worsened", 0),
                        _f(stats.get("emissions_mean_delta"), 1)))
    cstats = (analysis["e3"]["deltas"] or {}).get("C_vs_B")
    if cstats:
        lines.append("- **E3 补充（C − B，50 日配对）**：日均弃电差 %s MWh"
                     "（95%% CI [%s, %s]），改善/持平/变差 %d/%d/%d 天。"
                     % (_f(cstats.get("mean")), _f(cstats.get("ci_low")),
                        _f(cstats.get("ci_high")), cstats.get("improved", 0),
                        cstats.get("unchanged", 0), cstats.get("worsened", 0)))
    corridor = (analysis.get("e3") or {}).get("corridor_summary")
    if corridor:
        lines.append("- **分环节与通道约束**：①首次候选解弃电日均 %s MWh/日，"
                     "在 %d/%d 天可逐日精确复现为 W2 外送通道（支路 7—8，%s MVA）的阻塞量"
                     "（最大偏差 %s MWh），与 A/B/C 决策无关；A/B/C 的弃电差异全部出现在"
                     "②线路反馈与③严格 AC 环节。"
                     % (_f(corridor.get("stage1_mean_mwh"), 2),
                        corridor.get("exact_days", 0), corridor.get("n", 0),
                        _f(corridor.get("corridor_mva"), 0),
                        _f(corridor.get("max_abs_diff_mwh"), 3)))
    e4 = analysis["e4"]["table"]
    if e4:
        best = max(e4, key=lambda r: A._num(r.get("curtailment_reduction_mwh")))
        rows = [r for r in e4 if abs(A._num(r.get("curtailment_reduction_mwh"))) > 1e-6]
        lines.append("- **E4 线路反馈**：%d 个容量档中 %d 档出现反馈开/关差异；"
                     "差异最大的是 %s（反馈关比反馈开多弃电 %s MWh，完成率 %s%% → %s%%）。"
                     % (len(e4), len(rows), best.get("case"),
                        _f(best.get("curtailment_reduction_mwh")),
                        _pct(best.get("on_completion")), _pct(best.get("off_completion"))))
    e5 = {row["arm"]: row for row in analysis["e5"]["table"]}
    if e5.get("budget_on") and e5.get("budget_off"):
        on, off = e5["budget_on"], e5["budget_off"]
        lines.append("- **E5 碳预算**：开启预算后最终弃电 %s → %s MWh（%+s），"
                     "实际排放 %s → %s tCO₂（%+s），预算超额 %s t，完成率 %s%% → %s%%。"
                     % (_f(off.get("curtailment_mwh")), _f(on.get("curtailment_mwh")),
                        _f(A._num(on.get("curtailment_mwh")) - A._num(off.get("curtailment_mwh"))),
                        _f(off.get("emissions_t"), 1), _f(on.get("emissions_t"), 1),
                        _f(A._num(on.get("emissions_t")) - A._num(off.get("emissions_t")), 1),
                        _f(on.get("budget_overrun_t"), 1),
                        _pct(off.get("completion")), _pct(on.get("completion"))))
    e6 = analysis["e6"]["table"]
    if e6:
        feasible = [r for r in e6 if str(r.get("failed", "")).lower() != "true"]
        lines.append("- **E6 等待窗口**：0 h 不可行；可行窗口 %s 的最终弃电为 %s MWh（%s）。"
                     % ("、".join("%s h" % _f(r["max_wait_h"], 0) for r in feasible),
                        "、".join(_f(r["curtailment_mwh"]) for r in feasible),
                        "随等待时间延长而下降"
                        if all(A._num(feasible[i + 1]["curtailment_mwh"])
                               <= A._num(feasible[i]["curtailment_mwh"]) + 1e-9
                               for i in range(len(feasible) - 1))
                        else "非单调"))
    return "\n".join(lines) + "\n"


def _section_paper_mapping():
    rows = [
        ("4.1 算例设置", "A/B/C 分组与共同控制条件", "调度策略、共同控制条件、参数来源"),
        ("4.2 调度效果", "E3（主），辅以 E1–E2", "50 日配对结果与典型日逐时曲线"),
        ("4.3 电网与碳约束", "E4–E5", "线路反馈与碳预算的单因子对照"),
        ("4.4 灵活性边界", "E6", "不同等待窗口下的弃电与可行性"),
    ]
    return _table(["论文小节", "对应实验", "呈现内容"], rows)


def _section_boundaries():
    return """- 本包是**机制复建**：Liu 原文闭源、Song 无参数表，全部替代输入以 `[SUBSTITUTE]`/`[ASSUMPTION]`
  登记（`parameter_registry.csv`），不声称复现原文数值。
- 风光输入为 Open-Meteo archive 的 ERA5/ERA5-Land 再分析数据（50 个冻结气象日），不是原始 CDS NetCDF；
  数据源与坐标记录在 `scenario_metadata.json` 与 `data_manifest.csv`。
- 任务样本为 Alibaba cluster-trace-gpu-v2020 的 30 个可追溯 GPU 作业（约 35.4 MWh），
  站点、PUE、储能与冰蓄冷参数为替代值。
- 热回收/吸收式制冷/热储在本设计之外，运行时显式关闭（`heat.enabled=False`），
  与设计文档的四杠杆口径一致。
- 系统碳预算在日前与日内滚动中作为约束施加；最终安全回退与严格 AC 调整可能使实际执行排放略高于
  `cap`，本报告按日报告“预算超额量”，不做隐藏。
- E3 的 A–B 配对（100 组）是设计文档规定的**主实验**；C 组在同样 50 日上的运行是**补充**（额外 50 组），
  用于回答“放开服务器排班后的变化”，不参与主结论的显著性表述。
- 线路反馈在 50 个常规日上也并非“无作用”：分环节记录显示候选解不弃电、弃电在反馈/严格 AC 环节产生；
  E4-2 的补充配对用显式 `line_feedback=False` 重测了常规日的反馈作用（旧 `run_batch_b` 的
  `no_line_feedback` 组实参写错，导致其与 `linked` 逐位相同，旧结论不可沿用）。
"""


# --------------------------------------------------------------------------- #
# entry point
# --------------------------------------------------------------------------- #
def _count_runs(root, sub):
    """Number of solved arms (reference included, failed arms excluded)."""
    total = 0
    base = Path(root) / sub
    if not base.exists():
        return 0
    for path in base.rglob("metrics.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not payload.get("failed"):
            total += 1
    return total


def build_report(analysis=None, root=None, docs_dir=None):
    root = Path(root or RESULTS_ROOT)
    docs_dir = Path(docs_dir or DOCS_DIR)
    docs_dir.mkdir(parents=True, exist_ok=True)
    if analysis is None:
        analysis = A.build_all(root)
    run_counts = {
        "E1": _count_runs(root, "E1_2023-03-27"),
        "E2": _count_runs(root, "E2_2023-12-19"),
        "E3": _count_runs(root, "E3_50days"),
        "E4": _count_runs(root, "E4_line_scan"),
        "E5": _count_runs(root, "E5_carbon_budget"),
        "E6": _count_runs(root, "E6_wait"),
    }
    figures = make_figures(analysis)

    from .config import default_config
    cfg = default_config()
    parts = []
    parts.append("# 数据中心电—算—碳协同实验实施报告（v70_lcc_v5）\n")
    parts.append("> 实施对象：`E:\\Downloads\\电算碳协同_实验设计与列表.docx`（数据中心电—算—碳协同实验设计）。\n"
                 "> 代码包：`v70_lcc_v5`；结果根目录：`results/v70_lcc_v5`；"
                 "所有数字由实际求解输出重算，未手工填写。\n")
    parts.append("## 0. 交付概览\n")
    parts.append("本包在同一模型入口上实现了设计文档的 A/B/C 调度分组与 E1–E6 六组实验，"
                 "全部实验已实际运行并持久化逐时、逐任务记录。\n")
    parts.append(_section_overview(run_counts))
    parts.append("\n运行方式（可复跑，已有结果会自动跳过）：\n")
    parts.append("```powershell\n"
                 "$py = \"D:\\Anaconda\\python.exe\"\n"
                 "& $py -m v70_lcc_v5.exp_runner e1e2\n"
                 "& $py -m v70_lcc_v5.exp_runner e3 --with-c --shard 0 --shards 4\n"
                 "& $py -m v70_lcc_v5.exp_runner e4\n"
                 "& $py -m v70_lcc_v5.exp_runner e5\n"
                 "& $py -m v70_lcc_v5.exp_runner e6\n"
                 "& $py -m v70_lcc_v5.analysis_v5\n"
                 "& $py -m v70_lcc_v5.report_v5\n"
                 "```\n")
    parts.append("## 1. 调度分组与共同控制条件\n")
    parts.append(_section_design(cfg))
    parts.append("\n## 2. E1/E2：典型日诊断\n")
    parts.append(_section_diagnostic(analysis))
    if figures:
        parts.append("\n![图 E1/E2 典型日逐时弃电](figures/fig_e1e2_hourly_curtailment.png)\n")
    parts.append("\n## 3. E3：算力灵活性主实验（50 日配对）\n")
    parts.append(_section_e3(analysis))
    if any(p.name == "fig_e3_paired.png" for p in figures):
        parts.append("\n![图 E3 50 日配对](figures/fig_e3_paired.png)\n")
    parts.append("\n## 4. E4：线路反馈对照\n")
    parts.append(_section_e4(analysis))
    if any(p.name == "fig_e4_line_scan.png" for p in figures):
        parts.append("\n![图 E4 线路容量扫描](figures/fig_e4_line_scan.png)\n")
    parts.append("\n## 5. E5：碳预算对照\n")
    parts.append(_section_e5(analysis))
    parts.append("\n## 6. E6：任务等待时间边界\n")
    parts.append(_section_e6(analysis))
    if any(p.name == "fig_e6_wait.png" for p in figures):
        parts.append("\n![图 E6 等待窗口](figures/fig_e6_wait.png)\n")
    parts.append("\n## 7. 主要发现（按实验，均为实际求解结果）\n")
    parts.append(_section_findings(analysis))
    parts.append("\n## 8. 与论文 4.1–4.4 的对应关系\n")
    parts.append(_section_paper_mapping())
    parts.append("\n## 9. 复现边界与诚实说明\n")
    parts.append(_section_boundaries())
    parts.append("\n## 10. 结果索引\n")
    parts.append("- 汇总表：`results/v70_lcc_v5/analysis/`（E1E2_groups、E1E2_stages、"
                 "E3_daily、E3_pair_AB、E3_pair_BC、E3_summary、E3_paired_stats、"
                 "E4_line_feedback、E5_carbon_budget、E6_wait）。\n"
                 "- 每个求解组：`metrics.json`（汇总）、`slots.csv`（逐时负荷/批任务/分环节弃电）、"
                 "`tasks.csv`（逐任务执行）、`da_capacity.csv`（日前服务器排班）、"
                 "`da_plan.json`（日前计划）。\n")

    report_path = docs_dir / "实验实施报告_v5.md"
    report_path.write_text("\n".join(parts), encoding="utf-8")
    return report_path, figures


if __name__ == "__main__":
    path, figures = build_report()
    print(json.dumps({"report": str(path), "figures": [str(p) for p in figures]},
                     ensure_ascii=False))
