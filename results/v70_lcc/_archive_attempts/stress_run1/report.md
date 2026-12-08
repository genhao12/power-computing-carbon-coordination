# 电–算–碳协同联动 IEEE 14 节点机制复建：运行报告

> 本报告由 `python -m v70_lcc.runner` 自动生成。模型按照 Liu et al. (2026, *Renewable Energy* 256:124626) 的公开机制骨架（IEEE 14 节点、动态碳强度、交互/批处理负载、电储能与冰蓄冷、跨区负荷迁移）与 Song et al. (2026, *Applied Energy* 426:128602) 的确定性双时间尺度架构（日前服务器容量 + 日内滚动调度）重建；交流潮流与安全性校核、系统碳排预算为任务书要求的扩展。**Liu 原文闭源、Song 无参数表，所有替代输入均在 `parameter_registry.csv` 中以 `[SUBSTITUTE]` 标注，本报告数值不可与原文数字直接对标。**

## 1. 运行信息

| 项目 | 值 |
|---|---|
| run_id | stress_run1 |
| case | liu_ieee14_lcc_stress_stress |
| seed | 20261207 |
| slots / dt | 24 / 1.00 h |
| modes | no_carbon_budget, linked, no_line_feedback |
| python | 3.9.13 (main, Aug 25 2022, 23:51:50) [MSC v.1916 64 bit (AMD64)] |
| started | 2026-12-07 18:51:22 |
| outputs | results\v70_lcc\stress_run1 |


场景规模：系统日负荷 6146.2 MWh；可用风光 2891.5 MWh；交互型算力 150.0 MWh(IT)；批处理任务 512.9 MWh(IT)，共 30 个任务。

## 2. 基准与校核

**IEEE 14 节点网架与交流潮流。** 数据来自 MATPOWER `case14`（IEEE 14-bus CDF，100 MVA）。交流潮流用 Newton–Raphson 实现，与 PYPOWER (MATPOWER Python 移植) 同一算例的潮流解逐节点对比：最大电压幅值误差 5.48e-12 pu、最大相角误差 2.62e-10°、最大无功出力误差 5.98e-09 MVAr（收敛判据 1e-9）。MATPOWER `case14.m` 中自带的 Vm/Va 列为 CDF 舍入状态，与本实现存在 1.3e-3 pu / 0.017° 的固有差异，不作为校核目标。

**碳排放流。** 采用碳感知最优潮流（C-OPF, Chen et al., arXiv:2308.03240）的比例共享节点碳强度方程 `(diag(P_in) - P_B) w = r_G`，支路流量采用受端测量值、线损按送端碳强度归属。代表性时隙的碳守恒相对残差为 1.06e-15。

**Liu 式 IEEE 14 节点基准检查点（常规调度：数据中心负荷不可调、成本最小化 OPF + 碳排放流）。** 弃风弃光 239.91 MWh（8.30%），系统排放 2967.80 tCO2，发电及调度成本 152488.06 CNY，数据中心绿电匹配率 29.43%。该基准不做 AC 反馈校核，24 个时隙中有 16 个存在支路越限（最大负载率 1.134），这正是需要在联动层加入交流潮流反馈的原因。

> 文献参照（不可对标）：Liu et al. 摘要报告 IDC 运行成本下降 19.778%%、弃可再生率 5.996%%→1.210%%、碳排责任 40.896→11.448 tCO2、风光互补指标 0.449→0.465。原文参数未公开，本项目只对机制与优化方向负责。

## 3. 主结果：完整联动与消融

| 方案 | 弃电 MWh | 弃电率 % | 系统排放 t | DC 碳责任 t | DC 绿电匹配 % | 总成本 CNY | 批任务完成 % | SLA 罚金 CNY | 回退次数 | 候选 AC 越限时隙 | 最终 AC 越限时隙 | 严格校核未通过 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| benchmark（常规 OPF+CEF） | 239.91 | 8.30 | 2,967.8 | — | 29.43 | 152,488.1 | 100.00 | 0.00 | 0 | — | — | — |

## 4. 有无线路反馈对照（相同输入、相同最终 AC 校核与回退规则）

_（无数据）_

## 5. 有无系统碳排预算对照

_（无数据）_

> 说明：解除预算时仍保留节点碳强度信号、弃电目标、线路反馈与全部运行约束；两者唯一差异是系统排放上限。这样可把排放差归因于碳预算本身。

## 6. 机制明细

### 6.1 日内迭代与 AC 反馈


### 6.2 逐时绿电匹配与碳责任

## 7. 复现边界与替代输入登记

1. **可高保真复现**：IEEE 14-bus 网架、参数、交流潮流与基准潮流解；碳流/节点碳强度计算范式（C-OPF 比例共享）；OPF + 碳排放流 + 数据中心负荷回送的迭代机制；日前/日内滚动调度结构。
2. **机制复建（替代输入）**：Liu 原文闭源（Unpaywall: closed，无 OA 副本），IDC 接入母线/容量/PUE、风光装机与曲线、支路容量（case14 原始 rateA=0）、储能/冰蓄冷参数、任务到达与期限、成本/排放因子、碳预算与时间尺度均自设，全部登记于 `parameter_registry.csv`。Song 原文无参数表，仅采用其方程结构（Eq.(6)-(22) 确定性版本），未复刻 SAC 与 Wasserstein-DRCC。
3. **未建模/局限**：日前能量–碳联合市场出清（Song 无此层，本项目也未建模）；储能碳足迹归属（按网购电净负荷计入碳责任，未用 C-OPF 水箱/LCG 模型）；无功优化（仅通过 AC 潮流校核）；N-1 与动态稳定；跨区输电权/绿证交易。
4. **历史资料**：项目已有 96 时隙支路 1 事件与 S0–S4/50 场景资料属于既有 IEEE33/多微网实验线，与本 IEEE14 算例的网架、站点和输入不同，不能直接配对；本项目按要求在 IEEE14 上完成端到端算例及两组消融，历史资料状态另见 `00_实施管理/V7.0_...md`。

## 8. 文件与复现

```text

v70_lcc/                    模型代码（network14, carbon, scenario, model, ac_feedback, runner, report）

v70_lcc/configs/            可复跑配置（base.json / stress.json）

results/v70_lcc/<run>/      本次运行输出（summary, slots, tasks, dispatch, ac_checks, iterations, report, manifest）

```

```bash

# 主算例（基准 + 完整联动 + 两组消融）

python -m v70_lcc.runner --config v70_lcc/configs/v70_lcc/base.json --out results/v70_lcc/base

# 受限线路压力算例

python -m v70_lcc.runner --config v70_lcc/configs/v70_lcc/stress.json --stress --out results/v70_lcc/stress

# 单元测试

python -m unittest discover -s v70_lcc/tests -v

```

求解器日志：`logs/run.log`（Python 编排、迭代、AC 校核）与各阶段 Gurobi 返回状态；每次运行的求解状态、目标值、约束规模均可从 `*.json` / `iterations.csv` 追溯。
