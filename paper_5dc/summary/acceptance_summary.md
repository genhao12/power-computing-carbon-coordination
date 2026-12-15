# 5-DC 独立实验矩阵验收汇总

生成时间：2026-12-10 18:56:20

## 1. study 级 acceptance

| study | acceptance | 来源 |
|---|---|---|
| `exp1_5dc/base` | PASS | acceptance_checks.json |
| `exp1_5dc/stress` | PASS | acceptance_checks.json |
| `exp4_ieee39/base` | PASS | acceptance_checks.json |
| `exp4_ieee39/stress` | PASS | acceptance_checks.json |

## 2. 扫描/风险门禁

| 实验 | n_rows | 门禁 | errors |
|---|---|---|---|
| `exp2_5dc_sensitivity` | 105 | PASS | 0 |
| `exp3_5dc_risk_50d` | 200 | PASS | 0 |

## 3. 完整性

| study | 期望 run | 实际行 | 缺失 | AC 越限合计 | NaN 单元 |
|---|---|---|---|---|---|
| `exp1_5dc/base` | 5 | 5 | 0 | 0 | 0 |
| `exp1_5dc/stress` | 3 | 3 | 0 | 0 | 0 |
| `exp2_5dc_sensitivity` | 105 | 105 | 0 | 0 | 0 |
| `exp3_5dc_risk_50d` | 200 | 200 | 0 | 0 | 0 |
| `exp4_ieee39/base` | 3 | 3 | 0 | 0 | 0 |
| `exp4_ieee39/stress` | 3 | 3 | 0 | 0 | 0 |

**总体：PASS**
