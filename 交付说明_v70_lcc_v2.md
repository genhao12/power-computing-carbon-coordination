# 电–算–碳协同模型交付说明（v70_lcc_v2，修订验收版）

> 对应任务：在现有 `v70_lcc` 工程中完成模型复跑、修正和验收；修改与新结果写入独立版本目录；实际执行测试和求解并提交运行证据。
> 包版本：`v70_lcc_v2`
> 交付运行：`results/v70_lcc_v2/base_v2`、`results/v70_lcc_v2/stress_v2`
> 旧版本 `v70_lcc` 与旧结果 `results/v70_lcc/` 保留，仅作历史证据。\n\n相关文档：[修改文件清单](修改文件清单.md)、[版本审计与交付版本确认](版本审计与交付版本确认.md)、[包 README](../v70_lcc_v2/README.md)。

---

## 0. 结论摘要

- **版本已统一**：代码包、配置、`run_all.ps1`、结果目录、`manifest.json`、`metrics.json`、`config_used.json`、`report.md` 全部使用 `v70_lcc_v2` / `base_v2` / `stress_v2`。旧交付说明中 `stress_run6` 与 `stress_run7` 混用的问题已修正，详见 [版本审计与交付版本确认](版本审计与交付版本确认.md)。
- **固定负荷 benchmark 已改为满足最终 AC 约束**：与完整联动使用相同风光输入、电网安全限值、最终 AC 严格校核与回退；回退只用电网侧动作，不削减算力负荷；主算例/压力算例均为 `ac_final_insecure_slots=0`、`infeasible_slots=0`。
- **主算例**：固定负荷基准弃电 100.98 MWh/3.49%、排放 3265.46 t；完整联动弃电 19.91 MWh/0.69%、排放 2879.93 t、DC 绿电匹配 48.50%、成本 159,241 CNY。完整联动 − 基准：弃电 −81.07 MWh（−80.28%）、排放 −385.53 t（−11.81%）、DC 碳责任 −173.70 t（−36.22%）、绿电匹配 +14.99 pp（相对 +44.73%）、成本 +4,108.63 CNY（+2.65%）。基准成本更低是因为它是纯成本最小、固定负荷且不调度储能，并非同口径的经济性优势。
- **线路反馈消融**：关闭反馈后弃电 19.91→429.24 MWh、排放 2879.93→3004.84 t、成本 +18,714 CNY、回退 1→20 次；线路反馈在候选阶段消除 19/20 个越限时隙。
- **碳预算消融**：含预算相对解除预算排放 −103.88 t（−3.48%）、成本 +1,547.85 CNY（+0.98%）、DC 碳责任 −22.84 t（−6.95%）；预算为**同场景无预算实际执行排放 × 97% 的离线事后标定**（报告中已标注）。
- **压力算例**：完整联动弃电 138.38 MWh、排放 2975.20 t（cap 2975.47 t 内）、成本 136,499 CNY、批任务完成 99.48%、回退 3 次；关闭反馈弃电 402.57 MWh、排放 3109.08 t（超预算 133.62 t）、成本 149,046 CNY、回退 13 次。压力算例存在真实代价：相对固定负荷基准，联动弃电更高（+83.42 MWh）、任务完成低 0.52 pp、系统运行成本 +1.19%（不含 SLA；含 6,277 元罚金后 +5.84%），但排放 −132.15 t、DC 碳责任 −94.66 t、绿电匹配 +6.70 pp。
- **验收**：`acceptance.py` 对两个结果目录逐项重算并通过（`passed: true`, 0 errors）；21 项单元测试全部通过；`analysis.py` 产出逐时权衡与负荷回补表。

---

## 1. 版本确认（对应任务一）

| 运行 | 包/配置 | seed | manifest | 状态 | 用途 |
|---|---|---|---|---|---|
| `results/v70_lcc_v2/base_v2` | `v70_lcc_v2` / `configs/base.json` | 20261207 | `package_version=v70_lcc_v2`, `run_id=base_v2` | completed | **v2 主算例交付** |
| `results/v70_lcc_v2/stress_v2` | `v70_lcc_v2` / `configs/stress.json --stress` | 20261207 | `package_version=v70_lcc_v2`, `run_id=stress_v2` | completed | **v2 压力算例交付** |
| `results/v70_lcc/base_run6` | `v70_lcc` / `base.json` | 20261207 | 无 package_version | completed | 旧 v1 主算例，仅历史 |
| `results/v70_lcc/stress_run7` | `v70_lcc` / `stress.json --stress` | 20261207 | 无 package_version | completed | 旧 v1 压力最终版；旧文档 0.72/93.17/99.55% 的实际来源 |
| `results/v70_lcc/_archive_attempts/stress_run6` | 同上 | 20261207 | 无 package_version | completed | 旧压力第一次，已被 run7 取代；旧交付说明 §1/§2 误引 |

**旧交付说明的不一致**：`交付说明_v70.md` §1 交付清单与 §2 命令写 `stress_run6`，但 §3.4 与 README 的数值引用 `stress_run7`。核对结果：0.72 MWh、93.17 MWh、99.55% 三个数字对应 `stress_run7`（旧 benchmark 弃电 0.7171、linked 弃电 93.1703、linked 完成率 0.99548）；`stress_run6` 的 linked 为 89.265 MWh / 99.52%，与引用不符。v2 不再引用旧结果数值，统一用 `base_v2` / `stress_v2`。

---

## 2. 实际执行命令、环境与测试

环境：Python 3.9.13（`D:\Anaconda\python.exe`），Gurobi 10.0.1（gurobipy 10.0.1），Windows。

```powershell
cd "R:\支撑绿电消纳的电-算-碳协同联动机制"
$py = "D:\Anaconda\python.exe"

# 1) 单元测试（21 项）
& $py -m unittest discover -s v70_lcc_v2/tests -v

# 2) 主算例（固定负荷 AC 安全基准 + linked + no_line_feedback + no_carbon_budget）
& $py -m v70_lcc_v2.runner --config v70_lcc_v2\configs\base.json `
    --out results\v70_lcc_v2\base_v2 --run-id base_v2

# 3) 压力算例
& $py -m v70_lcc_v2.runner --config v70_lcc_v2\configs\stress.json --stress `
    --out results\v70_lcc_v2\stress_v2 --run-id stress_v2

# 4) 验收校核（重算并写 acceptance_checks.json）
& $py -m v70_lcc_v2.acceptance results\v70_lcc_v2\base_v2 results\v70_lcc_v2\stress_v2

# 5) 逐时权衡/负荷回补分析
& $py -m v70_lcc_v2.analysis results\v70_lcc_v2\base_v2 results\v70_lcc_v2\stress_v2

# 或一键执行
.\run_all.ps1
```

实际运行证据：
- `base_v2/manifest.json`：`runtime_s=134.3`，41 个输出文件，seed 20261207，Gurobi 10.0.1；
- `stress_v2/manifest.json`：`runtime_s=96.7`，41 个输出文件；
- 两个目录的 `logs/run.log`（逐时隙、AC 校核、回退、预算）与 `logs/gurobi.log`（求解器原始日志）；
- 测试输出：`Ran 21 tests ... OK`（含新增固定负荷基准测试）。

---

## 3. 固定负荷 AC 安全基准（对应任务二）

**策略定义**：每个批任务在原站点、`[arrival, deadline]` 内摊平；不迁移、不调度电池/蓄冰、不削减算力负荷。与旧 benchmark 的区别是：使用与完整联动相同的风光输入、电网安全限值、最终 AC 严格校核与回退规则；回退只允许电网侧动作——发电机电压设定值、支路降额重调度、可再生削减；仍不可行时记录受限元件与求解状态，不削减负荷。

**主算例基准结果**（`base_v2/benchmark`）：弃电 100.98 MWh（3.49%）、排放 3265.46 tCO₂、总成本 155,132.33 CNY、DC 绿电匹配 33.51%、DC 碳责任 479.57 t、任务完成 100%、回退 8 个时隙、回退前 7 个时隙越限、最终严格 AC 未通过 0、最大负载率 0.99982、不可行时隙 0。
**压力算例基准结果**（`stress_v2/benchmark`）：弃电 54.96 MWh（1.90%）、排放 3107.35 t、成本 134,894.14 CNY、DC 绿电匹配 37.39%、任务完成 100%、回退 6 个时隙、回退前 6 个时隙越限、最终未通过 0、不可行时隙 0。

**统一口径**：基准与联动均按最终执行出力计算排放（含 AC 回退后的机组/电压调整，外购电=0）；成本 = 发电+服务器+储能+迁移（基准储能、迁移为 0；SLA 罚金单列，不计入 total_cost_cny）；储能初末状态均取 0.5（基准不调度）；任务完成量按实际服务电量计，不再硬编码 100%。

**不可行记录**：两个算例均无可行的基准约束冲突；若未来出现，`benchmark/infeasible_slots.csv` 会逐时隙记录 `constrained_branches/constrained_buses/solver_status`。

---

## 4. 主算例结果（base_v2，24 时隙，30 个任务）

| 方案 | 弃电 MWh / 率 % | 系统排放 tCO₂ | DC 碳责任 t | DC 绿电匹配 % | 总成本 CNY | 批任务完成 % | 回退 | 最终 AC 未通过 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| benchmark（固定负荷+AC 安全） | 100.98 / 3.49 | 3265.46 | 479.57 | 33.51 | 155,132.3 | 100.00 | 8 | 0 |
| **linked（完整联动）** | **19.91 / 0.69** | **2879.93** | **305.88** | **48.50** | 159,241.0 | 100.00 | 1 | 0 |
| no_carbon_budget | 17.38 / 0.60 | 2983.81 | 328.72 | 47.72 | 157,693.1 | 100.00 | 1 | 0 |
| no_line_feedback | 429.24 / 14.85 | 3004.84 | 347.88 | 38.77 | 177,955.4 | 100.00 | 20 | 0 |

**完整联动 − 固定负荷基准**（正值为联动更高；百分比以基准值为分母，下同）：弃电 −81.07 MWh（−80.28%）、系统排放 −385.53 t（−11.81%）、DC 碳责任 −173.70 t（−36.22%）、DC 绿电匹配 +14.99 pp（相对 +44.73%）、总成本 +4,108.63 CNY（+2.65%）。成本差应解释为目标优先级和灵活性差异：基准为纯成本最小、固定算力、不调度储能，并非“基准更优”。

### 4.1 线路反馈消融（相同输入、碳预算、最终 AC 规则）

| 指标 | linked | no_line_feedback | 差值 |
|---|---:|---:|---:|
| 弃电 MWh | 19.91 | 429.24 | −409.33 |
| 系统排放 t | 2879.93 | 3004.84 | −124.91 |
| 总成本 CNY | 159,240.97 | 177,955.40 | −18,714.43 |
| DC 碳责任 t | 305.88 | 347.88 | −42.00 |
| DC 绿电匹配 % | 48.50 | 38.77 | +9.74 pp |
| 回退次数 | 1 | 20 | −19 |
| 候选 AC 越限时隙 / 反馈消除 | 20 / 19 | 20 / 0 | +19 |
| 应急削减可再生 MWh | 13.70 | 428.52 | −414.82 |
| 碳预算状态 | within | over（超 110.55 t） | — |

反馈作用路径：20 个候选越限时隙中 19 个通过站点负荷上限/支路降额/新能源上限在 MILP 阶段消除，仅 1 个触发应急回退；关闭反馈时 20 个全部依赖回退，推高弃电、排放、成本并导致碳预算超限。

### 4.2 碳预算消融（仅解除系统碳预算）

| 指标 | linked（含预算） | no_carbon_budget | 差值 |
|---|---:|---:|---:|
| 系统排放 t | 2879.93 | 2983.81 | −103.88（−3.48%） |
| 总成本 CNY | 159,240.97 | 157,693.12 | +1,547.85（+0.98%） |
| 弃电 MWh | 19.91 | 17.38 | +2.53 |
| DC 碳责任 t | 305.88 | 328.72 | −22.84（−6.95%） |
| DC 绿电匹配 % | 48.50 | 47.72 | +0.78 pp |
| 回退次数 | 1 | 1 | 0 |
| 预算 cap / 实际 | 2894.30 / 2879.93 | — | 低于 cap 14.37 t |

**预算来源与标定时间**：cap = 同场景“无碳预算”方案**最终执行排放** × (1−3%) = 2894.30 t；该无预算方案先运行，因此属于**离线事后标定**（不是日前已知参数），报告与 `constraint_status.csv` 已标注；日前按 cap、日内按剩余预算滚动扣减。

---

## 5. 压力算例结果与权衡（stress_v2）

| 方案 | 弃电 MWh / 率 % | 系统排放 t | DC 碳责任 t | DC 绿电匹配 % | 总成本 CNY | 批任务完成 % | SLA 罚金 CNY | 回退 | 最终 AC 未通过 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| benchmark（固定负荷+AC 安全） | 54.96 / 1.90 | 3107.35 | 315.20 | 37.39 | 134,894.1 | 100.00 | 0 | 6 | 0 |
| **linked** | **138.38 / 4.79** | **2975.20** | **220.54** | **44.09** | 136,499.1 | 99.48 | 6,277.0 | 3 | 0 |
| no_carbon_budget | 91.42 / 3.16 | 3067.49 | 250.88 | 44.32 | 136,741.7 | 98.96 | 11,542.3 | 3 | 0 |
| no_line_feedback | 402.57 / 13.92 | 3109.08 | 258.63 | 34.59 | 149,045.7 | 98.92 | 12,088.8 | 13 | 0 |

### 5.1 旧数字 0.72 / 93.17 / 99.55% 的核对

| 引用值 | 实际来源（旧 v1） | v2 对应值 | 差异原因 |
|---|---|---|---|
| 0.72 MWh | `stress_run7/benchmark_fixed...`（旧 benchmark，AC 不安全）弃电 0.7171 | `stress_v2/benchmark` 弃电 **54.96 MWh** | v2 benchmark 用相同 AC 校核与电网侧回退；旧值未承担 AC 安全成本、且任务完成/DC 电量口径未统一 |
| 93.17 MWh | `stress_run7/linked` 弃电 93.1703 | `stress_v2/linked` 弃电 **138.38 MWh** | v2 修正了“应急削减批任务后仍按原执行量记账”的口径不一致：削减电量现在真实延后/到期未完成，后续负荷回补增加，导致弃电上升 |
| 99.55% | `stress_run7/linked` 完成率 0.99548 | `stress_v2/linked` 完成率 **99.48%** | 同上，应急削减的 0.628 MWh 批任务电量现在计入未完成/SLA，完成率与 SLA 罚金随之变化 |

> 旧值证据文件：`results/v70_lcc/stress_run7/benchmark/metrics.json`（0.7171 MWh）、`.../stress_run7/linked/metrics.json`（93.1703 MWh、0.99548）、`.../stress_run7/summary.csv`；v2 值证据：`results/v70_lcc_v2/stress_v2/benchmark/metrics.json`、`.../stress_v2/linked/metrics.json`、`.../stress_v2/summary.csv`。

### 5.2 完整联动相对基准/关闭反馈的收益、代价与不可行

- **完整联动 − 固定负荷基准**（正值为联动更高；百分比以基准值为分母）：弃电 +83.42 MWh（+151.79%）、系统排放 −132.15 t（−4.25%）、DC 碳责任 −94.66 t（−30.03%）、绿电匹配 +6.70 pp（相对 +17.91%）、系统运行成本（不含 SLA）+1,604.94 CNY（+1.19%）、任务完成 −0.52 pp（相对 −0.52%）。若计入 SLA 罚金，成本增量为 +5.84%，见 5.3。
- **相对关闭线路反馈**（linked − no_line）：弃电 −264.19 MWh、排放 −133.88 t、系统运行成本（不含 SLA）−12,546.65 CNY（计入 SLA 后 −18,358.43 CNY）、DC 碳责任 −38.09 t、绿电匹配 +9.50 pp、回退 3 vs 13、任务完成 +0.56 pp；关闭反馈时碳预算超 133.62 t。
- **不可行/约束状态**：两方案最终 AC 均通过（0 个未通过时隙），但 `no_line_feedback` 碳预算状态为 `over`（超 133.62 t），`linked` 为 `within`；压力算例存在 SLA 未达成（linked 未完成 1.08 MWh、no_line 2.24 MWh），已在 `constraint_status.csv` 与报告中逐项记录。
- **逐时负荷回补（已按任务 ID 和时隙重核）**：见 5.4；原表述“时隙 14 回补”不成立——时隙 14 早于首次回退 15，属于提前调度/时段平移；回退后（17 时隙后）没有按原计划补做，最终仍有 1.082 MWh 未完成。

### 5.3 成本是否包含 SLA 罚金（核对结论）

**结论：`total_cost_cny` 不包含 SLA 罚金，罚金在 `sla_penalty_cny` 单列；**
新增 `total_cost_incl_sla_cny = total_cost_cny + sla_penalty_cny` 便于核对。压力算例：

| 项目 | 基准 | linked | 差值（linked − 基准） |
|---|---:|---:|---:|
| 系统运行成本（发电+服务器+储能+迁移，不含 SLA） | 134,894.14 | 136,499.08 | +1,604.94（+1.19%） |
| SLA 罚金 | 0 | 6,276.97 | +6,276.97 |
| 含 SLA 总成本 | 134,894.14 | 142,776.04 | +7,881.90（+5.84%） |

因此前文“成本增加 1.19%”是**不含 SLA** 的口径；计入 6,276.97 元罚金后约为 **+5.84%**，与核对值一致。
主算例四方案 SLA 罚金均为 0，成本不受影响。

### 5.4 任务回补时序核对（任务 ID × 时隙）

- linked 回退时隙为 **15、16、17**，首次回退是 15；**只有时隙 17 发生批任务削减**（0.628 MWh），15/16 只削减可再生。
- **时隙 14 不是回退后的回补**：14 < 首次回退 15。实际是提前调度/时段平移；例如 `DC-S-B02` 在时隙 14 的日前计划为 1.57 MWh、实际执行为 7.18 MWh，多出的 5.61 MWh 属于提前执行。回退前（<15）实际高于日前计划的电量合计 47.511 MWh。
- **回退窗口内确有“推迟完成”**：15–17 内执行 90.132 MWh；其中 20.625 MWh 对应日前计划本应更早、但被推迟到回退窗口内完成的任务（`deferred_into_fallback_mwh`）。例如：
  - `DC-C-B01`：日前计划时隙 12 执行 6.95 MWh，实际在时隙 15（6.78 MWh）和 17（0.17 MWh）完成；
  - `DC-N-B00`：日前计划时隙 14 执行 4.87 MWh，实际主要在时隙 15（4.60 MWh）和 17（4.80 MWh）完成。
  这属于“推迟到回退窗口内完成”，不是“回退后补做”。
- **回退之后没有按原计划补做**：17 时隙之后（18–23）执行 5.159 MWh，其中高于日前计划 1.230 MWh，但这些主要是日前计划本来就在 18–20 时隙的任务；对“回退前已有缺口”的任务，回退后按原计划补做量为 **0**（`post_fallback_makeup_mwh=0`）。
- 因此 17 时隙削减的 0.628 MWh **没有在后续时隙补回**，与其它缺口共同形成最终未完成 **1.082 MWh**（SLA 罚金 6,276.97 元）。
- 逐任务/逐时隙证据：`task_schedule.csv`（实际执行）、`da_task_schedule.csv`（日前计划）、`task_rebound_audit.csv`（逐任务差值），以及 `tradeoff_analysis.md`。


---

## 6. 指标口径（对应任务五）

| 指标 | 计算口径 | 数据来源/文件 |
|---|---|---|
| 弃电量/弃电率 | Σ(可用风光 − 实际消纳风光) / Σ可用风光 | `slots.csv` 的 `curtail_mwh/avail_mwh`；汇总 `metrics.json` |
| 系统排放 | Σ(最终执行 AC 出力 × 机组排放因子) × dt；外购电=0 | `dispatch.csv`（最终执行 pg）+ `slots.csv.emissions_t` |
| DC 碳责任 | Σ 数据中心负荷按节点碳强度分摊的碳排（逐时） | `slots.csv.dc_carbon_t`、`nodal_ci.csv` |
| DC 绿电匹配率 | 数据中心负荷对应的绿电归属电量 / 数据中心总用电量；绿电按比例共享沿支路注入归属 | `slots.csv.green_matching`、`metrics.json.dc_green_matching_rate` |
| 总成本 | `total_cost_cny` = 发电 + 服务器 + 储能 + 迁移（基准储能/迁移为 0），**不含 SLA**；`total_cost_incl_sla_cny` = 总成本 + SLA 罚金 | `slots.csv`、`metrics.json`、`constraint_status.csv` |
| 任务完成率 | 实际服务批任务电量（迁移任务按计划量封顶）/ 计划批任务电量 | `tasks.csv`、`metrics.json` |
| SLA | 全部任务按期完成、无期末未完成、无交互削减；罚金按未完成/削减电量×统一单价 | `tasks.csv`、`constraint_status.csv` |
| 碳预算 | cap = 同场景无预算最终执行排放×(1−3%)；逐时剩余预算滚动扣减 | `metrics.json.carbon_cap_source`、`slots.csv.budget_remaining_t` |
| 回退 | 应急电压/支路重调度/可再生削减/批任务削减次数与电量 | `slots.csv.fallback*`、`ac_checks.csv` |

---

## 7. 逐项验收状态

| 任务项 | 状态 | 证据 |
|---|---|---|
| 一、版本核对与统一 | **通过** | [版本审计](版本审计与交付版本确认.md)；`base_v2/manifest.json`、`stress_v2/manifest.json`（`package_version=v70_lcc_v2`）；`run_all.ps1` v2 |
| 一、同一入口复跑主/压力 | **通过** | `results/v70_lcc_v2/base_v2`、`stress_v2`；`logs/run.log`、`logs/gurobi.log` |
| 二、固定负荷基准满足 AC | **通过** | `base_v2/benchmark/`、`stress_v2/benchmark/`：`ac_final_insecure_slots=0`、`infeasible_slots=0`；`tasks.csv` 完成量、SOC=0.5、统一成本 |
| 二、固定负荷不可行记录机制 | **通过（本算例无不可行）** | `infeasible_slots.csv`（空表带表头）；`runner.py` 记录 constrained branches/buses/status |
| 三、线路反馈消融 | **通过** | `comparison_line_feedback.csv`；AC 候选/消除/回退、弃电、排放、成本定量 |
| 三、碳预算消融 | **通过** | `comparison_carbon_budget.csv`；budget 来源/离线标定在 `metrics.json` 与报告标注 |
| 三、按最终执行出力重算排放 | **通过** | `acceptance_checks.json`：排放与逐时执行求和一致；`emissions_method` 字段 |
| 三、AC/碳预算/SLA 实际状态 | **通过** | `constraint_status.csv`、`report.md` §3.1；no_line 碳预算 over、压力算例 SLA unmet 均如实记录 |
| 四、压力算例权衡与数值对应 | **通过** | §5；`stress_v2/tradeoff_analysis.md`；逐时 `tradeoff_hourly.csv` |
| 四、逐时弃电/未完成/越限/回补 | **通过** | `tradeoff_hourly.csv`（逐时隙）、`ac_checks.csv`（越限支路/负载率） |
| 四、任务回补时序按任务 ID/时隙核对 | **通过** | `task_schedule.csv`、`da_task_schedule.csv`、`task_rebound_audit.csv`、`tradeoff_analysis.md`：时隙 14 属提前调度，回退后补做量为 0 |
| 五、可复跑验收包 | **通过** | 代码/配置/命令/测试/日志/结果表/报告/验收 JSON；`run_all.ps1` |
| 单元测试 | **通过** | `Ran 21 tests ... OK` |
| 验收脚本 | **通过** | `base_v2/acceptance_checks.json`、`stress_v2/acceptance_checks.json`（`passed: true`，0 errors） |
| Liu 原文数值复现 | **待补数据** | 原文闭源；仅摘要级机制复建，不声称数值复现 |
| 第 96 时隙 / 原 50 场景 | **待补数据** | 工作区无输入；见 `docs/历史资料到位情况.md` |
| 市场层/储能碳足迹/无功优化/N-1/绿证 | **未纳入范围（待补）** | 见 README §7 与 `docs/论文对照与实现映射.md` |

---

## 8. 运行证据索引

| 证据 | 路径 |
|---|---|
| 主算例 manifest | `results/v70_lcc_v2/base_v2/manifest.json` |
| 压力算例 manifest | `results/v70_lcc_v2/stress_v2/manifest.json` |
| 主算例 run.log / gurobi.log | `results/v70_lcc_v2/base_v2/logs/run.log`、`logs/gurobi.log` |
| 压力算例 run.log / gurobi.log | `results/v70_lcc_v2/stress_v2/logs/run.log`、`logs/gurobi.log` |
| 汇总表（含弃电/排放/DC 碳/绿电/成本/完成率/回退） | `results/v70_lcc_v2/base_v2/summary.csv`、`stress_v2/summary.csv` |
| 约束状态（AC/碳预算/SLA） | `results/v70_lcc_v2/base_v2/constraint_status.csv`、`stress_v2/constraint_status.csv` |
| 逐时结果 | `results/v70_lcc_v2/<run>/<arm>/slots.csv`、`dispatch.csv`、`tasks.csv`、`ac_checks.csv`、`iterations.csv`、`nodal_ci.csv` |
| 任务时序（计划/实际/核对） | `<arm>/da_task_schedule.csv`、`task_schedule.csv`；`<run>/task_rebound_audit.csv` |
| 固定负荷基准逐时/任务/AC/不可行 | `results/v70_lcc_v2/<run>/benchmark/` |
| 验收 JSON | `results/v70_lcc_v2/base_v2/acceptance_checks.json`、`stress_v2/acceptance_checks.json` |
| 逐时权衡/回补 | `results/v70_lcc_v2/base_v2/tradeoff_hourly.csv`、`tradeoff_analysis.md`（stress 同） |
| 自动报告 | `results/v70_lcc_v2/base_v2/report.md`、`stress_v2/report.md` |
| 参数来源登记 | `results/v70_lcc_v2/<run>/parameter_registry.csv`、`docs/参数替代登记.md` |
| 旧版本证据 | `results/v70_lcc/base_run6`、`stress_run7`、`_archive_attempts/stress_run6` |

---

## 9. 复现边界与待补数据

1. Liu 原文闭源、Song 无参数表；本包是机制复建，全部替代输入登记为 `[SUBSTITUTE]`/`[ASSUMPTION]`，**不声称复现** Liu 摘要中的 19.778%、5.996%→1.210%、40.896→11.448 tCO₂ 等数值。
2. 第 96 时隙支路 1 事件与 50 场景历史资料未提供，未执行；接入方式见 `docs/历史资料到位情况.md`。
3. 压力算例的碳预算 cap 由同场景无预算方案事后排放标定，属于离线对照；实际运行中 `linked` 排放 2975.20 t 低于 cap 2975.47 t，`no_line_feedback` 超 133.62 t。
4. 压力算例存在真实不可行/SLA 未达成：批任务未完成 1.08 MWh（linked）、2.24 MWh（no_line），已在约束状态与 SLA 罚金中体现，不作隐藏。
5. 未建模：日前能量–碳联合市场出清、储能碳足迹、无功优化、N-1、绿证/输电权交易。



