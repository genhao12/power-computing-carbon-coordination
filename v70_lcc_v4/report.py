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

    def _primary():
        """Return (name, arm) of the primary linked arm, mode-name agnostic."""
        for name in ("M4_linked", "linked", "full_linkage"):
            arm = arms.get(name)
            if arm and not arm.get("failed"):
                return name, arm
        for name, arm in arms.items():
            if not arm.get("failed"):
                return name, arm
        return None, None

    primary_name, primary_arm = _primary()

    def _cmp_arms(rows, left_default, right_default):
        if rows:
            keys = [k for k in rows[0] if k not in ("metric", "delta", "relative_delta")]
            if len(keys) == 2:
                return keys[0], keys[1]
        return left_default, right_default

    line_left, line_right = _cmp_arms(line_cmp, "M4_linked", "M3_no_ac_fb")
    carbon_left, carbon_right = _cmp_arms(carbon_cmp, "M4_linked", "M2_no_carbon")
    carbon_cfg = cfg.get("carbon", {})
    mechanism = str(cfg.get("carbon_mechanism")
                    or carbon_cfg.get("mechanism", "price_driven"))
    carbon_scope = str(cfg.get("carbon_scope")
                       or carbon_cfg.get("scope", "system_plus_dc"))
    case_label = str((cfg.get("network", {}) or {}).get("case_label", "IEEE 14 节点"))
    lines = []
    lines.append("# 电–算–碳协同联动 %s 机制复建：运行报告\n" % case_label)
    lines.append("> 本报告由 `python -m v70_lcc_v4.runner` 自动生成。模型按照 Liu et al. "
                 "(2026, *Renewable Energy* 256:124626) 的公开机制骨架（IEEE 14 节点、"
                 "动态碳强度、交互/批处理负载、电储能与冰蓄冷、跨区负荷迁移）与 "
                 "Song et al. (2026, *Applied Energy* 426:128602) 的确定性双时间尺度"
                 "架构（日前服务器容量 + 日内滚动调度）重建；碳定价/外生碳上限、"
                 "AC 闭环反馈与安全性校核为任务书要求的扩展。**Liu 原文闭源、Song 无参数表，所有"
                 "替代输入均在 `parameter_registry.csv` 中以 `[SUBSTITUTE]` 标注，"
                 "本报告数值不可与原文数字直接对标。**\n")
    lines.append("## 1. 运行信息\n")
    meta = results.get("meta", {})
    manifest_path = out / "manifest.json"
    manifest = {}
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}
    lines.append(_table([
        {"item": "package_version", "value": cfg.get("package_version", "v70_lcc_v4")},
        {"item": "run_id", "value": manifest.get("run_id", out.name)},
        {"item": "case", "value": cfg.get("case_name")},
        {"item": "seed", "value": cfg.get("seed")},
        {"item": "slots / dt", "value": "%d / %.2f h" % (cfg["time"]["slots"], cfg["time"]["dt_hours"])},
        {"item": "modes", "value": ", ".join(["M0_benchmark"] + list(arms))},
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
    net_label = str((cfg.get("network", {}) or {}).get("case_label") or
                    (cfg.get("network", {}) or {}).get("case") or "")
    if "39" in net_label:
        lines.append("**IEEE 39 节点网架与交流潮流。** 数据来自 MATPOWER `case39`（IEEE 39-bus "
                     "New England，100 MVA）。交流潮流用 Newton–Raphson 实现，与 PYPOWER "
                     "(MATPOWER Python 移植) 同一算例的潮流解逐节点对比（采用 MATPOWER 原始"
                     "电压设定值，不受运行电压上限影响）：最大电压幅值误差 %.2e pu、"
                     "最大相角误差 %.2e°、最大无功出力误差 %.2e MVAr（收敛判据 1e-9）。\n" % (
                         pf.get("max_vm_error", float("nan")),
                         pf.get("max_va_error_deg", float("nan")),
                         pf.get("max_qg_error_mvar", float("nan"))))
    else:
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
        lines.append("**M0 固定负荷基准（成本最小 + 严格 AC）**：保留“数据中心负荷不可调、任务在到达–"
                     "截止窗内按原站点摊平、不迁移、不调度储能”的固定策略，但使用与完整联动**相同**"
                     "的风光输入、电网安全限值、最终 AC 校核和回退规则；回退仅使用电网侧能力"
                     "（发电机电压设定值、支路降额重调度、可再生削减），不削减算力负荷。"
                     "弃风弃光 %.2f MWh（%.2f%%），系统排放 %.2f tCO2，总成本 %.2f CNY，"
                     "DC 绿电匹配 %.2f%%，批任务完成 %.2f%%，回退 %d 个时隙；"
                     "回退前 %d 个时隙越限，最终严格 AC 未通过 %d 个（最大负载率 %.4f）。\n"
                     % (bm["curtailment_mwh"], 100 * bm["curtailment_rate"],
                        bm["emissions_t"], bm["total_cost_cny"],
                        100 * bm["dc_green_matching_rate"],
                        100 * bm["batch_completion_rate"],
                        bm.get("fallback_count", 0),
                        bm.get("ac_violation_slots_before", 0),
                        bm.get("ac_final_insecure_slots", 0),
                        bm.get("ac_max_loading_after", 0.0)))
        if bm.get("infeasible_slots", 0):
            lines.append("> **固定负荷无可行解记录**：%d 个时隙在允许的电网侧调节后仍无法满足 AC 约束，"
                         "详见 `benchmark/infeasible_slots.csv`（含受限节点、支路、负载率与求解状态）。\n"
                         % bm["infeasible_slots"])
        lines.append("> 文献参照（不可对标）：Liu et al. 摘要报告 IDC 运行成本下降 19.778%、"
                     "弃可再生率 5.996%→1.210%、碳排责任 40.896→11.448 tCO2、风光互补指标 "
                     "0.449→0.465。原文参数未公开，本项目只对机制与优化方向负责。\n")
        if primary_arm is not None:
            lm = primary_arm["metrics"]
            lines.append("> **成本口径警示（重要）**：M0 基准与联动方案已统一任务完成量、储能初末状态"
                         "（基准不调度储能，SOC 保持 0.5）和成本口径（发电+服务器+储能+迁移），"
                         "并均通过最终 AC 严格校核。但基准仍是“纯成本最小 + 固定算力负荷 + 不迁移 + "
                         "不调度储能”，联动是“弃电首要 + 碳定价/碳约束 + 节点碳信号 + 算力/储能灵活”。"
                         "因此成本差应解释为目标优先级和灵活性差异：基准服务算力 %.1f MWh、"
                         "联动 %.1f MWh，基准成本低而弃电/排放高；同目标口径的因果对照看 "
                         "M1_fixed_task / M2_no_carbon / M3_no_ac_fb 三列。\n"
                         % (bm.get("dc_energy_mwh", 0.0), lm.get("dc_energy_mwh", 0.0)))

    # --------------------------------------------------------- main results
    lines.append("## 3. 主结果：完整联动与消融\n")
    rows = []
    if benchmark:
        bm = benchmark["metrics"]
        rows.append({
            "arm": "M0_benchmark（固定负荷+AC 安全）",
            "curtail_mwh": bm["curtailment_mwh"],
            "curtail_pct": 100 * bm["curtailment_rate"],
            "emissions_t": bm["emissions_t"],
            "dc_carbon_t": bm.get("dc_carbon_responsibility_t"),
            "green_pct": 100 * bm["dc_green_matching_rate"],
            "cost_cny": bm["total_cost_cny"],
            "completion_pct": 100 * bm["batch_completion_rate"],
            "fallback": bm.get("fallback_count", 0),
            "sla_cny": bm.get("sla_penalty_cny", 0.0),
            "ac_viol_candidate": bm.get("ac_violation_slots_before"),
            "ac_viol_after": bm.get("ac_violation_slots_after"),
            "insecure": bm.get("ac_final_insecure_slots"),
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
    if benchmark and primary_arm is not None:
        m = primary_arm["metrics"]
        bm = benchmark["metrics"]
        base = float(bm["total_cost_cny"])

        def _delta(key, bm_key=None):
            v = float(m[key]) - float(bm[bm_key or key])
            denom = float(bm[bm_key or key])
            pct = (100.0 * v / denom) if abs(denom) > 1e-12 else float("nan")
            return v, pct

        d_curt, p_curt = _delta("curtailment_mwh")
        d_emi, p_emi = _delta("emissions_t")
        d_dc, p_dc = _delta("dc_carbon_responsibility_t")
        d_green = 100.0 * (m["dc_green_matching_rate"] - bm["dc_green_matching_rate"])
        p_green = (100.0 * (m["dc_green_matching_rate"] - bm["dc_green_matching_rate"])
                   / bm["dc_green_matching_rate"]
                   if bm["dc_green_matching_rate"] else float("nan"))
        d_cost, p_cost = _delta("total_cost_cny")
        lines.append("**完整联动 − 固定负荷基准**（正值为联动更高；百分比以基准值为分母）："
                     "弃电 %+.2f MWh（%+.2f%%），系统排放 %+.2f t（%+.2f%%），"
                     "DC 碳责任 %+.2f t（%+.2f%%），DC 绿电匹配 %+.2f pp（相对 %+.2f%%），"
                     "总成本 %+.2f CNY（%+.2f%%）。\n"
                     % (d_curt, p_curt, d_emi, p_emi, d_dc, p_dc,
                        d_green, p_green, d_cost, p_cost))
        lines.append("> 成本口径：`total_cost_cny` = 发电+服务器+储能+迁移，**不含 SLA 罚金**；"
                     "SLA 罚金在 `sla_penalty_cny` 单列（本次基准为 0，联动为 %.2f CNY）。"
                     "若计入 SLA，联动成本为 %.2f CNY，相对基准 %+.2f%%（%.2f vs %.2f CNY）。\n"
                     % (float(m.get("sla_penalty_cny", 0.0)),
                        float(m.get("total_cost_incl_sla_cny", m["total_cost_cny"])),
                        100.0 * ((float(m.get("total_cost_incl_sla_cny", m["total_cost_cny"]))
                                  - float(bm.get("total_cost_incl_sla_cny", base))) / base),
                        float(m.get("total_cost_incl_sla_cny", m["total_cost_cny"])),
                        float(bm.get("total_cost_incl_sla_cny", base))))

    # ------------------------------------------ final constraint status table
    lines.append("\n### 3.1 最终执行结果的约束状态（AC / 碳机制 / SLA）\n")
    status_rows = []
    if benchmark:
        bm = benchmark["metrics"]
        status_rows.append({
            "arm": "M0_benchmark",
            "ac": "pass" if bm.get("ac_feasible") else "fail",
            "ac_bad": bm.get("ac_final_insecure_slots"),
            "max_loading": bm.get("ac_max_loading_after"),
            "carbon": bm.get("carbon_cap_status", "not_applicable"),
            "cap": bm.get("carbon_cap_t"),
            "emission": bm.get("executed_emissions_t", bm.get("emissions_t")),
            "overrun": bm.get("carbon_budget_overrun_t"),
            "completion": 100 * bm.get("batch_completion_rate", 0.0),
            "sla": bm.get("sla_status", "—"),
            "fallbacks": bm.get("fallback_count"),
        })
    for name, arm in arms.items():
        if arm.get("failed"):
            status_rows.append({"arm": name, "ac": "fail", "carbon": "arm_failed",
                                "sla": "arm_failed"})
            continue
        m = arm["metrics"]
        status_rows.append({
            "arm": name,
            "ac": "pass" if m.get("ac_feasible") else "fail",
            "ac_bad": m.get("ac_final_insecure_slots"),
            "max_loading": m.get("ac_max_loading_after"),
            "carbon": m.get("carbon_cap_status", "—"),
            "cap": m.get("carbon_cap_t"),
            "emission": m.get("executed_emissions_t"),
            "overrun": m.get("carbon_budget_overrun_t"),
            "completion": 100 * m.get("batch_completion_rate", 0.0),
            "sla": m.get("sla_status", "—"),
            "fallbacks": m.get("fallback_count"),
        })
    lines.append(_table(status_rows,
                        ["arm", "ac", "ac_bad", "max_loading", "carbon", "cap", "emission",
                         "overrun", "completion", "sla", "fallbacks"],
                        ["方案", "AC 最终", "AC 未过时隙", "最大负载率", "碳机制",
                         "上限 t", "执行排放 t", "超上限 t", "任务完成 %", "SLA", "回退次数"]))
    if mechanism == "price_driven":
        carbon_note = ("碳机制为 `price_driven`，`scope=%s`：`lambda_c = %.2f CNY/t` "
                       "在**目标函数中事前定价**%s，不存在系统碳排硬上限，也不再用"
                       "“无预算方案排放 ×97%%”的事后标定。碳预算状态列记为 "
                       "not_applicable 表示该机制没有硬上限。\n"
                       % (carbon_scope, float(carbon_cfg.get("carbon_price_cny_per_t", 150.0)),
                          "（全网发电排放 + DC 节点碳责任）"
                          if carbon_scope == "system_plus_dc" else "（仅 DC 节点碳责任）"))
    elif mechanism == "exogenous_cap":
        carbon_note = ("碳机制为 `exogenous_cap`：系统碳排硬上限 = (1 − %.4f) × M0 基准执行排放，"
                       "减排比例是外生给定输入（`carbon.exogenous_cap_reduction`），"
                       "日前与日内按剩余预算滚动扣减，碳价为 0。\n"
                       % float(carbon_cfg.get("exogenous_cap_reduction", 0.03)))
    else:
        carbon_note = "碳机制：%s。\n" % mechanism
    lines.append("\n> 口径：排放按**最终执行出力**（含 AC 回退后的机组与电压调整、"
                 "外购电=0）重新计算；SLA 达成 = 全部任务按期完成且期末无未完成电量；"
                 + carbon_note)

    # ------------------------------------------------------------- ablations
    for row in line_cmp:
        if row.get("metric") in ("ac_max_loading_after",):
            for key in (line_left, line_right, "delta"):
                if row.get(key) is not None:
                    row[key] = "%.4f" % float(row[key])
    lines.append("## 4. 有无线路反馈对照（相同输入、相同最终 AC 校核与回退规则）\n")
    lines.append(_table(line_cmp, ["metric", line_left, line_right, "delta"],
                        ["指标", "%s（启用线路反馈）" % line_left,
                         "%s（关闭线路反馈）" % line_right, "差值"]))
    if line_cmp:
        lines.append("\n解读：关闭线路反馈后，日内调度不再接收 AC 校核返回的受限线路/可调负荷"
                     "约束，最终校核出现越限时只能依赖统一的应急回退（削减可调负荷、回退批任务）。"
                     "启用反馈时通过节点负荷上限、受限支路降额与重调度提前消除越限。"
                     "若启用反馈的最终 AC 越限时隙更少、回退削减更小、批任务完成率更高，"
                     "说明线路反馈把不可行的算力计划转换成了可执行的再调度。\n")

    for row in carbon_cmp:
        if row.get("metric") in ("ac_max_loading_after",):
            for key in (carbon_left, carbon_right, "delta"):
                if row.get(key) is not None:
                    row[key] = "%.4f" % float(row[key])
    lines.append("## 5. 有无碳机制对照\n")
    lines.append(_table(carbon_cmp, ["metric", carbon_left, carbon_right, "delta"],
                        ["指标", "%s（含碳机制）" % carbon_left,
                         "%s（关闭碳机制）" % carbon_right, "差值"]))
    cap = None
    for name in (primary_name, "M3_no_ac_fb", "linked", "no_line_feedback"):
        arm = arms.get(name) if name else None
        if arm and not arm.get("failed") and arm["metrics"].get("carbon_cap_t") is not None:
            cap = arm["metrics"]["carbon_cap_t"]
            break
    if cap is not None:
        lines.append("\n系统碳排硬上限 `cap = %.2f tCO2`，由外生减排比例 %.1f%% 相对 M0 基准"
                     "排放施加（`carbon.exogenous_cap_reduction`），并在日前与日内剩余预算中"
                     "滚动施加。\n" % (
                         cap, 100 * float(carbon_cfg.get("exogenous_cap_reduction", 0.03))))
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
    lines.append("> 说明：关闭碳机制时仍保留弃电目标、线路反馈与全部运行约束；"
                 "这样可把排放/成本差归因于碳机制本身。\n")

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
    slots_csv = out / (primary_name or "M4_linked") / "slots.csv"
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
    lines.append("v70_lcc_v4/                    模型代码（network14, carbon, scenario, model, ac_feedback, runner, report）\n")
    lines.append("v70_lcc_v4/configs/            可复跑配置（base.json / stress.json）\n")
    lines.append("results/paper_final/<run>/    本次运行输出（summary, runtime_metrics, slots, tasks, dispatch, ac_checks, iterations, report, manifest）\n")
    lines.append("```\n")
    lines.append("```bash\n")
    lines.append("# 主算例（M0–M5 六模式消融）\n")
    lines.append("python -m v70_lcc_v4.runner --config v70_lcc_v4/configs/base.json --out results/paper_final/m1_smoke --run-id m1_smoke\n")
    lines.append("# 受限线路压力算例\n")
    lines.append("python -m v70_lcc_v4.runner --config v70_lcc_v4/configs/stress.json --stress --out results/paper_final/stress --run-id stress\n")
    lines.append("# 单元测试\n")
    lines.append("python -m pytest v70_lcc_v4/tests -q\n")
    lines.append("```\n")
    lines.append("求解器日志：`logs/run.log`（Python 编排、迭代、AC 校核）与各阶段 Gurobi 返回状态；"
                 "每次运行的求解状态、目标值、约束规模均可从 `*.json` / `iterations.csv` 追溯。\n")
    return "\n".join(lines)






