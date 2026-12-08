# Song et al. (2026, *Applied Energy* 426:128602) 精读笔记
## —— 面向"确定性版本"复现的方程、符号与参数提取

> **原文**：C. Song, H. Chen, J. Wang, Y. Sun, C. Gong, D. Chauhan, C. Zhang, D. Srinivasan,
> "Bi-timescale distributionally robust optimization for power-computing-carbon coordination in multi-microgrids with data centers",
> *Applied Energy* **426** (2026) 128602. DOI: 10.1016/j.apenergy.2026.128602
> 收稿 2026-04-26 / 修回 2026-07-11 / 录用 2026-07-31 / 在线 2026-08-06。
>
> **本笔记的来源**：英文抽取全文 19 页（2875 行）逐页通读；并用中文译本
> （`含数据中心的多微电网电力-算力-碳协同双时间尺度分布鲁棒优化.txt`，2498 行，同源译文）交叉核对术语。
> 已用 grep 检索 `Table / Appendix / parameter / MW / MWh / CNY / tCO2 / 参数 / 表` 等关键词确认：**全文除 Table 1、Table 2 外没有任何参数表、附录或参数清单**。
>
> **标注约定**
> - **【原文】**＝论文明确写出（含公式编号与页码）。
> - **【推断】**＝由公式结构、量纲或上下文必然推出，但论文未逐字说明。
> - **【缺失】**＝论文未给，做确定性复现必须外生设定。
> - **【观察】**＝本人对模型性质的分析判断，可能带批判性，非论文观点。
>
> **页码**指 PDF 物理页（"===== PAGE n =====" 编号），与刊物页码一致（p.1–19）。

---

## 0. 一句话结论与复现可行性判断

【原文】该文提出"日前 SAC 定整数服务器数 → 准实时 Wasserstein-DRCC 调度 → 分布式 ADMM 求解 → 采样 Shapley 分摊"的四段式框架，覆盖 5 微电网 + 5 数据中心的电-算-碳协同（摘要 p.1；§1.3 p.4）。

【观察】**该文是"结构性"论文，不是"参数可复现"论文**。全文定量信息仅有：
① 算例规模 5 MG / 5 DC；② 七案例相对降幅 32.3% / 27.7% / 75.4%；③ 闲置 IT 功率降约 13%；
④ Table 2 的 5 个微电网成本与 Shapley 分摊（元）；⑤ 引言中 IEA 的 415 TWh / 945 TWh。
**没有** Δt、调度时段数、PUE、服务器数上下限、服务率、功率系数、带宽、延迟窗、任何电价/碳价/排放因子/配额/绿证系数、目标权重、Wasserstein 半径、违约概率、样本数、ADMM 与 SAC 超参。
→ **结论：模型结构与方程可 100% 复现；数值结果不可复现**。下文第 5.5 节列出完整缺失参数清单，第 7 节给出确定性版本的落地建议。

---

## 1. 双时间尺度架构：谁决定什么、日前量如何锁死日内问题

### 1.1 层级划分（§2.1, p.4–5；Fig. 1, p.5；Fig. 3, p.9）

【原文】系统由多微电网协调运营商（multi-microgrid coordination operator）与若干自治微电网构成；微电网内部保留本地运行信息、成本函数与设备约束（§2.1, p.4）。

| 时标 | 论文称谓 | 决策者 | **决策内容（原文范围）** | 出处 |
|---|---|---|---|---|
| 慢时标（慢于日内） | slow timescale，"day-ahead" | SAC 智能体 | **仅**每个数据中心被激活的整数服务器数 $S_{d,h}$ | §2.1 p.4–5；§5.1 Eq.(39) p.9；§5.2 Eq.(41) p.9 |
| 快时标 | fast timescale / quasi-real-time | 分布式优化（proximal adaptive ADMM） | 数据中心工作负载调度、微电网调度、SLA、碳配额与绿证采购、DR-CVaR 辅助变量 | 摘要 p.1；§6.1 p.11 |

【原文·关键】"At the slow timescale, the soft actor-critic (SAC) algorithm is used to determine the number of activated servers for each data center. The resulting server count is then passed to the fast timescale as a **fixed capacity parameter**."（§2.1, p.4–5）

【原文】日前层**不含任何功率、能量、碳市场投标决策**：CER/TGC 采购变量 $B^{CER}_{m,t}, B^{TGC}_{m,t}$ 属于快时标决策集合 $\Xi$（Eq.(15)–(16), (20), p.7）。这意味着本文没有"日前能量-碳联合出清"层，只有"服务器容量预配置 + 全时域滚动鲁棒调度"两层。

### 1.2 日前层（SAC）的完整形式化（§5, p.9–10）

**(a) 固定化机制——全篇最关键的耦合方程**

$$\bar S_{d,h} := S_{d,h},\qquad \forall d\in\mathcal D,\ h\in\mathcal T^{\text{slow}} \tag{39, p.9}$$

【原文·逐字】"The overbar indicates that the day-ahead server-count decision is fixed when the fast-timescale model is solved, **rather than representing an upper bound or an average value**. For all $t\in\mathcal T_h$, $\bar S_{d,h}$ is treated as a **known parameter** in the workload-capacity constraint and the data center power model."（§5.1, p.9）

**(b) MDP 定义（§5.2, p.9–10）**

- **状态**（Eq.(40), p.9）——只含外生预测统计量：
$$\mathbf s_h=\Big[\{\hat\mu^{int}_{d,h},\hat\sigma^{int}_{d,h},\hat\mu^{bat}_{d,h},\hat\sigma^{bat}_{d,h}\}_{d\in\mathcal D},\ \{\hat\mu^{ren}_{m,h},\hat\sigma^{ren}_{m,h},\hat\mu^{load}_{m,h},\hat\sigma^{load}_{m,h}\}_{m\in\mathcal M}\Big]^\top\in\mathbb R^{n_s}$$
【原文】"The state includes only exogenous predictive information and **excludes fast-timescale decision variables**."（p.9）
【推断·量纲】$n_s = 4|\mathcal D| + 4|\mathcal M|$；5 MG + 5 DC 时为 **40**。统计量取自 §4.1 的样本集，与不确定性表示一致。
- **动作**（Eq.(41), p.9）：$\mathbf a_h=(S_{d,h})_{d\in\mathcal D}$，$S_{d,h}\in\{S^{\min}_d,\dots,S^{\max}_d\}$，整数；动作维数 $|\mathcal D|=5$。
- **转移**（Eq.(42), p.10）：$\mathbf s_{h+1}=\boldsymbol\omega_{h+1}$（下一快时域预测统计量）。【原文】"its effect is reflected in the reward rather than in the state-transition model."（p.10）——服务器数不改变外生统计量。
- **奖励**（Eq.(43)–(48), p.10）：
$$\hat C^{op}_h=\big(C^{econ}+w^{carbon}C^{carbon}\big)\big|_{\Xi=\Xi^*},\qquad \hat C^{SLA}_h=C^{SLA}\big|_{\Xi=\Xi^*}$$
$$\Phi^{DRCC}_h=\begin{cases}0,&\text{feasible}\\ \Phi^{\max},&\text{infeasible}\end{cases}\qquad(\Phi^{\max}>0)$$
$$r_h=-\psi^{econ}\hat C^{op}_h-\psi^{SLA}\hat C^{SLA}_h\ (\text{可行});\qquad r_h=-\psi^{infeas}\Phi^{DRCC}_h=-\psi^{infeas}\Phi^{\max}\ (\text{不可行})$$
【原文·明确给出的权重归一化公式】$\psi^{econ}=1$，$\psi^{infeas}=\mathbb E[\hat C^{op}_h]/(\mathbb E[\Phi^{DRCC}_h]+\epsilon_0)$，$\psi^{SLA}=\mathbb E[\hat C^{op}_h]/(\mathbb E[\hat C^{SLA}_h]+\epsilon_0)$；$\epsilon_0$ 防零除；成本与 SLA 均值只在可行转移上统计，$\mathbb E[\Phi^{DRCC}_h]$ 在所有采样配置上统计（Eq.(48), p.10）。
【缺失】$\Phi^{\max},\epsilon_0$ 数值。

**(c) SAC 训练细节（§5.3, p.10）**

- 最大熵目标（Eq.(49), p.10）：$J(\pi_\theta)=\mathbb E_{\pi_\theta}\big[\sum_{h=0}^{|\mathcal T^{\text{slow}}|-1}\gamma^h(r_h-\alpha\log\pi_\theta(\mathbf z_h|\mathbf s_h))\big]$，**注意求和上限 $|\mathcal T^{\text{slow}}|-1$ 显式出现**，说明慢时标可有多个周期。
- 重参数化（Eq.(50)）：$\mathbf z_h=\boldsymbol\mu_\theta(\mathbf s_h)+\boldsymbol\sigma_\theta(\mathbf s_h)\odot\boldsymbol\eta_h$，$\boldsymbol\eta_h\sim\mathcal N(\mathbf 0,\mathbf I_{|\mathcal D|})$，$\mathbf z_h\in\mathbb R^{|\mathcal D|}$。
- **整数映射（可直接复用的公式）**（Eq.(51), p.10）：
$$S_{d,h}=\mathrm{clip}\Big(\mathrm{round}\big(S^{\min}_d+(S^{\max}_d-S^{\min}_d)\sigma(z_{d,h})\big),\,S^{\min}_d,\,S^{\max}_d\Big)$$
- STE 代理导数（Eq.(52)）：$\partial S_{d,h}/\partial z_{d,h}\approx(S^{\max}_d-S^{\min}_d)\sigma(z_{d,h})(1-\sigma(z_{d,h}))$。
- 双评论家 TD 目标/损失/策略损失/温度损失/软更新：Eq.(53)–(57), p.10；**目标熵 $H^{tar}=-|\mathcal D|$ 明确给出**（Eq.(56) 后，p.10）。
【缺失】$\gamma,\alpha$ 初值、学习率、回放池大小、批量、训练回合数、$\tau^{tar}$、训练所用历史数据来源、训练/测试是否同一系统。

### 1.3 准实时层（快时标）到底决策什么

【原文】给定 $\bar S_{d,h}$ 后，在 $\mathcal T_h$ 上**一次性求解** Wasserstein-DRCC 调度问题（§5.1 p.9；§6.1 p.11），决策集合 $\Xi$ 包含（据 §3 全部方程）：
1. $\nu_{d\to d',t}$（交互式工作负载的**同时段**空间分配，p.6 Eq.(7)）
2. $q_{d\to d',t\to\tau}$（批处理工作负载的**空间+时间**分配，p.6 Eq.(7)）
3. $w^{drop,int}_{d,t},w^{drop,bat}_{d,t}$（未服务量，p.6 Eq.(7)–(8)）
4. $W^{proc}_{d,t}$（处理量，由守恒式决定，p.6 Eq.(7)）
5. $P^{DC}_{d,t},p^{DC,+}_{d,t},p^{DC,-}_{d,t}$（数据中心功率与相对基线的减/增分量，p.7 Eq.(10)–(13)）
6. 微电网侧 $P^{gen},P^{ren},P^{dis},P^{ch},P^{buy},P^{sell},P^{in},P^{out},SOC$（p.6 Eq.(1)–(5)）
7. 碳侧 $B^{CER}_{m,t},B^{TGC}_{m,t}$（p.7 Eq.(15)–(16)）
8. DR-CVaR 辅助变量 $\theta_{i,t},s^{(n)}_{i,t}$（p.8–9 Eq.(31)–(36)）

【原文】"the fast-timescale Wasserstein-DRCC scheduling model treats $\bar S_{d,h}$ as fixed **within each horizon**"（§5.1, p.9）。
【缺失】**是否"只执行首时段再滚动"未说明**；从 §5.2 的状态取下一时域预测统计量、且 §6.1 "the reformulated ... problem **over $\mathcal T_h$**"看，更接近"每个慢周期解一个全时域问题"，但**执行-滚动机制（receding horizon）与 $\Delta t$、$|\mathcal T_h|$ 均未给出**。

### 1.4 日前量如何"锁死"日内问题——机制链（这是本文的核心创新点）

【原文】§5 开头明确："If server counts were optimized jointly with workload scheduling and microgrid dispatch, **mixed-integer coupling** would be introduced into the data center capacity and power models, which would weaken the tractability of the reformulated scheduling problem."（p.9）

【原文/推断】链条如下（每步均有原文或公式支撑）：

1. **定值化**：Eq.(39) 把整数决策降维成参数（p.9）。
2. **进入处理能力约束**：Eq.(8) 上限 $3600\Delta t\,\mu_d\bar S_{d,h}$ 变为常数 → 约束线性（p.6）。
3. **进入功率模型**：Eq.(10) $P^{IT}=p^{idle}_d\bar S_{d,h}+\kappa_d W^{proc}/(3600\Delta t)$ → 闲置项变常数；进而 Eq.(11) 基线 $P^{DC,0}$ 为确定常数，Eq.(13) 偏差 $p^{+}-p^{-}=\mathrm{PUE}_d\kappa_d(\lambda^{int}+\lambda^{bat}-W^{proc})/(3600\Delta t)$ 对决策变量**线性**（p.6–7）。
4. **保仿射性 → 保 DRCC 可解性**：【原文】"The affine dependence on uncertainty is retained **because the server-count parameter $\bar S_{d,h}$ is fixed** before the quasi-real-time problem is solved."（§4.3, p.8，Eq.(30) 之前）。若 $S$ 是变量，则 $P^{IT}$ 含 $S\cdot W^{proc}$ **双线性项**，$g_{i,t}(\Xi,\boldsymbol\xi_t)$ 不再对 $\boldsymbol\xi_t$ 仿射，Eq.(31)→Eq.(32) 的 DR-CVaR 有限维重构失效（【推断】此即"preserve convexity"的实质）。
5. **反馈闭环**：快时标解出 $\Xi^*$ 后，把 $\hat C^{op}_h,\hat C^{SLA}_h,\Phi^{DRCC}_h$ 回传给 SAC 作为奖励（Eq.(43)–(48), p.10），SAC 据此更新策略——**这是"离线训练"闭环，不是在线滚动闭环**（【推断】：论文未提在线更新策略）。

【观察·版本差异提示】本文的"日前"其实只是"慢时标"，且慢时标周期数 $|\mathcal T^{\text{slow}}|$ 未给定：可能是 1（真日前，全天一个服务器数）也可能是若干（日内多次调整服务器数）。§7.7 说 SAC "adjusted the server provisioning level according to **time-varying** operating conditions"（p.16），暗示 $|\mathcal T^{\text{slow}}|>1$。**复现时需自行决定，并作为敏感性维度。**

---

## 2. 数据中心模型（§2.2, p.5；§3.2, p.6–7）

### 2.1 工作负载分类（§2.2, p.5；§3.2, p.6）

【原文】按 SLA 延迟容忍度分两类：
- **交互式（interactive）**：必须"immediately"服务、**不允许延期**；只能在**同一时段**内做空间迁移（"scheduled within the arrival period"）。
- **批处理（batch）**：可在**最大延迟窗**内延期（"can be deferred within a prescribed maximum delay window"）。
【原文】时空调度 = 空间迁移（跨 DC 分配）＋ 时间延期（批处理跨时段），两者"distinct but coupled"（§2.2, p.5）。

### 2.2 有效延迟窗（Eq.(6), p.6）

$$W^{eff}_{d,t}=\min\{W^{\max}_d,\ |\mathcal T_h|-t\},\qquad \forall d\in\mathcal D,\ t\in\mathcal T_h$$

【原文】作用："prevents batch workloads from being scheduled beyond the horizon"（p.6）。
【缺失】$W^{\max}_d$ 数值、$|\mathcal T_h|$ 数值。

### 2.3 时空分配变量与守恒方程（Eq.(7)–(8), p.6）

**变量语义（原文逐条）**：
- $\nu_{d\to d',t}$：period $t$ 在源 DC $d$ 产生的**标称交互式**负载中，被承诺在**同一时段**由 DC $d'$ 服务的部分（$d'=d$ 为本地执行，$d'\neq d$ 为跨站）。
- $q_{d\to d',t\to\tau}$：period $t$ 到达 DC $d$ 的**批处理**负载中，被分配到 DC $d'$ 在 period $\tau$ 处理的部分（$\tau\ge t$）。
- $w^{drop,int}_{d,t},w^{drop,bat}_{d,t}$：未服务的交互式/批处理负载（进入 SLA 罚金）。
- $W^{proc}_{d,t}$：DC $d$ 在 period $t$ 实际处理的工作负载（单位：**每时段请求数**，p.6 原文明确）。

**守恒方程（Eq.(7), p.6）**：
$$
\begin{cases}
A_{d,t}=\lambda^{int}_{d,t}+\lambda^{bat}_{d,t}\\[2pt]
\lambda^{int}_{d,t}=\displaystyle\sum_{d'\in\mathcal D}\nu_{d\to d',t}+w^{drop,int}_{d,t}\\[2pt]
\lambda^{bat}_{d,t}=\displaystyle\sum_{d'\in\mathcal D}\ \sum_{\tau=t}^{t+W^{eff}_{d,t}}q_{d\to d',t\to\tau}+w^{drop,bat}_{d,t}\\[2pt]
W^{proc}_{d,t}=\displaystyle\sum_{d'\in\mathcal D}\nu_{d'\to d,t}+\sum_{d'\in\mathcal D}\ \sum_{\tau'=\max\{1,\,t-W^{\max}_{d'}\}}^{t}q_{d'\to d,\tau'\to t}
\end{cases}
$$
【原文】$\lambda^{int}_{d,t},\lambda^{bat}_{d,t}$ 是"**nominal** interactive/batch workload arrivals **used for scheduling**"（Nomenclature, p.2）——**注意是标称值，不是实现值**；实现值 $\tilde\lambda$ 只出现在 DRCC 中（Eq.(27), p.8）。

【推断】第 4 式接收侧的下界 $\tau'\ge t-W^{\max}_{d'}$ 等价于"源 DC $d'$ 的批次在其到达后 $W^{\max}_{d'}$ 内必须被处理"，与源侧 $\tau\le t+W^{eff}_{d,t}$ 一致；$\max\{1,\cdot\}$ 防止越出时域下界。**【观察】**这一接收侧下标用的是 $W^{\max}_{d'}$ 而非 $W^{eff}_{d',\tau'}$，是论文自身写法；复现时建议统一为"$\tau' + W^{\max}_{d'}\ge t$ 且 $\tau'\ge1$"，二者等价。

**【观察·重要】** 因为守恒式用标称 $\lambda^{int}$ 且 $w^{drop,int}\ge0$，隐含 $\sum_{d'}\nu_{d\to d',t}\le\lambda^{int}_{d,t}$——即**调度承诺量不会超过标称到达量**。所以当实际到达 $\tilde\lambda^{int}>\lambda^{int}$ 时，DRCC（Eq.(27)/(36)）本质上是在约束"实现值不超过已承诺量"的概率，而不是允许超配。复现时要意识到这一点（否则会误以为可以"多服务"）。

### 2.4 处理能力约束（Eq.(8), p.6）

$$\nu_{d\to d',t}\ge0,\quad q_{d\to d',t\to\tau}\ge0,\quad w^{drop,\cdot}_{d,t}\ge0,\quad 0\le W^{proc}_{d,t}\le3600\,\Delta t\,\mu_d\,\bar S_{d,h}$$

【原文·单位说明】"Since $W^{proc}_{d,t}$ is measured as a **period-wise request count**, $3600\Delta t\mu_d\bar S_{d,h}$ gives the available processing capacity within period $t$."（p.6）
【推断·量纲】$3600\Delta t$ 把 $\Delta t$ 从**小时**换成秒 ⇒ **$\Delta t$ 以小时计**（这是全文唯一能反推时隙单位的线索）；从而 $\mu_d$ 单位为 **请求·s⁻¹·服务器⁻¹**（服务器服务率）。

### 2.5 WAN 带宽约束（Eq.(9), p.6）

$$b^{int}_{req}\,\nu_{d\to d',t}+b^{bat}_{req}\sum_{\tau=t}^{t+W^{eff}_{d,t}}q_{d\to d',t\to\tau}\le B^{\max}_{d\to d',t}\,3600\Delta t,\qquad \forall d\neq d',\ t\in\mathcal T_h$$

【原文】"The left-hand side represents the **data volume** induced by workloads assigned from $d$ to $d'$ during period $t$, and the right-hand side represents the **reserved WAN transmission capacity** over the same period."（p.6）
【推断·量纲】$b^{int}_{req},b^{bat}_{req}$＝单请求数据量（bit 或 MB/请求）；$B^{\max}_{d\to d',t}$＝**预留带宽**（数据量/秒），乘 $3600\Delta t$ 得每时段可传数据量。
【观察·关键缺口】这是**唯一的网络约束**：无时延/抖动约束、无链路级路由、无拥塞动态、无跨跳累加；结论 §8 也承认 "Network bandwidth and migration latency were treated as known parameters"（p.18），但正文其实**没有把时延写成约束**（只在结论里作为局限提了一句）。**带宽是硬上限，时延不是约束**。

### 2.6 IT 功率与 PUE 模型（Eq.(10), p.6）

$$\begin{cases}P^{IT}_{d,t}=p^{idle}_d\,\bar S_{d,h}+\kappa_d\,W^{proc}_{d,t}/(3600\Delta t)\\[3pt] P^{DC}_{d,t}=\mathrm{PUE}_d\,P^{IT}_{d,t}\end{cases}\qquad \forall d\in\mathcal D,\ t\in\mathcal T_h$$

【原文】"A linear **idle-plus-load-proportional** server power model, together with power usage effectiveness (PUE)"（§2.2, p.5）。
【推断·量纲】$p^{idle}_d$＝**每台激活服务器的闲置功率**（Nomenclature 原文："idle power per active server"）；$\kappa_d$＝**每请求能耗**（Nomenclature："workload-power coefficient"；因 $W^{proc}/(3600\Delta t)$ 为请求/秒，故 $\kappa_d$ 为 能量/请求，若功率用 kW 则 kWh/请求）；$\mathrm{PUE}_d$ 无量纲。
【原文】冷却模型**只有乘数 PUE**：无温度/负荷率依赖、无风扇/冷水机组分项、无 PUE 随负载率变化。
【缺失】$p^{idle}_d,\kappa_d,\mathrm{PUE}_d$ 数值（§7.1 只说各 DC 的 PUE 等"heterogeneous"，p.13，不给值）。

### 2.7 无弹性基线功率与功率偏差分解（Eq.(11)–(13), p.7）

【原文】"A **no-flexibility baseline** power profile is defined by assuming **local same-period processing** of the arriving workloads"（即所有 $d'=d$、所有批次 $\tau=t$）：
$$P^{DC,0}_{d,t}=\mathrm{PUE}_d\Big(p^{idle}_d\bar S_{d,h}+\kappa_d(\lambda^{int}_{d,t}+\lambda^{bat}_{d,t})/(3600\Delta t)\Big)\tag{11}$$

$$P^{DC}_{d,t}=P^{DC,0}_{d,t}-p^{DC,+}_{d,t}+p^{DC,-}_{d,t},\qquad p^{DC,+}_{d,t}\ge0,\ p^{DC,-}_{d,t}\ge0\tag{12}$$

$$p^{DC,+}_{d,t}-p^{DC,-}_{d,t}=\mathrm{PUE}_d\,\kappa_d\big(\lambda^{int}_{d,t}+\lambda^{bat}_{d,t}-W^{proc}_{d,t}\big)/(3600\Delta t)\tag{13}$$

【原文·符号定义，极易搞反】"$p^{DC,+}_{d,t}$ and $p^{DC,-}_{d,t}$ are defined as the non-negative **reduction** and **increase** components of data center power **relative to the baseline**, respectively."（p.7）→ 即 $p^{DC,+}$＝**削减**、$p^{DC,-}$＝**增载**；Eq.(12) 中削减取负号、增载取正号，与语义一致。
【原文】"Their net value is determined by Eq.(13)."

### 2.8 SLA 约束与罚金

- **结构性硬约束**：交互式只能同时段（Eq.(7) 中 $\nu$ 无 $\tau$ 维）；批处理截止＝Eq.(6) 的 $W^{eff}$ 窗；超出时域即不可排。
- **未服务罚金（软）**（Eq.(19), p.7）：
$$C^{SLA}=\sum_{t\in\mathcal T_h}\sum_{d\in\mathcal D}\Big(\pi^{drop}_{int}w^{drop,int}_{d,t}+\pi^{drop}_{bat}w^{drop,bat}_{d,t}\Big)$$
【原文】$\pi^{drop}_{int}>\pi^{drop}_{bat}\ge0$，"reflecting the stricter service requirement of interactive workloads"。
- **交互式服务覆盖的机会约束（仅不确定性版本有）**（Eq.(27), p.8）：$g^{sla}_{d,t}(\Xi,\boldsymbol\xi_t):=\tilde\lambda^{int}_{d,t}-\sum_{d'\in\mathcal D}\nu_{d\to d',t}$，要求 $\le0$ 以概率 $\ge1-\varepsilon^{sla}_{d,t}$（Eq.(29), p.8）。**批处理不受机会约束**（原文："Batch workloads are handled through admissible deferral and unserved-workload penalties rather than risk-controlled constraints", p.8）。
【观察】确定性版本中，Eq.(27) 退化为 $\sum_{d'}\nu_{d\to d',t}\ge\lambda^{int}_{d,t}$（用标称值），与 Eq.(7) 守恒式联立即得 $w^{drop,int}_{d,t}\le0\Rightarrow=0$：**确定性模型下交互式永不丢包**（罚金只剩批处理项）。这是把随机模型"确定性化"最容易被忽略的副作用。

### 2.9 功率-算力耦合链条（一张图看懂）

```
到达 λ_int, λ_bat(标称)
   │  Eq.(7) 守恒：只能"本地处理/迁移/延期/丢弃"
   ▼
ν (交互，同时段) , q (批，跨站跨时) , w_drop
   │  Eq.(7) 第4式
   ▼
W_proc (处理请求数/时段)
   │  Eq.(8) 能力上限 3600Δt·μ·S̄ ； Eq.(9) WAN 带宽上限
   ▼
P_IT = p_idle·S̄ + κ·W_proc/(3600Δt)        ← Eq.(10) 闲置项(常数) + 负荷项(线性)
   ▼  ×PUE
P_DC = P_DC,0 − p⁺ + p⁻                     ← Eq.(11)-(13)
   ▼
微电网功率平衡 Eq.(1) → 发电/购电/储能/互济 → 碳 Eq.(14) → 成本 Eq.(17)-(21) → J Eq.(22)
```

### 2.10 数据中心侧参数清单

| 符号 | 含义 | 单位 | 论文是否给值 |
|---|---|---|---|
| $\bar S_{d,h}$/$S_{d,h}$ | 激活服务器数（整数） | 台 | 【缺失】（仅给 $S^{\min}_d,S^{\max}_d$ 符号，无值） |
| $\mu_d$ | 服务器服务率 | 请求·s⁻¹·台⁻¹【推断】 | 【缺失】 |
| $p^{idle}_d$ | 单台闲置功率 | 功率/台【推断】 | 【缺失】 |
| $\kappa_d$ | 负载功率系数（每请求能耗） | 能量/请求【推断】 | 【缺失】 |
| $\mathrm{PUE}_d$ | 电能使用效率 | 无量纲 | 【缺失】（只说异质） |
| $W^{\max}_d$ | 最大延迟窗 | 时段数 | 【缺失】 |
| $b^{int}_{req},b^{bat}_{req}$ | 单请求数据量 | 数据量/请求【推断】 | 【缺失】 |
| $B^{\max}_{d\to d',t}$ | 预留 WAN 带宽 | 数据量/时段 或 /s【推断】 | 【缺失】 |
| $c^{mig}_{int},c^{mig}_{bat}$ | 交互/批处理迁移成本系数 | 元/请求（【推断】按 Eq.(18) 无 Δt 乘子） | 【缺失】 |
| $\pi^{drop}_{int},\pi^{drop}_{bat}$ | 未服务罚金 | 元/请求 | 【缺失】（仅给大小关系） |
| $\pi^{DC,+}_t,\pi^{DC,-}_t$ | 数据中心功率偏差结算价 | 元/单位电量 | 【缺失】（仅给 $\pi^{+}>\pi^{-}\ge0$） |

### 2.11 数据中心模型的隐含假设（复现时必须显式化）

1. 【原文】无迁移**能耗**：跨站迁移只改变"哪个 DC 处理"，WAN 传输电耗**未建模**（全文无此项）。
2. 【原文】容量约束用**服务率×服务器数**的乘积上限，无 M/M/c 排队、无等待队列长度状态；"队列守恒"实为 Eq.(7) 的**流量守恒 + 延期窗**。
3. 【原文】无服务器启停/休眠成本、无迁移启动时延、无预热功耗；服务器数只在慢时标变化（$|\mathcal T^{\text{slow}}|$ 内恒定）。
4. 【原文】无 DC 内部网络/冷却非线性、无温度约束、无备用容量要求。
5. 【观察】$W^{proc}$ 上界与 $P^{DC}$ 同时由 $\bar S$ 决定 ⇒ 服务器数是"算力上限"与"闲置功耗"的**单一权衡旋钮**，这正是 SAC 要学的东西。

---

## 3. 微电网 / 电网模型与碳机制（§3.1, §3.3, §3.4, p.5–7）

### 3.1 功率平衡（Eq.(1), p.6）——**母线级，无潮流**

$$P^{gen}_{m,t}+P^{ren}_{m,t}+P^{dis}_{m,t}+P^{buy}_{m,t}+P^{in}_{m,t}=P^{load}_{m,t}+P^{ch}_{m,t}+P^{sell}_{m,t}+P^{out}_{m,t}+\sum_{d\in\mathcal D_m}P^{DC}_{d,t}$$

【原文】$P^{load}$＝"Local non-DC load"（非数据中心本地负荷）。
【观察·关键差异】这是**单母线聚合平衡**：全文**没有**节点导纳/电压幅值/支路容量/无功/网损/AC 潮流。若本项目要做 AC 校核（如团队实施方案 §二所述），**必须替换掉 Eq.(1)**，其余 DC 侧与碳侧方程可原样移植。

### 3.2 发电与新能源（Eq.(2), p.6）

$$0\le P^{gen}_{m,t}\le\bar P^{gen}_m,\qquad 0\le P^{ren}_{m,t}\le\bar P^{ren}_{m,t}$$
【观察】$P^{ren}\le\bar P^{ren}$ 即**允许弃风弃光**（$P^{ren}$ 是"实际利用"而非"可用"）；无最小出力、无爬坡、无启停、无备用。

### 3.3 购售电（Eq.(3), p.6）

$$0\le P^{buy}_{m,t}\le\bar P^{buy}_m,\qquad 0\le P^{sell}_{m,t}\le\bar P^{sell}_m,\qquad \pi^{sell}_t<\pi^{buy}_t$$
【原文】"The price inequality rules out arbitrage profits from simultaneous grid purchase and sale."（p.6）
【观察】这是**价格假设**而非硬约束：模型仍允许同时买卖（因 $\bar P^{buy},\bar P^{sell}$ 独立），只是最优解会自动避开（因 $(\pi^{buy}-\pi^{sell})\delta>0$）。复现时若取 $\pi^{sell}\ge\pi^{buy}$ 会退化为套利。

### 3.4 微电网互济（Eq.(4), p.6；Eq.(63), p.11）

$$0\le P^{in}_{m,t}\le\bar P^{ex}_m,\qquad 0\le P^{out}_{m,t}\le\bar P^{ex}_m,\qquad -\bar P^{ex}_m\le P^{out}_{m,t}-P^{in}_{m,t}\le\bar P^{ex}_m$$
【原文】净互济注入 $u_{m,t}(\Xi_m):=P^{out}_{m,t}-P^{in}_{m,t}$（Eq.(63), p.11）。
【观察·**最容易踩的实现坑**】**集中式模型 Eq.(1)–(22) 里没有"$\sum_m P^{in}_{m,t}=\sum_m P^{out}_{m,t}$"这一条！** 该一致性只在分布式形式里由共识集 $\mathcal C$ 施加：【原文】"The set $\mathcal C$ enforces **mutual-support balance** and cross-microgrid workload consistency"（§6.1, p.11；Eq.(64)）。因此**若直接照抄 Eq.(1)–(22) 集中式求解，会出现"凭空多出能量"的伪解**。确定性实现必须显式补：
$$\sum_{m\in\mathcal M}P^{out}_{m,t}=\sum_{m\in\mathcal M}P^{in}_{m,t},\qquad \forall t\in\mathcal T_h\quad【必须补，原文隐含】$$
【观察·退化】Eq.(4) 不排除 $P^{in},P^{out}$ 同时为正（无二元变量，保凸性）；集中式求解存在退化解，可加极小正惩罚（如 $10^{-6}(P^{in}+P^{out})$）或事后清理。

### 3.5 储能（Eq.(5), p.6）

$$
\begin{cases}
0\le P^{ch}_{m,t}\le\bar P^{ch}_m,\quad 0\le P^{dis}_{m,t}\le\bar P^{dis}_m\\
SOC_{m,t}=SOC_{m,t-1}+\Delta t\big(\eta^{ch}_mP^{ch}_{m,t}-P^{dis}_{m,t}/\eta^{dis}_m\big)/E^{ess}_m\\
\underline{SOC}_m\le SOC_{m,t}\le\overline{SOC}_m\\
SOC_{m,0}=SOC0_m
\end{cases}
$$
【原文】初始荷电状态由 $SOC0_m$ 指定（p.6 末）。
【缺失】**无末时段 SOC 约束**（无 $SOC_{m,T}=SOC_{m,0}$），也无循环寿命/日吞吐量限制。→ 确定性复现若不加末态约束，储能会被"放空套利"，结果不可比。【观察】

### 3.6 碳排放核算（Eq.(14), p.7）

$$e_{m,t}=\big(\xi^{grid}_tP^{buy}_{m,t}+\xi^{gen}_mP^{gen}_{m,t}\big)\Delta t,\qquad \forall m\in\mathcal M,\ t\in\mathcal T_h$$
【原文】$\xi^{grid}_t$＝电网排放因子（**分时**），$\xi^{gen}_m$＝本地发电排放因子（**按微电网**）。
【观察】核算边界只含"购电 + 本地常规机组"；新能源、互济互供、储能损耗**均不计碳**（互济电力的碳归属未定义，这是一个可讨论的建模缺口）。
【原文·可复用的定性参数关系】§7.5 明确："the **local generation emission factor was higher than the grid emission factor** in the plotted periods"（Microgrid 4，p.14）→ 测试系统里存在 $\xi^{gen}_m>\xi^{grid}_t$ 的时段，因此碳价会驱动"减本地发电、增购电"。这说明其算例的排放因子结构是"本地机组更脏"，与很多国内算例（电网更脏）相反，**设置参数时要注意方向**。

### 3.7 碳配额、碳排放权（CER）与绿证（TGC）（Eq.(15)–(16), p.7）

$$B^{CER}_{m,t}\ge0,\qquad B^{TGC}_{m,t}\ge0 \tag{15}$$
$$\sum_{t\in\mathcal T_h}e_{m,t}\ \le\ E^{cap}_m+\sum_{t\in\mathcal T_h}B^{CER}_{m,t}+\gamma^{TGC}\sum_{t\in\mathcal T_h}B^{TGC}_{m,t} \tag{16}$$

【原文】$E^{cap}_m$＝"Allocated carbon-emission quota"（分配碳配额）；$\gamma^{TGC}$＝"Carbon-equivalent conversion coefficient of TGC"（绿证碳当量折算系数）。
【原文】"The TGCs term is incorporated through its **carbon-equivalent entitlement contribution**"（p.7）。
【观察·重要】
- 绿证在此**只是"碳配额当量"的购买工具**：全文**没有**可再生能源配额制（RPS）/绿证强制消纳比例约束，也没有绿证与绿电的物理对应。与团队方案中"绿电属性追溯/证书核算"是**不同的机制**，不可直接等同。
- Eq.(15) 只给下界，**未给 CER/TGC 购买上限**（无 $\bar B^{CER},\bar B^{TGC}$）。因此 Eq.(16) 在数学上"永远可满足"（超排就买），碳机制实际是**价格内化**而非**硬上限**。【观察】若本项目要"系统运行碳排放上限"（团队方案明确要求），**必须额外加 $\sum_t\sum_m e_{m,t}\le \overline E$ 之类的硬约束**——Song 的 Eq.(16) 不提供该功能。
- 无 CER/TGC 出售（$B\ge0$ 单向），故无"超额减排收益"。

### 3.8 目标函数各项与单位（§3.4, p.7）

**(a) 成本项**
$$C^{gen}_m(P^{gen}_{m,t})=a_m(P^{gen}_{m,t})^2+b_mP^{gen}_{m,t}+c_m,\qquad C^{ess}_m(P^{ch},P^{dis})=c^{deg}_m(P^{ch}_{m,t}+P^{dis}_{m,t}),\qquad a_m\ge0 \tag{17}$$

$$C^{stf}=\underbrace{\sum_{t\in\mathcal T_h}\sum_{d\in\mathcal D}\big(\pi^{DC,+}_t p^{DC,+}_{d,t}-\pi^{DC,-}_t p^{DC,-}_{d,t}\big)\Delta t}_{\text{DC 功率偏差净结算}}+\underbrace{\sum_{t}\sum_{m}\sum_{d\in\mathcal D_m}\sum_{d'\in\mathcal D\setminus\{d\}}\Big(c^{mig}_{int}\nu_{d\to d',t}+c^{mig}_{bat}\sum_{\tau=t}^{t+W^{eff}_{d,t}}q_{d\to d',t\to\tau}\Big)}_{\text{工作负载迁移成本}} \tag{18}$$

$$C^{SLA}=\sum_{t}\sum_{d}\big(\pi^{drop}_{int}w^{drop,int}_{d,t}+\pi^{drop}_{bat}w^{drop,bat}_{d,t}\big) \tag{19}$$

$$C^{carbon}=\sum_{t}\sum_{m}\big(\pi^{CER}_tB^{CER}_{m,t}+\pi^{TGC}_tB^{TGC}_{m,t}\big) \tag{20}$$

$$C^{econ}=\sum_{t}\sum_{m}\Big(\pi^{buy}_tP^{buy}_{m,t}-\pi^{sell}_tP^{sell}_{m,t}+C^{gen}_m(P^{gen}_{m,t})+C^{ess}_m(P^{ch},P^{dis})\Big)\Delta t\ +\ C^{stf} \tag{21}$$

**(b) 标量化目标**
$$\min_{\Xi}\ J:=C^{econ}+w^{carbon}C^{carbon}+w^{sla}C^{SLA} \tag{22}$$

【原文】三项"retained as separate components before scalarization to preserve their respective operational interpretations"（p.7）；$w^{carbon},w^{sla}$ 用于与 $C^{econ}$ 标量化。
【缺失】$w^{carbon},w^{sla}$ 数值（全文未给任何取值或敏感性分析）。

**【观察·符号陷阱，务必核对】** Eq.(18) 第一项按原文是 $+\pi^{DC,+}p^{DC,+}-\pi^{DC,-}p^{DC,-}$，而 $p^{DC,+}$ 是**削减**量。若按常规需求响应语义（"削减获得补偿"），该项符号应为负；按原文写法，**数据中心削减功率反而增加系统成本** $\pi^{+}p^{+}$、增载反而减少成本 $\pi^{-}p^{-}$。原文只解释了 $\pi^{+}>\pi^{-}$ 用于排除 $p^{+},p^{-}$ 同时为正（"both can be reduced without changing the net deviation while decreasing $C^{stf}$", p.7），**没有解释支付方向**。→ **实现时以原文符号为准，但必须做符号敏感性检查**；如需"削减获补偿"语义，应改为 $-\pi^{+}p^{+}+\pi^{-}p^{-}$（此时仍可用 $\pi^{+}>\pi^{-}$ 排除同时为正）。

**【推断·成本单位】** 由 Eq.(21) 中 $\Delta t$ 的位置可反推：$C^{gen}_m,C^{ess}_m$ 必须是**功率口径成本（元/h）**，故
- $a_m$：元/(h·功率²)；$b_m$：元/(h·功率)；$c_m$：元/h（空载成本）；
- $c^{deg}_m$：元/(h·功率)；
- $\pi^{buy}_t,\pi^{sell}_t$：元/电量（如 元/MWh）；$C^{stf}$ 第一项同理；
- $\pi^{CER}_t$：元/tCO₂；$\pi^{TGC}_t$：元/张（或元/单位绿证）；$\gamma^{TGC}$：tCO₂/张；
- 迁移成本 $c^{mig}$ 与未服务罚金 $\pi^{drop}$：**元/请求**（Eq.(18) 第二项与 Eq.(19) 均无 $\Delta t$ 乘子）。
- 全部正文只用"元（CNY）"作为货币单位（Table 2, p.17），**功率/电量单位全文未声明**。

### 3.9 微电网侧明确缺失的约束（复现时按需补）

【缺失】电压上下限、支路/变压器容量、节点功率平衡、无功、网损、机组爬坡、最小启停时间、旋转备用、储能末态、系统碳排硬上限、CER/TGC 购买上限、绿证强制配额、弃风弃光惩罚（弃电不罚，只体现在 $P^{ren}$ 上界）。→ 该文电网层是**最简线性母线模型**，任何"电网安全校核"都需外部补充。

---

## 4. 不确定性与 Wasserstein-DRCC（确定性版本要删除的部分）

> 本节只需知道"删什么、参数缺什么"；公式给出便于核对删除边界。

- **不确定量**（Eq.(23), p.7）：$\boldsymbol\xi_t=[\{\tilde P^{load}_{m,t}\}_{m},\{\tilde P^{ren}_{m,t}\}_{m},\{\tilde\lambda^{int}_{d,t}\}_{d},\{\tilde\lambda^{bat}_{d,t}\}_{d}]^\top\in\mathbb R^{n_\xi}$。【推断】$n_\xi=2|\mathcal M|+2|\mathcal D|$，5+5 时为 **20**。**样本是同时刻同步采样**，保留跨源相关性、不假设独立（p.8 原文）。
- **经验分布**（Eq.(24)）按**时段分别**构造 $\hat{\mathbb P}_t$；【原文】"period-wise empirical distributions allow **time-varying** uncertainty statistics, while interperiod coupling is retained through storage dynamics and workload-deferral constraints"（p.8）→ **不建模时序自相关**。
- **模糊集**（Eq.(25), p.8）：$\mathcal P_t(\rho_t)=\{\mathbb P\in\mathcal P(\mathcal X_t)\mid W_1(\mathbb P,\hat{\mathbb P}_t)\le\rho_t\}$，一阶 Wasserstein；【原文】样本"expressed in **scaled coordinates**"（p.8）→ 【缺失】缩放方式/归一化常数。
- **受控约束只有两条**（Eq.(26)–(28), p.8）：微电网功率平衡 $g^{bal}_{m,t}\le0$ 与交互式服务覆盖 $g^{sla}_{d,t}\le0$；指标集 $\mathcal I=\{(\!m,bal)\}\cup\{(d,sla)\}$。
- **DRCC**（Eq.(29)）：$\inf_{\mathbb P\in\mathcal P_t(\rho_t)}\mathbb P(g_{i,t}(\Xi,\boldsymbol\xi_t)\le0)\ge1-\varepsilon_{i,t}$。【观察】**逐条（individual）机会约束**，不是联合机会约束；Fig.12 报的"joint violation probability"只是评价指标，模型未施加联合约束（p.16）。
- **DR-CVaR 保守重构**（Eq.(30)–(32), p.8）：$g=a_{i,t}(\Xi)+\mathbf b_{i,t}^\top\boldsymbol\xi_t$（**仿射性是前提，靠 Eq.(39) 保证**），
$$\begin{cases}a_{i,t}+\theta_{i,t}+\sum_{n=1}^{N_t}s^{(n)}_{i,t}/(\varepsilon_{i,t}N_t)+\rho_t\|\mathbf b_{i,t}\|_\infty/\varepsilon_{i,t}\le0\\ \mathbf b_{i,t}^\top\hat{\boldsymbol\xi}^{(n)}_t-\theta_{i,t}\le s^{(n)}_{i,t},\quad s^{(n)}_{i,t}\ge0,\ n=1..N_t\end{cases}$$
其中功率平衡的 $\mathbf b^{bal}$ 在 $\tilde P^{load}$ 上取 $+1$、$\tilde P^{ren}$ 上取 $-1$（由 Eq.(34) 的样本行 $\hat P^{load,(n)}-\hat P^{ren,(n)}-\theta\le s$ 反推）；SLA 的 $\mathbf b^{sla}$ 在 $\tilde\lambda^{int}$ 上取 $+1$（Eq.(36)）。
- **约束筛选**（Eq.(37)–(38), p.9）：$\zeta_{i,t}(\Xi):=\max_n g_{i,t}(\Xi,\hat{\boldsymbol\xi}^{(n)}_t)+\rho_t\|\mathbf b_{i,t}\|_\infty/\varepsilon_{i,t}$；$\mathcal I^{eff}_h:=\{(i,t)\mid\zeta_{i,t}(\Xi^{(0)})>-\delta_{i,t}\}$；解完在全部 $\mathcal I\times\mathcal T_h$ 上重评、补入、重解至收敛。
- 【缺失】$N_t$（样本数）、$\varepsilon^{bal}_{m,t},\varepsilon^{sla}_{d,t}$、$\rho_t$、$\delta_{i,t}$、参考解 $\Xi^{(0)}$ 的构造方式、缩放常数。

**确定性化建议（【推断】，非原文）**：删除 Eq.(23)–(38) 全部；把 Eq.(1) 中的 $\tilde P^{load},\tilde P^{ren}$ 换成点预测；把 Eq.(27)/(36) 换成硬约束 $\sum_{d'}\nu_{d\to d',t}\ge\lambda^{int}_{d,t}$（或直接删除，见 §2.8 的观察）；$C^{SLA}$ 只保留批处理项。**其余 §3 方程一字不改即可成为确定性模型。**

---

## 5. 测试系统与算例参数

### 5.1 系统规模（§7.1, p.13）

【原文】"A test system with **five microgrids and five data centers** was used in the case study."（p.13）
【原文】"The microgrids and data centers are configured with **heterogeneous** operating characteristics, including generation capacity, load scale, server configuration, PUE, SLA requirement, and workload composition."（p.13）——**只定性，不给值**。
【推断】5 个 DC 与 5 个 MG 配成 1:1（每个 $d\in\mathcal D_m$ 对应一个 $m$）；Fig.8/§7.5 提到 "data center 4"/"Microgrid 4"，索引 1–5 一致。
【缺失·重要】**时间尺度全部缺失**：$\Delta t$、$|\mathcal T_h|$、$|\mathcal T^{\text{slow}}|$、总调度时域长度。"daily operating cost"（摘要）与"over the scheduling horizon"（§7.8, p.16）两种表述并存，只能推断"单日调度"（【推断】，未证实）；且 §3.2 用 $3600\Delta t$ 暗示 $\Delta t$ 以**小时**计。

### 5.2 Table 1（原文唯一算例设计表，p.13）——七案例设计，逐字抄录

| Case | 碳机制 | 空间灵活性 | 时间灵活性 | 不确定性处理 | 服务器配置 |
|---|---|---|---|---|---|
| Case 1 | ✘ | ✘ | ✘ | Deterministic | Fixed |
| Case 2 | ✘ | ✓ | ✘ | Deterministic | Fixed |
| Case 3 | ✘ | ✓ | ✓ | Deterministic | Fixed |
| Case 4 | ✓ | ✓ | ✓ | Deterministic | Fixed |
| Case 5 | ✓ | ✓ | ✓ | Scenario-SP | Fixed |
| Case 6 | ✓ | ✓ | ✓ | W-DRCC | Fixed |
| Case 7 | ✓ | ✓ | ✓ | W-DRCC | SAC-adaptive |

**【观察·对确定性复现极有价值】** **Case 4 就是"完整确定性模型"**（碳机制 + 空间 + 时间 + 确定性 + 固定服务器数）；Case 1→2→3→4 恰好是天然的消融阶梯：
- Case 1：无任何 DC 灵活性（对照基线，摘要中的 "baseline case"）
- Case 2：仅空间迁移
- Case 3：空间 + 时间（批处理延期）
- Case 4：+ 碳机制（CER/TGC）
→ 只做确定性版本时，**按 Case 1–4 复现即可完整支撑"空间/时间/碳"三因素归因**，不必碰 SAC 与 DRCC。

### 5.3 Table 2（原文唯一数值表，p.17）——案例 7 合作联盟成本与 Shapley 分摊

| Microgrid | Stand-alone cost (CNY) | Cooperative operating cost (CNY) | Coalition saving (CNY) |
|---|---|---|---|
| MG1 | 4212.37 | 4083.72 | 128.65 |
| MG2 | 7588.95 | 6695.68 | 893.27 |
| MG3 | 10,376.30 | 9289.36 | 1086.94 |
| MG4 | 13,481.71 | 12,550.15 | 931.56 |
| MG5 | 8937.88 | 8761.67 | 176.21 |
| **Total** | **44,597.2** | **41,380.6** | **3216.6** |

【原文】"The total stand-alone cost of the five microgrids is reduced from 44,597.2 CNY to 41,380.6 CNY **over the scheduling horizon** under cooperative operation, yielding a coalition saving of 3216.6 CNY."（p.16；结论 p.18 重复）
**【观察·数值自校验】** 列和可对上：$4212.37+\dots+8937.88=44597.21$；$4083.72+\dots+8761.67=41380.58$；节约和 $=3216.63$。→ 表内自洽（四舍五入级差），可作为量级参考。

**【观察·必须区分的两个百分比】**
- **32.3% / 27.7% / 75.4%**：Case 1 → Case 7 的**日运行成本 / 碳排放 / SLA 罚金**降幅（§7.2, p.13；摘要 p.1；结论 p.18）。**不是**合作联盟的分配比例。
- **7.2%**：Table 2 的合作节约率 $3216.6/44597.2$（Case 7 内部"合作 vs 独立"），属 Shapley 分摊范畴。混用会得出矛盾结论。

### 5.4 全文出现的全部定量信息（穷举，防漏）

| 项 | 值 | 单位 | 出处 |
|---|---|---|---|
| 微电网数 | 5 | 个 | §7.1, p.13 |
| 数据中心数 | 5 | 个 | §7.1, p.13 |
| 对比案例数 | 7 | 个 | Table 1, p.13 |
| 算例成本降幅（Case1→7） | 32.3 | % | 摘要 p.1；§7.2 p.13；§8 p.18 |
| 碳排放降幅（Case1→7） | 27.7 | % | 同上 |
| SLA 罚金降幅（Case1→7） | 75.4 | % | 摘要 p.1；§7.2 p.13；§7.3 p.13–14；§8 p.18 |
| 闲置 IT 功率降幅（Case6→7） | ≈13 | % | 摘要 p.1；§7.7 p.16；§8 p.18 |
| 联盟总独立成本 | 44,597.2 | CNY | §7.8 p.16；Table 2 p.17；§8 p.18 |
| 联盟总合作成本 | 41,380.6 | CNY | 同上 |
| 联盟节约 | 3216.6 | CNY | 同上 |
| 目标熵 $H^{tar}$ | $-|\mathcal D|$=（−5） | — | §5.3, p.10 |
| IEA 数据中心用电（背景） | 415（2024）/ 945（2030） | TWh | §1.1 p.3，引自 [1] |

### 5.5 【缺失】参数总清单（做确定性复现必须外生给定）

| # | 参数 | 说明 | 论文状态 |
|---|---|---|---|
| 1 | $\Delta t$ | 时隙长度（推断为小时） | 未给 |
| 2 | $|\mathcal T_h|$ | 快时域时段数（如 24） | 未给 |
| 3 | $|\mathcal T^{\text{slow}}|$ | 慢时域周期数（1 或 >1 未知） | 未给 |
| 4 | 调度总时域 | 单日/多日 | 未给 |
| 5 | $P^{load}_{m,t}$ | 非 DC 负荷曲线 | 未给 |
| 6 | $\bar P^{ren}_{m,t}$ | 风光可用出力曲线 | 未给 |
| 7 | $\bar P^{gen}_m$ | 常规机组容量 | 未给（只说异质） |
| 8 | $a_m,b_m,c_m$ | 发电成本系数（二次） | 未给 |
| 9 | $\bar P^{buy}_m,\bar P^{sell}_m,\bar P^{ex}_m$ | 购/售/互济功率上限 | 未给 |
| 10 | $\pi^{buy}_t,\pi^{sell}_t$ | 分时购售电价 | 未给 |
| 11 | ESS: $\bar P^{ch}_m,\bar P^{dis}_m,\eta^{ch},\eta^{dis},E^{ess}_m,\underline{SOC},\overline{SOC},SOC0_m,c^{deg}_m$ | 储能全套 | 未给 |
| 12 | $\xi^{grid}_t,\xi^{gen}_m$ | 排放因子（分时/分微网） | 未给（仅定性：某 MG 本地机组更脏） |
| 13 | $E^{cap}_m$ | 碳配额 | 未给 |
| 14 | $\gamma^{TGC}$ | 绿证碳当量系数 | 未给 |
| 15 | $\pi^{CER}_t,\pi^{TGC}_t$ | 碳价、绿证价 | 未给 |
| 16 | $\bar B^{CER},\bar B^{TGC}$ | 购买上限 | **模型中不存在**（下界为 0） |
| 17 | $w^{carbon},w^{sla}$ | 目标标量化权重 | 未给 |
| 18 | DC: $S^{\min}_d,S^{\max}_d,\mu_d,p^{idle}_d,\kappa_d,\mathrm{PUE}_d,W^{\max}_d$ | 服务器/功率/延迟窗 | 未给 |
| 19 | $b^{int}_{req},b^{bat}_{req},B^{\max}_{d\to d',t}$ | WAN 数据量与带宽 | 未给 |
| 20 | $c^{mig}_{int},c^{mig}_{bat}$ | 迁移成本 | 未给 |
| 21 | $\pi^{drop}_{int},\pi^{drop}_{bat}$ | 未服务罚金 | 未给（仅 $\pi^{drop}_{int}>\pi^{drop}_{bat}\ge0$） |
| 22 | $\pi^{DC,+}_t,\pi^{DC,-}_t$ | DC 偏差结算价 | 未给（仅 $\pi^{+}>\pi^{-}\ge0$） |
| 23 | $N_t$ | Wasserstein 样本数 | 未给 |
| 24 | $\varepsilon^{bal}_{m,t},\varepsilon^{sla}_{d,t}$ | 违约概率上限 | 未给 |
| 25 | $\rho_t$ | Wasserstein 半径 | 未给（仅图 13/14 定性："selected radius located in the middle of the tested range"） |
| 26 | 样本缩放方式 | "scaled coordinates" | 未说明 |
| 27 | $\delta_{i,t}$ | 筛选安全裕度 | 未给 |
| 28 | $\Xi^{(0)}$ | 筛选参考解构造 | 未说明 |
| 29 | ADMM: $\beta_0,\tau^{inc},\tau^{dec},\mu^{ad},\epsilon_{pri},\epsilon_{dual},\eta_m$ | 全部 | 未给 |
| 30 | SAC: $\gamma,\alpha$ 初值、学习率、批量、回放池、$\tau^{tar}$、回合数 | 训练超参 | 未给 |
| 31 | $K$ | Shapley 采样排列数 | 未给 |
| 32 | $\Phi^{\max},\epsilon_0$ | 奖励惩罚常数 | 未给（仅 $\Phi^{\max}>0$） |
| 33 | 功率单位 | MW 还是 kW | **全文未声明**（仅货币用元） |

---

## 6. 可直接复用的"非数值"资产（最有价值的部分）

1. **两时标解耦范式**（§1.3 贡献 1，p.4）：把整数容量决策外提到慢时标，使运筹层变成凸问题。→ 本项目可直接借用该**分层理由与接口设计**（慢层输出常数、快层输出成本/可行/SLA 三路反馈），无需复刻 SAC。
2. **DC 功率-算力线性耦合四件套**：Eq.(7) 守恒 + Eq.(8) 能力 + Eq.(10) IT 功率 + Eq.(11)-(13) 基线偏差分解。这是全篇最"可搬运"的部分：变量少、全线性、物理意义清晰。
3. **"有效延迟窗"处理时域末端**（Eq.(6)）：一行公式解决"批处理不能排到时域外"的边界问题，可直接用。
4. **交互/批处理二分与差异化罚金**（$\pi^{drop}_{int}>\pi^{drop}_{bat}$、批处理不进机会约束）：可直接用。
5. **碳-绿证耦合的一条不等式**（Eq.(16)）：配额 + 碳权购买 + $\gamma^{TGC}$×绿证购买 ≥ 排放。结构极简、易嵌入任何 MILP/LP。
6. **算例设计矩阵**（Table 1）：七案例＝(碳机制 2 档)×(空间 2 档)×(时间 2 档)×(不确定性 3 档)×(服务器配置 2 档) 的不完全因子设计；**Case 1–4 正好是确定性部分的 2×2×2 消融**（碳 × 空间 × 时间，但 Case1 无碳无空间无时间、Case2/3 逐级加），可直接照搬用于归因实验。
7. **Shapley 采样近似 + 预算平衡/个体理性校验**（Eq.(78)–(83), p.12）：若需做联盟分摊，可复用其"采样排列 + $\sum\hat\phi=\Pi$ + $J^{sett}_m\le J^{(0)}_m$"三件套。
8. **可引用的定性结论**（用于写作时的对标）：
   - 空间迁移是**最大**成本节约来源；时间延期是**互补**来源（§7.2 + Fig.5, p.13）。
   - W-DRCC 是**唯一**边际成本为正的组件（鲁棒性溢价）（§7.2, p.13）。
   - 批处理 SLA 违约率更高，但罚金主要来自交互式（§7.3, p.13–14）→ 支持"两类负载必须分开建约束"。
   - 时间灵活性主要改变 DC 功率的**时序形状**（峰谷差显著下降），全天总电量与 Case 2 接近（§7.4, p.14）。
   - 碳机制的作用是**总量减排**，但不保证逐时减排（§7.5, p.16）。

---

## 7. 面向"确定性版本"的实现路径（【推断/建议】，非原文）

### 7.1 模型选择
- **主模型 = Case 4**：碳机制 ✓ + 空间 ✓ + 时间 ✓ + 确定性 + 服务器数固定。
- 消融 = Case 1 / 2 / 3（关碳、关时间、关空间）。
- **不要**引入 SAC 与 DRCC（前者需强化学习训练数据、后者需样本与半径标定，均无参数）。

### 7.2 保留 / 删除清单
| 保留（一字不改） | 删除 |
|---|---|
| Eq.(1) 功率平衡（换成本项目拓扑的节点平衡/AC 潮流） | Eq.(23)–(25) 不确定集 |
| Eq.(2)–(5) 发用电与储能（补爬坡/备用/末态 SOC） | Eq.(26)–(29) 违约函数与 DRCC |
| Eq.(6)–(13) 数据中心全套 | Eq.(30)–(38) DR-CVaR 与筛选 |
| Eq.(14)–(16) 碳核算与配额/绿证 | Eq.(39)–(57) SAC 与 MDP |
| Eq.(17)–(22) 成本与目标 | Eq.(58)–(73) ADMM（集中式求解不需要） |
| Eq.(74)–(83) Shapley（可选，若要分摊） | — |

### 7.3 必须自行补写的方程（原文缺失或仅在分布式形式隐含）
1. **互济平衡**：$\sum_m P^{out}_{m,t}=\sum_m P^{in}_{m,t}$（原文只在共识集 $\mathcal C$ 中，集中式必须显式加）。
2. **储能末态**：$SOC_{m,|\mathcal T|}=SOC_{m,0}$（或 $\ge$ 某比例），否则会放空套利。
3. **系统碳排硬上限**（若需要"碳预算"）：$\sum_t\sum_m e_{m,t}\le\overline E$——Eq.(16) 只保证"配额+可无限购买的碳权"，不是硬上限。
4. **CER/TGC 购买上限**（若希望碳价真正稀缺）：$\bar B^{CER},\bar B^{TGC}$。
5. **功率平衡松弛量**（可选）：Eq.(1) 是等式且无松弛，高峰可能不可行；确定性版本建议加切负荷/弃电松弛并罚。
6. **确定性下的交互式 SLA**：$\sum_{d'}\nu_{d\to d',t}\ge\lambda^{int}_{d,t}$。注意：**只有加上这一条**，与 Eq.(7) 守恒式联立才得 $w^{drop,int}_{d,t}=0$（交互式零丢包）；若直接删除 Eq.(27) 而不补此式，$w^{drop,int}$ 仍可大于 0，交互式丢包仍可能发生（见 §2.8 观察）。

### 7.4 数学性质与求解
- 固定 $\bar S$ 后：约束**全线性**（Eq.(1)–(16)），目标仅 Eq.(17) 二次 ⇒ **凸 QP**（若 $a_m=0$ 则 LP）。**无整数变量**。→ 可用 Gurobi/CPLEX/HiGHS 直接求全局最优；规模随 $|\mathcal T_h|\times|\mathcal D|^2$ 增长（$q$ 变量约 $|\mathcal D|^2\cdot|\mathcal T_h|\cdot$平均窗宽），5 DC × 24 时段量级在 $10^4$ 变量以内【推断】，笔记本可解。
- 若把 $S_{d,h}$ 也变成决策（即回到"联合优化"）：出现 $S\cdot W^{proc}$ **双线性**项 + 整数 ⇒ MINLP/MIQP；可用 McCormick 或枚举 $S_d$ 离散档位求解（5 个 DC 各取 5 档 → $5^5=3125$ 组合，可穷举）【推断】——这是不引入 SAC 也能做"服务器容量优化"的替代路线，且**优于**论文做法（论文用 SAC 近似，牺牲了最优性保证）。
- **符号检查清单**（本笔记发现的三处易错点）：① Eq.(18) 首项 $\pi^{DC,+}$ 的符号（见 §3.8 观察）；② $p^{DC,+}$＝削减 / $p^{DC,-}$＝增载（见 §2.7）；③ 互济 $\sum P^{in}=\sum P^{out}$ 必须补（见 §3.4）。

### 7.5 单位一致性检查清单
- $\Delta t$ 必须用**小时**（因 Eq.(8)(9)(10) 中有 $3600\Delta t$）；若改用秒需把 $3600$ 去掉。
- $\mu_d$ 与 $\kappa_d$ 的量纲互逆耦合：$\mu$［请求/s/台］、$\kappa$［能量/请求］。改动其一必查 Eq.(10) 是否仍得功率。
- 电价 π 用"元/MWh"时，功率必须用 MW、$\Delta t$ 用 h，电量才是 MWh。
- 迁移成本与未服务罚金是**元/请求**（不带 $\Delta t$），与功率类成本不可混用同一套价格参数。

---

## 8. 页码—内容索引（便于回查原文）

| 页 | 内容 |
|---|---|
| p.1 | 标题/作者/摘要/亮点（SAC 定服务器数；W-DRCC+筛选；碳权与绿证；32.3%/27.7%/75.4%/13%） |
| p.2 | Nomenclature（**全部符号定义**，做符号表时首选） |
| p.3 | §1.1 背景（IEA 415/945 TWh）；§1.2 文献与四个 gap |
| p.4 | §1.3 四条贡献；§2 架构；§2.1 系统实体与双时标（"fixed capacity parameter"） |
| p.5 | Fig.1；§2.2 DC 功率-算力耦合（线性 idle+负载、PUE、SLA 分类）；§2.3 碳权/绿证；§2.4 分布式接口；§3 引言 |
| p.6 | **§3.1 Eq.(1)–(5) 微电网**；**§3.2 Eq.(6)–(10) DC 守恒/能力/WAN/功率** |
| p.7 | §3.2 Eq.(11)–(13) 基线偏差；§3.3 Eq.(14)–(16) 碳核算/配额/绿证；§3.4 Eq.(17)–(22) 成本与目标；§4 引言/§4.1 Eq.(23) |
| p.8 | §4.1 Eq.(24)–(25)；§4.2 Eq.(26)–(29)；§4.3 Eq.(30)–(35)（**仿射性依赖 Eq.(39)**） |
| p.9 | Eq.(36)；Eq.(37)–(38) 筛选；§5/§5.1 **Eq.(39)**；§5.2 Eq.(40)–(41)；Fig.3 |
| p.10 | Eq.(42)–(48) 转移与奖励；§5.3 Eq.(49)–(57) SAC（**$H^{tar}=-|\mathcal D|$**） |
| p.11 | §6.1 Eq.(58)–(64) 局部分解（**$\mathcal C$ 含互济平衡**）；§6.2 Eq.(65)–(67) ADMM |
| p.12 | Eq.(68)–(71) 残差/惩罚；§6.3 Eq.(72)–(73) 定价；§6.4 Eq.(74)–(83) Shapley |
| p.13 | **Table 1**；§7.1 测试系统；§7.2 结果；§7.3 SLA（Fig.4–5） |
| p.14 | §7.3 续（Fig.6）；§7.4 时空灵活性（Fig.7）；§7.5 碳响应（Fig.10，本地排放因子高于电网） |
| p.15 | Fig.8/9/10 |
| p.16 | Fig.11；§7.5 结论；§7.6 W-DRCC 可靠性；§7.7 SAC 闲置功率 −13%；§7.8 Shapley（**Table 2 数值段**） |
| p.17 | **Table 2**；Fig.12–15 |
| p.18 | §8 结论（三条降幅 + 局限：带宽/时延按已知参数、Shapley 规模、自适应半径） |
| p.19 | 参考文献 [24]–[36] |

---

## 9. 给团队的一句话建议

若目标是"确定性版本 + AC 校核 + 碳预算"，**建议这样拼接**：以 Song 的 **Eq.(6)–(22)（Case 4）** 作为"算力侧 + 碳侧"骨架（这是它最扎实、最可复现、参数缺失最少影响的部分），把 **Eq.(1) 的母线平衡替换为本项目已有 AC 网络与潮流约束**，并在其上**补三条 Song 没有的约束**（互济/联络线平衡、储能末态、系统碳排硬上限）。**不要**复刻 SAC 与 DRCC（参数全缺、且确定性版本不需要）；若确实想优化服务器容量，用"离散档位穷举 + QP"可得到比 SAC 更可信的最优性保证。
