# v70_lcc_v2 — 电–算–碳协同联动模型（IEEE 14 节点机制复建，修订版）

本目录是 `v70_lcc` 的独立修订版本（包版本 `v70_lcc_v2`），对应 2026-12-07 验收任务。
与 `v70_lcc` 的主要差异：

1. **固定负荷基准改为满足最终 AC 约束**：保留“数据中心负荷不可调、任务在原站点到达–截止窗内摊平、不迁移、不调度储能”的固定策略；使用与完整联动相同的风光输入、电网安全限值、最终 AC 严格校核与回退规则。回退只允许电网侧动作（发电机电压设定值、支路降额重调度、可再生削减），**不削减算力负荷**；若仍无可行解，记录受限节点/支路、负载率和求解状态到 `benchmark/infeasible_slots.csv`。
2. **统一成本/任务/储能口径**：基准成本 = 发电 + 服务器 + 储能(0) + 迁移(0)；基准不调度储能，SOC 保持初值 0.5；任务完成量按固定策略实际服务量计（不再一律记 100%）。完整联动等方案的成本口径不变。
3. **最终执行结果校核**：每个方案按最终执行出力（含 AC 回退后的机组、电压调整、储能动作；外购电=0）重新计算排放；新增 `constraint_status.csv`，逐方案记录 AC 可行性、碳预算是否超额、SLA 是否达成。
4. **回退后的任务执行**：应急回退削减的批任务电量现在会真实减少当时执行量；若期限内可行则在后续时隙补回，否则到期未完成（压力算例中削减量没有在回退后补回，最终未完成 1.082 MWh）。不再出现“回退削减但任务仍记为完成”的口径不一致；新增逐时 `batch_exec_mwh / batch_deficit_mwh / batch_shed_mwh / batch_plan_da_mwh`，并按任务/时隙输出 `task_schedule.csv`、`da_task_schedule.csv`、`task_rebound_audit.csv`，用于区分提前调度与回退后补做。
5. **版本与验收脚本**：`v70_lcc_v2` 包、`results/v70_lcc_v2` 结果根目录、`run_all.ps1`、报告和 manifest 统一版本号；新增 `acceptance.py`（逐项校核结果文件）与 `analysis.py`（逐时弃电/任务未完成/线路越限/负荷回补）。
6. **交付版本确认**：旧 `v70_lcc` 的 `base_run6`、`stress_run6`（归档）、`stress_run7` 仅作为历史证据保留；v2 交付以 `results/v70_lcc_v2/base_v2` 与 `results/v70_lcc_v2/stress_v2` 为准。旧交付说明中 `stress_run6` 与 `stress_run7` 混用的问题已在新版交付说明中修正。

## 1. 环境与依赖

- Python 3.9.13（`D:\Anaconda\python.exe`）
- gurobipy 10.0.1（Gurobi 10.0.1）
- numpy / scipy / pandas（scipy 的 `linprog` 用于 AC 反馈灵敏度 LP）
- 运行环境为 Windows，路径使用本机绝对/相对路径；无外部服务依赖。

## 2. 运行入口

```powershell
cd "R:\支撑绿电消纳的电-算-碳协同联动机制"
$py = "D:\Anaconda\python.exe"

# 单元测试（21 项）
& $py -m unittest discover -s v70_lcc_v2/tests -v

# 主算例：固定负荷基准 + linked + no_line_feedback + no_carbon_budget
& $py -m v70_lcc_v2.runner --config v70_lcc_v2\configs\base.json `
    --out results\v70_lcc_v2\base_v2 --run-id base_v2

# 受限线路压力算例
& $py -m v70_lcc_v2.runner --config v70_lcc_v2\configs\stress.json --stress `
    --out results\v70_lcc_v2\stress_v2 --run-id stress_v2

# 验收校核（写 acceptance_checks.json，失败返回非 0）
& $py -m v70_lcc_v2.acceptance results\v70_lcc_v2\base_v2 results\v70_lcc_v2\stress_v2

# 逐时权衡/负荷回补分析（写 tradeoff_hourly.csv / tradeoff_analysis.md）
& $py -m v70_lcc_v2.analysis results\v70_lcc_v2\base_v2 results\v70_lcc_v2\stress_v2

# 或一键执行以上全部
.\run_all.ps1
```

## 3. 文件与职责

| 文件 | 职责 |
|---|---|
| `config.py` | 默认配置、`PACKAGE_VERSION="v70_lcc_v2"`、参数来源登记；`RESULTS_ROOT=results/v70_lcc_v2` |
| `network14.py` | MATPOWER case14 网架、Newton–Raphson AC 潮流、与 PYPOWER 的校核 |
| `carbon.py` | 碳排放流、节点碳强度、绿电归属、负荷碳责任 |
| `scenario.py` | 负荷/风光/任务/站点/储能/冰蓄冷场景生成（种子固定） |
| `model.py` | 日前服务器容量 MILP、日内滚动 MILP、常规成本最小 OPF、碳预算与 AC 松弛约束 |
| `ac_feedback.py` | AC 校核、越限灵敏度、反馈上界、统一安全回退 |
| `runner.py` | 唯一运行入口；固定负荷 AC 安全基准、日内滚动、回退、指标、报告与清单 |
| `report.py` | 自动 `report.md`：基准、主结果、约束状态、两组消融、机制明细、复现边界 |
| `acceptance.py` | 验收校核：按持久化逐时/逐任务表重算弃电、排放、成本、AC、碳预算、SLA |
| `analysis.py` | 逐时弃电/任务未完成/线路越限/后续负荷回补分析；按任务 ID 与时隙比较日前计划与实际执行，区分“提前调度”和“回退后补做” |
| `rebuild_report.py` | 从已有结果目录重建 `report.md`（不重新求解） |
| `tests/` | 21 个单元测试（AC 潮流、CEF、场景、MILP、反馈/回退、固定负荷 AC 安全基准） |
| `configs/base.json`、`configs/stress.json` | 主算例与压力算例配置 |

## 4. 模型要点

- **日前**：MILP 联合优化服务器容量整数变量、批任务站点/时段分配、可迁移任务、带宽、电池/蓄冰、风光消纳与碳预算；节点碳信号迭代更新。
- **日内**：滚动时隙重优化剩余任务与储能，接收 AC 校核反馈（站点负荷上限、支路降额因子、新能源上限），预算按剩余量滚动扣减。
- **AC 反馈**：AC 潮流校核 → 越限支路/母线灵敏度 → 线性规划给出负荷/新能源调整量 → 回送 MILP；最多 4 轮。
- **统一回退**：反馈不收敛时按固定顺序使用电压设定值、电池/蓄冰、批任务、交互负荷、可再生削减、成本最小 OPF 重调度；最终再做零容差 AC 调整；批任务被削减的电量会延后执行（期限内）或到期未完成。
- **固定负荷基准**：任务在原站点按窗口摊平、不迁移、不调度储能；只允许电网侧安全回退；最终 AC 严格可行（若不可行则记录受限元件与状态）。

## 5. 输出文件

`results/v70_lcc_v2/<run_id>/` 下：

- `manifest.json`：包版本、run_id、命令、种子、Gurobi 版本、运行时间、输出清单
- `config_used.json`、`scenario_metadata.json`、`parameter_registry.csv`
- `validation_checks.json`：AC 潮流 vs PYPOWER、CEF 守恒
- `benchmark/`：`metrics.json`、`slots.csv`、`dispatch.csv`、`ac_checks.csv`、`tasks.csv`、`infeasible_slots.csv`
- `linked/`、`no_carbon_budget/`、`no_line_feedback/`：`metrics.json`、`da_plan.json`、`slots.csv`、`dispatch.csv`、`tasks.csv`、`ac_checks.csv`、`nodal_ci.csv`、`iterations.csv`、`task_schedule.csv`（实际任务执行）、`da_task_schedule.csv`（日前任务计划）
- `summary.csv`、`constraint_status.csv`、`comparison_line_feedback.csv`、`comparison_carbon_budget.csv`
- `logs/run.log`（编排/逐时隙/回退/AC 校核）与 `logs/gurobi.log`（求解器原始日志）
- `report.md`、`acceptance_checks.json`（验收后）、`tradeoff_hourly.csv`、`task_rebound_audit.csv`、`tradeoff_analysis.md`（分析后）

## 6. 绿电匹配率与碳责任口径

- **DC 绿电匹配率** = 数据中心负荷对应的绿电归属电量 / 数据中心总用电量；绿电归属采用 `carbon.green_attribute_flow` 的按比例共享（绿电沿支路注入、按负荷份额归属），数据来自场景 `renewables` 的逐时可用出力与实际消纳出力，以及 AC 潮流/CEF 计算得到的负荷份额。逐时值在 `slots.csv` 的 `green_matching`，汇总在 `metrics.json` 的 `dc_green_matching_rate`。
- **DC 网购电碳责任** = 数据中心负荷按节点碳强度分摊的碳排放（`cef_for_slot` 的 `dc_carbon_t_per_h` 逐时累加），单位 tCO₂；不是数据中心的直接排放。
- **系统排放** = 最终执行出力（含 AC 回退后的机组与电压调整）乘以机组排放因子再乘 dt；外购电=0（单 IEEE14 系统无外部购电）。
- **总成本**：`total_cost_cny` = 发电 + 服务器 + 储能 + 迁移（基准储能/迁移为 0），**不含 SLA 罚金**；`sla_penalty_cny` 单列，`total_cost_incl_sla_cny` = 总成本 + SLA 罚金。
- **SLA** = 全部批任务按期完成、无期末未完成电量、无交互负荷削减；SLA 罚金按未完成/削减电量乘以统一单价。压力算例 linked 的系统运行成本增量为 +1.19%（不含 SLA），计入 6,276.97 元罚金后为 +5.84%。

## 7. 复现边界

- Liu 原文闭源（无正文/补充材料），Song 无参数表；本包是机制复建，全部替代输入以 `[SUBSTITUTE]`/`[ASSUMPTION]` 登记，**不声称复现原文数值**。
- 第 96 时隙支路 1 事件、50 场景历史资料未提供，未执行，见 `docs/历史资料到位情况.md`。
- 未建模：日前能量–碳联合市场出清、储能碳足迹、无功优化、N-1、绿证/输电权交易。
