# v70_lcc — 电–算–碳协同联动模型（IEEE 14 节点机制复建）

本目录是任务书《电–算–碳协同模型一次性交付任务书》的可执行实现。模型以
Liu et al. (2026, *Renewable Energy* 256:124626) 的公开机制骨架（IEEE 14 节点、
碳排放流/动态碳强度、交互+批处理算力、电储能与冰蓄冷、碳感知负荷迁移、弃电最小化）
为文献基准，以 Song et al. (2026, *Applied Energy* 426:128602) 的确定性双时间尺度
结构（日前服务器容量 + 日内滚动调度）组织算力侧，并按任务书扩展交流潮流反馈与
系统碳排预算。

> **口径声明**：Liu 原文闭源（Unpaywall 判定 closed，无 OA 副本），Song 原文无参数表。
> 因此本算例是**机制复建**，不是原文数值复现；所有替代输入在
> `parameter_registry.csv` 中标为 `[SUBSTITUTE]`，运行报告中不将结果与原文数字对标。

---

## 1. 环境与依赖

| 项目 | 实测值 |
| --- | --- |
| Python | 3.9.13（`D:\Anaconda\python.exe`） |
| 求解器 | Gurobi 10.0.1（`gurobipy`，本机 license 可解 ≤5000 变量 MILP） |
| 数值库 | numpy / scipy / pandas |
| 测试 | 标准库 unittest（无需 pytest） |

```powershell
cd "R:\支撑绿电消纳的电-算-碳协同联动机制"
$py = "D:\Anaconda\python.exe"
& $py -m unittest discover -s v70_lcc/tests -v
```

## 2. 运行入口

```powershell
# 主算例：IEEE14 基准 + 完整联动 + 有无线路反馈 + 有无碳预算（单入口、同输入、同种子）
& $py -m v70_lcc.runner --config v70_lcc\configs\base.json --out results\v70_lcc\base_run6

# 受限线路压力算例（收紧支路容量、批任务集中到达，用于确认反馈驱动重调度）
& $py -m v70_lcc.runner --config v70_lcc\configs\stress.json --stress --out results\v70_lcc\stress_run7
```

`--config` 是覆盖默认配置的 JSON（默认值在 `config.py`）；`--out` 指定输出目录；
`--modes linked,no_line_feedback` 可只跑指定方案；`--verbose` 打印 Gurobi 日志。
单次主算例约 3–8 分钟（24 时隙 × 3 方案 × 日内滚动 + AC 反馈迭代 + Gurobi 求解）。

## 3. 文件与职责

| 文件 | 内容 |
| --- | --- |
| `network14.py` | IEEE 14-bus 原始参数、Ybus/变压器分接头、Newton–Raphson 交流潮流（PV/PQ 切换、Q 限值）、DC 潮流/PTDF、PYPOWER 基准校核 |
| `carbon.py` | 碳排放流（C-OPF 比例共享：`(diag(P_in)-P_B)w=r_G`，受端测量潮流、线损归属、反向流处理）；绿电属性流与逐时匹配率 |
| `scenario.py` | 可复现输入：系统负荷、风光实际/日前预测、交互负载、批任务（到达/期限/电量/数据量/可迁移）、储能/蓄冷参数、WAN 带宽 |
| `model.py` | 联合 MILP：DC OPF（凸分段发电成本）+ 服务器容量（日前整数变量）+ 任务时空迁移/延期 + 储能/蓄冷 + 碳预算 + 节点碳强度信号 + AC 反馈上界 |
| `ac_feedback.py` | 交流潮流校核、数值灵敏度、受限线路/电压违约的最小负荷削减 LP、公共安全回退规则 |
| `runner.py` | 唯一运行入口：校验 → 基准 → 日前 → 日内滚动（含反馈迭代）→ 消融 → 结果表/报告/manifest |
| `report.py` | 自动生成 `report.md`（主结果、消融、机制明细、复现边界） |
| `configs/base.json` | 主算例配置（可复跑） |
| `configs/stress.json` | 受限线路压力算例配置 |
| `tests/` | 18 个单元测试（AC 潮流 vs PYPOWER、CEF 手算/守恒、场景、MILP、反馈/回退） |

## 4. 模型要点

**时间尺度。** 日前（24 h，1 h 步长，4 个 6 h 慢时标块）决定各站服务器数量
`S_{s,p}`、首批任务/储能/弃电计划；日内以 1 h 为步长滚动求解剩余时域，固定
`S`、传递已执行任务、SOC、剩余碳预算，逐时隙执行首段并重新校核。

**算力侧（Song Eq.(6)–(13) 确定性化）。**
- 交互任务：本地、当 slot 服务，`interactive_mwh[s,t]` 固定；
- 批任务：可空间迁移 + 在 `[到达, 期限]` 内延期，任务守恒 `Σ x + drop = E`；
- 站点能力：`(interactive + x_batch)/Δt ≤ p_load · S`；
- WAN：`Σ data_gb · y ≤ bw · Δt`（按 origin→destination、到达时隙）；
- IT 功率：`P_IT = p_idle·S + (interactive+x_batch)/Δt`；制冷 `P_cool = (PUE-1)·P_IT + ice_ch - ice_dis`；
- 站点净负荷 = IT + 制冷 + 电池充电 − 放电，映射到并网母线；算力 Q 按 `0.1×P` 计入 AC 潮流。

**电网侧。** 无损耗 DC OPF（凸分段成本、支路容量、爬坡、机组出力），加
“网损估计负荷”（由 AC 校核反馈的实际网损迭代修正）。执行时用 AC 潮流得到实际
机组出力（含网损）、节点电压、支路两端容量；AC 越限信息回送日内 MILP。

**碳信号与碳预算。**
- 每时隙用 CEF 计算节点碳强度 `w_b`，站点碳责任 `Σ_s w_{bus(s)}·P_site,s`；
- 节点碳强度作为 MILP 中的软信号项（`w_nodal`），日内逐时隙更新（动态反馈）；
- 系统碳排预算硬约束 `Σ γ_g P_g Δt ≤ cap_remaining + slack`，cap 由同场景
  “无碳预算”方案的实际排放按 `budget_reduction` 标定，日前/日内滚动扣减；
- 报告同时给出系统排放（tCO₂）、数据中心网购电碳责任（tCO₂）与逐时绿电匹配率。

**目标函数（MWh 当量加权）。**
```
J = 1.0·弃电量(MWh) + 1e-6·运行成本(CNY) + 2e-6·系统排放(t) + 2e-4·节点碳信号(t)
    + 惩罚(任务未完成、碳预算松弛、AC 反馈松弛)
```
弃电为首要目标；成本与排放为次级量纲统一项；交互任务不可丢（数据中固定服务）。

**AC 反馈（任务书 §2 交流潮流反馈）。**
1. 对日内 MILP 的候选解做 AC 潮流，检查 `V∈[0.94,1.06]` 与 `|S|≤rating`；
2. 若有越限：数值扰动得到 `∂loading/∂P_site`、`∂V/∂P_site`，解小 LP 求最小站点负荷削减，
   形成下一轮 MILP 的 `site_net` 上限；对受限支路在 DC 约束中降额；必要时对过电压
   母线追加新能源出力上限；
3. 重解并复核，记录候选、迭代、收敛状态；
4. 若达到最大迭代仍越限（或该方案关闭反馈），执行**统一的公共安全回退**：
   先按灵敏度 LP 削减新能源出力（优先，避免负荷损失），再依次削减电池充电→蓄冰充电→
   批任务执行（回退为未完成/超期）→交互负荷；仍不满足时用成本最小 OPF 重调度，
   最后才将站点负荷与新能源清零。记录回退次数、各路削减电量与对任务完成率的影响。
   两个对照方案使用同一回退规则。
5. 若日内 MILP 在滚动中因已执行状态/反馈上界/碳预算残余而不可行，按固定顺序做
   应急松弛并记录：爬坡边界→AC 反馈上界→剩余碳预算→应急任务缺口（最后手段，
   罚金 50 MWh 当量/MWh），避免把“求解器不可行”误当成“方案失败”。

## 5. 输出文件

`results/v70_lcc/<run>/` 下：

| 文件 | 内容 |
| --- | --- |
| `summary.csv` | 基准 + 各方案主指标（弃电、排放、碳责任、绿电匹配、成本、完成率、回退、AC 越限） |
| `comparison_line_feedback.csv` | 有无线路反馈配对差值 |
| `comparison_carbon_budget.csv` | 有无碳预算配对差值 |
| `<arm>/slots.csv` | 逐时隙负荷、弃电、排放、碳责任、绿电匹配、AC 校核前后指标、回退 |
| `<arm>/dispatch.csv` | 逐时隙机组出力、风光接纳、站点净负荷与储能 |
| `<arm>/tasks.csv` | 每个任务的执行量、执行站点、迁移、是否按期完成 |
| `<arm>/nodal_ci.csv` | 逐时隙逐母线节点碳强度 |
| `<arm>/ac_checks.csv` | 逐时隙 AC 校核前后最大负载率、电压、越限数、回退记录 |
| `<arm>/iterations.csv` | 每次 MILP/AC 迭代的时隙、状态、负载率、电压、越限数 |
| `<arm>/metrics.json`, `<arm>/da_plan.json` | 方案指标与日前计划 |
| `benchmark/` | Liu 式基准检查点（OPF+CEF+常规数据中心负荷） |
| `validation_checks.json` | AC 潮流 vs PYPOWER、碳流守恒校核 |
| `config_used.json`, `scenario_metadata.json`, `parameter_registry.csv` | 输入、场景、参数来源登记 |
| `report.md`, `manifest.json` | 自动报告与运行清单 |
| `logs/run.log` | Python 编排/迭代/AC 校核日志（Gurobi 状态另见 `metrics.json`/`iterations.csv`） |

## 6. 实测结果（2026-12-07，seed 20261207）

主算例 `results/v70_lcc/base_run6`（24 时隙，30 个批任务）：

| 方案 | 弃电 MWh/% | 系统排放 tCO₂ | DC 碳责任 t | DC 绿电匹配 | 总成本 CNY | 回退 | 候选/最终 AC 越限 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| benchmark（常规 OPF+CEF） | 49.70 / 1.72% | 3196.7 | — | 32.97% | 148,951 | 0 | 7 处越限（1.078） |
| linked（完整联动） | 19.91 / 0.69% | 2879.9 | 305.9 | 48.50% | 159,241 | 1 | 20 / 0 |
| no_carbon_budget | 17.38 / 0.60% | 2983.8 | 328.7 | 47.72% | 157,693 | 1 | 16 / 0 |
| no_line_feedback | 429.24 / 14.84% | 3004.8 | 347.9 | 38.77% | 177,955 | 20 | 20 / 0 |

- 线路反馈：相对关闭反馈，弃电 −409.33 MWh、系统排放 −124.91 t、成本 −18,714 CNY（−10.5%）、DC 绿电匹配 +9.74 pp、回退 20→1；反馈在候选阶段消除 19/20 个 AC 越限时隙。
- 碳预算：相对无预算，排放 −103.88 t（−3.48%）、成本 +1,548 CNY（+0.98%）、DC 碳责任 −22.84 t（−6.95%）；cap=2894.30 t，最终排放 2879.93 t。
- 压力算例 `results/v70_lcc/stress_run7`：线路反馈使弃电由 396.89 降至 93.17 MWh、成本由 148,263 降至 135,188 CNY、回退 14→3；关闭反馈时排放超预算约 99.7 t。压力场景下批任务完成率约 99.5%（1.1 MWh 应急缺口）。
- **成本口径警示**：benchmark 是“纯成本最小 + 固定数据中心负荷 + 无 AC 回退”的文献检查点，服务算力电量 834.9 MWh（联动 941.2 MWh），且有 7 个 AC 越限时隙；因此其成本（148,951 CNY）不是同口径经济性基线。给 benchmark 施加相同 AC 回退的说明性核算约为 152,717 CNY / 弃电 164.95 MWh / 排放 3313 t。同目标口径下：碳预算 +0.98% 成本换 −3.48% 排放；线路反馈 −10.5% 成本、−95% 弃电。

## 7. 校核与复现边界

- **AC 潮流**：与 PYPOWER `runpf(case14)` 对比，Vm/Va/Qg 误差 <1e-6；
  `case14.m` 自带 Vm/Va 是 CDF 舍入状态（差 1.3e-3 pu），不作校核目标。
- **碳流守恒**：`Σ 发电排放 = Σ 负荷碳责任 + Σ 线损碳责任`，逐时隙相对残差 ~1e-15。
- **功率平衡/任务守恒/SOC/期限/线路容量**：`tests/test_model.py` 与运行时 `summary.csv` 校核。
- **不可对标**：Liu 摘要的 4 组数字（−19.778%、5.996%→1.210%、40.896→11.448 tCO₂、0.449→0.465）
  依赖未公开参数与基准定义，报告仅作文献参照，不声称复现。
- **未建模**：能量–碳联合市场出清（Song 亦无）、储能碳足迹（C-OPF 水箱/LCG 模型）、
  N-1/动态稳定、绿证/输电权交易、SAC 与 Wasserstein-DRCC。



