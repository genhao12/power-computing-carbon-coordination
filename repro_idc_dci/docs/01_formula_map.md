# 公式 → 代码 逐条映射

> 论文公式编号依据 Renewable Energy 256 (2026) 124626 的正文编号。
> 代码路径相对 `src/idc_repro/`。

## 1. 数据中心数据流（3.1 节）

| 公式 | 内容 | 代码位置 | 说明 |
|---|---|---|---|
| (1) | `z_p = u_in + w_in + Σ_{td∈Tdelay} w_out(t−td)` | `model.py:build()` 数据流段 | 实现为 `z_p − u_in + w_out[t] − Σ_d w_out[t−d] = y[t]`，其中 `w_in = y − w_out[t]` |
| (2) | `Σ_n x = Σ_n(u_in+u_out)`；`Σ_n y = Σ_n(w_in+w_out)` | 同上 | 交互数据用**池化**口径：`Σ_n u_in[n,t] = Σ_n x[n,t]`，`u_out[n,t] ≥ x[n,t] − u_in[n,t]`；批数据用**逐站**口径：`w_in = y − w_out` |
| (3) | `Σ_n u_out(tmax)=0`，`Σ_n w_out(tmax)=0` | 同上 | 交互数据：`t=24` 强制 `u_out=0`；批数据：`t ≥ T−Tdelay` 强制 `w_out=0` |
| (4) | 日总量守恒 | 由 (1)+(3) 自动满足 | 望远镜求和，见 `tests/test_model_consistency.py::test_deferral_horizon` |

## 2. 服务器功率与 QoS（3.1 节）

| 公式 | 内容 | 代码位置 | 说明 |
|---|---|---|---|
| (5) | `P_DC = (P_peak−P_idle)·z_p/λ + n·P_idle` | `model.py` 电气平衡 + `solve()` 的 `p_dc` | 无需引入 `P_DC` 变量，直接展开为 `z_p`/`n` 的线性式 |
| (6) | `n ≤ N` | `model.py` `plane("n_srv", ub=C.N_SERVERS)` | — |
| (7) | `z_p ≤ U_max·λ·n` | `model.py` `add_le({zp: SRV_PER_UNIT/U_MAX, n: -1}, 0)` | `SRV_PER_UNIT = 1e6/λ`，把"数据单位"换成"服务器台数" |
| (8) | M/M/1 稳定性 `λ − z_p/n ≥ 1/T_max` | **未实现**（见 `02_assumptions.md` §2） | 两种 λ 口径下都被 (7) 蕴含；若按字面单位会与 (7) 冲突 |
| (9) | 服务器功率上下界 | 隐含在 (5)+(6) | — |

## 3. 储能与蓄冰空调（3.2 节）

| 公式 | 内容 | 代码位置 | 说明 |
|---|---|---|---|
| (10) | `E_S(t+1) = E_S(t) + η_S P_char − P_disc/η_S` | `model.py` EES 递推 | `soc_ees[ti]` 定义为**第 ti 小时末**的 SOC |
| (11) | `XS,char=0 (t∉Tvalley)`，`XS,disc=0 (t∈Tvalley)`，`XS,char+XS,disc≤1` | `model.py` 变量上界 | 见 `02_assumptions.md` §5：两个 0-1 变量被时段**完全决定**，故用变量上界替代 |
| (12) | `P_AC = (R_AC+R_Making)/η_C` | `model.py` 电气平衡 `r_ac/COP + r_make/COP` | — |
| (13) | `E_IS(t+1) = (1−η_IS)E_IS(t) + η_Making R_Making − R_Melting/η_Melting` | `model.py` IS 递推 | 含 3 %/h 自损 |
| (14) | 蓄冰空调 6 条约束 | `model.py` ISAC 段 | `X_AC=0, t∈Tvalley` **未实现**（与 (36) 冲突，见 `02_assumptions.md` §6）；`X_Making+X_Melting≤1` 由时段互斥自动满足 |

## 4. 光伏（3.2 节）

| 公式 | 内容 | 代码位置 |
|---|---|---|
| (15) | `P_PV = 0.9·Q_PV·(I/I_std)·[1+α(T_surf−T_std)]` | `profiles.py::pv_availability()` |
| (16) | `T_surf` 的 NOCT 型表达式 | 同上 |

## 5. 碳流（3.3 节）

| 公式 | 内容 | 代码位置 | 说明 |
|---|---|---|---|
| (17) | 支路碳流率 `P_{p,q}·ρ_{p,q}` | `cef.py::nodal_carbon_intensity()` | — |
| (18) | `e_q = (P_G,q ω_q + Σ_in P·e_p)/(P_G,q + Σ_in P)` | 同上，组装成线性方程组 `(I−A)e = b` | 直接解析求解，可处理**有环**潮流；Gauss-Seidel 不行 |
| (19) | 节点碳势定义 | 同上 | — |
| (20) | `ρ_{p,q} = e_q (P≥0)` / `e_p (P<0)` | 同上，按支路潮流符号定向 | — |

碳守恒校验：`cef.check_carbon_conservation()`，无网损时要求
`Σ_k load_k·e_k = Σ_g P_g·ω_g`。8 个 Case 全部满足（相对误差 < 1e-9），
见 `tests/test_model_consistency.py::test_cef_conservation`。

## 6. 跨区互补性（3.4 节）

| 公式 | 内容 | 代码位置 |
|---|---|---|
| (21) | 标幺化 | `complementarity.py::_normalise()` |
| (22) | `r_WT = Q_WT/(Q_WT+Q_PV)` | `complementarity.py::complementarity()` |
| (23) | 合成出力 | 同上（作为中间量） |
| (24)-(25) | 权重 `d_WT, d_PV`（ε=0.8） | 同上 |
| (26) | 四种差分 | 同上，**按下标 j−i 还原**（见 §7） |
| (27) | `σ^{WT→PV}`, `σ^{PV→WT}` | 同上 |
| (28) | `σ^{day}` | 同上 |

## 7. 两阶段目标（3.5 节）

| 公式 | 内容 | 代码位置 | 说明 |
|---|---|---|---|
| (29)-(31) | 购电成本 `Σ λ_buy(t)·P_grid(t)` | `model.py` 目标函数 | TOU 电价 ×1000（元/kWh→元/MWh） |
| (32) | 维护成本（PV/EES/AC/IS） | 同上 | 逐项系数来自表 3 |
| (33) | 服务器启停成本 | `model.py` 的 `ss[]` 变量 + `model.py:solve()` 的 `c_startstop` | **改为 Σ\|Δn\|**，见 `02_assumptions.md` §3 |
| (34) | 第一阶段目标 `F1` | `build(case=..., e_node=None)` | — |
| (35) | 第二阶段目标 `F2 = F1 + λ_C·Σ P_grid·e` | `build()` 末尾的碳价项 | — |
| (36) | 功率平衡 + 热平衡 | `model.py` 电气平衡/热平衡两行 | — |
| (37) | 机组出力上下界 | `ieee14.py::solve_dc_opf()` 的 `bounds` | — |
| (38) | 线路容量 | 同上 `A_ub/b_ub` | 全部 20 条支路统一 13 MW |
| (39) | Big-M 线性化 | **不需要** | 所有乘积均为 `0-1 × 有界连续`，本身已线性；采用更紧的形式 `P ≤ P_max·X` |

## 8. 表 5 的 8 个 Case

`config.py::CASES`：`CaseSwitch(power, cooling, data, carbon)`。
- `power`：EES 可调度（表 5 全部为 ✓）
- `cooling`：蓄冰空调可调度
- `data`：时空数据调度
- `carbon`：是否把碳交易计入目标（第二阶段）

## 9. 两阶段迭代（Fig. 3）

```
Stage 1  IDC 最小化 F1（无碳信号）
         ↓ 聚合 P_grid
         DC OPF（24 小时）→ 潮流
         ↓
         CEF → 节点碳势 e(k,t)
         ↓
Stage 2  IDC 最小化 F2 = F1 + λ_C Σ P_grid·e
         ↓ 聚合 P_grid'
         → 重新 OPF/CEF → e'
         if max|e'−e| < ε: 停
```

代码：`twostage.py::run()`。收敛判据 `CV_TOL=1e-6`，阻尼 `CV_DAMPING=0.5`，
上限 `CV_MAX_ITER=40`。**本文算例下不收敛**，见 `05_convergence.md`。
