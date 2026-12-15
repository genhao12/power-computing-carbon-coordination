# paper_5dc — 纯 5-DC 论文写作包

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
$py = "D:\Anaconda\python.exe"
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
