# v70_lcc_v5 — 电–算–碳协同 A/B/C 分组实验包

本目录实现 `E:\Downloads\电算碳协同_实验设计与列表.docx`（《数据中心电—算—碳协同实验设计》）的
调度分组与 E1–E6 实验清单。模型核心沿用 `v70_lcc_v4`，本包只做设计文档要求的增补：

1. **A/B/C 分组**：A 固定任务（日前排班由固定任务方案生成）、B 灵活任务（逐站点、逐时段复用 A 组日前排班）、
   C 完整联动（任务规则同 B，服务器排班与任务联合优化）。
2. **固定排班的日前 MILP**：`SolveInputs.fixed_capacity` 允许把 B 组的日前服务器台数钉在 A 组方案上
   （`model.solve_horizon` 新增分支，其他调用默认 `None`，行为不变）。
3. **分环节弃电**：逐时段记录 `curtail_candidate_mwh`（日内首次候选解）、`curtail_feedback_mwh`
   （线路反馈后调度解）、`curtail_exec_mwh`（最终执行），汇总入 `metrics.json`。
4. **逐时、逐站点记录**：`slots.csv` 含各数据中心负荷、批任务执行量与分环节弃电；
   `tasks.csv` 含逐任务执行与按期标记；`da_capacity.csv` 含日前服务器排班。
5. **实验驱动与报告**：`exp_runner.py`（E1–E6）、`analysis_v5.py`（汇总与配对统计）、
   `report_v5.py`（生成 `docs_v5/实验实施报告_v5.md` 与图）、`acceptance_v5.py`（验收校核）。

与 v4 的其余差异：热回收/吸收式制冷/热储在本设计中关闭（`heat.enabled` 默认 `False`），
其余模型、AC 反馈、碳预算与回退逻辑与 v4 相同。

## 1. 环境

- Python 3.9.13（`D:\Anaconda\python.exe`）
- gurobipy 10.0.1（Gurobi 10.0.1，需有效许可证）
- numpy / scipy / pandas / matplotlib（图）
- 数据：`data_raw/era5/*.json`（Open-Meteo archive 的 ERA5/ERA5-Land 逐时数据）、
  `data_processed/alibaba_v2020_24h.csv`（30 个可追溯 GPU 作业）、`data_processed/liu_a2_curves.csv`

## 2. 运行

```powershell
cd "R:\支撑绿电消纳的电-算-碳协同联动机制"
$py = "D:\Anaconda\python.exe"

# E1/E2 典型日诊断（每日本参考组 + A/B/C 三组）
& $py -m v70_lcc_v5.exp_runner e1e2

# E3 主实验：50 个冻结气象日，A 与 B 逐日配对（--with-c 追加补充的 C 组）
& $py -m v70_lcc_v5.exp_runner e3 --with-c --shard 0 --shards 4
& $py -m v70_lcc_v5.exp_runner e3 --with-c --shard 1 --shards 4
& $py -m v70_lcc_v5.exp_runner e3 --with-c --shard 2 --shards 4
& $py -m v70_lcc_v5.exp_runner e3 --with-c --shard 3 --shards 4

# E4 线路反馈对照（A2 + 2023-01-04，5 个容量档，反馈开/关）
& $py -m v70_lcc_v5.exp_runner e4

# E5 碳预算对照（A2 算例，仅切换碳预算）
& $py -m v70_lcc_v5.exp_runner e5

# E6 任务等待时间边界（A2 算例，等待 0/1/2/4 h）
& $py -m v70_lcc_v5.exp_runner e6

# 汇总统计 → 报告与图 → 验收校核
& $py -m v70_lcc_v5.analysis_v5
& $py -m v70_lcc_v5.report_v5
& $py -m v70_lcc_v5.acceptance_v5
```

批量运行可复跑：每个求解组已有 `metrics.json` 时会被跳过（`--force` 可强制重算）。

## 3. 文件职责

| 文件 | 职责 |
|---|---|
| `config.py` | v5 配置：版本、ABC 实验参数（分组、诊断日、E4 容量档、E6 等待窗口）、参数登记 |
| `model.py` | 日前/日内 MILP；新增 `fixed_capacity`（钉住 B 组日前排班）；热回收默认关闭 |
| `runner.py` | 唯一求解入口 `run_arm`：新增 `capacity_override` 与分环节弃电记录、逐站点批任务执行 |
| `abc.py` | A/B/C 分组编排、参考组与碳预算标定、结果持久化（`slots.csv`/`tasks.csv`/`da_capacity.csv`） |
| `exp_runner.py` | E1–E6 实验驱动（可分片、可复跑） |
| `analysis_v5.py` | 汇总表、配对 bootstrap 置信区间、Wilcoxon 检验、站点/时段归因 |
| `report_v5.py` | 生成 `docs_v5/实验实施报告_v5.md` 与 4 张图 |
| `acceptance_v5.py` | 逐项校核：运行完整性、逐时弃电求和一致、分环节列齐全、同日共同碳预算、交付物存在 |
| `data_io/` | ERA5（Open-Meteo archive）、Alibaba 任务、Liu A2 曲线读取 |
| `network14.py`、`carbon.py`、`ac_feedback.py`、`scenario*.py` | 网架/AC 潮流、碳排放流、AC 反馈、场景生成（与 v4 相同） |

## 4. 分组与指标口径

- **A**：任务固定在原站点 `[到达, 截止]` 窗口内摊平；日前 MILP 在该固定任务方案上生成服务器台数排班。
- **B**：任务可跨站点迁移或在截止期内延期；日前服务器台数排班逐站点、逐时段复用 A 组方案
  （`capacity_override`），日前 MILP 只重排任务、储能与机组。
- **C**：任务规则同 B，服务器台数与任务联合优化。
- **共同控制条件**：同日的风光输入、任务样本、线路限值、碳预算 `cap=0.97×E_ref`、
  最终严格 AC 校核规则完全一致；三组均开启线路反馈；储能参数与初末 SOC 约束相同。
- **主指标**：`Δ = 最终弃电(B) − 最终弃电(A)`，负值表示 B 提高了绿电消纳。
- **分环节弃电**：① 日内首次候选解 → ② 线路反馈后的调度解 → ③ 最终执行（严格 AC 调整后）。

## 5. 结果位置

- `results/v70_lcc_v5/E1_2023-03-27/`、`E2_2023-12-19/`：`reference/` 与三个分组目录。
- `results/v70_lcc_v5/E3_50days/<日期>/`：每个气象日的 `day_summary.json` 与 `reference/`、三个分组目录。
- `results/v70_lcc_v5/E4_line_scan/<算例>_L<容量系数>/{reference,feedback_on,feedback_off}/`
- `results/v70_lcc_v5/E5_carbon_budget/a2_interface/{reference,budget_on,budget_off}/`
- `results/v70_lcc_v5/E6_wait/a2_interface/wait<N>h/{reference,C_full_linkage}/`
- `results/v70_lcc_v5/analysis/`：全部汇总 CSV；`results/v70_lcc_v5/acceptance_checks.json`：验收结果。
- `docs_v5/实验实施报告_v5.md`、`docs_v5/figures/`：实施报告与图。

每个求解组目录下：`metrics.json`（聚合指标）、`slots.csv`（逐时负荷/批任务/分环节弃电/AC）、
`tasks.csv`（逐任务执行与按期）、`da_capacity.csv`（日前服务器排班）、`da_plan.json`（日前计划）。

## 6. 复现边界

- 机制复建：Liu 原文闭源、Song 无参数表，替代输入以 `[SUBSTITUTE]`/`[ASSUMPTION]` 登记，不声称复现原文数值。
- 风光为 Open-Meteo archive 的 ERA5/ERA5-Land 再分析数据，非原始 CDS NetCDF。
- 热回收/吸收式制冷/热储不在本设计内，运行时关闭。
- 系统碳预算在日前/日内作为约束施加；最终安全回退与严格 AC 调整可能使实际排放略高于 `cap`，
  报告按日给出“预算超额量”，不隐藏不利结果。
- E3 的 A–B 配对（100 组）为主实验；C 组 50 日运行是补充，不参与主结论的显著性表述。
