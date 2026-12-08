# v70_lcc_v3 公开数据驱动算例报告

生成时间：2026-12-07（自动汇总）

## 0. 结论

所有验收项通过；以下为完整公开数据实验汇总。

## 1. 数据来源与替代

- Alibaba cluster-trace-gpu-v2020 官方七表：已下载、SHA256 校验、解压。
- Liu Renewable Energy 2025 补充材料 mmc1.docx：Fig. A1/A2 已取得；A2 首轮数字化。
- ERA5：CDS 无凭证；当前使用 Open-Meteo archive（ERA5/ERA5-Land reanalysis），不是 CDS 原始 NetCDF。
- A2 的 IDC 1–5 辐照度曲线仍为共享形状近似，不能视为精确复现。
- Batch D 的 compute 工况是任务电量偏差代理；v3 尚未分离任务预测值与执行值，因此不能等同于严格的双侧预测误差实验。

## 2. 批次状态

| 批次 | 行数 | 说明 |
|---|---:|---|
| A | 8 | 目标 8；完成 |
| B | 200 | 目标 200；完成 |
| C | 30 | 目标 30；完成 |
| D | 160 | 目标 160；完成 |
| E | 12 | 目标 12；完成 |

## 3. Batch A 接口验证

| scenario | arm | curtailment_mwh | emissions_t | batch_completion_rate | ac_feasible |
|---|---|---|---|---|---|
| a2_interface | fixed_task_same_objective | 258.7642 | 1562.1929 | 1 | True |
| a2_interface | no_line_feedback | 497.1527 | 3007.999 | 0.7022 | True |
| a2_interface | linked | 290.5923 | 1565.5049 | 1 | True |
| a2_interface | no_carbon_budget | 270.1359 | 1611.4175 | 1 | True |
| v2_curve_interface | fixed_task_same_objective | 8.5669 | 1446.726 | 1 | True |
| v2_curve_interface | no_line_feedback | 199.277 | 1602.5023 | 1 | True |
| v2_curve_interface | linked | 8.5508 | 1370.2486 | 1 | True |
| v2_curve_interface | no_carbon_budget | 8.4252 | 1310.1673 | 1 | True |

## 4. 各批按策略均值

### A
| arm | runs | curtailment_mwh | emissions_t | total_cost_cny | batch_completion_rate | fallback_count | ac_pass_rate |
|---|---|---|---|---|---|---|---|
| fixed_task_same_objective | 2 | 133.6655 | 1504.4594 | 169915.4109 | 1 | 0 | 1 |
| linked | 2 | 149.5715 | 1467.8768 | 167753.7784 | 1 | 0 | 1 |
| no_carbon_budget | 2 | 139.2806 | 1460.7924 | 164945.5419 | 1 | 0 | 1 |
| no_line_feedback | 2 | 348.2148 | 2305.2506 | 162242.7446 | 0.8511 | 16 | 1 |

### B
| arm | runs | curtailment_mwh | emissions_t | total_cost_cny | batch_completion_rate | fallback_count | ac_pass_rate |
|---|---|---|---|---|---|---|---|
| fixed_task_same_objective | 50 | 57.6015 | 2300.8461 | 215271.5132 | 1 | 0 | 1 |
| linked | 50 | 61.4624 | 2268.3283 | 213586.8189 | 1 | 0 | 1 |
| no_carbon_budget | 50 | 153.0004 | 3196.522 | 200908.4891 | 0.8213 | 16.44 | 1 |
| no_line_feedback | 50 | 61.4624 | 2268.3283 | 213586.8189 | 1 | 0 | 1 |

### C
| arm | runs | curtailment_mwh | emissions_t | total_cost_cny | batch_completion_rate | fallback_count | ac_pass_rate |
|---|---|---|---|---|---|---|---|
| fixed_task_same_objective | 10 | 141.2576 | 2035.0274 | 205311.227 | 1 | 0 | 1 |
| linked | 10 | 155.7461 | 2025.6756 | 203764.6708 | 1 | 0 | 1 |
| no_line_feedback | 10 | 315.7307 | 3202.3894 | 191518.9802 | 0.8021 | 16.4 | 1 |

### D
| arm | runs | curtailment_mwh | emissions_t | total_cost_cny | batch_completion_rate | fallback_count | ac_pass_rate |
|---|---|---|---|---|---|---|---|
| fixed_task_same_objective | 40 | 23.1893 | 2361.6839 | 215301.1652 | 1 | 0 | 1 |
| linked | 40 | 24.1269 | 2304.7022 | 214285.6556 | 1 | 0 | 1 |
| no_carbon_budget | 40 | 24.0129 | 2308.1448 | 212963.6084 | 1 | 0 | 1 |
| no_line_feedback | 40 | 109.5294 | 3081.023 | 205657.6614 | 0.8028 | 16.6 | 1 |

### E
| wait_h | budget_reduction | failed | curtailment_mwh | emissions_t | batch_completion_rate | carbon_cap_status |
|---|---|---|---|---|---|---|
| 0 | 0 | True | nan | nan | nan | nan |
| 0 | 0.03 | True | nan | nan | nan | nan |
| 0 | 0.06 | True | nan | nan | nan | nan |
| 1 | 0 | False | 267.1433 | 1619.6296 | 1 | within |
| 1 | 0.03 | False | 291.1434 | 1575.4719 | 1 | over |
| 1 | 0.06 | False | 285.6805 | 1563.6839 | 1 | over |
| 2 | 0 | False | 246.7996 | 1605.5957 | 1 | within |
| 2 | 0.03 | False | 268.4143 | 1560.5558 | 1 | over |
| 2 | 0.06 | False | 283.2086 | 1555.3209 | 1 | over |
| 4 | 0 | False | 268.7391 | 1610.1651 | 1 | over |
| 4 | 0.03 | False | 290.3936 | 1567.9857 | 1 | over |
| 4 | 0.06 | False | 296.7865 | 1567.5089 | 1 | over |

## 5. 关键发现

- Batch B 中 linked 相对 no_carbon_budget 的弃电配对中位差为 -87.11 MWh，50/50 个日期均更低；但 no_carbon_budget 的任务完成率均值仅 0.8213，说明“无碳预算”并不是无条件更好。
- 线路反馈关闭在 A2/C/D 中造成明显退化：A2 任务完成率 70.2%，C 批弃电约为 linked 的 3.4 倍，D 批完成率 0.8028；Batch B 的 ERA5 日期未触发越限，故 linked 与 no_line 相同。
- Batch E 的 0 h 等待三组均 DA infeasible（单时隙任务超站点容量）；1–2 h 可行，但 3%/6% 预算削减多次超排；4 h 即使 0% 削减也超排。
- 固定任务同目标臂在 B 批排放均值 2300.85 t，高于 linked 的 2268.33 t；固定任务并不自动更低碳。

## 6. 配对差值（Batch B）

| left | right | metric | n | median | mean | wins | losses |
|---|---|---|---|---|---|---|---|
| linked | no_carbon_budget | curtailment_mwh | 50 | -87.1073 | -91.538 | 50 | 0 |
| fixed_task_same_objective | linked | curtailment_mwh | 50 | -0.1136 | -3.8609 | 37 | 13 |
| no_line_feedback | linked | curtailment_mwh | 50 | 0 | 0 | 0 | 0 |

## 7. 关键真实工况

- Batch E 零等待（0 h）三组均 DA infeasible：单时隙任务超出站点容量，保留为边界结果。
- 固定任务/紧碳预算下多次出现 `carbon_cap_status=over`，报告不剔除。
- 单日无线路越限时 linked 与 no_line_feedback 指标相同，符合反馈只在越限时生效的设计。

## 8. 验收

```json
{
  "passed": true,
  "checks": [
    {
      "id": "data_manifest",
      "passed": true,
      "evidence": "data_processed\\data_manifest.csv"
    },
    {
      "id": "alibaba_v2020_tables",
      "passed": true,
      "evidence": "9 ALI rows in data_manifest"
    },
    {
      "id": "liu_a2_supplementary",
      "passed": true,
      "evidence": "LIU_RE_A2_SUPPLEMENTARY row"
    },
    {
      "id": "unit_tests",
      "passed": true,
      "evidence": [
        "Ran 24 tests in 3.744s",
        "",
        "OK"
      ]
    },
    {
      "id": "batch_A_rows",
      "status": "passed",
      "passed": true,
      "evidence": "8 summary rows"
    },
    {
      "id": "batch_B_rows",
      "status": "passed",
      "passed": true,
      "evidence": "200 summary rows; 50 date dirs"
    },
    {
      "id": "batch_C_rows",
      "status": "passed",
      "passed": true,
      "evidence": "30 summary rows"
    },
    {
      "id": "batch_D_rows",
      "status": "passed",
      "passed": true,
      "evidence": "160 summary rows"
    },
    {
      "id": "batch_E_rows",
      "status": "passed",
      "passed": true,
      "evidence": "12 summary rows"
    },
    {
      "id": "doc_公开数据驱动算例实施计划.md",
      "passed": true,
      "evidence": "docs_v3\\公开数据驱动算例实施计划.md"
    },
    {
      "id": "doc_实施进展_20261207.md",
      "passed": true,
      "evidence": "docs_v3\\实施进展_20261207.md"
    },
    {
      "id": "doc_report_v3.md",
      "passed": true,
      "evidence": "docs_v3\\report_v3.md"
    }
  ]
}
```
