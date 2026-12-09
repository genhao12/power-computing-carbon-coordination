# 任务书：v70_lcc_v4 论文发表级重构与全量实验闭环（AGENT_TASK_PAPER_V1）

> **归档说明**：原始 `AGENT_TASK_PAPER_V1.md` 未随仓库提供。本文件由本次会话收到的任务书正文、红线约束与两轮验收指令整理归档；
> 其中第 2 节红线约束与第 5 节追加指令逐字保留，第 1/3/4 节为任务书条目化复述。若与纸质/原始任务书存在差异，
> 以原始任务书为准，并在修改本文件时保留修订记录。

## 1. 背景与唯一代码基线

- 工作目录：当前仓库根目录；唯一开发基线为 `v70_lcc_v4/`。
- 输出目录：所有新实验统一输出至 `results/paper_final/`，不得覆盖或混用 `results/v70_lcc_v2/`。
- 运行环境：Windows；Python `D:\Anaconda\python.exe`（3.9.13），gurobipy 10.0.1，numpy 1.24.4，pandas 2.3.3，pytest 7.1.2。
- 论文目标：在已通过 PYPOWER 校验的 IEEE 14 节点电–算–碳协同模型上，完成 M0–M5 对照协议、事前碳约束、
  运行统计、全量实验（exp1–exp4）、论文级图表与正文，形成可复现闭环。
- 唯一基线目录之外的 `v70_lcc_v5/`、`docs_v5/`、`paper/` 既有内容不得被本次任务覆盖或混用。

## 2. 红线约束（逐字保留）

- 1. **禁改物理核**：禁止修改已通过 PYPOWER 校验（误差 < 1e-9 pu）的 AC 潮流计算核与 CEF 碳流守恒方程（残差 < 1e-12）；
- 如确需调整接口，必须先报告并等待确认。
- 2. **严禁伪造或降级结果**：Gurobi 求解失败或不可行时，必须如实暴露日志并排查建模原因，严禁 mock 数据、放宽 AC 越限容差或跳过零容差回退。
- 4. **准确命名不确定性方法**：将 `dro_reserve.py` 接入后的方案统一命名为 `risk_aware`（WGAN-guided risk-aware reserve），禁止在代码、图表或文档中宣称其为“Full Two-Stage Wasserstein DRO”。
- **每完成一个 Milestone 必须立即停止**，输出验收证据，等待人工指令后再进入下一阶段。
- **验收门禁（必须全部通过）**：
- 4. **建议的 Git Commit Message**

## 3. Milestone 任务分解

**Milestone 1：M0–M5 对照协议 + 事前碳约束 + 运行统计 + 单日冒烟**

- 在 `runner.py` 与配置加载逻辑中固化六组模式：`M0_benchmark`、`M1_fixed_task`、`M2_no_carbon`、
  `M3_no_ac_fb`、`M4_linked`、`M5_risk_aware`；每组模式显式声明碳信号/碳约束、线路反馈、固定任务、
  储能调度、风险备用、迁移开关。
- `price_driven` 机制：`lambda_c * 节点碳强度` 以 `carbon_price_cny_per_t` **事前写入目标函数**，
  删除“无预算方案排放 ×97%”的事后标定；`exogenous_cap` 以 `carbon.exogenous_cap_reduction` 相对
  M0 基准排放施加硬上限。
- 主实验剥离电–算–热支线：`heat.enabled=false`，热回收代码保留、仅附录脚本显式开启。
- 输出 `runtime_metrics.json`：MILP 耗时、Gurobi 耗时、日前/日内耗时、AC 反馈轮次、求解次数、
  求解器状态分布、回退次数。
- 验收：现有单元测试全部通过，并为 M0–M5 与 `carbon_mechanism` 新增至少 4 项单测；用 `base.json`
  跑通 M0–M5 单日冒烟，最终 AC 严格校核未通过时隙数均为 0；`acceptance.py` 独立重算误差 < 1e-4；
  `summary.csv` 含 M0–M5 全部行，`runtime_metrics.json` 含“MILP 耗时 / 日内耗时 / AC 反馈轮次 / 回退次数”；
  所有新实验输出至 `results/paper_final/`。

**Milestone 2：全量论文实验**

- `configs/ieee39_base.json`、`configs/ieee39_stress.json`：基于 MATPOWER case39，布置 5–6 座数据中心，
  复用现有 DC 参数模板；输出相对 IEEE14 的扩展性与运行效率。
- `run_paper_experiments.py` 批量入口，支持多进程并行与可配置 Gurobi `MIPGap`：
  - `exp1_main`：IEEE14 base + stress，M0–M4 全消融。
  - `exp2_sensitivity`：M1/M3/M4；扫描 (a) 南部输电走廊支路容量 ×[1.0,0.9,0.8,0.7,0.6]；
    (b) 碳价 [0,50,100,150,200,300] CNY/t；(c) 批任务最大延迟 [0,1,2,4,6,8] h 与可迁移比例
    [0.0,0.2,0.5,0.8,1.0]；(d) 风光渗透率 [0.2,0.4,0.6,0.8]。
  - `exp3_risk_50d`：50 日真实/WGAN 场景，M1/M2/M4/M5；统计均值/中位数/P95/CVaR95/完成率。
  - `exp4_ieee39`：IEEE39 base + stress，M1/M3/M4 运行时间、AC 轮次与核心指标。
- 验收：`exp1_main` 与 `exp4_ieee39` 的 `acceptance.py` 全部通过；`summary.csv` 与 `runtime_metrics.json`
  完整；所有扫描点最终 AC 越限 0 时隙、无 NaN/缺失行；exp3 统计完整；IEEE39 可复现。
- 并行与求解器：`exp3_risk_50d`、`exp4_ieee39` 配置多进程；Gurobi `MIPGap=1e-3`。

**Milestone 3：图表与一键流水线**

- 按统一术语与配色生成论文图（系统架构、M0–M4 主消融、碳价/支路容量/延迟扫描、50 日风险统计、
  IEEE39 扩展性），输出 300 dpi PNG/PDF 并回填论文。
- `run_all.ps1`：从原始数据到图表可一键复跑。

**Milestone 4：论文稿与数值一致性**

- 按期刊结构完成论文全文（摘要/引言/方法/算例/结果/讨论/结论/复现边界）。
- 全部结论必须与结果文件一一对应，禁止硬编码或"美化"数值；图表与正文数值可追溯。

## 4. 交付物与提交要求

- 代码、配置、实验输出、图表、论文稿、复现说明与参数来源登记。
- Git 提交信息需包含改动范围与验证结论（建议格式见每轮汇报第 4 节）。
- 每完成一个 Milestone 立即停止并汇报验收证据，等待人工指令后再进入下一阶段。

## 5. 追加指令（逐字保留）

### 5.1 Milestone 1 验收通过后的 3 项小调整

> Milestone 1 整体验收通过（物理核未动、40 项单测与 acceptance.py 均通过，0 AC 越限，执行期零容差严格 AC 回退保留）。
>
> 但在正式 Commit 并进入 Milestone 2 之前，请先确认并完成以下 3 项小调整：
> 1. **碳价作用域修正（解决 M4 相对 M1 的网内碳泄漏）**：
>    - 在 `m1_smoke` 中，`M4_linked` 虽然把 DC 绿电匹配率从 36.31% 提到 43.92%、成本降了 1.6 万元，但系统总排放（3183.5 t）反而高于 `M1_fixed_task`（3054.9 t），原因是 `lambda_c=50` 仅作用于 DC 负荷，导致系统级 MILP 用廉价煤电替代了高价低碳机组。
>    - 请将 `price_driven` 扩展为支持 `carbon_scope`: `"system_plus_dc"`（默认，全网发电排放按 `lambda_c` 计价，同时保留 CEF 节点碳强度用于 DC 碳责任核算与引导）与 `"dc_only"`（保留用于对比），并将 `base.json` / `stress.json` 的默认碳价调整为 `150 CNY/t`（对标 Liu et al. 2026）。请重跑一次 `m1_smoke` 与 `acceptance.py`，核对 M1→M4 是否实现系统减排与降弃电双优。
> 2. **确认 M5 口径**：
>    - 同意 `risk_aware.apply_to = "forecast"`（日前保守降额、日内按实际出力滚动）。请同时核查并汇报：当前 `base.json` 与后续 `exp3_risk_50d` 中，日前预测与日内实际之间是否已有风光预测误差（若无，需在 `exp3` 中加入合理预测误差，避免 M4 具备“完美预测”的不公平优势）。
> 3. **落盘与提交**：
>    - 将本次任务书正文保存为仓库根目录 `AGENT_TASK_PAPER_V1.md`，完成上述小修并确认 40+ 单测与 `acceptance.py` 通过后，按你建议的 commit message 提交 Milestone 1。
>
> 完成以上 3 项后，请直接开始执行 **Milestone 2**（注意为 `exp3_risk_50d` 和 `exp4_ieee39` 合理配置多进程并行与 Gurobi `MIPGap=1e-3`），完成后立即停止并按 4 项标准格式汇报结果。

## 6. 修订记录

| 日期 | 变更 | 说明 |
|---|---|---|
| 2026-12-09 | 归档 | 建立本文件；记录 Milestone 1 验收与 3 项小调整；碳价作用域扩展为 `system_plus_dc`/`dc_only`，默认 `lambda_c=150 CNY/t`；M5 保持 `apply_to="forecast"`；exp3 的 ERA5 场景启用与 base 相同的 AR(1) 风光预测误差。 |
