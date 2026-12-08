# 01 模型：双时间尺度电-算-碳协同 DRCC 调度

对应原文 Song et al., *Applied Energy* 426 (2026) 128602 第 2-4 节。
本文件给出复现代码与原文公式的逐条映射，便于核查"机制是否一致"。

## 1. 符号与集合

| 代码 | 原文 | 含义 |
|---|---|---|
| `C.HORIZON=24` | \|T_h\| | 快时间尺度小时段 |
| `C.SLOW_BLOCKS=6`、`C.BLOCK_LEN=4` | \|T_slow\| | 慢时间尺度 4 h 区块 |
| `C.MGS`（5 个） | M | 微电网集合 |
| `C.DCS`（5 个） | D | 数据中心集合，`dc.mg` 给出所属微电网 |
| `C.N_TRAIN=30` | \|N_t\| | 每个时段用于构造经验分布的样本数 |
| `C.N_TEST=300` | — | 样本外可靠性检验场景数（优化器不可见） |
| `C.BATCH_MAX_DELAY=3` | W^max_d | 批处理最大可延迟时段数 |

## 2. 快时间尺度运行约束

### 2.1 微电网（式 (1)-(5), (15)-(17)）

代码：`model.FastModel._build` 中 `bal[...]`、`soc[...]`、`soc0[...]`、`mutual[...]`、`carbon[...]`。

- **功率平衡 (1)**：`Pg + Pren + Pdis + Pbuy + Pin = load + Pch + Psell + Pout + Σ PDC`
- **机组出力与爬坡 (2)**：`0 ≤ Pg ≤ Pgen_max`（本算例不计爬坡，见 02 假设 A-03）
- **购售电 (3)**：`0 ≤ Pbuy ≤ Pbw_max`，`0 ≤ Psell ≤ Psl_max`，且 `πsell = 0.30·πbuy < πbuy`
- **互济 (4)**：`0 ≤ Pin, Pout ≤ Pex_max`，全体成员满足 `Σ_m Pin = Σ_m Pout`
  （原文将互济平衡放在 ADMM 的共识集 C 中，集中式为等价约束）
- **储能 (5)**：`SOC_{t}·E = SOC_{t-1}·E + Δt(η_ch Pch − Pdis/η_dis)`，
  `SOC_0 = SOC0` 为给定量，`0.1 ≤ SOC ≤ 0.9`，充放互斥由目标函数中的退化成本近似
  （见 02 假设 A-04）
- **碳排放配额 (16)**：`Σ_t (EF_grid,t·Pbuy + EF_gen,m·Pg)·Δt ≤ E_cap,m + Σ_t B_CER + γ_TGC·Σ_t B_TGC`
- **运行成本 (17)**：购电、售电、二次发电成本、储能退化、碳权（CER/TGC）与 SLA 罚金
- **目标 (22)**：`J = C_econ + w_c·C_carbon + w_s·C_SLA`，本复现取 `w_c = w_s = 1`

### 2.2 数据中心（式 (6)-(13)）

代码：`model.FastModel._build` 中 `cons_int`、`cons_bat`、`wproc`、`cap`、`pdc`、`pdev`、`wan`。

- **交互式工作负载守恒 (7)(10)**：`λ_int,d,t = Σ_d' ν_{d,d',t} + w_drop_int`
- **批处理守恒 (7)(11)**：`λ_bat,d,t = Σ_d' Σ_τ q_{d,d',t,τ} + w_drop_bat`，
  `τ ∈ [t, t+W_d,t]`，`W_d,t = min(Wmax_d, |T_h|−1−t)`
- **处理量 (12)**：`Wproc_{d,t} = Σ_d' ν_{d',d,t} + Σ_d' Σ_τ q_{d',d,τ,t}`
- **服务器容量 (8)**：`Wproc_{d,t} ≤ 3600·Δt·μ_d·S̄_d`（`res` 为服务承诺，不占用
  专用容量，与原文式 (8) 一致；见 02 补充说明）
- **IT 功率 (10)**：`P_IT = S̄_d·p_idle + (p_peak/(3600μ_d))·Wproc`
- **PUE (11)**：`P_DC = PUE_d · P_IT`
- **功率偏差 (13)**：`p⁺ − p⁻ = PUE·(p_peak/(3600μ_d))·(λ_int+λ_bat − Wproc)`
- **WAN 带宽 (9)**：`Σ b_req·迁移量/1000 ≤ WanCap_{d,d'}·Δt`（GB/h）
- **功率结算 (18)**：`C_STF = Σ_t (π⁺p⁺ − π⁻p⁻)Δt + Σ 迁移费用`
- **SLA (19)**：`C_SLA = Σ (π_drop_int·w_drop_int + π_drop_bat·w_drop_bat)`

## 3. 不确定性建模（式 (23)-(38)）

- **不确定量 (23)**：`ξ = (P̃_load, P̃_ren, λ̃_int, λ̃_bat)`，`N=30` 个同步样本，
  生成器见 `data.simulate_days`：空间天气相关、跨 DC 工作负载相关、小时 AR(1) 噪声。
- **一般形式 (24)-(25)**：以训练样本经验分布近似真实分布。
- **功率平衡风险约束 (26)**：
  `g_bal,m,t = (P̃_load−P̃_ren)+ΣP_DC −(Pg+Pdis+Pbuy+Pin−Pch−Psell−Pout) − r_bal ≤ 0`
- **交互式 SLA 风险约束 (27)**：
  `g_sla,d,t = λ̃_int − (Σν + res) ≤ 0`
- **Wasserstein 模糊集 (28)-(31)**：标准化坐标下的 L∞ 球，半径 ρ（`C.RHO`）。
- **DR-CVaR 重构 (32)-(36)**：引入 θ、s_n，得到
  `a'(Ξ) + θ + (1/(εN))Σ s_n + ρ‖b'‖∞/ε ≤ 0`，
  `z_n − θ ≤ s_n`，`s_n ≥ 0`。
- **时段筛选 (37)-(38)**：`screening_pairs()` 先用确定性参考解计算筛选指标，
  只激活 `ζ > −δ` 的对；再用完整模型校验并补加，直至无新增。

## 4. 慢时间尺度 SAC 容量预配置（式 (39)-(57)）

- 状态 (49)-(50)：区块预测统计量（各 DC 到达均值/标准差、各 MG 负荷/新能源均值/标准差）
  + 区块 one-hot，见 `sac.block_state`。
- 动作 (51)：`S_d = S_min + σ(φ_max·tanh(a_d))·(S_max−S_min)`，取整，见 `sac.decode_servers`。
- 奖励 (56)：`r_h = −(C_econ + w_s C_SLA)/500`（4 h 区块模型，见 02 假设 A-09）。
- SAC 损失 (53)-(55) 与温度自适应见 `sac.SACAgent.update`。

## 5. 分布式求解与结算（第 6 节）

- **局部子问题 (58)-(62)**：`admm.LocalModel`，每个微电网独立建模，
  仅通过边界变量 `u_m = Pout_m − Pin_m` 与跨 MG 工作负载副本与邻居耦合。
- **共识集 C (64)**：`{Σ_m v_m,t = 0}`（互济）与跨 MG 工作负载副本相等。
- **更新 (65)-(71)**：缩放对偶形式
  `u^k = argmin J_m + (β/2)‖u−v^{k−1}+λ^{k−1}‖²`，
  `v^k = Proj_C(α u^k + (1−α)v^{k−1} + λ^{k−1})`，
  `λ^k = λ^{k−1} + (α u^k + (1−α)v^{k−1} − v^k)`，
  β 按残差平衡规则 (70) 自适应。
- **价格信号 (73)**：集中式取各微电网功率平衡约束的对偶（`Solution.prices`）；
  ADMM 中对应收敛后的共识乘子 `βλ`。
- **Shapley 结算 (74)-(75)**：`settlement.shapley_values` 精确枚举 2^5 = 32 个联盟。

## 6. 与原文的差异

见 `05_deviations.md` 的逐条对照；影响机制实现的差异集中在：
DR-CVaR 约束中的**容量备用变量** `r_bal`、**服务预留** `res`、
以及慢时间尺度奖励使用 4 时段区块模型。
