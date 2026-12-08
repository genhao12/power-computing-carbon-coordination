# -*- coding: utf-8 -*-
"""Markdown report builder for the v70 LCC study."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np


def _fmt(value, digits=2):
    if value is None:
        return "—"
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    if isinstance(value, float):
        if abs(value) >= 1e6:
            return "{:,.0f}".format(value)
        if abs(value) >= 1e3:
            return "{:,.1f}".format(value)
        if abs(value) < 1e-3 and value != 0:
            return "{:.2e}".format(value)
        return "{:.{}f}".format(value, digits)
    return str(value)


def _table(rows, columns, headers=None, align=None):
    if not rows:
        return "_（无数据）_\n"
    headers = headers or columns
    lines = ["| " + " | ".join(headers) + " |",
             "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        vals = []
        for col in columns:
            v = row.get(col)
            if isinstance(v, str):
                vals.append(v)
            elif "loading" in col.lower() and isinstance(v, (int, float)):
                vals.append("%.4f" % float(v))
            else:
                vals.append(_fmt(v))
        lines.append("| " + " | ".join(vals) + " |")
    return "\n".join(lines) + "\n"


def build_report(cfg, output_dir, results, arms, line_cmp, carbon_cmp):
    out = Path(output_dir)
    validation = results.get("validation", {})
    benchmark = results.get("benchmark")
    lines = []
    lines.append("# 电–算–碳协同联动 IEEE 14 节点机制复建：运行报告\n")
    lines.append("> 本报告由 `python -m v70_lcc.runner` 自动生成。模型按照 Liu et al. "
                 "(2026, *Renewable Energy* 256:124626) 的公开机制骨架（IEEE 14 节点、"
                 "动态碳强度、交互/批处理负载、电储能与冰蓄冷、跨区负荷迁移）与 "
                 "Song et al. (2026, *Applied Energy* 426:128602) 的确定性双时间尺度"
                 "架构（日前服务器容量 + 日内滚动调度）重建；交流潮流与安全性校核、"
                 "系统碳排预算为任务书要求的扩展。**Liu 原文闭源、Song 无参数表，所有"
                 "替代输入均在 `parameter_registry.csv` 中以 `[SUBSTITUTE]` 标注，"
                 "本报告数值不可与原文数字直接对标。**\n")
    lines.append("## 1. 运行信息\n")
    meta = results.get("meta", {})
    lines.append(_table([
        {"item": "run_id", "value": out.name},
        {"item": "case", "value": cfg.get("case_name")},
        {"item": "seed", "value": cfg.get("seed")},
        {"item": "slots / dt", "value": "%d / %.2f h" % (cfg["time"]["slots"], cfg["time"]["dt_hours"])},
        {"item": "modes", "value": ", ".join(a for a in arms)},
        {"item": "python", "value": results.get("meta", {}).get("python", "").split("\n")[0]},
        {"item": "started", "value": meta.get("started")},
        {"item": "outputs", "value": str(out)},
    ], ["item", "value"], ["项目", "值"]))
    lines.append("\n场景规模：系统日负荷 %.1f MWh；可用风光 %.1f MWh；交互型算力 %.1f MWh(IT)；"
                 "批处理任务 %.1f MWh(IT)，共 %d 个任务。\n" % (
                     results["meta"]["scenario"]["total_system_load_mwh"],
                     results["meta"]["scenario"]["total_renewable_available_mwh"],
                     results["meta"]["scenario"]["total_interactive_mwh"],
                     results["meta"]["scenario"]["total_batch_mwh"],
                     results["meta"]["scenario"]["n_tasks"]))

    # ------------------------------------------------------------ validation
    lines.append("## 2. 基准与校核\n")
    pf = validation.get("ac_power_flow_vs_matpower", {})
    cef = validation.get("carbon_flow_conservation") or {}
    lines.append("**IEEE 14 节点网架与交流潮流。** 数据来自 MATPOWER `case14`（IEEE 14-bus "
                 "CDF，100 MVA）。交流潮流用 Newton–Raphson 实现，与 PYPOWER (MATPOWER "
                 "Python 移植) 同一算例的潮流解逐节点对比：最大电压幅值误差 %.2e pu、"
                 "最大相角误差 %.2e°、最大无功出力误差 %.2e MVAr（收敛判据 1e-9）。"
                 "MATPOWER `case14.m` 中自带的 Vm/Va 列为 CDF 舍入状态，与本实现存在 "
                 "1.3e-3 pu / 0.017° 的固有差异，不作为校核目标。\n" % (
                     pf.get("max_vm_error", float("nan")),
                     pf.get("max_va_error_deg", float("nan")),
                     pf.get("max_qg_error_mvar", float("nan"))))
    lines.append("**碳排放流。** 采用碳感知最优潮流（C-OPF, Chen et al., arXiv:2308.03240）"
                 "的比例共享节点碳强度方程 `(diag(P_in) - P_B) w = r_G`，支路流量采用受端"
                 "测量值、线损按送端碳强度归属。代表性时隙的碳守恒相对残差为 %.2e。\n"
                 % cef.get("conservation_rel_error", float("nan")))
    if benchmark:
        bm = benchmark["metrics"]
        lines.append("**Liu 式 IEEE 14 节点基准检查点（常规调度：数据中心负荷不可调、"
                     "成本最小化 OPF + 碳排放流）。** 弃风弃光 %.2f MWh（%.2f%%），"
                     "系统排放 %.2f tCO2，总运行成本（含服务器容量）%.2f CNY，数据中心绿电匹配率 %.2f%%。"
                     "该基准不做 AC 反馈校核，24 个时隙中有 %d 个存在支路越限（最大负载率 %.3f），"
                     "这正是需要在联动层加入交流潮流反馈的原因。\n"
                     % (bm["curtailment_mwh"], 100 * bm["curtailment_rate"],
                        bm["emissions_t"], bm["generation_and_dispatch_cost_cny"],
                        100 * bm["dc_green_matching_rate"],
                        bm.get("ac_violation_slots", 0), bm.get("ac_max_loading", 0.0)))
        lines.append("> 文献参照（不可对标）：Liu et al. 摘要报告 IDC 运行成本下降 19.778%、"
                     "弃可再生率 5.996%→1.210%、碳排责任 40.896→11.448 tCO2、风光互补指标 "
                     "0.449→0.465。原文参数未公开，本项目只对机制与优化方向负责。\n")
        if "linked" in arms and not arms["linked"].get("failed"):
            lm = arms["linked"]["metrics"]
            lines.append("> **成本口径警示（重要）**：基准的服务算力电量为 %.1f MWh，完整联动为 "
                         "%.1f MWh；基准的常规排程会把部分批任务溢出/未完成，而汇总表对基准按"
                         "“无任务跟踪”记为 100%% 完成。此外基准有 %d 个支路越限时隙（最大负载率 "
                         "%.3f）且不做 AC 安全回退。因此基准成本是“少服务算力 + 忽略 AC 安全 + "
                         "纯成本最小”的数字，不能作为完整联动的同口径经济性基线；成本对比应优先看"
                         "同一目标函数下的 linked / no_carbon_budget / no_line_feedback 三列。\n"
                         % (bm.get("dc_energy_mwh", 0.0), lm.get("dc_energy_mwh", 0.0),
                            bm.get("ac_violation_slots", 0), bm.get("ac_max_loading", 0.0)))

    # --------------------------------------------------------- main results
    lines.append("## 3. 主结果：完整联动与消融\n")
    rows = []
    if benchmark:
        bm = benchmark["metrics"]
        rows.append({
            "arm": "benchmark（常规 OPF+CEF）",
            "curtail_mwh": bm["curtailment_mwh"],
            "curtail_pct": 100 * bm["curtailment_rate"],
            "emissions_t": bm["emissions_t"],
            "dc_carbon_t": None,
            "green_pct": 100 * bm["dc_green_matching_rate"],
            "cost_cny": bm["generation_and_dispatch_cost_cny"],
            "completion_pct": 100.0,
            "fallback": 0,
            "sla_cny": 0.0,
            "ac_viol_candidate": None,
            "ac_viol_after": None,
            "insecure": None,
        })
    for name, arm in arms.items():
        if arm.get("failed"):
            continue
        m = arm["metrics"]
        rows.append({
            "arm": name,
            "curtail_mwh": m["curtailment_mwh"],
            "curtail_pct": 100 * m["curtailment_rate"],
            "emissions_t": m["emissions_t"],
            "dc_carbon_t": m["dc_carbon_responsibility_t"],
            "green_pct": 100 * m["dc_green_matching_rate"],
            "cost_cny": m["total_cost_cny"],
            "completion_pct": 100 * m["batch_completion_rate"],
            "fallback": m["fallback_count"],
            "sla_cny": m.get("sla_penalty_cny", 0.0),
            "ac_viol_candidate": m.get("ac_candidate_violation_slots",
                                       m.get("ac_violation_slots_before")),
            "ac_viol_after": m["ac_violation_slots_after"],
            "insecure": m.get("ac_final_insecure_slots", 0),
        })
    lines.append(_table(rows,
                        ["arm", "curtail_mwh", "curtail_pct", "emissions_t", "dc_carbon_t",
                         "green_pct", "cost_cny", "completion_pct", "sla_cny", "fallback",
                         "ac_viol_candidate", "ac_viol_after", "insecure"],
                        ["方案", "弃电 MWh", "弃电率 %", "系统排放 t", "DC 碳责任 t",
                         "DC 绿电匹配 %", "总成本 CNY", "批任务完成 %", "SLA 罚金 CNY",
                         "回退次数", "候选 AC 越限时隙", "最终 AC 越限时隙",
                         "严格校核未通过"]))
    if benchmark and "linked" in arms and not arms["linked"].get("failed"):
        m = arms["linked"]["metrics"]
        bm = benchmark["metrics"]
        d_curt = bm["curtailment_mwh"] - m["curtailment_mwh"]
        d_emi = bm["emissions_t"] - m["emissions_t"]
        lines.append("相对常规基准，完整联动方案弃电变化 %+.2f MWh、系统排放变化 %+.2f t、"
                     "数据中心碳责任 %.2f t、绿电匹配率 %.2f%%、批任务完成率 %.2f%%，"
                     "安全回退 %d 次。\n" % (
                         -d_curt, -d_emi, m["dc_carbon_responsibility_t"],
                         100 * m["dc_green_matching_rate"],
                         100 * m["batch_completion_rate"], m["fallback_count"]))

    # ------------------------------------------------------------- ablations
    for row in line_cmp:
        if row.get("metric") in ("ac_max_loading_after",):
            for key in ("linked", "no_line_feedback", "delta"):
                if row.get(key) is not None:
                    row[key] = "%.4f" % float(row[key])
    lines.append("## 4. 有无线路反馈对照（相同输入、相同最终 AC 校核与回退规则）\n")
    lines.append(_table(line_cmp, ["metric", "linked", "no_line_feedback", "delta"],
                        ["指标", "启用线路反馈", "关闭线路反馈", "差值"]))
    if line_cmp:
        by = {r["metric"]: r for r in line_cmp}
        lines.append("\n解读：关闭线路反馈后，日内调度不再接收 AC 校核返回的受限线路/可调负荷"
                     "约束，最终校核出现越限时只能依赖统一的应急回退（削减可调负荷、回退批任务）。"
                     "启用反馈时通过节点负荷上限、受限支路降额与重调度提前消除越限。"
                     "若启用反馈的最终 AC 越限时隙更少、回退削减更小、批任务完成率更高，"
                     "说明线路反馈把不可行的算力计划转换成了可执行的再调度。\n")

    for row in carbon_cmp:
        if row.get("metric") in ("ac_max_loading_after",):
            for key in ("linked", "no_carbon_budget", "delta"):
                if row.get(key) is not None:
                    row[key] = "%.4f" % float(row[key])
    lines.append("## 5. 有无系统碳排预算对照\n")
    lines.append(_table(carbon_cmp, ["metric", "linked", "no_carbon_budget", "delta"],
                        ["指标", "含碳预算", "解除碳预算", "差值"]))
    cap = None
    for name in ("linked", "no_line_feedback"):
        arm = arms.get(name)
        if arm and not arm.get("failed") and arm["metrics"].get("carbon_cap_t") is not None:
            cap = arm["metrics"]["carbon_cap_t"]
            break
    if cap is not None:
        lines.append("\n系统碳排预算 `cap = %.2f tCO2`，由“无碳预算”方案的实际排放按 "
                     "%.1f%% 减排比例标定（`carbon.budget_reduction`），"
                     "并在日前与日内剩余预算中滚动施加。\n" % (
                         cap, 100 * cfg["carbon"]["budget_reduction"]))
    overruns = []
    for name, arm in arms.items():
        if arm.get("failed"):
            continue
        m = arm["metrics"]
        over = m.get("carbon_budget_overrun_t") or 0.0
        if over > 0.5:
            overruns.append((name, over, m.get("fallback_count", 0)))
    if overruns:
        lines.append("\n> **预算超限记录**：" + "；".join(
            "%s 实际排放超出预算 %.1f tCO2（回退 %d 次，应急可再生削减改变了实际发电结构）"
            % (name, over, fb) for name, over, fb in overruns) + "。")
    lines.append("> 说明：解除预算时仍保留节点碳强度信号、弃电目标、线路反馈与全部运行约束；"
                 "两者唯一差异是系统排放上限。这样可把排放差归因于碳预算本身。\n")

    # --------------------------------------------------- mechanism details
    lines.append("## 6. 机制明细\n")
    lines.append("### 6.1 日内迭代与 AC 反馈\n")
    for name, arm in arms.items():
        if arm.get("failed"):
            continue
        m = arm["metrics"]
        lines.append("- **%s**：日内平均求解轮次 %.2f；候选 AC 越限时隙 %d/%d，"
                     "最终 AC 越限时隙 %d/%d（严格校核未通过 %d）；"
                     "最大支路负载率 %.4f；电压范围 [%.3f, %.3f] pu；"
                     "回退 %d 次（削减批任务 %.2f MWh、可再生 %.2f MWh、交互 %.2f MWh）；"
                     "严格 AC 调整额外削减可再生 %.2f MWh；"
                     "弃电 %.2f MWh，系统排放 %.2f tCO2，DC 碳责任 %.2f tCO2，"
                     "批任务完成率 %.2f%%，SLA 罚金 %.0f CNY。\n" % (
                         name, m["id_iterations_mean"],
                         m.get("ac_candidate_violation_slots", 0), cfg["time"]["slots"],
                         m["ac_violation_slots_after"], cfg["time"]["slots"],
                         m.get("ac_final_insecure_slots", 0),
                         m["ac_max_loading_after"],
                         m["ac_min_vm_after"], m["ac_max_vm_after"],
                         m["fallback_count"], m["fallback_shed_batch_mwh"],
                         m.get("fallback_shed_renewable_mwh", 0.0),
                         m["interactive_shed_mwh"],
                         m.get("strict_renewable_mwh", 0.0),
                         m["curtailment_mwh"], m["emissions_t"],
                         m["dc_carbon_responsibility_t"],
                         100 * m["batch_completion_rate"],
                         m.get("sla_penalty_cny", 0.0)))
    lines.append("\n### 6.2 逐时绿电匹配与碳责任\n")
    import csv
    slots_csv = out / "linked" / "slots.csv"
    green_rows = []
    if slots_csv.exists():
        with open(slots_csv, "r", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                green_rows.append({
                    "slot": int(row["slot"]),
                    "dc_load_mw": float(row["dc_load_mw"]),
                    "green_matching_pct": 100 * float(row["green_matching"]),
                    "dc_carbon_t": float(row["dc_carbon_t"]),
                    "curtail_mwh": float(row["curtail_mwh"]),
                    "ac_max_loading": float(row["ac_max_loading_after"]),
                    "fallback": row["fallback"],
                })
    if green_rows:
        lines.append(_table(green_rows, ["slot", "dc_load_mw", "green_matching_pct",
                                         "dc_carbon_t", "curtail_mwh", "ac_max_loading"],
                            ["时隙", "DC 负荷 MW", "绿电匹配 %", "DC 碳责任 t/h",
                             "弃电 MWh", "最大负载率"]))
        g = np.array([r["green_matching_pct"] for r in green_rows])
        lines.append("\n逐时匹配率均值 %.2f%%，最小 %.2f%%，最大 %.2f%%；"
                     "按电量加权汇总见主结果表。\n" % (g.mean(), g.min(), g.max()))

    # ----------------------------------------------------------- boundaries
    lines.append("## 7. 复现边界与替代输入登记\n")
    lines.append("1. **可高保真复现**：IEEE 14-bus 网架、参数、交流潮流与基准潮流解；"
                 "碳流/节点碳强度计算范式（C-OPF 比例共享）；OPF + 碳排放流 + 数据中心"
                 "负荷回送的迭代机制；日前/日内滚动调度结构。")
    lines.append("2. **机制复建（替代输入）**：Liu 原文闭源（Unpaywall: closed，无 OA 副本），"
                 "IDC 接入母线/容量/PUE、风光装机与曲线、支路容量（case14 原始 rateA=0）、"
                 "储能/冰蓄冷参数、任务到达与期限、成本/排放因子、碳预算与时间尺度均自设，"
                 "全部登记于 `parameter_registry.csv`。Song 原文无参数表，仅采用其方程结构"
                 "（Eq.(6)-(22) 确定性版本），未复刻 SAC 与 Wasserstein-DRCC。")
    lines.append("3. **未建模/局限**：日前能量–碳联合市场出清（Song 无此层，本项目也未建模）；"
                 "储能碳足迹归属（按网购电净负荷计入碳责任，未用 C-OPF 水箱/LCG 模型）；"
                 "无功优化（仅通过 AC 潮流校核）；N-1 与动态稳定；跨区输电权/绿证交易。")
    lines.append("4. **历史资料**：项目已有 96 时隙支路 1 事件与 S0–S4/50 场景资料属于"
                 "既有 IEEE33/多微网实验线，与本 IEEE14 算例的网架、站点和输入不同，"
                 "不能直接配对；本项目按要求在 IEEE14 上完成端到端算例及两组消融，"
                 "历史资料状态另见 `00_实施管理/V7.0_...md`。\n")

    lines.append("## 8. 文件与复现\n")
    lines.append("```text\n")
    lines.append("v70_lcc/                    模型代码（network14, carbon, scenario, model, ac_feedback, runner, report）\n")
    lines.append("v70_lcc/configs/            可复跑配置（base.json / stress.json）\n")
    lines.append("results/v70_lcc/<run>/      本次运行输出（summary, slots, tasks, dispatch, ac_checks, iterations, report, manifest）\n")
    lines.append("```\n")
    lines.append("```bash\n")
    lines.append("# 主算例（基准 + 完整联动 + 两组消融）\n")
    lines.append("python -m v70_lcc.runner --config v70_lcc/configs/v70_lcc/base.json --out results/v70_lcc/base\n")
    lines.append("# 受限线路压力算例\n")
    lines.append("python -m v70_lcc.runner --config v70_lcc/configs/v70_lcc/stress.json --stress --out results/v70_lcc/stress\n")
    lines.append("# 单元测试\n")
    lines.append("python -m unittest discover -s v70_lcc/tests -v\n")
    lines.append("```\n")
    lines.append("求解器日志：`logs/run.log`（Python 编排、迭代、AC 校核）与各阶段 Gurobi 返回状态；"
                 "每次运行的求解状态、目标值、约束规模均可从 `*.json` / `iterations.csv` 追溯。\n")
    return "\n".join(lines)




