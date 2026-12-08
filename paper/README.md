# Paper Package

Manuscript: **Risk-Constrained Electricity–Computing–Heat–Carbon Co-Scheduling for Data Centers: A Public-Data IEEE 14-Bus Study**

## Files

| Path | Content |
|---|---|
| `manuscript_zh.md` | 中文全文（Markdown 源） |
| `manuscript_zh.docx` | 中文投稿稿（Word） |
| `pdf/manuscript_zh.pdf` | 中文投稿稿（PDF 预览） |
| `manuscript_en.md` | 英文全文（Markdown 源） |
| `manuscript_en.docx` | 英文投稿稿（Word） |
| `pdf/manuscript_en.pdf` | 英文投稿稿（PDF 预览） |
| `manuscript_en_abstract.md` | 英文标题、摘要、关键词、Highlights |
| `cover_letter.md` | Cover letter |
| `highlights.md` | 中英文 Highlights |
| `submission_checklist.md` | 投稿前检查清单与审稿人问题应对 |
| `figures/` | 8 张 300 dpi 主图（另含 2 张 DRO 诊断图） |
| `tables/` | 主表与附录表（CSV + Markdown），含 `table_b_decomposition.*`（表 4/5 数据源） |
| `analysis.py` | 统计、配对检验与图表生成脚本 |
| `build_docx.py` | Word 构建脚本 |
| `../acceptance/v70_lcc_v3_public_data_acceptance.zip` | 代码、数据清单、A–E 批结果、日志、验收 |

## Target-journal adaptation

The manuscript is written in Chinese with an English abstract and cover letter. For an international journal, translate the main text and adapt the reference style; all figures, tables and numerical results can be reused. For a Chinese journal, apply the target template (reference style, figure/table placement, line numbers, author affiliations).

## Key numerical results

- Batch B, 50 paired days: full linkage vs no-budget — curtailment median −87.11 MWh (95% CI −105.23 to −70.39), emissions median −741.79 tCO₂ (−1058.11 to −373.60), 50/50 wins; cost median +7,822 CNY.
- No-budget: lower cost but task completion 82.13%, 16.44 fallbacks/day.
- Line feedback: A2 completion 70.2% → 100%; C batch curtailment 315.73 → 155.75 MWh; D batch completion 80.3% → 100%.
- Fixed task: emissions 2300.85 tCO₂ vs linked 2268.33 tCO₂; not automatically lower-carbon.
- E batch: 0 h infeasible; 1–2 h feasible but 3%/6% budget often over cap; 4 h over cap even at 0%.

## Disclosure

ERA5 was retrieved via Open-Meteo archive (ERA5/ERA5-Land), not raw CDS NetCDF. The five IDC irradiance curves in Liu A2 overlap in the source figure and are approximated by a shared shape; A2 is used for interface validation, not the main quantitative claim. Batch D's compute case is a task-energy deviation proxy, not a strict forecast/realized separation. These limitations are stated in the manuscript and checklist.
