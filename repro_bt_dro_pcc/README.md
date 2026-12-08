# 复现：Bi-timescale distributionally robust optimization for power-computing-carbon coordination in multi-microgrids with data centers

- **原文**：Song et al., *Applied Energy* 426 (2026) 128602
- **复现等级**：**B 级（机制级复现）**——模型结构、DRCC 重构、SAC 预配置、
  ADMM 分解与 Shapley 结算均按原文实现；原文未公布的测试系统与参数按
  Table 2 量级标定，绝对数值不可直接比对，比较相对趋势与百分比。
- **结论**：核心机制（空间/时间柔性、碳市场、Wasserstein DRCC、SAC、Shapley）
  全部复现且方向一致；整体成本降幅未达原文 32.3%（本复现约 6-9%），
  原因见 [`docs/05_deviations.md`](docs/05_deviations.md)。

## 目录

```
repro_bt_dro_pcc/
├─ src/bt_dro/
│  ├─ config.py        参数、案例、论文对照值
│  ├─ data.py          名义曲线 + 相关不确定性生成器（固定种子）
│  ├─ model.py         快时间尺度 DRCC 模型、DR-CVaR 重构、筛选、样本外评估
│  ├─ admm.py          近端自适应 ADMM（局部子问题 + 共识投影）
│  ├─ sac.py           SAC 日前服务器预配置（区块环境 + 训练/评估）
│  ├─ settlement.py    联盟成本、Shapley 分摊、价格信号
│  ├─ figures.py       13 张论文图
│  ├─ report.py        自动生成 results/RESULTS.md
│  └─ run_all.py       全流程驱动
├─ tests/              26 个 pytest 用例
├─ docs/               01 模型 / 02 假设 / 03 算法 / 04 实验 / 05 偏差
├─ src/src/data/dataset.npz    固定种子数据集（可删除后重建）
└─ results/            results.pkl/json、RESULTS.md、VERIFICATION.md、figures/
```

## 快速开始

```powershell
$env:PYTHONPATH = "R:\支撑绿电消纳的电-算-碳协同联动机制\repro_bt_dro_pcc\src"
$py = "D:\Anaconda\python.exe"      # 需 gurobipy 10.0.1（Gurobi 10 license）

# 1. 全流程（约 3-8 分钟：7 案例 + SAC 训练 + Shapley + ρ 扫描）
& $py -u -m bt_dro.run_all --stage all

# 2. 图表（写入 results/figures）
& $py -m bt_dro.figures

# 3. 结果报告（写入 results/RESULTS.md）
& $py -m bt_dro.report

# 4. 自检验证（27 项独立检查 + pytest，写入 results/VERIFICATION.md）
& $py -m bt_dro.verify

# 5. 测试
& $py -m pytest tests -q
```

## 复现内容

| 模块 | 内容 | 代码 |
|---|---|---|
| 快时间尺度 | 5 MG + 5 DC 的功率-算力-碳耦合调度，24 h 逐时 | `model.FastModel` |
| 不确定性 | 负荷/新能源/交互式/批处理到达四类相关不确定性 | `data.simulate_days` |
| Wasserstein DRCC | 数据驱动模糊集 + DR-CVaR 重构 + 约束筛选 | `model._add_drcc`、`screening_pairs` |
| 慢时间尺度 | SAC 学习 6 个 4 h 区块的服务器数 | `sac.py` |
| 分布式 | 近端自适应 ADMM（互济 + 跨 MG 工作负载共识） | `admm.py` |
| 结算 | 32 联盟成本、Shapley 节省、风险感知电价 | `settlement.py` |

## 关键结果（详见 `results/RESULTS.md`）

| 指标 | 原文 | 本复现 |
|---|---|---|
| 日运行成本（Case 1 → Case 3） | 空间柔性最大降幅 | 79,848 → 69,780 CNY（−12.6%） |
| 日运行成本（Case 1 → Case 7） | −32.3% | −11.6%（79,848 → 70,557 CNY） |
| 碳排放（Case 1 → Case 7） | −27.7% | −6.6%（105.1 → 98.1 tCO₂） |
| SLA 罚金（Case 1 → Case 7） | −75.4% | −71.1%（27,767 → 8,020 CNY） |
| 空闲 IT 能耗（SAC vs 固定） | −13.0% | −12.3%（26.40 → 23.15 MWh） |
| 样本外功率违反概率（确定性 → DRCC） | 显著下降 | 49.4% → 3.7% |
| 样本外 SLA 违反概率（确定性 → DRCC） | 显著下降 | 50.1% → 2.2% |
| ρ=0 → 0.2 的功率违反概率 | 单调下降 | 5.1% → 0.1%（成本 73,756 → 75,191） |
| 大联盟节省 / 最大受益 MG | 3,216.6 CNY / MG3 1,086.9 | 19,640 CNY / MG4 8,059 |

- **SHAP 结算**：MG3 节省比例最高（79.9%），MG4 绝对节省最大（8,059 CNY）；
- **ADMM**：实现完整但本文算例未收敛（诊断 run 的 gap 不可用于结论），
  见 `docs/05_deviations.md` D-07。

## 与原文的差异

逐条登记于 [`docs/05_deviations.md`](docs/05_deviations.md)。最重要的三条：

1. **测试系统参数未公布** → 按 Table 2 成本占比与量级标定，绝对成本不可比；
2. **原文式 (1) 为等式平衡**，式 (26)-(27) 的风险裕度无处安放 →
   引入容量备用 `r_bal` 与服务预留 `res` 两个显式裕度变量（已登记）；
3. **ADMM**：近端项在原始量纲下数值不可用（已禁用）；冷启动振荡、
   热启动未完全复现集中式最优，故不用于数值结论。

## 环境

- Python 3.9（Anaconda），`gurobipy 10.0.1` + Gurobi 10 license（必需）
- `numpy`、`scipy`、`matplotlib`、`torch`（CPU 即可）、`pytest`
- 单机 8 线程；全流程峰值内存 < 2 GB

## 引用

```bibtex
@article{song2026bitimescale,
  title   = {Bi-timescale distributionally robust optimization for power-computing-carbon
             coordination in multi-microgrids with data centers},
  journal = {Applied Energy},
  volume  = {426},
  pages   = {128602},
  year    = {2026}
}
```
