# 04 实验设计与运行

## 1. 七个案例（对应原文 Table 1）

| Case | 碳市场 | 空间柔性 | 时间柔性 | 不确定性处理 | 慢时间尺度 |
|---|---|---|---|---|---|
| 1 | ✗ | ✗ | ✗ | 确定性 | 固定服务器 |
| 2 | ✗ | ✓ | ✗ | 确定性 | 固定服务器 |
| 3 | ✗ | ✓ | ✓ | 确定性 | 固定服务器 |
| 4 | ✓ | ✓ | ✓ | 确定性 | 固定服务器 |
| 5 | ✓ | ✓ | ✓ | 样本平均 CVaR（ρ=0） | 固定服务器 |
| 6 | ✓ | ✓ | ✓ | Wasserstein DR-CVaR | 固定服务器 |
| 7 | ✓ | ✓ | ✓ | Wasserstein DR-CVaR | SAC 自适应 |

代码：`config.CASES`；驱动：`run_all.main`。

## 2. 指标定义

- **日运行成本** `C_op = C_econ + w_c·C_carbon`（式 (43)），
  其中 `C_econ` 含购售电、发电、储能、功率结算、备用与迁移；
- **碳排放**：`Σ_t (EF_grid·Pbuy + EF_gen·Pg)·Δt`，单位 tCO₂；
- **SLA 罚金（样本外）**：在 300 个测试日上按计划执行，
  `π_int·E[unserved_int] + π_bat·E[unserved_bat]`；
- **违反概率**：式 (26)/(27) 在测试集上的经验频率（`model.out_of_sample`）；
- **鲁棒性溢价**：Case 6 与 Case 4/5 的成本差；
- **空闲 IT 能耗**：`Σ_t Σ_d p_idle·S̄_d,t·Δt`（固定 vs SAC）；
- **Shapley 节省**：`φ_m`，账单 `c({m}) − φ_m`。

## 3. 数据与规模

| 项 | 值 |
|---|---|
| 时段 | 24 h，Δt=1 h |
| 微电网 | 5 个，负荷峰值合计约 4.9 MW（`SIZE_SCALE=2.20`） |
| 数据中心 | 5 个，服务器上限 1,155 / 2,079 / 2,841 / 3,696 / 2,448 |
| 固定配置 | `0.9·S_max`（Case 1-6） |
| 日名义负荷 | 约 96 MWh |
| 日新能源可用量 | 约 78 MWh |
| 日交互式到达 | 约 465 Mreq |
| 日批处理到达 | 约 339 Mreq |
| 训练/测试样本 | 30 / 300 |

（具体数值由 `results.json` 的 `cases` 段给出。）

## 4. 运行方式

```powershell
# 完整实验（约 3-8 分钟）
$env:PYTHONPATH = "…\repro_bt_dro_pcc\src"
& "D:\Anaconda\python.exe" -m bt_dro.run_all --stage all

# 只重跑图
& "D:\Anaconda\python.exe" -m bt_dro.figures

# 测试
& "D:\Anaconda\python.exe" -m pytest tests -q
```

产物：

- `results/results.pkl` / `results.json`：全部数值结果；
- `results/figures/*.png|pdf`：13 张图；
- `results/RESULTS.md`：结果表；
- `results/VERIFICATION.md`：29 项自检结论（`python -m bt_dro.verify`）；
- `results/prev/run_a.json`、`run_b.json`：两次独立运行的结果快照（确定性证据）；
- `src/src/data/dataset.npz`：固定种子数据集。

## 4.1 自检验证

`verify.py` 独立于求解器复核：目标函数重构、排放一致性、确定性/DRCC 的
违反概率次序、ρ 单调性、碳机制方向、Shapley 效率性、SAC 配置边界与降幅、
产物完整性，并运行完整 pytest 套件。全部通过后才视为复现完成。

## 5. 对照原文的图表

| 本复现图 | 原文图 | 内容 |
|---|---|---|
| fig04_case_summary | Fig. 4-6 | 七案例成本/排放/SLA 罚金 |
| fig07_power_balance | Fig. 7 | 协同案例功率平衡 |
| fig08_spatial | Fig. 8 | 空间工作负载再分配 |
| fig09_temporal | Fig. 9 | 时间维度批处理调度 |
| fig10_carbon | Fig. 10 | 碳流与碳权交易 |
| fig12_reliability | Fig. 12 | 样本外违反概率 |
| fig13_rho_sweep | Fig. 13-14 | ρ 敏感性 |
| fig15_idle | Fig. 15 | 固定 vs SAC 服务器配置 |
| fig16_admm | Fig. 16 | ADMM 收敛（热启动验证） |
| fig_shapley | Table 2 | 联盟节省的 Shapley 分摊 |
| fig_price_signals | Fig. 11/17 | 风险感知价格信号 |
| fig_trends | Fig. 4 | 七案例成本-排放趋势 |
| fig_sac_training | — | SAC 训练曲线 |

## 6. 可重复性检查清单

1. `src/src/data/dataset.npz` 删除后重跑，结果逐位一致（固定种子）；
2. 每个案例的目标值与 `costs` 重构一致（测试覆盖）；
3. DRCC 约束在最优点满足（测试覆盖）；
4. Shapley 效率性成立（测试覆盖）；
5. `results.json` 中同时保留原始值与论文对照值，便于逐项核对。
