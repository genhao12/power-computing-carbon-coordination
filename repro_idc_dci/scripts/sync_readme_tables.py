"""Rewrite the two result tables of README.md from results/tables/comparison.csv."""
import pathlib

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
c = pd.read_csv(ROOT / "results" / "tables" / "comparison.csv")
readme = ROOT / "README.md"
s = readme.read_text(encoding="utf-8")

head6 = ("## 复现结果：表 6（运行成本，元）\n\n"
         "| Case | 复现 运行成本 | 论文 | 相对偏差 | 其中 购电 | 维护 | 启停 | 碳交易 |\n"
         "|---:|---:|---:|---:|---:|---:|---:|---:|\n")
body6 = "\n".join(
    "| %d | %.2f | %.2f | %+.2f %% | %.2f | %.2f | %.2f | %.2f |" % (
        r["case"], r["cost_repro"], r["cost_paper"], r["cost_err"],
        r["purch_repro"], r["main_repro"], r["ss_repro"], r["carb_repro"])
    for _, r in c.iterrows())

note = ("> 表 6 的分项口径经反推确认：**运行成本 = 购电 + 维护 + 启停 + 碳交易**，\n"
        "> 且碳交易 = 150 元/t × 碳排放责任。该恒等式在论文 8 行数据上逐行成立（见\n"
        "> `docs/03_unit_reconciliation.md`），本复现沿用同一口径。\n\n")

head7 = ("## 复现结果：表 7（弃电率 / 碳排放责任 / 互补性）\n\n"
         "| Case | 弃电率 全口径 % | 弃电率 仅外网 % | 论文 % | 碳排放责任 tCO₂ | 论文 | 互补性 | 论文 |\n"
         "|---:|---:|---:|---:|---:|---:|---:|---:|\n")
body7 = "\n".join(
    "| %d | %.3f | %.3f | %.3f | %.3f | %.3f | %.4f | %.3f |" % (
        r["case"], r["curt_repro"], r["curt_grid_repro"], r["curt_paper"],
        r["resp_repro"], r["resp_paper"], r["comp_repro"], r["comp_paper"])
    for _, r in c.iterrows())

i = s.index("## 复现结果：表 6")
j = s.index("## 相对论文的实质性发现")
new = (head6 + body6 + "\n\n" + note + head7 + body7 + "\n\n---\n\n")
s = s[:i] + new + s[j:]
readme.write_text(s, encoding="utf-8")
print("README tables regenerated")
