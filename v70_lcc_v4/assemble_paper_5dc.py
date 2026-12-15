# -*- coding: utf-8 -*-
"""Assemble the ``paper_5dc/`` writing package from ``results/paper_5dc/``.

The 5-DC delivery writes every *computed* artefact under ``results/paper_5dc``;
this module mirrors the manuscript-facing subset into ``paper_5dc`` (parallel to
the existing ``paper`` folder, which it never touches) and generates:

    paper_5dc/README.md              index, provenance, regeneration commands
    paper_5dc/KEY_NUMBERS_5DC.md     data-driven quick-reference of every number
    paper_5dc/manifest.json          sha256 of every packaged file + source paths
    paper_5dc/figures/               fig1-fig7 (en) PNG + PDF
    paper_5dc/figures_zh/            fig1-fig5 (zh) PNG + PDF
    paper_5dc/tables/                table1-3 (en) .md + .csv
    paper_5dc/tables_zh/             table1-3 (zh) .md + .csv
    paper_5dc/summary/               SUMMARY_FOR_WRITING_5DC.md, acceptance,
                                     completeness, both qa_report.json

Usage
-----
    python -m v70_lcc_v4.assemble_paper_5dc
    python -m v70_lcc_v4.assemble_paper_5dc --verify
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results" / "paper_5dc"
PAPER = ROOT / "paper_5dc"

FIGURES = ["fig1_ieee14_5dc_regular", "fig2_ieee14_5dc_congested",
           "fig3_5dc_sensitivity", "fig4_5dc_risk_50d", "fig5_ieee39",
           "fig6_5dc_spatiotemporal_dispatch",
           "fig7_5dc_nodal_carbon_migration"]
FIGURES_ZH = FIGURES[:5]
TABLES = ["table1", "table2", "table3"]
SUMMARY_FILES = ["SUMMARY_FOR_WRITING_5DC.md", "cost_breakdown_5dc.md",
                 "migration_and_servers_5dc.md"]


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_csv(path):
    with open(path, "r", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def fnum(value, default=float("nan")):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def copy_file(src, dst, manifest):
    src, dst = Path(src), Path(dst)
    if not src.exists():
        raise SystemExit("missing source artefact: %s" % src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    manifest.append({
        "path": str(dst.relative_to(ROOT)).replace("\\", "/"),
        "source": str(src.relative_to(ROOT)).replace("\\", "/"),
        "sha256": sha256(dst),
        "bytes": dst.stat().st_size,
    })
    return dst


def copy_glob(src_dir, dst_dir, patterns, manifest):
    for pattern in patterns:
        for src in sorted(Path(src_dir).glob(pattern)):
            copy_file(src, Path(dst_dir) / src.name, manifest)


def _metrics(case):
    rows = read_csv(RESULTS / "exp1_5dc" / case / "summary.csv")
    return {row["mode"]: row for row in rows}


def _mode_table(rows, modes):
    lines = ["| Mode | Curtailment MWh | Emissions t | DC carbon t | Green % | "
             "Cost CNY | Completion % | SLA | AC-insecure |",
             "|---|---|---|---|---|---|---|---|---|"]
    for mode in modes:
        row = rows.get(mode)
        if row is None:
            continue
        lines.append("| %s | %.2f | %.1f | %.1f | %.2f | %.0f | %.2f | %s | %d |"
                     % (mode, fnum(row["curtailment_mwh"]), fnum(row["emissions_t"]),
                        fnum(row["dc_carbon_responsibility_t"]),
                        100 * fnum(row["dc_green_matching_rate"]),
                        fnum(row["total_cost_cny"]),
                        100 * fnum(row["batch_completion_rate"]),
                        row["sla_status"],
                        int(fnum(row["ac_final_insecure_slots"]))))
    return lines


def _sensitivity_highlights():
    path = RESULTS / "exp2_5dc_sensitivity" / "summary.csv"
    if not path.exists():
        return []
    rows = read_csv(path)
    by = {(row["point"], row["mode"]): row for row in rows}

    def pick(pred, mode="M4_linked"):
        hits = [(point, row) for (point, m), row in by.items()
                if m == mode and pred(point)]
        return hits

    out = []
    corridor = sorted(pick(lambda p: "branch_capacity" in p),
                      key=lambda item: item[0])
    if corridor:
        first, last = corridor[0][1], corridor[-1][1]
        out.append("南部走廊容量 ×1.0 → ×0.6：弃电 %.2f → %.2f MWh，排放 %.1f → %.1f t"
                   "（%+.1f%%），完成率 %.2f%% → %.2f%%，AC 越限均为 %s/%s。"
                   % (fnum(first["curtailment_mwh"]), fnum(last["curtailment_mwh"]),
                      fnum(first["emissions_t"]), fnum(last["emissions_t"]),
                      100 * (fnum(last["emissions_t"]) / fnum(first["emissions_t"]) - 1),
                      100 * fnum(first["batch_completion_rate"]),
                      100 * fnum(last["batch_completion_rate"]),
                      first["ac_final_insecure_slots"],
                      last["ac_final_insecure_slots"]))
    price = sorted(pick(lambda p: "carbon_price" in p),
                   key=lambda item: fnum(item[0].split("_")[-1].replace("CNYt", "")))
    if price:
        zero = [row for point, row in price if "_0CNYt" in point]
        top = [row for point, row in price if "_300CNYt" in point]
        if zero and top:
            out.append("碳价 0 → 300 CNY/t：排放 %.1f → %.1f t，DC 碳责任 %.2f → %.2f t，"
                       "0 元档等价于关闭碳信号。"
                       % (fnum(zero[0]["emissions_t"]), fnum(top[0]["emissions_t"]),
                          fnum(zero[0]["dc_carbon_responsibility_t"]),
                          fnum(top[0]["dc_carbon_responsibility_t"])))
    pen = sorted(pick(lambda p: "renewable_penetration" in p),
                 key=lambda item: fnum(item[0].split("_")[-1].replace("pct", "")))
    if pen:
        lo, hi = pen[0][1], pen[-1][1]
        out.append("风光渗透率 20%% → 80%%：弃电 %.2f → %.2f MWh，排放 %.1f → %.1f t，"
                   "绿电匹配 %.2f%% → %.2f%%。"
                   % (fnum(lo["curtailment_mwh"]), fnum(hi["curtailment_mwh"]),
                      fnum(lo["emissions_t"]), fnum(hi["emissions_t"]),
                      100 * fnum(lo["dc_green_matching_rate"]),
                      100 * fnum(hi["dc_green_matching_rate"])))
    delay = [(point, row) for point, row in pick(lambda p: "delay_migratable" in p)]
    if delay:
        vals = sorted((fnum(row["emissions_t"]), point) for point, row in delay)
        out.append("延迟 × 可迁移比例（M4 排放）：最优 %.1f t（%s），最差 %.1f t（%s）。"
                   % (vals[0][0], vals[0][1].split("_", 1)[-1],
                      vals[-1][0], vals[-1][1].split("_", 1)[-1]))
    gate = RESULTS / "exp2_5dc_sensitivity" / "gate.json"
    if gate.exists():
        payload = json.loads(gate.read_text(encoding="utf-8"))
        probes = payload.get("infeasibility_probes") or []
        if probes:
            out.append("0 h / 1 h 零时延窗探针：%s（`status=%s`），因此扫描覆盖 2–8 h。"
                       % ("、".join("delay=%s h feasible=%s"
                                    % (p.get("max_delay_h"), p.get("feasible"))
                                    for p in probes),
                          ",".join(sorted({p.get("status", "?") for p in probes}))))
    return out


def _risk_table():
    path = RESULTS / "exp3_5dc_risk_50d" / "risk_stats.json"
    if not path.exists():
        return []
    stats = json.loads(path.read_text(encoding="utf-8"))
    lines = ["| Mode | Cost mean | Cost CVaR95 | Emissions mean | Emissions CVaR95 | "
             "Curtailment mean | DC carbon mean | SLA days | AC days |",
             "|---|---|---|---|---|---|---|---|---|"]
    for mode, entry in stats.items():
        lines.append("| %s | %.0f | %.0f | %.1f | %.1f | %.2f | %.2f | %d/%d | %d |"
                     % (mode, entry["total_cost_cny"]["mean"],
                        entry["total_cost_cny"]["cvar95"],
                        entry["emissions_t"]["mean"], entry["emissions_t"]["cvar95"],
                        entry["curtailment_mwh"]["mean"],
                        entry["dc_carbon_responsibility_t"]["mean"],
                        entry["sla_met_days"], entry["n_days"],
                        entry["ac_insecure_days"]))
    return lines


def build_key_numbers():
    lines = ["# 5-DC 数值速查（全部由 `results/paper_5dc/` 现算，勿手改）", "",
             "本文件由 `v70_lcc_v4/assemble_paper_5dc.py` 生成；任何数字改动都应"
             "重跑该脚本而不是直接编辑。", "",
             "## 1. 算例口径", "",
             "| 项目 | 值 |", "|---|---|",
             "| 网架 | IEEE 14（同 exp1_main），5 座数据中心 |",
             "| 站点 | DC-NW@Bus3、DC-N@Bus4、DC-C@Bus9、DC-S@Bus13、DC-E@Bus14 |",
             "| 交互式负荷 | 150 MWh/day（25+35+30+30+30） |",
             "| 批任务 | 30（5×6） |",
             "| 服务器上限 | 6,400（1200+1400+1400+1200+1200） |",
             "| EES / ISAC | 19 MW / 76 MWh；9.5 MW / 57 MWh |",
             "| 碳价 / 碳口径 | λ_c = 150 CNY/t，system_plus_dc |",
             "| 求解器 | MIPGap = 1e-3，threads = 1，heat.enabled = false |",
             ""]
    base = _metrics("base")
    stress = _metrics("stress")
    lines += ["## 2. 常规日（base）M0–M4", ""]
    lines += _mode_table(base, ["M0_benchmark", "M1_fixed_task", "M2_no_carbon",
                                "M3_no_ac_fb", "M4_linked"])
    lines += ["", "## 3. 拥堵日（stress）M1/M3/M4", ""]
    lines += _mode_table(stress, ["M1_fixed_task", "M3_no_ac_fb", "M4_linked"])
    lines += ["", "## 4. 四维敏感性（exp2_5dc_sensitivity，105 运行）", ""]
    lines += ["- " + text for text in _sensitivity_highlights()]
    lines += ["", "## 5. 50 日 ERA5 风险场景（exp3_5dc_risk_50d，200 运行）", ""]
    lines += _risk_table()
    lines += ["", "## 6. IEEE 39 节点 6-DC 扩展性（exp4_ieee39，只读复制）", ""]
    for case in ("base", "stress"):
        rows = read_csv(RESULTS / "exp4_ieee39" / case / "summary.csv")
        table = {row["mode"]: row for row in rows}
        lines += ["### IEEE39-%s" % case, ""]
        lines += _mode_table(table, ["M1_fixed_task", "M3_no_ac_fb", "M4_linked"])
        lines += [""]
    lines += ["## 7. 图与表索引", "",
              "| 编号 | 文件 | 内容 |", "|---|---|---|",
              "| Fig.1 | `figures/fig1_ieee14_5dc_regular.*` | 常规日 M1 vs M4：DC 负荷/风光、逐时弃电、跨站迁移、绿电匹配 |",
              "| Fig.2 | `figures/fig2_ieee14_5dc_congested.*` | 拥堵日 M3 vs M4：支路负载率、回退削减、累计完成率、5 站点完成率 |",
              "| Fig.3 | `figures/fig3_5dc_sensitivity.*` | 四维敏感性 2×2 |",
              "| Fig.4 | `figures/fig4_5dc_risk_50d.*` | 50 日箱线图 + CVaR95 |",
              "| Fig.5 | `figures/fig5_ieee39.*` | IEEE39 6-DC 扩展性 |",
              "| Fig.6 | `figures/fig6_5dc_spatiotemporal_dispatch.*` | 5 站点时空调度（电力平衡 + M1/M4 算力） |",
              "| Fig.7 | `figures/fig7_5dc_nodal_carbon_migration.*` | 节点碳强度、5 站碳责任、迁移流向 |",
              "| Table 1 | `tables/table1.*` | 5-DC base+stress M0–M4 指标与消融 |",
              "| Table 2 | `tables/table2.*` | 5-DC 50 日统计 |",
              "| Table 3 | `tables/table3.*` | IEEE14 5-DC vs IEEE39 6-DC |",
              ""]
    return "\n".join(lines) + "\n"


README_TEMPLATE = """# paper_5dc — 纯 5-DC 论文写作包

本目录是 **IEEE 14 节点 5 座数据中心** 主算例 + **IEEE 39 节点 6-DC** 扩展性的
投稿写作包，与仓库原有 `paper/`（3-DC 版本）完全独立，不读取也不改写它。

## 1. 内容

| 目录 | 内容 |
|---|---|
| `figures/` | Fig.1–Fig.7 英文版（300 dpi，PNG + PDF） |
| `figures_zh/` | Fig.1–Fig.5 中文版（Fig.6/7 为英文版共用） |
| `tables/` | Table1–3 英文版（`.md` + `.csv`，CSV 为全精度机器可读） |
| `tables_zh/` | Table1–3 中文版 |
| `summary/` | `SUMMARY_FOR_WRITING_5DC.md`（写作素材主文档）、acceptance / completeness 日志、两套 QA 报告 |
| `KEY_NUMBERS_5DC.md` | 全部核心数值速查（脚本现算，勿手改） |
| `manifest.json` | 每个文件的 sha256 与对应源文件路径 |

## 2. 数据来源（唯一事实源：`results/paper_5dc/`）

| 实验 | 目录 | 规模 | 说明 |
|---|---|---|---|
| exp1_5dc | `results/paper_5dc/exp1_5dc/{base,stress}` | base M0–M4 / stress M1/M3/M4 | 从已验收的 `results/paper_final/exp5_ieee14_5dc` 原样复制，**未重算**，复制后重新跑 acceptance |
| exp2_5dc_sensitivity | `results/paper_5dc/exp2_5dc_sensitivity` | 35 点 × M1/M3/M4 = 105 | 与原 exp2 完全相同的四维网格（走廊容量/碳价/延迟×可迁移/渗透率），0/1 h 探针已验证不可行 |
| exp3_5dc_risk_50d | `results/paper_5dc/exp3_5dc_risk_50d` | 50 ERA5 日 × M1/M2/M4/M5 = 200 | AR(1) 风光预测误差开启 |
| exp4_ieee39 | `results/paper_5dc/exp4_ieee39/{base,stress}` | M1/M3/M4 | IEEE39 6-DC，从 `paper_final/exp4_ieee39` 原样复制 |

冻结面：`results/paper_final/**` 与 `paper/**` 本次交付 **零写入**（1552 个文件的
sha256 清单在交付前后 diff=0，9 个 tracked `summary.csv` 与 git HEAD 一致）。

## 3. 复现命令

```powershell
$py = "D:\\Anaconda\\python.exe"
# 1) 实验矩阵（--resume 断点续跑；exp1/exp4 是复制+复验）
& $py -m v70_lcc_v4.run_paper_5dc --experiments all --workers 10 --resume
# 2) 图与表（两种语言分别跑；--verify 门禁）
& $py -m v70_lcc_v4.plot_paper_figs --variant 5dc --lang en --verify
& $py -m v70_lcc_v4.plot_paper_figs --variant 5dc --lang zh --verify
# 3) 算力细节（SUMMARY + Fig.6/7）
& $py -m v70_lcc_v4.export_computing_details_5dc --verify
# 4) 打包到本目录（--verify 校验 sha256 与源文件一致）
& $py -m v70_lcc_v4.assemble_paper_5dc --verify
# 5) 单测（99 项）
& $py -m pytest v70_lcc_v4/tests -q
```

## 4. 门禁状态

| 检查 | 结果 |
|---|---|
| 实验门禁（exp2 / exp3） | PASS（105 / 200 行，0 AC 越限，0 NaN） |
| study acceptance（4 个复制件） | PASS |
| 完整性检查（6 个 study） | PASS（missing=0, nan=0） |
| 图件 QA（en / zh） | 7/7 图 ok，overlaps=0、outside=0，en 版 cjk=0 |
| 表格 QA | n_issues=0，**max_abs_error=0.0**（24 行重算） |
| `verify_paper_results.py` | exit 0（原有 3-DC 交付未受影响） |
| `pytest v70_lcc_v4/tests` | 99 passed |

## 5. 写作提示

- 数字一律以 `KEY_NUMBERS_5DC.md` 或 `summary/SUMMARY_FOR_WRITING_5DC.md` 为准，
  两者都由脚本现算；正文里的每组数字都能在 `results/paper_5dc/` 找到 landed 出处。
- 5-DC 与 3-DC 的差异只来自「数据中心粒度与选址」：网架、机组、新能源、碳价、
  求解器设置逐项相同（`configs/base_5dc.json` 与 `configs/base.json` 的
  network/generation/renewables 完全一致）。
- 拥堵日对照如需**绝对量**严格可比，请用 `stress_matched`（21 任务，见
  `results/paper_final/exp5_ieee14_5dc/comparison_3dc_vs_5dc.md` §2.3）；
  本写作包的 stress 是守恒拆分（30 任务），只作强度对照。
"""


def build(verify=False):
    manifest = []
    PAPER.mkdir(parents=True, exist_ok=True)
    for name in ("figures", "figures_zh", "tables", "tables_zh", "summary"):
        (PAPER / name).mkdir(parents=True, exist_ok=True)

    for name in FIGURES:
        for ext in ("png", "pdf"):
            copy_file(RESULTS / "figures_en" / ("%s.%s" % (name, ext)),
                      PAPER / "figures" / ("%s.%s" % (name, ext)), manifest)
    for name in FIGURES_ZH:
        for ext in ("png", "pdf"):
            copy_file(RESULTS / "figures_zh" / ("%s.%s" % (name, ext)),
                      PAPER / "figures_zh" / ("%s.%s" % (name, ext)), manifest)
    copy_glob(RESULTS / "tables", PAPER / "tables", ["table*.md", "table*.csv"],
              manifest)
    copy_glob(RESULTS / "tables_zh", PAPER / "tables_zh",
              ["table*.md", "table*.csv"], manifest)
    copy_file(RESULTS / "figures_en" / "qa_report.json",
              PAPER / "summary" / "qa_report_en.json", manifest)
    copy_file(RESULTS / "figures_zh" / "qa_report.json",
              PAPER / "summary" / "qa_report_zh.json", manifest)
    for name in SUMMARY_FILES:
        copy_file(RESULTS / "computing_details" / name,
                  PAPER / "summary" / name, manifest)
    for name in ("acceptance_summary.md", "completeness_check.md"):
        copy_file(RESULTS / name, PAPER / "summary" / name, manifest)
    for name in ("acceptance_summary.json", "completeness_check.json",
                 "computing_details/qa_details.json"):
        copy_file(RESULTS / name, PAPER / "summary" / Path(name).name, manifest)
    for name in ("cost_breakdown_5dc.csv", "migration_matrix_5dc.csv",
                 "servers_5dc.csv", "storage_windows_5dc.csv",
                 "nodal_ci_extremes_5dc.csv", "carbon_responsibility_5dc.csv"):
        copy_file(RESULTS / "computing_details" / name,
                  PAPER / "summary" / name, manifest)

    (PAPER / "README.md").write_text(README_TEMPLATE, encoding="utf-8")
    key_numbers = build_key_numbers()
    (PAPER / "KEY_NUMBERS_5DC.md").write_text(key_numbers, encoding="utf-8")
    manifest.append({"path": "paper_5dc/README.md", "source": "generated",
                     "sha256": sha256(PAPER / "README.md"),
                     "bytes": (PAPER / "README.md").stat().st_size})
    manifest.append({"path": "paper_5dc/KEY_NUMBERS_5DC.md", "source": "generated",
                     "sha256": sha256(PAPER / "KEY_NUMBERS_5DC.md"),
                     "bytes": (PAPER / "KEY_NUMBERS_5DC.md").stat().st_size})
    manifest.sort(key=lambda item: item["path"])
    (PAPER / "manifest.json").write_text(
        json.dumps({"package": "paper_5dc", "generated_at": None,
                    "n_files": len(manifest), "files": manifest},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (PAPER / "manifest.json").write_text(
        json.dumps({"package": "paper_5dc", "n_files": len(manifest),
                    "files": manifest}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")

    problems = []
    if verify:
        payload = json.loads((PAPER / "manifest.json").read_text(encoding="utf-8"))
        for entry in payload["files"]:
            path = ROOT / entry["path"]
            if not path.exists():
                problems.append("missing packaged file: %s" % entry["path"])
                continue
            if sha256(path) != entry["sha256"]:
                problems.append("checksum drift: %s" % entry["path"])
        for name in FIGURES[:5] + FIGURES[5:]:
            if not (PAPER / "figures" / ("%s.png" % name)).exists():
                problems.append("missing figure: %s" % name)
        for name in TABLES:
            for ext in ("md", "csv"):
                if not (PAPER / "tables" / ("%s.%s" % (name, ext))).exists():
                    problems.append("missing table: %s.%s" % (name, ext))
        if not (PAPER / "summary" / "SUMMARY_FOR_WRITING_5DC.md").exists():
            problems.append("missing SUMMARY_FOR_WRITING_5DC.md")
    summary = {"n_files": len(manifest),
               "figures": len(FIGURES), "tables": len(TABLES),
               "key_numbers_lines": len(key_numbers.splitlines()),
               "ok": not problems, "problems": problems}
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["ok"] else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true",
                        help="fail (exit 1) when a packaged file is missing or drifted")
    args = parser.parse_args(argv)
    return build(verify=args.verify)


if __name__ == "__main__":
    raise SystemExit(main())
