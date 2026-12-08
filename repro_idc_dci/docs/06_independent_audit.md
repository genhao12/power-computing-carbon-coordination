# 独立审计报告：Liu et al. (2026) 复现代码

> **审计对象**：`repro_idc_dci/`（论文 *Harnessing dynamic carbon intensity for energy-data
> co-optimization in internet data centers*, Renewable Energy 256 (2026) 124626）
> **审计日期**：2026-12-07
> **审计人**：独立审计员（只读）
> **审计方式**：逐行静态审计 + 公式反推 + 在内存中重跑模型/读取已保存结果 + 对未公开假设做扰动实验
> **只读声明**：除本文件外，未修改 `src/`、`tests/`、`results/`、`data/` 下任何文件。
> 复算使用 `python -B`（禁止写字节码）与 `pytest -p no:cacheprovider`，临时脚本全部放在 `%TEMP%`。

---

## 0. 结论摘要（先给结论）

**分级：仅可作为「趋势复现」，不能作为「方法复现」。**

核心判断：

1. 代码整体是自洽的：CEF 碳守恒闭合到 `1e-15`，IDC 侧功率/热平衡闭合到 `1e-15`，
   18 项 pytest 全通过；8 个 Case 的成本偏差仅 `−2.57 % ~ −0.36 %`，主要机制
   （数据调度降本、碳感知迁移、Case 1–4 几乎无差异）方向正确。
2. 但它不是论文方法的忠实实现：**两阶段在 Case 6/8 按论文算法不收敛**（40 次迭代、
   0.1–1.0 阻尼均未收敛，进入有界循环），报告值取的是第 1 次迭代而非均衡；**Eq.(8) QoS 完全没实现**；
   **Eq.(1) 对批数据重复计数，违反 Eq.(2)/(4) 的数据守恒**；**Eq.(19) 与双向售电没实现**；
   **弃电率存在三套口径**；多个关键输入（λ、DATA_SCALE、燃料成本、线路 13 MW、数据搬移罚）
   是拟合参数而非论文数据。因此表 6/表 7 的绝对数值是"标定到论文值"，不是独立验证。
3. 若把论文的核心可证伪结论逐条检验：收敛性（✗）、SLA 可行性（✗）、
   弃电率 5.996 %→1.210 %（✗，口径不同）、IS 单独贡献 1.65 %（✗，复现 0.28 %）、
   Fig.17 时延↑成本↓（✗，非单调）、Fig.18 中等交互占比最优（✗，单调下降）、
   Fig.19 40 % 渗透率互补性最优（✗，10–40 % 持平后下降）、MILP/Big-M（✗，实际是 LP）
   均不成立。**只有排序、符号和主机制成立。**

**问题统计（本报告正文共 24 条）**

| 严重度 | 条数 | 编号 |
|---|---:|---|
| blocker | 1 | B-01 |
| high | 8 | H-01 … H-08 |
| medium | 10 | M-01 … M-10 |
| low | 5 | L-01 … L-05 |

**最严重 3 条**

1. **B-01**：两阶段在 Case 6/8 不收敛，表 6/表 7 的 Case 8 值取的是非均衡的第 1 次迭代；
   优化时用的碳价信号 `e_used` 与报告时用的 `e_new` 不同，Case 8 碳交易成本被低估约 23 %，
   Case 6 约 19 %。论文"迭代收敛到均衡"的核心贡献在复现中不成立。
2. **H-01**：`model.py:177-183` 在每小时同时回收 `w_out[t-1]` 与 `w_out[t-2]`，
   单个延迟变量被处理两次，导致 `Σz = Σu+Σy+Σw_out`；Case 8 多处理 10.32 个数据单位
   （+1.11 %），直接违反 Eq.(2)/(4)，并污染 Fig.17 的时延敏感性。
3. **H-03**：Table 7 的弃电率不是论文定义的单一口径：`runner` 把 5×1.5 MW 表后光伏计入，
   `figures.fig11` 又只算外网。Case 8 外网弃电实际为 **0.000 %**（论文 1.210 %），
   报告值 1.010 % 几乎全部来自 3.79 MWh 的表后 PV 弃电；Case 1 外网弃电 3.209 %、
   混合口径 7.478 %（论文 5.996 %）。表 7 第一列不可比。

一句话：**这是一份"标定得相当好"的机制复现，但不是论文方法的可信复现；定量结论只能当趋势看，且 Fig.17/18/19 的部分趋势本身也不成立。**

---

## 1. 审计范围与方法

### 1.1 审计材料

| 类别 | 内容 |
|---|---|
| 论文 | `D:\Temp\genhao\paper_repro\paper_full.txt`（2549 行，20 页，公式为乱序抽取） |
| 补充材料 | `D:\Temp\genhao\paper_repro\mmc1.txt`；`data/raw/supp_pages/supp_page1.png`（Fig. A1–A3）；`main_pages/page10-14.png`（表 1–4、Fig. 5–9） |
| 代码 | `src/idc_repro/{config,ieee14,cef,profiles,model,milp,twostage,complementarity,runner,sensitivity,figures}.py`、`scripts/*.py` |
| 结果 | `results/tables/*.csv`、`results/runs/cases.json`、`results/runs/case_arrays.npz`、`results/figures/*.png` |
| 文档 | `docs/01–05`、`README.md` |
| 测试 | `tests/test_model_consistency.py`、`tests/test_digitized_data.py`（18 项） |

### 1.2 方法

1. **公式-代码逐条映射**：按 Eq.(1)–(39) 顺序读公式、读代码、检查索引/符号/单位/边界；
   对论文中明显排版错误的公式（Eq.26/28/33 等）同时检查"照字面实现"和"还原实现"。
2. **数值一致性复算**：直接加载 `results/runs/case_arrays.npz`，独立复算
   - 数据守恒：`Σz_p` vs `Σ(x+y)`，逐时 `z_p` 与 Eq.(1) 右端；
   - 电/热平衡：`p_dc+p_char+p_ac+p_pv_curt = p_grid+p_disc+p_pv`，`r_ac+r_melt = 0.97 p_dc`；
   - SOC 递推、Eq.(7) 利用率边界、启停成本、CEF 守恒；
   - 表 6 恒等式（购电+维护+启停+碳交易=运行成本）。
3. **保守/替代假设实验**（在内存中改 `config`，不写结果文件）：
   - `λ_eff` 取表 2 的 72,000 vs 复现的 7,000；
   - `DATA_SCALE` 0.93 vs 1.0；
   - 燃料 Merit Order 反转（煤/气成本互换）；
   - 线路容量 13 → 130 MW；
   - 非 IDC 负荷 ±10 %；
   - 数据搬移罚 `TRANSFER_PENALTY` 0 / 0.01 / 1.0；
   - 两阶段阻尼 α = 0.1/0.2/0.3/0.5/0.8/1.0；
   - `BATCH_DELAY_MAX` = 0/1/2/3/4/6。
4. **测试套件**：`python -B -m pytest repro_idc_dci/tests -q -p no:cacheprovider` → 18 passed（6.05 s）。
5. **图/补充材料核对**：查看 `page10-12.png` 的表 1/2 与 Fig. 5/6，核对 Table 1 的 "13"、
   Table 2 的 λ/T_max、Fig. 6 的服务器/数据量级、Fig. C1–C7 的轴标签（`figure_meta.json`）。

### 1.3 审计限制

- 论文纯文本是 PDF 乱序抽取，个别公式（尤其 Eq.1/2/19/26/35）只能按上下文还原；
  本报告对"论文本身有歧义"与"代码实现错误"分开标注。
- 论文未公开的输入（外网负荷绝对值、燃料成本、风速曲线、环境温度、IDC 1/4/5 的母线、
  EES/IS 功率上限）无法从论文独立验证；本报告只能检查它们是否被文档化、是否稳健。
- 补充材料图 A1–A3 的数字化由仓库自带的矢量提取脚本完成，本审计只核对了量级/形状，
  没有逐点重做数字化（该脚本的像素→数据标定方法本身是合理的，见 §2.9）。

---

## 2. 公式-代码逐条核对表

结论口径：**一致** = 数学上与论文（按可读的还原）等价；**偏离** = 有实质差异（含"论文写错、
代码按经济/物理含义修正"）；**存疑** = 论文本身歧义或代码选择无法由论文唯一确定。

### 2.1 数据流 Eq.(1)–(4)

| 公式 | 代码位置 | 结论 | 说明 |
|---|---|---|---|
| Eq.(1) `z_p = u_in + w_in + Σ_{td} w_out(t−td)` | `model.py:177-183` | **偏离** | 代码用 `w_in = y − w_out[t]`，逐时 `z = u_in + (y−w_out[t]) + w_out[t−1] + w_out[t−2]`。单个 `w_out[t]` 在 t+1、t+2 两次被回收；全时求和 `Σz = Σu+Σy+Σw_out`。见 H-01。 |
| Eq.(2) 交互/批数据总量守恒 | `model.py:191-197` | **偏离** | 交互数据改成"池化"：`Σ_n u_in[n,t] = Σ_n x[n,t]`，`u_out ≥ u_in − x`；批数据 `w_in = y−w_out` 隐含。见 H-01、M-08。 |
| Eq.(3) `u_out(tmax)=w_out(tmax)=0` | `model.py:198-203` | **一致（加强）** | 交互在 t=24 强制 0；批数据在最后 `BATCH_DELAY_MAX` 小时强制 0，比论文只要求 tmax 更强，必要且合理。 |
| Eq.(4) 日总量守恒 | 无显式约束（`model.py:201-207`） | **偏离** | 交互数据的逐时舰队守恒强于 Eq.(4)；批数据的日总量守恒被 Eq.(1) 的重复计数破坏。`docs/01` 第 13 行称"由 (1)+(3) 自动满足"，数值上为假。 |

### 2.2 服务器功率与 QoS Eq.(5)–(9)

| 公式 | 代码位置 | 结论 | 说明 |
|---|---|---|---|
| Eq.(5) `P_DC=(P_peak−P_idle)z_p/λ+nP_idle` | `model.py:214,219-220,298-300` | **一致** | 用 `SRV_PER_UNIT=1e6/λ_eff` 把数据单位换成服务器台数；λ 用 `λ_eff=7,000`（见 §4.1）。 |
| Eq.(6) `H_DC=η_H P_DC` | `model.py:219-220`（热平衡） | **一致** | 热平衡 `r_ac+r_melt=0.97 p_dc`；`docs/01` 把 Eq.(6) 标成 `n≤N`，标错。 |
| Eq.(7) `z_p/(λn) ≤ U_max` | `model.py:186` | **一致** | `(1e6/λ_eff)/U_max·z_p − n ≤ 0`；18 项测试中利用率全为 0.9。 |
| Eq.(8) M/M/1 `1/(λ−z_p/n) ≤ T_max` | **未实现**（`config.py:80` 的 `T_MAX_S` 是死参数） | **偏离（未实现）** | 代码/文档声称"被 Eq.(7) 蕴含或没有信息量"，这两种说法都错；用 `λ_eff=7,000/h` 时 `1/λ=0.514 s > 0.1 s`，Eq.(8) 对任何 n 都不可行。见 H-02。 |
| Eq.(9) `0 ≤ n ≤ N_DC` | `model.py:129` | **一致** | 上界 10,000；默认连续，`integer_servers=True` 才整数（见 M-03）。 |

### 2.3 储能与蓄冰空调 Eq.(10)–(14)

| 公式 | 代码位置 | 结论 | 说明 |
|---|---|---|---|
| Eq.(10) EES SOC 递推 | `model.py:229-239` | **一致** | `soc_t = soc_{t−1}+η p_char−p_disc/η`；t=1 用初始 0.15；日末=`0.15`（论文未要求，`[X]`）。 |
| Eq.(11) 谷时充电/非谷时放电/互斥 | `model.py:137-148,231-232` | **偏离/存疑** | 时段互斥用变量上界精确实现（合理）；但 SOC 下界用 `0.15`（表 3），论文 Eq.(11) 是 `0.2·ES_max=0.30`。见 M-01。 |
| Eq.(12) `P_AC=(R_AC+R_Make)/η_C` | `model.py:225-226` | **一致** | 电平衡里加 `r_ac/COP + r_make/COP`。 |
| Eq.(13) IS SOC 递推 | `model.py:241-252` | **一致** | `E_t=(1−0.03)E_{t−1}+0.92 R_make−R_melt/0.92`；日末循环约束同 EES（`[X]`）。 |
| Eq.(14) ISAC 六条约束 | `model.py:140-149,256` | **偏离（必要）** | `X_Making=0 (t∉valley)`、`X_Melting=0 (t∈valley)` 保留；`X_AC=0 (t∈valley)` 未实现——否则谷时热平衡不可行（论文自相矛盾，`docs/02 §6` 已说明）。另外压缩机上限用 `AC_CAP·COP=27.5 MW_th`（见 M-02）。 |

### 2.4 光伏 Eq.(15)–(16)

| 公式 | 代码位置 | 结论 | 说明 |
|---|---|---|---|
| Eq.(15) `P_PV=0.9Q_PV(I/I_std)[1+α(T_surf−T_std)]` | `profiles.py:55-66` | **一致** | 0.9 系数、α=−0.0045、T_std=25 对得上；结果 clip 到 `[0,Q_PV]`。 |
| Eq.(16) `T_surf` NOCT 型公式 | `profiles.py:61-65` | **一致** | `T_a + ΔT_std·(I/I_std)·[1−η(1−αT_std)/0.9] / [1+ΔT_std·αηI/(0.9I_std)]`。环境温度 `[X]`（`profiles.py:49-52`）。 |

### 2.5 碳流 CEF Eq.(17)–(20)

| 公式 | 代码位置 | 结论 | 说明 |
|---|---|---|---|
| Eq.(17) 节点功率注入 | `ieee14.py:130-144` + DC 平衡 | **一致（隐式）** | 无损 DC OPF 的节点功率平衡隐含 Eq.(17)；没有显式写 `P_q` 变量。 |
| Eq.(18) `e_q=(P_G e_G+ΣPρ)/(P_G+ΣP)` | `cef.py:48-80` | **一致** | 组装 `(I−A)e=b` 稀疏线性系统，可处理环流；数值碳守恒 1e-15。 |
| Eq.(19) IDC EES 碳强度 `e_G,n` | **未实现** | **偏离（未实现）** | `cef.py` 没有 `F_0/T_0/e_G`；代码把 IDC 当纯负荷，`p_grid≥0`，不能售电。`docs/01` 第 48 行把 Eq.(19) 映射到 `cef.py`，不实。见 H-06。 |
| Eq.(20) `ρ=e_q (P≥0) / e_p (P<0)` | `cef.py:50-61` | **偏离（合理）** | 论文正文说"支路碳流密度由起点节点决定"，但印出的 Eq.(20) 正功率取**终点** `e_q`；代码按正文取起点 `e_src`。这是论文的符号/下标笔误（第 4 处），代码修正正确，但 `docs/01` 没指出。 |

### 2.6 互补性 Eq.(21)–(28)

| 公式 | 代码位置 | 结论 | 说明 |
|---|---|---|---|
| Eq.(21) min-max 标幺 | `complementarity.py:39-44` | **一致** | 对 24 h 序列各自 min-max。 |
| Eq.(22) `r_WT=Q_WT/(Q_WT+Q_PV)`, `r_PV=1−r_WT` | `complementarity.py:55-56` | **一致** | Q_WT=15, Q_PV=20。 |
| Eq.(23) `P_comb=r_WT P_WT+r_PV P_PV` | `complementarity.py:62-64` | **一致** | 作为中间量。 |
| Eq.(24)-(25) 折减因子 `d_WT=d_PV` | `complementarity.py:57` | **一致** | 两式相同，ε=0.8，d=0.95。 |
| Eq.(26) 差分 `ΔP^WT/ΔP^PV/ΔP^re/ΔP^comb` | `complementarity.py:60-64` | **偏离（合理）** | 论文印为 `P_j−P_j+P_j−P_j≡0`；代码按匹配下标 `j−i` 还原。见 §4.3。 |
| Eq.(27) `σ^{WT→PV}, σ^{PV→WT}` | `complementarity.py:66-72` | **存疑** | 代码保留论文的非对称分母 `r_WT·abs(ΔP^WT) + r_PV·abs(ΔP^re)`；对称版（更自然）得 Case 1=0.395，非对称版得 0.452，论文 0.449。见 M-06/§4.3。 |
| Eq.(28) `σ_day=(σ1+σ2)/2 × T(T−1)/2` | `complementarity.py:76` | **偏离（合理）** | 代码取**平均**（除以对数 T(T−1)/2）而非乘。按印刷公式会得到 124 量级，与"指标 0–1"和表 7 的 0.449 矛盾；代码修正正确。 |

### 2.7 两阶段目标 Eq.(29)–(35)

| 公式 | 代码位置 | 结论 | 说明 |
|---|---|---|---|
| Eq.(29) `F1=Cgrid+Cmain+C_ITss` | `model.py:154-170` | **一致** | 目标系数逐项叠加。 |
| Eq.(30) `Cgrid=Σλ_buy P_grid` | `model.py:156-158` | **一致** | `tou_price×1000` 元/kWh→元/MWh；`p_grid≥0`，无售电（见 H-06）。 |
| Eq.(31) `Cmain=CPV+CEES+CISAC` | `model.py:159-163,305-311` | **一致** | EES `83(ηPchar+Pdisc/η)`；AC `9.7(R_AC+R_make)`；IS `20(0.92R_make+R_melt/0.92)`。论文表 3 的单位 "Yuan/MW" 与式中的 MWh 吞吐不自洽，代码按数值照用。 |
| Eq.(32) `CPV=λ_PV ΣP_PV` | `model.py:305` | **一致** | 用 `pv_avail−p_pv_curt`，即"已利用 PV"；论文写 `ΣP_PV`（可读作已发电）。 |
| Eq.(33) `C_ITss=λ_IT(Σ_{t=2}^T n_t−Σ_{t=1}^{T−1}n_t)` | `model.py:258-266` | **偏离（合理）** | 印刷式望远镜后只剩 `n_T−n_1`，约几元；代码用 `Σabs(Δn)`。见 §4.2。 |
| Eq.(34) `F2=min(F1+Cct)` | `model.py:268-273` | **一致** | 碳价项仅当 `case.carbon and e_node is not None`。 |
| Eq.(35) `Cct=λ_C Σ[(P_G e_G+ΣPρ)/(P_G+ΣP)]P_grid` | `model.py:269-272` | **偏离** | 代码直接 `λ_C·e_node·P_grid`；因 `P_G=0` 时括号退化为 `e_node`，这一步本身可接受，但 Eq.(19) 的 `e_G`（EES 碳强度）和 IDC 自身发电的混合项没有，见 H-06。 |

### 2.8 约束 Eq.(36)–(39)

| 公式 | 代码位置 | 结论 | 说明 |
|---|---|---|---|
| Eq.(36) 功率/热平衡 | `model.py:218-227` | **一致** | `p_dc+p_char+p_ac = p_grid+p_disc+p_pv_used`；`r_ac+r_melt=0.97p_dc`。 |
| Eq.(37) 机组出力上下界 | `ieee14.py:124-137` | **一致** | 每台机 `[0,min(cap,avail)]`。 |
| Eq.(38) 线路容量 | `ieee14.py:132-133` | **存疑** | 代码对全部 20 条支路 `abs(flow)≤13 MW`；论文 Table 1 只有一行 `Transmission line [-] 13 [-]`，既可读作单条线 13 MW，也可读作线路数 13。若按 130 MW 解释，碳排/互补性显著变化（见 H-04）。 |
| Eq.(39) Big-M 线性化 | 未使用 | **存疑** | 代码没有双线性项：状态 0-1 被时段上界替代，`n_srv` 默认连续，整体是 LP 而非 MILP。`docs/README` 仍称 MILP；Big-M 没有实现，也不需要。见 M-03。 |

### 2.9 汇总

- **一致 24 条**：Eq.3（加强）、5、6、7、9、10、12、13、15、16、17、18、21、22、23、24、25、29、30、31、32、34、36、37。
- **偏离 12 条**：Eq.1、2、4、8、11、14、19、20、26、28、33、35。
- **存疑 3 条**：Eq.27、38、39。
- 另有 4 处论文排版/定义问题被代码正确或部分修正：Eq.20（终点/起点）、Eq.26（`j−i`）、
  Eq.28（乘/除）、Eq.33（望远镜）、Eq.14（谷时 AC）。其中 **Eq.1 的批数据重复计数未被识别**，
  是本复现相对其自身文档的最大遗漏。

**其他一致性复算（来自 `case_arrays.npz`）**

| 检查 | 结果 |
|---|---|
| IDC 电平衡 `p_dc+p_char+p_ac+p_pv_curt = p_grid+p_disc+p_pv` | 最大误差 4.4e-16（Case 8） |
| 热平衡 `r_ac+r_melt=0.97p_dc` | 最大误差 < 1e-15 |
| Eq.(7) 利用率 | 最大 0.9000，余量 < 1e-12 |
| CEF 碳守恒 | 相对误差 1.4e-15 ~ 2.0e-15 |
| 表 6 恒等式 | 8/8 成立（复现值与论文值均成立） |
| **批数据守恒 `Σz=Σ(x+y)`** | **不成立**：Case 5/6/8 分别 +9.25/+10.45/+10.32（1.0–1.1 %） |
| **Eq.(8) 可行性** | **不成立**：`1/λ_eff=0.514 s > T_max=0.1 s` |

---

## 3. 问题清单（按严重度）

> 每条都给出：证据（文件:行号 + 关键代码）、影响、建议修法。
> 严重度定义：**blocker** = 论文核心结论/方法在此复现中不成立；**high** = 会改变表 6/表 7 的
> 可比性或关键机制；**medium** = 局部错误/文档不一致/稳健性不足；**low** = 清理项。

### 3.1 Blocker（1 条）

#### B-01 两阶段在 Case 6/8 不收敛；报告值是第 1 次迭代而非均衡，且碳成本信号前后不一致

**证据**

- `src/idc_repro/twostage.py:139-164`：

  ```python
  for it in range(1, C.CV_MAX_ITER + 1):
      m, idx = build(..., e_node=e_used, ...)
      idc_new = solve(..., e_node=e_used, ...)
      grid_new = run_grid(net, idc_new, exogenous)
      e_new = grid_new.idc_intensity()
      delta = float(np.max(np.abs(e_new - e_used)))
      ...
      if best is None or idc_new.operating_cost < best[0]:
          best = (idc_new.operating_cost, idc_new, grid_new, it)
      ...
      if delta < C.CV_TOL:
          return ...
      e_used = alpha * e_new + (1.0 - alpha) * e_used
  _, idc_b, grid_b, it_b = best
  return TwoStageResult(..., iterations=it_b,
                        residual=float(history[-1]["delta"]))
  ```

- `src/idc_repro/model.py:314-315`：`out.c_carbon` 用的是**传入的** `e_node`（即 `e_used`）；
- `src/idc_repro/runner.py:70-71`：报告用的碳排/碳成本却用 `grid.idc_intensity()`（即 `e_new`）重算；
- `results/runs/cases.json`：Case 6/8 的 `history` 有 40 条，`converged=False`，
  `reproduced_cases.csv` 里 `iterations=1`（不是 40！），`residual=0.150/0.429`；
- 本审计用 α = 0.1/0.2/0.3/0.5/0.8/1.0 重跑 Case 8：**没有任何阻尼收敛**，
  最小 `delta` 仍在 0.10 量级；
- Case 8：报告成本 `79,225.407`，第 1 次迭代目标 `78,792.750`；反推优化时的碳成本
  `1,865.745 − 432.657 = 1,433.09`，报告碳成本 `1,865.75`，**低估 23.2 %**；
  Case 6：`79,551.282 − 79,210.188 = 341.09`，`1,793.93 − 341.09 = 1,452.84`，**低估 19.0 %**。
- Case 8 循环内（第 38–40 次）成本 `79,036.6–79,061.3`、碳排 `11.09–11.44`；
  报告值 `79,225.4 / 12.438`（成本 +0.23 %，碳排 **+9 %**，不在循环内）。
  Case 6 循环碳排 `11.31–11.65`，报告 `11.960`（+2.7 %）。

**影响**

论文贡献 (2) 明确承诺"iterative optimization scheme ensures convergence toward an
equilibrium"（paper_full.txt:352-355）。复现表明该算法在论文自己的算例上按固定阻尼迭代
**不收敛**，进入有界循环；这不足以证明数学上不存在不动点，但足以否定论文"收敛到均衡"的
声明。而且报告值不是在同一个 `e` 下自洽的最优解：Case 6/8 的碳交易成本和总成本都被系统性低估。
表 6/表 7 的 Case 6/8 数值只能看作"某次迭代的 heuristic 结果"，不能作为方法复现的证据。

**建议**

1. 把 `e_used` 与 `e_new` 的评估统一：`operating_cost` 必须用**同一组** `e` 计算，
   不能在 `e_used` 下优化、在 `e_new` 下报成本；
2. 若固定点不存在，应报告**循环区间**（成本/碳排的 min–max）而不是取"成本最低的迭代"；
   若坚持取一个代表解，应说明选择规则并证明其对结论不敏感；
3. 从方法上消除不连续：用不含自身负荷的节点碳势（价格接受者）、或用时间窗平均碳势、
   或改成单层 MPEC/KKT；`docs/05` 已列出这三条，但没有实施；
4. 修正元数据：`iterations` 应为实际迭代次数（40），`residual` 应为循环振幅，
   `converged=False` 必须在表 6/表 7 的同一行可见。

---

### 3.2 High（8 条）

#### H-01 Eq.(1) 对批数据重复计数，违反 Eq.(2)/(4) 数据守恒

**证据**

- `src/idc_repro/model.py:177-183`：

  ```python
  # z_p = u_in + (y - w_out[t]) + w_out[t-1] + w_out[t-2]     Eq. (1)
  coefs = {zp: 1.0, u_in: -1.0, w_out: 1.0}
  for d in range(1, C.BATCH_DELAY_MAX + 1):
      if ti - d >= 0:
          coefs[I["w_out"][ti - d, ni]] = coefs.get(...) - 1.0
  m.add_eq(coefs, float(y[ti, ni]))
  ```

  单个 `w_out[t]` 在 t 被减去一次、在 t+1 和 t+2 各被加回一次；对全天求和：
  `Σz = Σu + Σy + Σw_out`。若 `BATCH_DELAY_MAX=d`，多处理 `(d−1)Σw_out`。
- 实测（`case_arrays.npz`）：
  - Case 5 `Σz=935.584` vs `Σ(x+y)=926.335`，**+9.248**（+1.00 %）；
  - Case 6 `+10.448`（+1.13 %）；Case 8 `+10.322`（+1.11 %）；
  - `BATCH_DELAY_MAX=3` 时 Case 8 多 **17.233**（+1.86 %）；
  - `BATCH_DELAY_MAX=6` 时模型干脆不用延迟（`w_out=0`、extra=0），
    因为每次延迟都会被多处理 5 次，经济上不划算。
- `tests/test_model_consistency.py:73-77` 只检查 `Σ_n u_in[n,t]=Σ_n x[n,t]`，
  没有任何 `Σz=Σ(x+y)` 或批数据逐时守恒的检查。
- `docs/01_formula_map.md:13` 明确写 "Eq.(4) 日总量守恒 | 由 (1)+(3) 自动满足 |
  望远镜求和" —— 这个断言是**错的**。

**影响**

- 违反论文 Eq.(2)/(4) 与"数据必须全部处理"的物理约束；多处理的数据约
  `10.3 × 0.0643 ≈ 0.66 MWh/日` 的 IT 电量（Case 8 的 0.62 %），
  对应约 600–700 元/日（约 0.8 %）成本和 0.1–0.2 tCO2（约 1 %）；
- 更严重的是**污染敏感性**：Fig.17 的时延扫描里，`delay≥2` 时每个延迟单位都多处理数据，
  延迟窗口越长、成本反而越高；这解释了 `sensitivity_delay.csv` 中
  `cost 75,593 (1 h) → 79,225 (2 h) → 79,427 (3 h) → 80,352 (6 h)` 的上升。
  `docs/05` 把 Fig.17 的非单调全归因于"循环选择"，不完整。

**建议**

1. 把延迟变量拆成 `w_out[t,d]`，加 `Σ_d w_out[t,d] = w_out[t]`，并在 t+d 时刻回收
   `w_out[t,d]`（或只允许一个固定延迟，`BATCH_DELAY_MAX=2` 时禁止再叠加）；
2. 加硬校验：`Σ_t Σ_n z_p = Σ_t Σ_n (x+y)`、逐时 `Σ_n z_p[n,t] = Σ_n(x+y)[n,t] +
   延迟净流入`；
3. 重跑 Fig.17；在报告中把"数据守恒"从"由 (1)+(3) 自动满足"改为显式测试。

#### H-02 Eq.(8) QoS 约束完全缺失；`λ_eff=7,000` 使 Eq.(8) 不可行；文档"被 Eq.(7) 蕴含"是错的

**证据**

- `src/idc_repro/config.py:80`：`T_MAX_S = 0.1` 仅定义，**全仓库没有任何引用**
  （`grep T_MAX_S` 只命中 config.py 自身）；`model.py:186` 只写了 Eq.(7)；
- `docs/02_assumptions.md:41-51` 的处理理由：
  "若 λ 按请求/秒解读，λ=72,000/s 时 (8) 退化为利用率<1，被 (7) 的 0.9 上界蕴含；
  若按请求/小时解读，1/T_max=36,000/h，与 λ=7,000/h 组成 −z/n≥29,000 直接不可行"。
  —— 前半句用的是 **72,000/s**（与服务率量级矛盾），后半句承认不可行；两种口径不能同时成立。
- 数学：
  - `λ_eff=7,000/h`：`1/λ = 1.43e-4 h = 0.514 s > 0.1 s`，即使 `z_p/n→0` 也不满足 Eq.(8)；
  - `λ=72,000/h`：Eq.(8) 要求 `λ−z/n ≥ 36,000/h`，即 `z/n ≤ 36,000/h`，
    等价 `U=z/(λn) ≤ 0.5`；Eq.(7) 允许 `U≤0.9`，所以 **Eq.(8) 比 Eq.(7) 更紧**，不可能被蕴含；
  - 只有把 λ 当"请求/秒"（72,000/s）时 Eq.(8) 才被 Eq.(7) 蕴含，但这与 Fig.6 的服务器数
    （15,000 台）差 10 倍，不可用。
- `tests/test_model_consistency.py:110-114` 只检查 `U≤0.9`，没有 Eq.(8)。

**影响**

论文的 QoS/SLA 约束（Table 2 的 `T_max=0.1 s`）在复现中**完全没有进入模型**。
更严重的是：复现选定的 `λ_eff=7,000/h` 使 Eq.(8) 必然不可行，意味着**这套标定本身违反论文的
SLA**。因此任何关于"SLA 满足/排队时延"的结论都不成立；`docs/02` 的"影响：无"是错误判断。

**建议**

1. 按论文单位把 Eq.(8) 写成硬约束（`T_max` 秒→小时，`1/(λ−z/n)≤T_max`）；
2. 若用 `λ_eff` 标定，必须同时报告 Eq.(8) 的不可行性，并说明这是论文 Table 2 与
   Fig.6/Table 6 不自洽的后果，而不是"无影响"；
3. 在 `test_model_consistency.py` 增加 Eq.(8) 可行性测试；如果不可行，测试应标红而不是删掉。

#### H-03 Table 7 的弃电率存在三套口径，报告列不是论文定义

**证据**

- `src/idc_repro/runner.py:55-57`（Table 7 用的）：

  ```python
  ren = [2, 4]
  avail = grid.avail[:, ren].sum() + idc.p_pv.sum()
  used  = grid.gen[:, ren].sum() + (idc.p_pv - idc.p_pv_curt).sum()
  ```

  即把 5×1.5 MW 的表后光伏计入分子/分母；
- `src/idc_repro/twostage.py:59-63` 的 `GridDay.curtailment_rate`：只算外网 PV+wind；
- `src/idc_repro/figures.py:166-168` 的 Fig.11：只算外网 `curt/avail`；
- 实测：
  - Case 1：外网弃电 **3.209 %**；全口径 **7.478 %**（论文 5.996 %）；
  - Case 8：外网弃电 **0.000 %**；全口径 **1.010 %**（论文 1.210 %）；
  - Case 1 表后 PV 弃电 `17.68 / 51.65 MWh = 34.2 %`；Case 8 为 `3.79 MWh`。

**影响**

论文 Table 7 的定义是 "the proportion of renewable generation **within the IEEE 14-bus
system** that is not utilized"（paper_full.txt:1944-1947），表后 IDC 光伏不属于 IEEE 14-bus
系统的发电。按论文定义，Case 8 的外网弃电是 **0 %**，不是 1.210 %；复现的 1.010 % 几乎全部
来自表后 PV 的 3.79 MWh 弃电。反过来，Case 1 的 7.478 % 也不是外网口径的 3.209 %。
**Table 7 第一列不可与论文比较；Fig.11 与 Table 7 自相矛盾。**

**建议**

1. 按论文定义只统计外网 20 MW PV + 15 MW wind，表后 PV 单列；
2. 重算 Table 7 和 Fig.11，并在报告中明确"表后 PV 弃电不计入论文口径"；
3. 如果认为论文定义应包含表后 PV，需要给出理由并同时报告两种口径，不能只报接近论文的那一个。

#### H-04 碳排/互补性对论文未给出的电网假设高度敏感（燃料成本、13 MW 的解释）

**证据**

- `src/idc_repro/config.py:71`：

  ```python
  FUEL_COST = {"coal": 320.0, "gas": 560.0, "pv": 0.0, "wind": 0.0}
  ```

  论文没有给燃料成本；这个 Merit Order 决定 OPF 的机组组合，从而决定 CEF 节点碳势；
- `src/idc_repro/ieee14.py:113`：`line_rating: float = LINE_RATING_MW`，
  `config.py:66` 的 `LINE_RATING_MW = 13.0` 被套到**全部 20 条支路**（`ieee14.py:132-133`），
  而 Table 1 只有一行 `Transmission line [-] 13 [-]`（page10 表 1），既可读作"一条线 13 MW"，
  也可读作"13 条线"；
- 本审计的扰动结果（Case 1 / Case 8 碳排 tCO2）：

  | 变体 | Case 1 | Case 8 |
  |---|---:|---:|
  | 基准 | 39.47 | 12.44 |
  | 煤/气成本互换（气更便宜） | 29.27（−25.8 %） | 8.50（−31.7 %） |
  | 线路 130 MW | 29.57（−25.1 %） | 7.74（−37.8 %） |
  | 非 IDC 负荷 −10 % | 35.59（−9.8 %） | 11.33（−8.9 %） |
  | 非 IDC 负荷 +10 % | **OPF infeasible** | **OPF infeasible** |

  而成本变化很小（燃料互换 Case 1 97,486 vs 99,015，−1.5 %）。

**影响**

Table 7 的碳排 40.896→11.448、互补性 0.449→0.465，以及"复现偏差仅 −3.5 %/+8.7 %"的
结论，都是在某一组未公开的燃料成本/线路解释下得到的；换一个同样合理的 Merit Order，
碳排变化 25–32 %，远超"复现偏差"。因此**碳排的绝对数值不是独立验证**，只是标定结果。
另外 13 MW 若按"13 条线"理解，整个阻塞/弃电机制会消失，Table 7 的弃电列也不成立。

**建议**

1. 从 Fig. B1（补充材料 page 2）数字化各 Case 的机组出力，反推 Merit Order，而不是只靠"顺序一致"；
2. 对 13 MW 给出来源证据（Table 1 的行、Fig. 4 的线路数），并做 13/130 MW 的敏感性；
3. 在 Table 7 旁报告碳排的合理区间（至少 fuel-order 与 line-rating 两个维度），
   不要把单点值当作复现值。

#### H-05 非碳 Case 的 LP 数据分配退化；`TRANSFER_PENALTY=0.01` 是拟合参数

**证据**

- `src/idc_repro/model.py:169-170`：

  ```python
  m.cost[I["u_out"][ti, ni]] += C.TRANSFER_PENALTY
  m.cost[I["w_out"][ti, ni]] += C.TRANSFER_PENALTY
  ```

  `config.py:180-182` 的 `TRANSFER_PENALTY = 0.01`（元/数据单位），相对 8 万元目标约 1e-5；
- 本审计扰动（Case 5 / Case 7 碳排放责任 tCO2）：

  | `TRANSFER_PENALTY` | Case 5 | Case 7 |
  |---:|---:|---:|
  | 0 | 31.85 | **21.14** |
  | 0.01（当前） | 33.83 | **35.19** |
  | 1.0 | 33.83 | 36.75 |
  | 论文 | 31.670 | 33.451 |

  0 与 0.01 之间 Case 7 碳排跳变 **+66 %**；没有哪个罚值能同时贴近 Case 5 和 Case 7。
- `docs/02_assumptions.md:154-170` 承认："Case 7 的碳排放责任从 21.1 t 回到 35.2 t
  （论文 33.5 t），是修正了一个伪结果，不是调参。" —— 但 35.2 恰好是选 0.01 得到的，
  本质仍是**用罚值选择 LP 顶点**；而且 0.01 对 Case 5 又把 31.85 推到 33.83（偏离论文 +6.8 %）。

**影响**

Case 5/7 没有碳信号，5 个 IDC 的 TOU 电价完全相同，数据在 IDC 间怎么分配在成本上是平局；
碳排责任完全取决于 LP 的顶点选择。论文的 Case 5/7 碳排（31.670/33.451）很可能来自另一种
分配规则（例如按容量比例、或某种确定性规则），复现用 0.01 罚值"碰"到 Case 7，
但 Case 5 反而变差。**"成本驱动 vs 碳感知"的对比被这个任意 tie-break 污染。**

**建议**

1. 用确定性规则消除退化：按"就地处理优先"的字典序、或按各 IDC 可用服务器容量比例分配；
2. 或者把整个最优面（多组数据分配下的碳排区间）报出来，不要只报一个顶点；
3. 如果保留罚值，必须做 0/0.001/0.01/0.1/1 的敏感性，并说明结论是否依赖它。

#### H-06 Eq.(19) 与 IDC 双向售电未实现，Eq.(35) 被简化

**证据**

- `src/idc_repro/cef.py` 只有 Eq.(18)/(20) 的节点碳势；没有 `e_G,n`、`F_0`、`T_0`，
  即论文 Eq.(19) 的"EES 碳累积/释放"完全没有实现；
- `src/idc_repro/model.py:151`：`I["p_grid"] = plane("p_grid", ub=C.P_GRID_MAX_MW)`，
  `plane` 默认 `lb=0.0`（`model.py:117`），所以 `p_grid≥0`，**不能向电网售电**；
- `src/idc_repro/model.py:269-272`：碳成本只对 `p_grid·e_node` 计费；
- `docs/01_formula_map.md:48` 把 Eq.(19) 标成 "节点碳势定义 | 同上"，与代码不符。

**影响**

- 论文把 IDC 描述为 prosumer，Eq.(19) 专门定义"IDC 向电网售电的碳强度"，
  Eq.(35) 的分子也含 `P_G,n e_G,n`；复现把 IDC 当纯负荷，**EES 的碳累积/释放机制缺失**，
  "carbon-aware EES dispatch"实际只通过 `p_grid` 的 TOU/碳价间接体现；
- 由于不能售电，表后 PV 在中午只能弃掉（Case 1 弃 17.68 MWh，34 %），
  这直接放大了 H-03 的弃电率，也压低了 PV 自消费；
- 因此论文关于"EES 作为碳累积/释放"和"prosumer 售电"的结论在复现中没有被检验。

**建议**

1. 实现 `e_G,n` 的 SOC 型状态（`F_t` 碳存量、`E_t` 电量、`e_G=F/E`），并允许 `p_grid<0`
   按 Eq.(30)/(35) 结算；
2. 若决定保持单向购电，应在报告中明确删除 Eq.(19)/prosumer 的结论，而不是把 Eq.(19)
   映射到一个不存在的实现；
3. 重新评估表后 PV 的弃电与 Table 7 的口径。

#### H-07 IS/蓄冰单独贡献 0.28 % vs 论文 1.65 %；Eq.(11) 谷时充电与 Fig.5 白天充电矛盾

**证据**

- `src/idc_repro/model.py:137-147`：

  ```python
  I["p_char"][ti, ni] = m.var(..., ub=P_CHAR_MAX if valley else 0.0)
  I["p_disc"][ti, ni] = m.var(..., ub=0.0 if valley else P_DISC_MAX)
  ```

  严格实现 Eq.(11) 的"谷时充电、非谷时放电"；
- 但论文 Fig.5 在 **9:00–10:00** 标注 "EES charge"、19:00–20:00 "EES discharge"，
  正文也说 "frequent charging/discharging ... particularly during the peak periods
  (e.g., between 8:00 and 12:00)"（paper_full.txt:1799-1801）。Fig.5 与 Eq.(11) 冲突；
- 结果：Case 1→3 成本下降 `99,015.44→98,734.67 = 0.283 %`，论文
  `100,870.913→99,203.689 = 1.653 %`；Case 2→4 复现 `0.270 %`，论文 `1.676 %`；
- Case 1 表后 PV 弃电 17.68 MWh（34.2 %），因为 EES 在中午不能充电、又不能售电；
- `docs/02_assumptions.md:121-132` 只讨论了 `X_AC=0` 的冲突，没有讨论 Fig.5 与 Eq.(11) 的冲突。

**影响**

论文"IS 单独带来 1.65 % 降本"的结论在复现中只有 0.28 %（差 6 倍）；
"EES 存储盈余 PV"的机制在 Fig.5 中可见，但代码严格按 Eq.(11) 反而无法复现。
Case 3/4 的结论（蓄冰的价值）不被支持；同时 PV 弃电被人为放大。

**建议**

1. 区分"电网充电"与"PV 盈余充电"：`p_char = p_char_grid + p_char_pv`，
   只对 `p_char_grid` 限制谷时，`p_char_pv` 允许中午追踪 PV；
2. 重新审视 Eq.(11)/Fig.5 的矛盾，在报告中把它列为论文内部冲突（和 Eq.(14) 同类）；
3. 重跑 Case 3/4，检查 IS 贡献是否回到 1.6 % 量级；如果不回到，说明论文的 IS 参数另有解释。

#### H-08 `λ_eff` 与 `DATA_SCALE` 是联合标定，不可唯一辨识；配置注释误读 Fig.6

**证据**

- `src/idc_repro/config.py:81-86`：

  ```python
  LAMBDA_TABLE = 72_000.0
  LAMBDA_EFF = 7_000.0
  # ... with the tabulated 72 000 ... IDC load ~0.11 MW, Fig. 5 shows ~1 MW
  # ... ratio ... in Fig. 6 implies ~5 000
  ```

  `config.py:169`：`DATA_SCALE=0.93`；
- `docs/03_unit_reconciliation.md:38-93` 的过程：Fig.6 的 "interactive 6.5×10⁷ / 16,000 台"
  给出 `λ_eff≈4,500`，但第 3 节又取 `7,000`；`DATA_SCALE=0.93` 是"让 Case 1 购电量从
  96.2 再压到接近 90.3"的微调；
- 本审计扰动：
  - `DATA_SCALE=1.0`：Case 1 成本 108,087（+9.2 %）、Case 8 88,239（+11.4 %）；
  - `λ_eff=72,000`：Case 1 IT 电量 11.6 MWh、购电 5.57 MWh、成本 3,730 元，
    与表 6 的 90,299 元差 24 倍；
- `config.py:84-85` 说 "Fig. 6 ... ~6.5 ... 16,500 servers"，但 Fig.6 的 6.5 是
  **interactive 分量**；把 interactive+batch 加起来约 9.1–9.6（10⁷），不是 6.5。

**影响**

- `λ_eff` 的选择是必要的（表 2 的 72,000 与 Fig.6/Table 6 差一个数量级），但
  **7,000 不是唯一反解**：4,500–7,000 都能让 Fig.6 的"数据/服务器"比例对上；
- `DATA_SCALE=0.93` 是一个 7 % 的拟合因子，把 Case 1 成本从 +9.2 % 拉到 −1.8 %；
  它不是从数据中"反解"出来的，值与理由都不唯一（0.96 会更接近表 6 的购电量）；
- 因此"复现"的绝对数值是 calibration，不是独立验证；`docs/03` 的"唯一"应改为"一组可行标定"。

**建议**

1. 把 `(λ_eff, DATA_SCALE)` 当作二维标定参数，报告拟合目标（表 6 购电、Fig.5 峰值、
   Fig.6 服务器）和残差，给出可行域（例如 λ 4,500–7,000、s 0.93–1.0）；
2. 删除"唯一"表述；把 0.93 的理由从"Fig.6 的 6.5"改成"让 Case 1 购电量贴近表 6"，
   并说明这是拟合；
3. 在结果表里同时给出标定区间下的成本/碳排范围，而不是单点三位小数。

---

### 3.3 Medium（10 条）

#### M-01 Eq.(11) SOC 下界 0.15 与 `0.2·ES_max=0.30` 冲突；日末循环约束是 `[X]`

- **证据**：`config.py:100-102` `EES_SOC_MIN=0.15`、`EES_SOC_MAX=1.35`、`EES_SOC_INIT=0.15`；
  `model.py:148` 把它作为 `soc_ees` 的下界；`model.py:238-239` 强制日末 `soc=0.15`。
  论文 Eq.(11) 是 `0.2·ES_max ≤ ES ≤ 0.9·ES_max`，即 `[0.30,1.35]`；Table 3 又写
  "EES/IS capacity lower limit 0.15"。
- **影响**：可用容量从 1.05 MWh 扩到 1.20 MWh（+14 %），过放深度更大；日末循环约束
  论文没有，会把最后几小时的 EES 锁死。
- **建议**：明确选 Table 3（0.15）还是 Eq.(11)（0.30）；做一次两边界对比；
  日末循环作为 `[X]` 在 `docs/02` 里列清楚。

#### M-02 AC 容量单位存疑：5.5 MW 电功率 → 27.5 MW_th，还是 5.5 MW_th？

- **证据**：`config.py:103` `AC_CAP=5.5  # MW electric`；`model.py:149`
  `ub=C.AC_CAP*C.AC_COP`；`model.py:256` `r_ac+r_make ≤ 27.5`。Table 3 只写
  "AC capacity, MW 5.5" + "AC cooling efficiency 5"。
- **影响**：当前冷却负荷约 1 MW_th，约束不绑定，所以结果不变；但若 `AC_CAP` 是
  冷却容量（更常见的 HVAC 写法），则上限应是 5.5 MW_th、电功率 1.1 MW，当前是 5 倍。
- **建议**：核对 Table 3 的 "AC capacity" 是电还是冷；在 `config.py` 注明；
  加一个 `R_AC_MAX` 变量而不是用 `AC_CAP*COP`。

#### M-03 模型实际是 LP，不是论文的 MILP；Eq.(39) 未使用

- **证据**：`model.py:129` `n_srv` 默认 `integer=False`；所有状态 0-1 被时段上界替代
  （`model.py:131-147`）；`milp.py:64-86` 求解的是 LP；`docs/01` 和 README 仍称 MILP；
  `model.py` 没有任何 Big-M/双线性项，Eq.(39) 未出现。
- **影响**："MILP + Big-M 可扩展到更大系统"的论文结论没有被复现；0.03 s 的求解时间
  不能作为 MILP 可解性的证据；`n_srv` 可以是小数（服务器台数的整数性被松弛）。
- **建议**：在 README/文档中区分"LP 等价模型"与"论文 MILP"；用
  `integer_servers=True` 跑一次对照，报告整数性与 LP 解的差；如果论文的 Eq.(39) 真有必要，
  说明哪些双线性项被消掉了。

#### M-04 参数缓存/默认参数导致运行时修改不生效

- **证据**：
  - `model.py:55` `SRV_PER_UNIT = C.REQ_PER_UNIT / C.LAMBDA_EFF` 在 import 时求值；
    之后改 `C.LAMBDA_EFF` 不会改变 Eq.(7)/Eq.(5) 的系数。本审计为了做 λ=72,000 实验，
    必须同时改 `model.SRV_PER_UNIT`；
  - `ieee14.py:113` `line_rating: float = LINE_RATING_MW` 是**函数默认参数**，
    import 时绑定；之后改 `C.LINE_RATING_MW` 对 `run_grid` 的调用无效。本审计为了做
    130 MW 实验，必须 monkeypatch `twostage.solve_dc_opf`；
  - `twostage._GENS`、`ieee14.FUEL_COST` 也是 import 时引用；如果 `sensitivity` 未来做
    λ/线路/燃料 sweep，`_patched` 不会生效。
- **影响**：参数扫描会静默地"跑基准"，得到假阴性；这是典型“缓存导致参数改动不生效”的 bug。
- **建议**：把 `SRV_PER_UNIT` 改成函数 `srv_per_unit()` 或在使用处现算；
  把 `line_rating` 默认改为 `None` 并在函数体读 `C.LINE_RATING_MW`；
  `_patched` 对 import-time 常量要显式 patch 目标模块。

#### M-05 两阶段元数据误报：`iterations=1` vs 40，`residual=last delta`，文档说"末 5 次均值"

- **证据**：`reproduced_cases.csv` Case 6/8 的 `iterations=1`，但 `cases.json` 的
  `history` 有 40 条；`twostage.py:162-164` 返回 `iterations=it_b`、`residual=history[-1]`；
  `docs/05_convergence.md:90-92` 写 "在所有迭代解中取运行成本最低"，
  `:91` 又写 "residual = 末 5 次 Δe 的均值"——代码是**末次**，不是均值。
- **影响**：读者会以为 Case 6/8 只迭代 1 次就失败；`residual` 不能代表循环振幅；
  文档与代码不一致，审计困难。
- **建议**：`iterations=len(history)`；`residual` 单独存"最后 5 次的 min/max/mean"；
  在 `reproduced_cases.csv` 增加 `iters_total`，不要复用 `iterations`。

#### M-06 敏感性 Fig.17/18/19 的趋势未复现；penetration sweep 还改变了总容量

- **证据**：
  - **Fig.17（时延）**：`sensitivity_delay.csv` 成本
    `80,323 (0 h) → 75,593 (1 h) → 79,225 (2 h) → 79,427 (3 h) → 79,977 (4 h) → 80,352 (6 h)`；
    论文说 "operating costs decrease consistently with longer deferral windows"
    （paper_full.txt:2255-2258）。复现非单调；H-01 的重复计数是原因之一。
  - **Fig.18（交互占比）**：成本 `93,822 (0) → 78,641 (0.9) → 79,490 (1.0)`，单调下降到 0.9；
    论文说 "decrease rapidly 0.0→0.3, stabilizing 0.4–0.6, then gradually increasing >0.7"
    （paper_full.txt:2277-2280）。复现没有平台/U 形；`docs/04:168` 却写"形状一致"。
  - **Fig.19（渗透率）**：复现 `comp_new` 在 10–40 % 恒为 0.4936，50 % 后下降到 0.4447；
    论文说 "first increasing then decreasing, optimal at 40 %"（paper_full.txt:2319-2323）。
    复现没有"先升"；`sensitivity.py:125-135` 的 `fos_new=max(fos_base, grid_total−re_grid)`
    在 RE>50 % 时让总容量超过 85 MW（90 % 时 122.8 MW），与注释 "total capacity stays 85 MW" 矛盾；
    `_scale_for_penetration` 用的是"外生需求能量占比"，不是装机容量占比。
- **影响**：论文 Fig.17/18/19 的三条结论都不被支持；README "四组敏感性趋势"只对 Fig.16 成立。
- **建议**：先修 H-01，再重跑 Fig.17；Fig.18 需要检查是否缺"空间灵活性成本"；
  Fig.19 改成容量占比、固定总容量（或明确说明总容量变化），并报告互补性原始值。

#### M-07 非 IDC 负荷重建在可行性边缘；+10 % 需求即 OPF 不可行

- **证据**：`config.py:152-160` 的 `PEAK_DEMAND_MW` 合计 48 MW，是 `[X]` 重建；
  本审计把 `exo` 乘 1.10 后，`twostage.run_grid` 在第 1 个小时就抛
  `DC OPF infeasible`；乘 0.90 时 Case 1 碳排 35.59（−9.8 %）。
- **影响**：负荷水平正好卡在"13 MW 线路 + 5 台机组"的可行边界上；`docs/03 §6` 说
  "负荷再高一点弃电就降下来"——但 +10 % 已经不可行，这个解释无法验证；
  13 MW 的任意性（H-04）与负荷水平耦合，Table 7 的弃电/碳排没有裕度。
- **建议**：给出 +2 %/+5 % 的可行性边界；把非 IDC 负荷作为不确定参数做区间；
  不要用"负荷再高"解释偏差。

#### M-08 文档与代码/结果不一致，存在多处 overclaim

- **证据**：
  - `docs/01:20` 把 Eq.(6) 标成 `n≤N`（实际 Eq.6 是热平衡，`n≤N` 是 Eq.9），
    `docs/01:23` 又把 Eq.(9) 标成"服务器功率上下界"；
  - `docs/01:48` 把 Eq.(19) 映射到 `cef.py`，但 `cef.py` 没有 Eq.(19)；
  - `docs/03:146` 说 "Fig.6 活跃服务器峰值 ~15,000~16,500 / 复现 15,2xx"，
    实际 `reproduced_cases.csv` 的 `servers_peak` 是 **14,140（Case 1）/12,890（Case 8）**；
  - `docs/03:145` 说 "Fig.5 IDC 负荷峰值 ~12 MW / 复现 12.8 MW"，
    实际 `runner` 的 `peak_idc_load` 是 **11.26 MW（Case 1）**；
  - `docs/05:91` 说 residual 是末 5 次均值，代码是末次；
  - `docs/05:67-72` 说"循环内碳排波动 0.36 t（3 %）"，
    但报告值 Case 8 是 12.438，循环内 11.09–11.44，报告值比循环高 **9 %**；
  - `docs/04:168` 说 Fig.18 "形状一致"，实际是单调下降 vs 论文 U 形。
- **影响**：文档是复现的"证据链"，这些错误会让读者高估复现质量；尤其 `15,2xx` 与
  `12.8 MW` 是硬数字对不上。
- **建议**：用脚本从 `reproduced_cases.csv` 自动生成文档中的表，避免手写漂移；
  把 overclaim 改成"当前结果不支持"。

#### M-09 测试覆盖不足：18 项全绿但没有覆盖守恒/QoS/收敛/指标定义

- **证据**：`tests/test_model_consistency.py:73-77` 只检查 `Σ_n u_in[n,t]=Σ_n x[n,t]`；
  没有 `Σz=Σ(x+y)`、没有 Eq.(8)、没有 SOC 递推、没有两阶段收敛、没有弃电率口径、
  没有碳排/互补性的独立复算；`tests/test_digitized_data.py` 只查形状/量级。
- **影响**：18 项全绿不能证明模型正确；H-01/H-02/B-01 都能在测试全绿的情况下存在。
- **建议**：加 6 个测试：
  `test_batch_conservation`、`test_eq8_qos_feasible`、`test_soc_recursion`、
  `test_two_stage_fixed_point_is_converged`、`test_curtailment_definition`、
  `test_table6_identity`（从 CSV 读）。

#### M-10 结果归档不完整 / 图表口径不一致

- **证据**：`runner.run_all` 保存的 `case_arrays.npz` 没有 `soc_ees`、`soc_is`
  （`runner.py:130-153` 的 key 列表），所以无法从归档复算 SOC 递推；
  `comparison.csv` 没有 `comp_err`、`curt_err`（`runner.py:163-179`）；
  `fig11` 用外网口径、`Table 7` 用混合口径（H-03）；`fig05` 没有画冷却负轴，
  `fig06` 没有区分 interactive/batch（`figures.py:48-94`）。
- **影响**：审计者/读者无法从归档独立验证 SOC 和指标；图与表会打架。
- **建议**：保存 `soc_ees/soc_is`；`comparison.csv` 加 `comp_err/curt_err`；
  图与表共用同一个 metric 函数。

---

### 3.4 Low（5 条）

#### L-01 死配置/死标志

- **证据**：`config.py:174` `CARBON_MODE="cef"` 未被任何代码读取；`config.py:81`
  `LAMBDA_TABLE=72_000` 只在注释里用；`CaseSwitch.power`（`config.py:189`）在
  `model.build()` 里从未使用（8 个 Case 全为 True，所以无影响）。
- **影响**：读者会以为存在 "average" 碳模式/功率开关，实际没有。
- **建议**：删除或实现；至少在注释说明 "reserved"。

#### L-02 `milp.Model.add()` 对重复变量系数静默覆盖

- **证据**：`milp.py:48-52` 把 `coefs` 直接存 dict；`milp.py:71-77` 逐项写 COO，
  同一变量在 dict 中出现两次时后值覆盖前值，不会报错。
- **影响**：当前代码没有触发（Eq.1 的 lag 下标互不相同），但这是建模器的隐患；
  未来改公式很容易静默丢项。
- **建议**：`add()` 里对重复 key 做 `coefs[j] = coefs.get(j,0)+v`，或断言不重复。

#### L-03 `lru_cache` 的数字化数据不会随文件更新

- **证据**：`profiles.py:24-46` 的 `load_shapes/solar_and_wind/data_requests` 都是
  `@lru_cache(maxsize=1)`；如果重新跑 `digitize_supplementary.py` 更新 CSV，
  同一进程内仍用旧值。
- **影响**：交互式重跑/敏感性时可能出现"数据已改、结果没变"的假象。
- **建议**：加 `load_shapes.cache_clear()` 或在文档中说明；审计脚本用 `python -B` 新进程。

#### L-04 `GridDay.curtailment_rate` 未被使用（第三套弃电定义）

- **证据**：`twostage.py:59-63` 定义外网口径属性；`runner.renewable_curtailment`
  用混合口径；`figures.fig11` 又用外网逐时口径。三处独立定义，`GridDay` 的属性是死代码。
- **影响**：维护者容易改错口径；读者无法确定 Table 7 用的是哪一个。
- **建议**：统一成一个函数，`GridDay` 属性调用它；删除重复实现。

#### L-05 `comparison.csv` 缺少互补性/弃电率的误差列

- **证据**：`runner.comparison_table`（`runner.py:157-179`）只算 `cost_err/purch_err/
  main_err/ss_err/carb_err/resp_err`；`comp_repro/comp_paper` 有值但无 `comp_err`，
  `curt_repro/curt_paper` 也没有 `curt_err`。
- **影响**：读者要手工算 Case 6/8 的 +0.029（+6 %）互补性偏差；表 7 的偏差不直观。
- **建议**：加两列 `comp_err`、`curt_err`；与 `resp_err` 一致。

---

## 4. 三个建模判断的评估

> 结论先行：**三个判断本身都基本合理，但都不是"唯一正确"的还原；其中 λ/DATA_SCALE
> 是标定，Eq.(33) 是经济含义修正，Eq.(26) 是排版修正，后两者比前者更有依据。**

### 4.1 λ=72,000 vs λ_eff=7,000 + DATA_SCALE=0.93

**论文侧证据**

- Table 2（page10）：`CPU service rate 72,000`、`T_max=0.1 s`、`U_max=0.9`；
- Fig. A3：`Data requests (10^7)`，5 个 IDC 各 0.1–4.1（10⁷/h），
  日总约 `9.96×10⁸` 请求/日；
- Fig. 6：`Data (10^7)` 0–10、`Active servers` 0–20,000；Case 1 峰值约 15,000 台，
  处理数据约 9×10⁷/h；
- Fig. C1–C7 的轴（`figure_meta.json`）：单个 IDC 的 `Data (10^7)` 0–8、
  `Active servers` 0–9,000——这已经暗示每个 IDC 的服务器数在千级，不是百级；
- 表 6：Case 1 购电 90,299 元 / 0.908 元·kWh⁻¹ ≈ 99.4 MWh/日；Fig.5 的 IDC 总负荷峰值约 12 MW。

**反推**

- λ=72,000/h：`9.96e8/72,000 = 13,833` 服务器·小时/日，平均 576 台，
  IT 电量约 10.8 MWh/日，只有 Fig.5/表 6 的 ~1/10；
- λ_eff=7,000/h：`9.96e8/7,000 = 142,286` 服务器·小时/日，平均 ~5,900 台，
  IT 电量约 111 MWh/日，与 Fig.5/表 6 一致；
- Fig.6 的"处理数据/活跃服务器"比值约 4,000–6,500 请求/台/h，
  除以 0.9 得 λ≈4,400–7,200/h。

**结论**

- **λ_eff=7,000 的方向是对的，而且有 Fig.6/Fig.C1/Table 6 三重支持**；
  Table 2 的 72,000 很可能是单位/量级错误（例如"每 10 台"或"每 10⁷ 请求"的换算）。
  本审计的 λ=72,000 实验给出 Case 1 成本 3,730 元、购电 5.57 MWh，与表 6 差 24 倍，
  证明 72,000 不能直接用。
- **但 DATA_SCALE=0.93 不是反解出来的**：Fig.6 的 6.5 是 interactive 分量，
  总处理量约 9.1–9.6（10⁷），与 Fig.A3 的 9.96（10⁷）只差 4–8 %；
  0.93 的作用是把 Case 1 成本从 108,087（s=1.0）压到 99,015，属于**拟合表 6**。
  `docs/03` 的"唯一"表述不成立：λ 4,500–7,000、s 0.93–1.0 都能落在 Fig.5/Fig.6 的读数误差内。
- **更合理的替代解释**：把 `λ_eff` 和 `s` 作为二维标定，报告可行域与残差；
  或者直接承认"论文的 λ 不可识别，本文取一组能同时复现 Fig.5/Fig.6/表 6 的标定值"。
  把 7,000/0.93 称为"反解"会高估其可信度。

### 4.2 Eq.(33) 启停成本：`Σn_t−Σn_{t−1}` vs `Σ|Δn|`

**论文侧**

- Eq.(33) 印为 `λ_IT(Σ_{t=2}^T Σ_n n_{n,t} − Σ_{t=1}^{T−1} Σ_n n_{n,t})`，
  两项都是同一组 n 的平移，望远镜后只剩 `Σ_n(n_{n,T}−n_{n,1})`；按 0.015 元/次，
  Case 1 只有几元，而 Table 6 报 2,279.745 元。印刷式必然有误。
- Table 2 的 "Server startup/shutdown cost, Yuan/time 0.015" 支持"按启停次数计费"。

**代码**

- `model.py:258-266` 用辅助变量 `ss` 和两组 `≥` 实现 `|n_t−n_{t−1}|`；
  `model.py:312-313` 报告 `0.015 Σ|Δn|`。
- 结果：Case 1 `1,958` vs 论文 `2,280`（−14 %）；Case 8 `1,214` vs `1,250`（−3 %）；
  Case 5/7 与论文几乎一致（1,059 vs 1,054/1,064）。**相对模式（数据调度使启停费腰斩）
  与论文完全一致。**

**替代解释**

- (a) 只计启动 `Σ max(n_t−n_{t−1},0)`：Case 1 可能只有 ~1,000 元，偏低；
- (b) 用 0-1 状态变量 `u_{n,t}` 计 `u_t(1−u_{t−1})+(1−u_t)u_{t−1}`：更"物理"，
  但需要整数服务器，且论文没给初始状态；
- (c) `|Δn|`：当前实现，是连续化后的最自然线性化，且与论文的量级/相对模式最吻合。

**结论**

**合理，且比 (a)/(b) 更有数据支持**；但它把"启动"和"停机"按同一价格计，
并把连续变化的服务器数当次数。建议在文档中明确这是"连续化代理"，
并做 (a) 的对照；当前 `docs/02 §3` 的说明是充分的。

### 4.3 Eq.(26) 互补性差分：`P_j−P_j+P_j−P_j` vs 匹配下标 `j−i`

**论文侧**

- Eq.(26) 第 3 行印为 `ΔP^re_{i,j}=P^WT_j−P^WT_j+P^PV_j−P^PV_j≡0`；
- 同式的第 4 行 `ΔP^{re,comb}_{i,j}=r_WT(P^WT_j−P^WT_i)+r_PV(P^PV_j−P^PV_i)`
  却用了 `j−i`；第 1/2 行又印成 `P^WT_j−P^PV_i`、`P^PV_j−P^WT_i`（交叉下标）。
  三行互相矛盾；
- 论文说指标范围 0–1（paper_full.txt:1183），而交叉下标会让 Eq.(27) 括号为负
  （`scripts/explore_complementarity.py` 的 `cross|print` 给 Case 1=0.150、Case 8=−0.128）。

**代码**

- `complementarity.py:60-64` 统一用匹配下标：
  `d_wt=wt[j]−wt[i]`、`d_pv=pv[j]−pv[i]`、`d_re=d_wt+d_pv`、
  `d_comb=r_wt·d_wt+r_pv·d_pv`；
- 结果：Case 1=0.4519（论文 0.449）、Case 8=0.4936（论文 0.465）。

**替代解释**

- (a) 匹配下标（当前）：唯一能保住 [0,1] 且接近 0.449 的读法；
- (b) 交叉下标：`ΔP^re = (WT_j−PV_i)+(PV_j−WT_i)`，Case 1=0.150、Case 8=−0.128，
  与 [0,1] 矛盾，排除；
- (c) 只用 `ΔP^{re,comb}`、删掉 `ΔP^re`：需要重写 Eq.(27) 分母，没有依据；
- (d) 把 Eq.(27) 的分母也改成对称形式 `r_WT|ΔP^WT|+r_PV|ΔP^PV|`：
  Case 1=0.395、Case 8=0.442，反而离 0.449 更远——说明代码保留的非对称分母是
  **为了对上论文值**，而不是唯一物理读法。

**结论**

**Eq.(26) 的匹配下标修正合理且必要**；但 **Eq.(27) 的分母仍是第二个自由度**，
代码选了"能复现 0.449"的那一个。建议在报告中同时给出对称版（0.395/0.442）作为
"公式歧义"的证据，不要声称互补性指标是唯一复现的。`docs/02 §4` 只讨论了 Eq.(26)，
没有讨论 Eq.(27) 的非对称分母，建议补充。

### 4.4 其他同类处理（补充）

| 公式 | 论文问题 | 代码处理 | 评价 |
|---|---|---|---|
| Eq.(20) | 正文说"起点碳势"，印刷式正功率取终点 `e_q` | 取起点 `e_src` | 合理；论文第 4 处排版错误 |
| Eq.(28) | 印为 `×T(T−1)/2`，会得到 124 量级 | 取平均（÷对数） | 合理；否则与"0–1"矛盾 |
| Eq.(14) | 谷时 `X_AC=0` 与 `X_Melting=0` + 热平衡不可行 | 谷时允许 AC | 必要修正；但削弱了 IS 的贡献（H-07） |
| Eq.(11) | `0.2ES_max` 与 Table 3 的 0.15 冲突 | 取 0.15 | 存疑；见 M-01 |
| Eq.(1) | 单个 `w_out` 对两个延迟求和 | 照字面实现 | **不合理**；导致数据不守恒，见 H-01 |

---

## 5. 结果可信度

### 5.1 `comparison.csv` 逐列评价

| 列 | 复现−论文范围 | 评价 |
|---|---|---|
| 运行成本 | −2.57 % ~ −0.36 % | 系统性偏低；由 DATA_SCALE/λ 标定，不是独立验证 |
| 购电成本 | −3.28 % ~ +0.05 % | 同上；Case 3/4 几乎完全一致是标定的结果 |
| 维护成本 | +2.96 % ~ +18.84 % | 系统偏高；小项（~300–400 元），但与论文的口径差异未解释清楚 |
| 启停成本 | −16.38 % ~ +0.48 % | Case 1–4 偏低 14–16 %；`Σabs(Δn)` 近似导致 |
| 碳交易成本 | −3.49 % ~ +8.65 % | 与碳排同向；Case 6/8 偏高 5–9 % |
| 弃电率 | +1.48 pp ~ −2.14 pp | **口径不可比**（H-03）；Case 5/7 偏低 2.1 pp |
| 碳排责任 | −3.49 % ~ +8.65 % | 方向对，绝对值受 fuel/line/penalty 影响（H-04/H-05） |
| 互补性 | +0.004 ~ +0.029 | Case 1–5/7 好；Case 6/8 偏高 6 %（H-06/§4.3） |

**判断**：这些偏差**大体在"输入数据缺失导致的合理重构"范围内**（2–9 %），
但**不能反过来证明模型正确**：λ、DATA_SCALE、燃料成本、线路 13 MW、搬移罚、非 IDC 负荷
都是可以调的量；把它们一起调，2 % 的吻合并不难。真正的独立验证应来自
（a）Fig. B1 的逐时机组出力；（b）Fig. 6 的逐时数据/服务器曲线；（c）Fig. 5 的逐时
EES/IS 功率。复现只做到了量级和部分形状，没有做到逐点。

### 5.2 哪些结论**不能**从这次复现得到支持

1. **"Δe<1e-6 收敛"**：Case 6/8 在 40 次、任意阻尼下都不收敛；报告值不是均衡（B-01）。
2. **表 6/表 7 的三位小数绝对数值**：输入未公开 + 多点标定；只能当区间/趋势。
3. **QoS/SLA 满足**：Eq.(8) 未实现，且 λ_eff 使 Eq.(8) 不可行（H-02）。
4. **弃电率 5.996 %→1.210 %**：口径不一致；外网口径 Case 8=0 %，混合口径 Case 1=7.478 %（H-03）。
5. **IS 单独贡献 1.653 %/1.676 %**：复现 0.283 %/0.270 %，差 6 倍（H-07）。
6. **EES 碳累积/释放、prosumer 售电**：Eq.(19) 未实现，`p_grid≥0`（H-06）。
7. **Fig.17 时延↑成本↓**：复现非单调，且被 Eq.(1) 重复计数污染（H-01/M-06）。
8. **Fig.18 中等交互占比最优（U 形）**：复现成本单调下降到 0.9；无平台（M-06）。
9. **Fig.19 40 % 渗透率互补性最优**：复现 10–40 % 持平、50 % 后下降；且总容量不恒定（M-06）。
10. **MILP/Big-M 可扩展性**：实际是 LP；`integer_servers=False`（M-03）。
11. **Fig.5 的 EES 9:00–10:00 充电 / 19:00–20:00 放电**：代码严格谷时充电，
    复现的 EES 只在 1–7 时充电（H-07）。
12. **Fig.12/13/14 的逐时调度**：复现只能对齐"形态/机制"，不能逐点（README 已承认）。

### 5.3 哪些结论**可以**得到支持

- **排序**：Case 1–4 成本/碳排几乎不变；Case 5–8 显著下降；Case 8 成本最低、
  Case 6 碳排最低——这些在复现和论文中一致（表 6/7 的行间排序）。
- **主机制**：数据时空调度（Cases 5–8）是降本/降碳的主要来源；碳感知（Cases 6/8）
  进一步把碳排压到 1/3；动态碳强度引导负荷向低碳节点（IDC2/PV、IDC3/wind）迁移，
  在复现中确实出现（`fig12/13/14` 的形态）。
- **符号**：碳价↑→碳排↓（弱）、渗透率↑→成本/碳排↓、弃电↓→互补性↑（方向）。
- **CEF 自洽**：碳守恒 1e-15；节点碳势在 [0,0.944]；OPF 功率平衡/线路限值成立。
- **成本结构**：购电 > 维护 > 碳交易 > 启停的相对大小、以及"数据调度使启停费腰斩"一致。

---

## 6. 结论与分级

### 6.1 分级

| 层级 | 判定 | 理由 |
|---|---|---|
| 可运行/可复算 | ✅ | 75 s 全流程；18 项测试通过；结果可重跑 |
| 公式实现正确 | ❌ | Eq.(1)/(8)/(19) 未正确实现；Eq.(2)/(4) 被违反；Eq.(35) 简化 |
| 机制复现 | ⚠️ 部分 | 数据迁移/降本降碳/CEF 出现；但 EES 碳累积、IS 价值、QoS 缺失 |
| 定量趋势复现 | ⚠️ 部分 | 成本/碳排主趋势成立；Fig.17/18/19 和 Table 7 弃电率不成立 |
| 数值精确复现 | ❌ | 输入缺失 + 多点标定；2–9 % 偏差不可当验证 |
| 收敛性复现 | ❌ | Case 6/8 按论文迭代不收敛（B-01） |

**最终分级：仅可作为「趋势复现」（C 级），不能作为「方法复现」，也不是「不可信」。**

- 不是"不可信"：模型自洽、代码可运行、CEF/功率/热平衡闭合、主机制和排序正确；
- 不是"方法复现"：QoS、EES 碳累积、数据守恒、两阶段均衡四个方法级要素缺失/失败；
- 是"趋势复现"：成本/碳排的方向、排序、主机制可用；但**只能引用符号和排序，
  不能引用三位小数、不能引用收敛性、不能引用 Table 7 的弃电率水平、不能引用
  Fig.17/18/19 的具体形状**。

### 6.2 修复优先级（如果要把它提升到"方法复现"）

1. **P0**：修 Eq.(1) 的 `w_out[t,d]`（H-01）+ 统一两阶段 `e_used/e_new` 评估（B-01）；
2. **P0**：实现 Eq.(8) 并处理 λ/T_max 的不可行（H-02）；
3. **P1**：统一弃电率口径（H-03）；实现 Eq.(19)/双向售电（H-06）；
4. **P1**：对 fuel/line/penalty 做敏感性并报告区间（H-04/H-05）；
5. **P2**：修 Fig.17/18/19 的敏感性定义（M-06）；修文档 overclaim（M-08）；
6. **P2**：补测试（M-09）、补归档（M-10）、修参数缓存（M-04）。

### 6.3 一句话

**这是一份工程质量很高、文档很诚实的"标定型趋势复现"；但论文方法层面的四个硬约束
（数据守恒、QoS、EES 碳累积、两阶段收敛）在复现中都不成立，因此不能把它当作论文方法的
可信复现，只能当作机制/趋势的独立佐证。**

---

## 附录 A：复算命令与关键实验

```powershell
# 1) 测试（不写缓存）
$py = "C:\Users\genhao\AppData\Local\Programs\Python\Python312\python.exe"
$env:PYTHONDONTWRITEBYTECODE = "1"
& $py -B -m pytest repro_idc_dci\tests -q -p no:cacheprovider
# -> 18 passed in 6.05s

# 2) 读取已保存结果，复算守恒/平衡（示例）
& $py -B <temp_script>.py   # 只读 case_arrays.npz / cases.json / comparison.csv

# 3) 参数扰动（在内存中改 config，不写任何结果文件）
#    λ=72,000: 需同时改 model.SRV_PER_UNIT
#    line=130: 需 monkeypatch twostage.solve_dc_opf(..., line_rating=130)
#    这些"必须 monkeypatch"本身就是 M-04 的证据
```

关键实验汇总：

| 实验 | Case 1（或 Case 5） | Case 8（或 Case 7） | 说明 |
|---|---:|---:|---|
| 基准成本（元） | 99,015.4 | 79,225.4 | 论文 100,870.9 / 80,921.0 |
| 基准碳排（tCO2） | 39.47 | 12.44 | 论文 40.896 / 11.448 |
| λ_eff=72,000 成本（元） | 3,730 | — | IT 11.6 MWh，购电 5.57 MWh |
| DATA_SCALE=1.0 成本（元） | 108,087 | 88,239 | +9.2 % / +11.4 % |
| 煤/气成本互换 碳排 | 29.27 | 8.50 | −25.8 % / −31.7 % |
| 线路 130 MW 碳排 | 29.57 | 7.74 | −25.1 % / −37.8 % |
| 负荷 −10 % 碳排 | 35.59 | 11.33 | −9.8 % / −8.9 % |
| 负荷 +10 % | **infeasible** | **infeasible** | 13 MW 线路无裕度 |
| 搬移罚 0 → 0.01 碳排（Case 5 / Case 7） | 31.85→33.83 | 21.14→35.19 | Case 7 跳变 +66 % |
| 阻尼 α=0.1…1.0 | — | 最小 Δe≈0.10 | 无收敛 |

## 附录 B：审计证据索引（文件:行号）

| 主题 | 证据 |
|---|---|
| Eq.(1) 重复计数 | `src/idc_repro/model.py:177-183` |
| 数据守恒测试缺口 | `tests/test_model_consistency.py:73-77` |
| Eq.(8)/T_max 死参数 | `src/idc_repro/config.py:80`；`model.py:186` |
| 弃电率混合口径 | `src/idc_repro/runner.py:55-57` |
| 弃电率外网口径 | `src/idc_repro/twostage.py:59-63`；`figures.py:166-168` |
| 两阶段 best/iterations | `src/idc_repro/twostage.py:139-164` |
| 碳成本 e_used | `src/idc_repro/model.py:314-315` |
| 报告用 e_new | `src/idc_repro/runner.py:70-71` |
| 燃料成本 | `src/idc_repro/config.py:71` |
| 线路 13 MW | `src/idc_repro/config.py:66`；`ieee14.py:113,132-133` |
| 搬移罚 | `src/idc_repro/model.py:169-170`；`config.py:180-182` |
| Eq.(19) 缺失 | `src/idc_repro/cef.py`（无 e_G/F0/T0）；`model.py:151` |
| p_grid≥0 | `src/idc_repro/model.py:117,151` |
| Eq.(11) SOC 下界 | `src/idc_repro/config.py:100-102`；`model.py:148` |
| AC 容量 | `src/idc_repro/config.py:103`；`model.py:149,256` |
| LP 非 MILP | `src/idc_repro/model.py:129`；`milp.py:64-86` |
| 参数缓存 | `src/idc_repro/model.py:55`；`ieee14.py:113` |
| 结果元数据 | `results/tables/reproduced_cases.csv` Case 6/8；`results/runs/cases.json` |
| 文档不一致 | `docs/01:20,23,48`；`docs/03:145-146`；`docs/05:67-72,91`；`docs/04:168` |

---

### 文件校验（审计时的版本）

| 文件 | SHA256（前 16 位） |
|---|---|
| `src/idc_repro/model.py` | `70D50EB4517DF380` |
| `src/idc_repro/twostage.py` | `CA2D5FC2EC5F0C60` |
| `src/idc_repro/runner.py` | `102EE95717F9C460` |
| `src/idc_repro/cef.py` | `E69A88F8345900C2` |
| `src/idc_repro/config.py` | `BF2984FD3397DEBD` |
| `results/tables/comparison.csv` | `61B6F5AE992EC4CC` |

*（本报告为只读审计；除本文件外未修改仓库内任何文件。）*
