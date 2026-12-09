# -*- coding: utf-8 -*-
"""Audit the English manuscript against the frozen paper results.

Checks
------
1. Every unit-tagged numeric claim in Sections 1-6 of ``paper/manuscript_en.md``
   (before References) must match a value recomputed from
   ``results/paper_final/{exp1_main,exp2_sensitivity,exp3_risk_50d,exp4_ieee39}``
   or the frozen aggregates in ``results/paper_final/tables_en/`` within the
   precision used in the text.
2. The three embedded tables must match ``tables_en/table{1,2,3}.csv``.
3. No legacy v2/v3 numbers, dataset names or the old "Heat/Risk-Constrained"
   contribution wording may remain.
4. Figures 1-5 and Tables 1-3 must be referenced.

Writes ``paper/audit_report.json``; exit code 0 only when every check passes.
"""
from __future__ import annotations

import csv
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "paper"
MD = PAPER / "manuscript_en.md"
MD_ABS = PAPER / "manuscript_en_abstract.md"
OUT = ROOT / "results" / "paper_final"
TABLES = OUT / "tables_en"
REPORT = PAPER / "audit_report.json"

LEGACY = [
    "3054.9", "3183.5", "87.11", "741.79", "82.13", "2300.85", "2268.33",
    "410 primary", "97%", "base_v2", "m1_smoke", "results/v70_lcc_v2",
    "v70_lcc_v3", "Risk-Constrained Electricity", "Computing–Heat–Carbon",
    "Computing-Heat-Carbon",
]


def read_csv(path):
    with open(path, "r", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def rows_by_mode(study):
    return {row["mode"]: row for row in read_csv(Path(study) / "summary.csv")}


def fnum(value, default=float("nan")):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def decimals(text):
    value = text.replace(",", "")
    if "e" in value or "E" in value:
        return 12
    if "." in value:
        return len(value.split(".")[1])
    return 0


def tol_for(text):
    d = decimals(text)
    if d >= 12:
        return 1e-12
    return 0.5 * (10.0 ** (-d)) * (1.0 + 1e-9) + 1e-12


class Facts:
    def __init__(self):
        self.items = []  # (value, unit)

    def add(self, value, unit):
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return
        self.items.append((float(value), unit))

    def ready(self):
        self.units = {}
        for value, unit in self.items:
            self.units.setdefault(unit, []).append(value)
        return self

    def has(self, value, unit, tol):
        candidates = self.units.get(unit, [])
        return any(abs(value - cand) <= tol for cand in candidates)


def build_facts():
    facts = Facts()
    # ---- tables (frozen aggregates: already contain means/medians/P95/CVaR95)
    t1 = read_csv(TABLES / "table1.csv")
    for row in t1:
        for col, unit in (("curtailment_mwh", "MWh"),
                          ("curtailment_rate_pct", "%"), ("emissions_t", "t"),
                          ("emissions_vs_m0_pct", "%"), ("dc_carbon_t", "t"),
                          ("green_pct", "%"), ("cost_cny", "CNY"),
                          ("cost_vs_m0_pct", "%"), ("completion_pct", "%"),
                          ("fallback_count", "count"), ("ac_insecure", "count"),
                          ("runtime_s", "s")):
            facts.add(fnum(row[col]), unit)
    t2 = read_csv(TABLES / "table2.csv")
    for row in t2:
        for short, unit in (("emissions", "t"), ("cost", "CNY"),
                            ("curtailment", "MWh")):
            for stat in ("mean", "median", "p95", "cvar95"):
                facts.add(fnum(row["%s_%s" % (short, stat)]), unit)
        facts.add(fnum(row["completion_mean_pct"]), "%")
        facts.add(fnum(row["sla_days"]), "count")
        facts.add(fnum(row["ac_insecure_days"]), "count")
        facts.add(fnum(row["n_days"]), "count")
    t3 = read_csv(TABLES / "table3.csv")
    t3_lookup = {}
    for row in t3:
        t3_lookup[(row["case"], row["mode"])] = row
        for col, unit in (("nbus", "count"), ("nbranch", "count"),
                          ("ngen", "count"), ("n_sites", "count"),
                          ("n_tasks", "count"), ("daily_load_mwh", "MWh"),
                          ("renewable_mwh", "MWh"), ("ac_feedback_rounds", "count"),
                          ("milp_time_s", "s"), ("runtime_s", "s"),
                          ("curtailment_mwh", "MWh"), ("emissions_t", "t"),
                          ("completion_pct", "%"), ("ac_insecure", "count")):
            facts.add(fnum(row[col]), unit)
    for case in ("IEEE14-base", "IEEE14-stress", "IEEE39-base", "IEEE39-stress"):
        try:
            m1 = t3_lookup[(case, "M1_fixed_task")]
            m3 = t3_lookup[(case, "M3_no_ac_fb")]
            m4 = t3_lookup[(case, "M4_linked")]
        except KeyError:
            continue
        facts.add(fnum(m4["completion_pct"]) - fnum(m3["completion_pct"]), "pp")
        facts.add(fnum(m4["completion_pct"]) - fnum(m1["completion_pct"]), "pp")

    # ---- raw experiment summaries (for derived ratios and extra values)
    base = rows_by_mode(OUT / "exp1_main" / "base")
    stress = rows_by_mode(OUT / "exp1_main" / "stress")
    exp4_base = rows_by_mode(OUT / "exp4_ieee39" / "base")
    exp4_stress = rows_by_mode(OUT / "exp4_ieee39" / "stress")
    for rows in (base, stress, exp4_base, exp4_stress):
        for row in rows.values():
            for col, unit in (("curtailment_mwh", "MWh"), ("emissions_t", "t"),
                              ("total_cost_cny", "CNY"),
                              ("batch_completion_rate", "fraction"),
                              ("fallback_count", "count"),
                              ("ac_final_insecure_slots", "count"),
                              ("dc_green_matching_rate", "fraction")):
                facts.add(fnum(row[col]), unit)

    def rel(a, b):
        return 100.0 * (a / b - 1.0) if b else float("nan")

    # exp1 regular/congested day derived percentages used in the text
    for rows in (base, stress):
        m1, m4 = rows["M1_fixed_task"], rows["M4_linked"]
        facts.add(rel(fnum(m4["emissions_t"]), fnum(m1["emissions_t"])), "%")
        facts.add(rel(fnum(m4["curtailment_mwh"]), fnum(m1["curtailment_mwh"])), "%")
        facts.add(rel(fnum(m4["total_cost_cny"]), fnum(m1["total_cost_cny"])), "%")
        facts.add(fnum(m4["emissions_t"]) - fnum(m1["emissions_t"]), "t")
        facts.add(fnum(m4["curtailment_mwh"]) - fnum(m1["curtailment_mwh"]), "MWh")
        facts.add(fnum(m4["total_cost_cny"]) - fnum(m1["total_cost_cny"]), "CNY")
        facts.add(abs(fnum(m4["total_cost_cny"]) - fnum(m1["total_cost_cny"])), "CNY")
    facts.add(rel(fnum(base["M2_no_carbon"]["emissions_t"]),
                  fnum(base["M4_linked"]["emissions_t"])), "%")

    # exp3 derived comparisons
    exp3 = {}
    for row in read_csv(OUT / "exp3_risk_50d" / "summary.csv"):
        exp3.setdefault(row["mode"], []).append(row)
    import numpy as np
    stats = {}
    for mode, rows in exp3.items():
        vals = np.array([fnum(r["emissions_t"]) for r in rows])
        stats[mode] = {"mean": float(vals.mean()),
                       "cvar95": float(np.sort(vals)[int(math.floor(0.95 * (len(vals) - 1))):].mean())}
    facts.add(rel(stats["M2_no_carbon"]["mean"], stats["M4_linked"]["mean"]), "%")
    facts.add(rel(stats["M2_no_carbon"]["cvar95"], stats["M4_linked"]["cvar95"]), "%")
    facts.add(rel(stats["M5_risk_aware"]["mean"], stats["M4_linked"]["mean"]), "%")
    facts.add(rel(stats["M5_risk_aware"]["cvar95"], stats["M4_linked"]["cvar95"]), "%")
    facts.add(abs(rel(stats["M5_risk_aware"]["mean"], stats["M4_linked"]["mean"])), "%")
    # cost difference M5 vs M4 (CNY)
    m4cost = np.mean([fnum(r["total_cost_cny"]) for r in exp3["M4_linked"]])
    m5cost = np.mean([fnum(r["total_cost_cny"]) for r in exp3["M5_risk_aware"]])
    facts.add(m4cost, "CNY")
    facts.add(m5cost, "CNY")
    facts.add(abs(rel(m5cost, m4cost)), "%")

    # exp4 derived comparisons
    mb1, mb3, mb4 = (exp4_base["M1_fixed_task"], exp4_base["M3_no_ac_fb"],
                     exp4_base["M4_linked"])
    ms1, ms3, ms4 = (exp4_stress["M1_fixed_task"], exp4_stress["M3_no_ac_fb"],
                     exp4_stress["M4_linked"])
    for m4, m3, m1 in ((mb4, mb3, mb1), (ms4, ms3, ms1)):
        facts.add(rel(fnum(m4["emissions_t"]), fnum(m3["emissions_t"])), "%")
        facts.add(rel(fnum(m4["curtailment_mwh"]), fnum(m3["curtailment_mwh"])), "%")
        facts.add(rel(fnum(m4["emissions_t"]), fnum(m1["emissions_t"])), "%")
        facts.add(rel(fnum(m4["curtailment_mwh"]), fnum(m1["curtailment_mwh"])), "%")
        facts.add(rel(fnum(m4["total_cost_cny"]), fnum(m1["total_cost_cny"])), "%")
        facts.add(100.0 * (fnum(m4["batch_completion_rate"])
                           - fnum(m3["batch_completion_rate"])), "pp")
        facts.add(100.0 * (fnum(m4["batch_completion_rate"])
                           - fnum(m1["batch_completion_rate"])), "pp")
        facts.add(fnum(m4["curtailment_mwh"]) - fnum(m3["curtailment_mwh"]), "MWh")
        facts.add(fnum(m4["curtailment_mwh"]) - fnum(m1["curtailment_mwh"]), "MWh")
    facts.add(rel(fnum(ms3["curtailment_mwh"]), fnum(ms4["curtailment_mwh"])), "%")

    # exp2 derived: corridor x0.6 M4 vs M1 reductions, delay range spread
    exp2 = {}
    for row in read_csv(OUT / "exp2_sensitivity" / "summary.csv"):
        exp2[row["point"]] = exp2.get(row["point"], {})
        exp2[row["point"]][row["mode"]] = row
    p06 = exp2["04_branch_capacity_x0.6"]
    facts.add(rel(fnum(p06["M4_linked"]["curtailment_mwh"]),
                  fnum(p06["M1_fixed_task"]["curtailment_mwh"])), "%")
    facts.add(rel(fnum(p06["M4_linked"]["emissions_t"]),
                  fnum(p06["M1_fixed_task"]["emissions_t"])), "%")
    for point, modes in exp2.items():
        for mode, row in modes.items():
            for col, unit in (("curtailment_mwh", "MWh"),
                              ("emissions_t", "t"), ("total_cost_cny", "CNY"),
                              ("batch_completion_rate", "fraction")):
                facts.add(fnum(row[col]), unit)
    for price in (0.0, 50.0, 100.0, 150.0, 200.0, 300.0):
        facts.add(price, "CNY/t")
    for delay in (2.0, 4.0, 6.0, 8.0):
        facts.add(delay, "h")
    delays = [p for p in exp2 if "delay_migratable" in p]
    vals = [fnum(exp2[p]["M4_linked"]["emissions_t"]) for p in delays]
    if vals:
        facts.add(max(vals), "t")
        facts.add(min(vals), "t")
        facts.add(100.0 * (max(vals) - min(vals)) / min(vals), "%")

    # Fig. 1 maximum per-slot migrated energy (task_schedule vs origin site)
    orig = {r["task_id"]: int(r["origin_site"])
            for r in read_csv(OUT / "exp1_main" / "base" / "M4_linked" / "tasks.csv")}
    mig = {}
    for r in read_csv(OUT / "exp1_main" / "base" / "M4_linked" / "task_schedule.csv"):
        if int(r["site"]) != orig.get(r["task_id"]):
            mig[int(r["slot"])] = mig.get(int(r["slot"]), 0.0) + fnum(r["executed_mwh"])
    if mig:
        facts.add(max(mig.values()), "MWh")

    # validation values (exp1 and exp4 validation_checks)
    v1 = json.loads((OUT / "exp1_main" / "base" / "validation_checks.json")
                    .read_text(encoding="utf-8"))
    v4 = json.loads((OUT / "exp4_ieee39" / "base" / "validation_checks.json")
                    .read_text(encoding="utf-8"))
    facts.add(v1["ac_power_flow_vs_matpower"]["max_vm_error"], "pu")
    facts.add(v1["carbon_flow_conservation"]["conservation_rel_error"], "unitless")
    facts.add(v4["ac_power_flow_vs_matpower"]["max_vm_error"], "pu")
    facts.add(v4["carbon_flow_conservation"]["conservation_rel_error"], "unitless")

    # constants used in the method/setup sections
    facts.add(150.0, "CNY/t")
    facts.add(24.0, "slots")
    facts.add(50.0, "days")
    facts.add(30.0, "jobs")
    facts.add(10.0, "iterations")
    facts.add(0.0, "tolerance")
    facts.add(1.05, "pu")
    facts.add(0.65, "factor")
    # row counts asserted in Section 4.6
    counts = [len(base), len(stress), 105, 200, len(exp4_base), len(exp4_stress)]
    facts.add(sum(counts[:2]), "count")
    facts.add(len(base), "count")
    facts.add(105.0, "count")
    facts.add(200.0, "count")
    facts.add(len(exp4_base) + len(exp4_stress), "count")
    return facts.ready()


CLAIM_UNITS = {
    "%": "%", "MWh": "MWh", "tCO2": "t", "t": "t", "CNY": "CNY",
    "CNY/t": "CNY/t", "s": "s", "h": "h", "pp": "pp", "pu": "pu",
    "slots": "slots", "days": "days", "jobs": "jobs",
    "iterations": "iterations", "percentage points": "pp",
    "factor": "factor",
}


def scan_claims(text, facts):
    body = text.split("## References")[0]
    body = body.split("## Appendix")[0]
    pattern = re.compile(
        r"(?<![\w.])(?<![eE][-+])"
        r"([-+]?\d{1,3}(?:,\d{3})*(?:\.\d+)?|[-+]?\d+(?:\.\d+)?)\s*"
        r"(%|MWh|tCO2|CNY/t|CNY|pp|pu|percentage points|slots|days|jobs|iterations|s|h)\b")
    unmatched = []
    checked = 0
    for match in pattern.finditer(body):
        raw, unit = match.group(1), match.group(2)
        unit = CLAIM_UNITS.get(unit, unit)
        value = float(raw.replace(",", ""))
        tol = tol_for(raw)
        checked += 1
        if not facts.has(value, unit, tol):
            context = body[max(0, match.start() - 60):match.end() + 20].replace("\n", " ")
            unmatched.append({"value": raw, "unit": unit, "context": context})
    # scientific notation claims
    sci = re.compile(r"(\d\.\d+[eE][-+]?\d+)\s*(pu)?")
    for match in sci.finditer(body):
        raw = match.group(1)
        value = float(raw)
        mantissa, exponent = re.split("[eE]", raw)
        digits = len(mantissa.split(".")[1]) if "." in mantissa else 0
        sci_tol = 0.5 * (10.0 ** (int(exponent) - digits)) * (1.0 + 1e-9)
        unit = "pu" if match.group(2) else "unitless"
        checked += 1
        if not facts.has(value, unit, sci_tol):
            context = body[max(0, match.start() - 60):match.end() + 10].replace("\n", " ")
            unmatched.append({"value": raw, "unit": unit, "context": context})
    return checked, unmatched


def _num(value):
    return float(str(value).replace(",", "").strip())


def check_tables(text):
    lines = text.splitlines()
    blocks = []
    idx = 0
    while idx < len(lines):
        if lines[idx].startswith("| Case |") or lines[idx].startswith("| Mode |"):
            block = []
            while idx < len(lines) and lines[idx].lstrip().startswith("|"):
                block.append(lines[idx])
                idx += 1
            blocks.append(block)
            continue
        idx += 1
    case_blocks = [b for b in blocks if b[0].startswith("| Case |")]
    mode_blocks = [b for b in blocks if b[0].startswith("| Mode |")]
    t1 = {(r["case"], r["mode_label"]): r for r in read_csv(TABLES / "table1.csv")}
    t2 = {r["mode_label"]: r for r in read_csv(TABLES / "table2.csv")}
    t3 = {(r["case"], r["mode_label"]): r for r in read_csv(TABLES / "table3.csv")}
    t1_cols = ["curtailment_mwh", "curtailment_rate_pct", "emissions_t",
               "emissions_vs_m0_pct", "dc_carbon_t", "green_pct", "cost_cny",
               "cost_vs_m0_pct", "completion_pct", "fallback_count",
               "ac_insecure", "runtime_s"]
    t2_cols = ["emissions_mean", "emissions_median", "emissions_p95",
               "emissions_cvar95", "cost_mean", "cost_median", "cost_p95",
               "cost_cvar95", "curtailment_mean", "curtailment_median",
               "curtailment_p95", "curtailment_cvar95", "completion_mean_pct"]
    t3_cols = ["nbus", "nbranch", "ngen", "n_sites", "n_tasks", "daily_load_mwh",
               "renewable_mwh", "ac_feedback_rounds", "milp_time_s", "runtime_s",
               "curtailment_mwh", "emissions_t", "completion_pct", "ac_insecure"]
    result = {"table1": {"rows": 0, "mismatches": []},
              "table2": {"rows": 0, "mismatches": []},
              "table3": {"rows": 0, "mismatches": []}}

    def numeric_cells(cells):
        return [c.strip() for c in cells
                if re.fullmatch(r"[-+]?\d[\d,]*(?:\.\d+)?", c.strip())]

    def compare(key, block, cols, source, skip_sep_columns):
        entry = result[key]
        for line in block[2:]:
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 4 or set(cells[0]) <= set("-: "):
                continue
            if key == "table2":
                row_key = cells[0]
                numeric = numeric_cells(cells[2:])
                src = source.get(row_key)
            else:
                row_key = (cells[0], cells[1])
                numeric = numeric_cells(cells[skip_sep_columns:])
                src = source.get(row_key)
            if src is None:
                entry["mismatches"].append("unknown row %r" % (row_key,))
                continue
            entry["rows"] += 1
            if key == "table2":
                pairs = []
                for col, cell in zip(t2_cols, numeric):
                    pairs.append((col, cell))
                # completion/ac-day columns after the 13 numeric statistics
                if len(numeric) >= 14:
                    pairs.append(("ac_insecure_days", numeric[13]))
            else:
                pairs = list(zip(cols, numeric))
            for col, cell in pairs:
                if col not in src:
                    continue
                try:
                    claimed = _num(cell)
                    expected_value = fnum(src[col])
                except (TypeError, ValueError):
                    continue
                if abs(claimed - expected_value) > tol_for(cell):
                    entry["mismatches"].append(
                        "%s %s: %s vs %s" % (row_key, col, cell, src[col]))

    if case_blocks:
        compare("table1", case_blocks[0], t1_cols, t1, 2)
    if len(case_blocks) > 1:
        compare("table3", case_blocks[1], t3_cols, t3, 2)
    if mode_blocks:
        compare("table2", mode_blocks[0], t2_cols, t2, 0)
    return result


def main():
    text = MD.read_text(encoding="utf-8")
    facts = build_facts()
    checked, unmatched = scan_claims(text, facts)
    abstract_checked, abstract_unmatched = (0, [])
    if MD_ABS.exists():
        abstract_checked, abstract_unmatched = scan_claims(
            MD_ABS.read_text(encoding="utf-8"), facts)
    table_checks = check_tables(text)
    table_mismatches = [m for t in table_checks.values() for m in t["mismatches"]]

    lowered = text.lower()
    blacklist_hits = [item for item in LEGACY if item.lower() in lowered]
    before_limits = text.split("### 5.3 Limitations")[0]
    heat_claims = re.findall(r"\bheat\b[^.\n]*", before_limits, flags=re.I)
    old_title = re.findall(r"Risk-Constrained|Electricity–Computing–Heat–Carbon",
                           text)
    refs = {key: bool(re.search(r"\b%s\s+%d\b" % (key, i), text))
            for key, rng in (("Fig.", 5), ("Table", 3)) for i in range(1, rng + 1)}

    report = {
        "manuscript": str(MD.relative_to(ROOT)),
        "sources": [
            "results/paper_final/exp1_main",
            "results/paper_final/exp2_sensitivity",
            "results/paper_final/exp3_risk_50d",
            "results/paper_final/exp4_ieee39",
            "results/paper_final/tables_en",
        ],
        "n_claims_checked": checked,
        "n_unmatched": len(unmatched),
        "unmatched": unmatched[:50],
        "abstract_claims_checked": abstract_checked,
        "abstract_unmatched": abstract_unmatched[:30],
        "tables": table_checks,
        "table_mismatches": table_mismatches,
        "legacy_hits": blacklist_hits,
        "heat_claims": heat_claims,
        "old_title_hits": old_title,
        "figure_table_refs": refs,
        "ok": bool(not unmatched and not abstract_unmatched and not table_mismatches
                   and not blacklist_hits and not heat_claims and not old_title
                   and all(refs.values())),
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                      encoding="utf-8")
    print(json.dumps({"n_claims": checked, "n_unmatched": len(unmatched),
                      "abstract_claims": abstract_checked,
                      "abstract_unmatched": len(abstract_unmatched),
                      "table_mismatches": len(table_mismatches),
                      "legacy_hits": blacklist_hits, "heat_claims": len(heat_claims),
                      "table_rows": {k: v["rows"] for k, v in table_checks.items()},
                      "ok": report["ok"]}, ensure_ascii=False))
    for item in unmatched[:15]:
        print("UNMATCHED", item["value"], item["unit"], "|", item["context"][-70:])
    for item in table_mismatches[:15]:
        print("TABLE", item)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
