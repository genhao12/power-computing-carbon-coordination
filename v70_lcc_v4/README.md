# v70_lcc_v4 — 电–算–碳协同联动模型（IEEE 14 节点机制复建，论文版）

本目录是 `v70_lcc` 的独立修订版本（包版本 `v70_lcc_v4`）。与 `v70_lcc` 的主要差异：

0. **M0–M5 论文对照协议**（2026-12 论文重构新增）：`config.MODE_SPECS` 是六组模式的唯一事实来源，`runner.py` 不再硬编码方案行为：
   - `M0_benchmark`：纯成本最小、固定任务、不调度储能、严格 AC 校核（固定负荷基准）；
   - `M1_fixed_task`：与主模型同目标函数、同储能调度、固定任务、开 AC 反馈；
   - `M2_no_carbon`：开算力时空迁移，关动态节点碳信号与碳约束，开 AC 反馈；
   - `M3_no_ac_fb`：开迁移与碳信号，关 AC 灵敏度反馈（仅保留执行期安全回退）；
   - `M4_linked`：完整确定性联动（迁移 + 动态碳信号 + AC 反馈）；
   - `M5_risk_aware`：M4 + `dro_reserve.py` 的 WGAN-guided risk-aware reserve（**不是** full two-stage Wasserstein DRO，统一命名 `risk_aware`）。
   旧方案名（`benchmark`/`linked`/`no_line_feedback`/`no_carbon_budget`/`fixed_task_same_objective`）自动映射到 M0–M5，旧脚本仍可运行。

1. **碳机制显式化**：新增 `carbon_mechanism`（顶层，同时保留 `carbon.mechanism` 镜像）与 `carbon_scope`：
   - `price_driven`（默认）：`lambda_c ×` 碳排放在**目标函数中事前定价**，默认 `lambda_c = 150 CNY/t`（对标 Liu et al. 2026）；`carbon_scope` 决定作用域：
     - `system_plus_dc`（默认）：全网发电排放按 `lambda_c` 计价，同时保留 CEF 节点碳强度对 DC 负荷碳责任的计价与引导；
     - `dc_only`：仅对 DC 消费侧节点碳责任计价（Milestone 1 旧口径，保留用于对比）。
   - `exogenous_cap`：以 `carbon.exogenous_cap_reduction` 相对 **M0 基准排放** 施加硬上限 `(1-r)×E_M0`，日前/日内按剩余预算滚动扣减，碳价为 0。
   - 删除“无预算方案排放 ×97%”的事后标定。

2. **主实验剥离电–算–热支线**：`heat.enabled=false`（`configs/base.json` 强制），热回收/吸收式制冷代码保留在 `model.py`，仅由 `run_heat_case.py` 等附录脚本显式开启（站点级 `heat.enabled` 优先于全局开关）。

3. **运行耗时与收敛统计**：每次运行输出 `runtime_metrics.json`（根目录 + 每个方案目录），含 MILP 耗时、Gurobi 耗时、日前/日内耗时、AC 反馈轮次、求解次数、求解器状态分布、回退次数；`acceptance.py` 会校核该文件覆盖全部模式。

4. **AC 反馈与回退的零容差对齐**：规划期 AC 灵敏度反馈使用与最终交付相同的零容差判据（`ac_feedback.violation_tolerance=0.0`、`max_iterations=10`）；执行期统一安全回退按“电池/蓄冰充电 → 批任务（可延后）→ 交互负荷 → 可再生削减”的顺序最小化削减量。若严格校核仍不可行，如实标记 `failure_fallback_slots` 并计入 `ac_final_insecure_slots`，**绝不以清零数据中心负荷的方式伪造通过**。

5. **固定负荷基准改为满足最终 AC 约束**：保留“数据中心负荷不可调、任务在原站点到达–截止窗内摊平、不迁移、不调度储能”的固定策略；使用与完整联动相同的风光输入、电网安全限值、最终 AC 严格校核与回退规则。回退只允许电网侧动作（发电机电压设定值、支路降额重调度、可再生削减），**不削减算力负荷**；若仍无可行解，记录受限节点/支路、负载率和求解状态到 `benchmark/infeasible_slots.csv`。

6. **统一成本/任务/储能口径**：基准成本 = 发电 + 服务器 + 储能(0) + 迁移(0)；基准不调度储能，SOC 保持初值 0.5；任务完成量按固定策略实际服务量计（不再一律记 100%）。完整联动等方案的成本口径不变。

7. **最终执行结果校核**：每个方案按最终执行出力（含 AC 回退后的机组、电压调整、储能动作；外购电=0）重新计算排放；`constraint_status.csv` 逐方案记录 AC 可行性、碳机制状态、SLA 是否达成。

8. **回退后的任务执行**：应急回退削减的批任务电量会真实减少当时执行量；若期限内可行则在后续时隙补回，否则到期未完成。`batch_executed_mwh` 按任务计划封顶，迁移数据搬运的额外 IT 能耗单列 `migration_overhead_mwh`，避免“执行量超过计划量”的口径不一致。

9. **版本与验收脚本**：`v70_lcc_v4` 包、`results/paper_final` 新实验结果目录、`run_all.ps1`、报告和 manifest 统一版本号；`acceptance.py` 逐项校核结果文件，`analysis.py` 做逐时弃电/任务未完成/线路越限/负荷回补分析。

10. **交付版本确认**：旧 `v70_lcc` 的 `base_run6`、`stress_run6`（归档）、`stress_run7` 仅作为历史证据保留；`results/v70_lcc_v2/` 为冻结的历史基线，新论文实验一律写入 `results/paper_final/`，不覆盖也不混用旧结果。

## 1. 环境与依赖

- Python 3.9.13（`D:\Anaconda\python.exe`）
- gurobipy 10.0.1（Gurobi 10.0.1）
- numpy / scipy / pandas（scipy 的 `linprog` 用于 AC 反馈灵敏度 LP）
- 运行环境为 Windows，路径使用本机绝对/相对路径；无外部服务依赖。

## 2. 运行入口

```powershell
cd "R:\支撑绿电消纳的电-算-碳协同联动机制"
$py = "D:\Anaconda\python.exe"

# 单元测试（24 项原有 + 18 项 M0–M5/碳机制/碳价作用域新增 + 22 项 5-DC 新增 = 67 项）
& $py -m pytest v70_lcc_v4/tests -q

# 主算例：M0–M5 六模式（M0 写入 benchmark/，M1–M5 写入同名目录）
& $py -m v70_lcc_v4.runner --config v70_lcc_v4\configs\base.json `
    --out results\paper_final\m1_smoke --run-id m1_smoke

# 只跑指定模式（旧方案名会自动映射）
& $py -m v70_lcc_v4.runner --config v70_lcc_v4\configs\base.json `
    --modes M0_benchmark,M4_linked,M5_risk_aware `
    --out results\paper_final\smoke_subset --run-id smoke_subset

# 受限线路压力算例
& $py -m v70_lcc_v4.runner --config v70_lcc_v4\configs\stress.json --stress `
    --out results\paper_final\stress_smoke --run-id stress_smoke

# 验收校核（写 acceptance_checks.json，失败返回非 0）
& $py -m v70_lcc_v4.acceptance results\paper_final\m1_smoke
```

## 3. 文件与职责

| 文件 | 职责 |
|---|---|
| `config.py` | 默认配置、`PACKAGE_VERSION="v70_lcc_v4"`、`MODE_SPECS`（M0–M5 唯一事实来源）、碳机制、参数来源登记 |
| `network14.py` | MATPOWER case14 网架、Newton–Raphson AC 潮流、与 PYPOWER 的校核 |
| `network39.py` | MATPOWER case39（IEEE 39 节点 New England）网架 + 同一套 AC/DC 计算核；内嵌 PYPOWER runpf 参考解，`validate_standard_pf` 校验（Vm 误差 < 1e-9 pu） |
| `run_paper_experiments.py` | Milestone-2 批量实验入口：exp1_main / exp2_sensitivity / exp3_risk_50d / exp4_ieee39 / exp5_ieee14_5dc，多进程并行 + 可配置 MIPGap；`--experiments` 与 `--exp` 等价 |
| `plot_paper_figs.py` | Milestone-3 论文图（Fig.1–5，PDF+PNG 300 dpi）与表（Table 1–3，Markdown+CSV），只读取 exp1–exp4，含图表 QA |
| `plot_paper_figs_pro.py` | 英文期刊版 Fig.1–5 重绘（17.5 cm 双栏、Times New Roman（新罗马）8 pt、600 dpi、统一色板、数值标注），复用上面同一份 exp1–exp4 数据与 QA，输出到 `results/paper_final/figures_en/` |
| `verify_paper_results.py` | 结果门禁校验：exp2/exp3 gate、exp1/exp4 acceptance、图表非空与表格 QA（供 `run_all.ps1` 调用） |
| `carbon.py` | 碳排放流、节点碳强度、绿电归属、负荷碳责任 |
| `scenario.py` | 负荷/风光/任务/站点/储能/冰蓄冷场景生成（种子固定）；全局 `heat.enabled` 开关 |
| `model.py` | 日前服务器容量 MILP、日内滚动 MILP、常规成本最小 OPF、`lambda_c × 节点碳强度` 事前碳价项、碳上限与 AC 松弛约束；热回收代码保留 |
| `ac_feedback.py` | AC 校核、越限灵敏度、反馈上界、统一安全回退 |
| `runner.py` | 唯一运行入口；M0–M5 编排、日内滚动、零容差回退、`runtime_metrics.json`、报告与清单 |
| `dro_reserve.py` | M5 的 WGAN-guided risk-aware reserve（每日能量分位数降额）；明确不是 full two-stage Wasserstein DRO |
| `report.py` | 自动 `report.md`：基准、主结果、约束状态、两组消融、机制明细、复现边界 |
| `acceptance.py` | 验收校核：按持久化逐时/逐任务表重算弃电、排放、成本、AC、碳机制、SLA、`runtime_metrics.json` 覆盖 |
| `analysis.py` | 逐时弃电/任务未完成/线路越限/后续负荷回补分析；按任务 ID 与时隙比较日前计划与实际执行，区分“提前调度”和“回退后补做” |
| `rebuild_report.py` | 从已有结果目录重建 `report.md`（不重新求解） |
| `tests/` | 67 个单元测试（AC 潮流、CEF、场景、MILP、反馈/回退、固定负荷 AC 安全基准、M0–M5/碳机制/碳价作用域、IEEE39 扩展、5-DC 配置总量守恒/WAN 矩阵/模型构建） |
| `configs/base.json`、`configs/stress.json` | 主算例与压力算例配置（均强制 `heat.enabled=false`、`carbon.mechanism=price_driven`） |
| `configs/base_5dc.json`、`configs/stress_5dc.json` | IEEE14 五数据中心（DC-NW/DC-N/DC-C/DC-S/DC-E）总量守恒拆分配置；网架、机组、新能源、λ_c、heat 开关与 3-DC 完全一致，仅站点粒度不同；`config.build_5dc_config(stress=False)` 为代码侧入口，并复核 stress 边界与 3-DC 逐项相同 |
| `configs/stress_5dc_matched.json` | 21 任务工作量严格对齐的拥堵对照：除站点级 `task_count`（4/5/4/4/4 = 21）外与 `stress_5dc.json` 逐字段相同（`build_5dc_config(stress=True, matched_stress=True)` / `build_5dc_matched_stress_config()` 会复核任务数与随机流前提）；用于把 3-DC stress 的 21 任务与 5-DC 的 21 任务按绝对量对齐，剥离规模效应 |
| `export_5dc_comparison.py` | 3-DC（exp1_main）vs 5-DC（exp5_ieee14_5dc）对比导出：`comparison_3dc_vs_5dc.csv`、`.md`、300 dpi `fig_5dc_comparison_en.png/.pdf` 与文字重叠/越界 QA（`qa_5dc_figure.json`，要求 overlaps=0、outside=0）；只读两个结果目录，不改动 fig1–fig5/table1–table3 |

## 4. 模型要点

- **日前**：MILP 联合优化服务器容量整数变量、批任务站点/时段分配、可迁移任务、带宽、电池/蓄冰、风光消纳与碳机制（`price_driven` 的 `lambda_c ×` 节点碳强度碳价项，或 `exogenous_cap` 的硬上限）；节点碳信号迭代更新。
- **日内**：滚动时隙重优化剩余任务与储能，接收 AC 校核反馈（站点负荷上限、支路降额因子、新能源上限），碳机制按剩余预算/碳价滚动施加。
- **AC 反馈**：AC 潮流校核 → 越限支路/母线灵敏度 → 线性规划给出负荷/新能源调整量 → 回送 MILP；最多 4 轮。
- **统一回退**：执行期以**零容差严格 AC 判据**触发回退，按固定顺序使用电压设定值、电池/蓄冰、批任务、交互负荷、可再生削减、成本最小 OPF 重调度；最终再做零容差 AC 调整；批任务被削减的电量会延后执行（期限内）或到期未完成。
- **固定负荷基准（M0）**：任务在原站点按窗口摊平、不迁移、不调度储能；只允许电网侧安全回退；最终 AC 严格可行（若不可行则记录受限元件与状态）。

## 5. 输出文件

`results/paper_final/<run_id>/` 下：

- `manifest.json`：包版本、run_id、模式列表、碳机制、`heat.enabled`、命令、种子、Gurobi 版本、运行时间、输出清单
- `config_used.json`、`scenario_metadata.json`、`parameter_registry.csv`
- `validation_checks.json`：AC 潮流 vs PYPOWER、CEF 守恒
- `runtime_metrics.json`：全模式 MILP 耗时、Gurobi 耗时、日前/日内耗时、AC 反馈轮次、求解次数、求解器状态分布、回退次数
- `benchmark/`（M0）：`metrics.json`、`runtime_metrics.json`、`slots.csv`、`dispatch.csv`、`ac_checks.csv`、`tasks.csv`、`infeasible_slots.csv`
- `M1_fixed_task/`、`M2_no_carbon/`、`M3_no_ac_fb/`、`M4_linked/`、`M5_risk_aware/`：`metrics.json`、`runtime_metrics.json`、`scenario_metadata.json`、`da_plan.json`、`slots.csv`、`dispatch.csv`、`tasks.csv`、`ac_checks.csv`、`nodal_ci.csv`、`iterations.csv`、`task_schedule.csv`（实际任务执行）、`da_task_schedule.csv`（日前任务计划）
- `summary.csv`、`constraint_status.csv`、`comparison_line_feedback.csv`、`comparison_carbon_budget.csv`
- `logs/run.log`（编排/逐时隙/回退/AC 校核）与 `logs/gurobi.log`（求解器原始日志）
- `report.md`、`acceptance_checks.json`（验收后）、`tradeoff_hourly.csv`、`tradeoff_analysis.md`（分析后）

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

## 8. 论文实验批量入口（Milestone 2）

```powershell
$py = "D:\Anaconda\python.exe"
# 全部实验（exp1/exp2/exp3/exp4/exp5），按 CPU 数配置并行度
& $py -m v70_lcc_v4.run_paper_experiments --experiments all --workers 8 --mip-gap 1e-3
# 单独运行（--experiments 与 --exp 等价，接受简称与全名）
& $py -m v70_lcc_v4.run_paper_experiments --experiments exp1 --workers 2
& $py -m v70_lcc_v4.run_paper_experiments --experiments exp3 --workers 8 --mip-gap 1e-3
& $py -m v70_lcc_v4.run_paper_experiments --exp exp5_ieee14_5dc --workers 2
# 只跑新增的 21 任务对齐拥堵工况（复用已发布的 base/stress，不覆盖它们）
& $py -m v70_lcc_v4.run_paper_experiments --exp exp5_stress_matched --workers 1
```

- `exp1_main`：IEEE14 base + stress，M0–M4 完整消融；每个算例是一个完整 study 目录（manifest/summary/runtime/report），并自动调用 `acceptance.py` 校验。
- `exp2_sensitivity`：IEEE14 base，M1/M3/M4；35 个扫描点 = 南部走廊容量 ×[1.0,0.9,0.8,0.7,0.6] + 碳价 [0,50,100,150,200,300] + 最大延迟 [2,4,6,8] h × 可迁移比例 [0,0.2,0.5,0.8,1.0] + 风光渗透率 [0.2,0.4,0.6,0.8]。0/1 h 的零窗口在冻结的服务器容量模板下 DA 不可行，作为 `infeasibility_probes` 如实记录，不伪造数据。
- `exp3_risk_50d`：50 个冻结 ERA5 日期（`data_io/era5.py` 的 `DATE_LIST`），M1/M2/M4/M5；ERA5 场景启用与 base 相同的 AR(1) 风光预测误差，M5 的 risk-aware reserve 只作用于日前预测；统计 mean/median/P95/CVaR95、完成率、AC 越限天数。
- `exp4_ieee39`：IEEE39 base + stress（南通道 ×0.65），M1/M3/M4；`threads=1`、`mip_gap=1e-3`，每个算例为完整 study 目录并自动 acceptance 校验（`network39.validate_standard_pf` 对 PYPOWER 的 Vm 误差 < 1e-9 pu）。
- `exp5_ieee14_5dc`：IEEE14 **五数据中心**版本（3-DC 的严格总量守恒拆分：交互式 150 MWh/day、30 个批任务、服务器上限 6400、EES 19 MW/76 MWh、ISAC 9.5 MW/57 MWh）；base 跑 M0–M4、stress 跑 M1/M3/M4、stress_matched 跑 M1/M3/M4；`threads=1`、`mip_gap=1e-3`。stress 与 stress_matched 均沿用 `exp1_main/stress` 的南部走廊收紧参数与 `load.scale=1.0`，与 3-DC 同一物理网架边界；其中 **stress_matched 只跑 21 个批任务（4/5/4/4/4）**，与冻结的 3-DC stress（`task_count_override=7`）任务数严格一致，因此拥堵工况的绝对量可以逐项对比。三个 study 均自动 `acceptance.py` 验收（最终 AC 越限 0、无 NaN）；单独重跑某个 study 时实验级 `summary.csv`/`gate.json` 按 run 标签合并，已发布的 base/stress 记录不会被覆盖。
- 所有实验目录写入 `results/paper_final/`：`<experiment>/summary.csv`、`runtime_metrics.json`、`batch_manifest.json`、`gate.json`（扫描点/统计门禁），exp1/exp4/exp5 另含完整 study 输出；`milestone2_gate.json` 按实验名逐项合并，单独重跑某个实验不会删除其它实验的通过记录。

## 9. 论文图表与一键流水线（Milestone 3）

```powershell
# 由已提交的 exp1–exp4 结果生成论文图与表（只读这四个实验目录，不混用 m1_smoke）
& $py -m v70_lcc_v4.plot_paper_figs --verify                 # 中文（默认）
& $py -m v70_lcc_v4.plot_paper_figs --lang en --verify       # 英文投稿版
# 英文期刊版重绘（17.5 cm 双栏 / Times New Roman / 600 dpi / 统一色板），写入 figures_en/
& $py -m v70_lcc_v4.plot_paper_figs_pro --verify
# 一键流水线：pytest(45) -> exp1..exp4 -> acceptance -> 图表；-SkipHeavy 复用已有结果
.\run_all.ps1 -SkipHeavy
.\run_all.ps1 -Workers 8            # 全量重算（约 2.5-3 小时，24 核）
```

- 图：`results/paper_final/figures/fig1_ieee14_regular`、`fig2_ieee14_congested`、`fig3_sensitivity`、`fig4_risk_50d`、`fig5_ieee39`（各 `.png` + `.pdf`，300 dpi）。
- 表：`results/paper_final/tables/table1`（IEEE14 base+stress M0–M4 消融）、`table2`（50 日 mean/median/P95/CVaR95）、`table3`（IEEE14 vs IEEE39 规模/AC 反馈/耗时/核心指标），各 `.md` + `.csv`。
- 自动 QA：`figures/qa_report.json` 记录每张图的文字框重叠/越界检查与表格数值回读校验（与 `summary.csv` 误差为 0，CSV 保存全精度字段）。
- 数据唯一来源约束：Fig.1/Fig.2/Table1 读 `exp1_main`，Fig.3 读 `exp2_sensitivity`，Fig.4/Table2 读 `exp3_risk_50d`，Fig.5/Table3 读 `exp4_ieee39`（统一的 MIPGap 口径，其中 exp3/exp4 为 1e-3）。

## 10. 3-DC vs 5-DC 对比导出（exp5）

```powershell
# 由已冻结的 exp1_main（3-DC）与 exp5_ieee14_5dc（5-DC）生成对比表与图，并跑 QA
& $py -m v70_lcc_v4.export_5dc_comparison --verify
```

- 输出（全部在 `results/paper_final/exp5_ieee14_5dc/` 下，不改动 fig1–fig5 / table1–table3）：
  `comparison_3dc_vs_5dc.csv`（case×mode×metric 长表，含 3DC/5DC/Δabs/Δ%）、
  `comparison_3dc_vs_5dc.md`（完整对比表 + 站点级分布 + 机理分析）、
  `fig_5dc_comparison_en.png/.pdf`（300 dpi：面板 (a) 相对变化，面板 (b)(c)(d) 5 站跨站迁移分布）、
  `qa_5dc_figure.json`（文字重叠/越界 QA，要求 `overlaps=0, outside=0`）。
- 跨站迁移电量由 `task_schedule.csv`（逐任务逐站点执行电量）与 `tasks.csv`（`origin_site`）
  重算，3-DC 与 5-DC 用同一算法；报告中同时给出单位电量强度指标（tCO2/MWh、CNY/MWh），
  用于把「粒度效应」与「工作量差异」分开。三个对照的口径：
  `base`（30 vs 30，同口径）、`stress`（21 vs 30，强度对照）、
  `stress_matched`（**21 vs 21**，绝对量严格对齐，报告 §2.3/§2.4 给出与 30 任务工况的结论差异）。

