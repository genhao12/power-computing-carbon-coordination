# 交流潮流校核下数据中心时空调度的减弃电条件与服务代价

## 摘要

计算迁移能否减少弃风弃光，取决于其负荷变化与输电约束的关系。本文在 IEEE 14 节点系统接入五座数据中心，比较固定任务、时间调节、空间迁移及联合排班。各组采用相同的服务要求，按小时校核机组有功与无功、爬坡、母线电压和支路容量。在合成算例中，${corridor}在另一组采用 ${workload_count} 项公开作业的实验中，每日有效计算电量为 $unit_kwh kWh。$head_stats${summary_service}因此，应在相同网络与服务约束下分别评价节能、减排和减少弃电的效果。

**关键词**　数据中心　新能源消纳　交流潮流　时空调度　碳排放流　服务质量

## 1 研究问题与相关工作

$corridor 判断算力灵活性是否有助于消纳，需要先说明有多少工作量能进入目标站点和时段，再考察负荷变化对支路潮流的影响。若灵活调度的首轮候选少弃电，潮流反馈和回退带来的追加弃电是否会抵消这部分差额？

Liu 等[1]已将电池、蓄冰、时空调节和动态碳强度纳入能量与数据的两阶段协调。Song 等[2]在多微网中研究日前整数服务器配置与准实时负荷调度，Ye 等[3]进一步研究不确定性与位置价格。Chen 等[4]给出了将碳流纳入最优潮流的方法。Yang 等[5]从作业功率与电量特征研究不同电网目标对灵活性的需求。这些工作说明，比较方案时既要约束实际交付，又要区分减排和消纳两种目标。

本文用相同负荷和风光输入对照不同线路限额，按统一的服务和交流判据筛选轨迹，并报告减少弃电与降低系统排放是否同向。选定的走廊对照用于事后诊断。若候选收益在两种容量下均保留，或差异只在未通过校核的方案中出现，则这组数据不足以支持合格方案间的方向反转。

## 2 方法

### 2.1 计算工作量与电量边界

公开轨迹主样本为 Alibaba GPU v2020 的 ${workload_count} 项作业。以分配的 GPU 小时 \(h_j\) 和每卡估计功率 \(p_j\)（W）计算有效工作量 \(W_j=h_j p_j/10^6\)（MWh）。该样本合计 $unit_kwh kWh，即 $unit_mwh MWh，其中电量最大的三项占 $share。这是给定功率估计下的 GPU 用电量，服务器空闲和制冷用电另计。读写量用作搬运数据量的代理。规模扫描取电量倍率 $group_sizes，其他作业属性不变。倍率只改变计算电量，不能直接解释为集群复制数量。

设 \(a_j,d_j,o_j,D_j\) 为到达时段、截止时段、原站和搬运量（GB），\(y_{js}\) 为执行站点选择，\(x_{jst}\) 为时段 \(t\) 的有效计算量（MWh）。完整服务要求

\[
\sum_s y_{js}=1,\quad y_{js}\in\{0,1\},\quad
\sum_{t=a_j}^{d_j}x_{jst}=W_j y_{js},\quad x_{jst}\ge 0,\quad
x_{jst}=0\ \ (t\notin[a_j,d_j]).\tag{1}
\]

不可迁移作业锁定原站。其余作业在到达时确定站点，允许分时执行。令 \(\Delta t=1\) h，\(B_{os}\) 为有向带宽（GB/h）。各跨站链路满足 \(\sum_{j:o_j=o,a_j=t}D_j y_{js}\le B_{os}\Delta t\)，其中 \(o\ne s\)。到达时在目的站一次计入搬运电量 \(M_{st}=0.002\sum_{j:o_j\ne s,a_j=t}D_j y_{js}\) MWh，费用为 0.5 元/GB。有效交付不包含搬运。

设 \(N_{st}\) 为每 6 小时更新一次的整数在线台数，\(I_{st}\) 为交互负荷电量，\(L_{st}=I_{st}+M_{st}+\sum_j x_{jst}\)。单机容量与空闲功率用 MW 表示，则站点取电满足

\[
L_{st}\le p_s^{\rm load}N_{st}\Delta t,\qquad
P_{st}^{\rm site}={\rm PUE}_s(p_s^{\rm idle}N_{st}+L_{st}/\Delta t)
+\sum_{k}(P^+_{kst}-P^-_{kst}).\tag{2}
\]

电池与蓄冰分别受功率及库存上下限约束。容量为 \(H_k\) 的设备按
\(u_{k,t+1}=u_{kt}+(\eta_k^+P^+_{kt}-P^-_{kt}/\eta_k^-)\Delta t/H_k\)
更新荷电比例，主实验末态不低于设定目标，允许数值容差。对同小时存在双向流的站点另行计数。

### 2.2 方案与基准

固定基准在原站时窗均分每项计算量。若超过原站容量，在不改变原站与交付量的前提下，最小化相对均分计划的绝对偏差，再按 6 小时内峰值配置服务器。若原站全部服务器在线仍不能形成可行基准，该点单列。表 1 描述五种主策略。

**表 1　时间、站点与排班的选择范围**

| 策略 | 作业执行时段 | 站点 | 服务器配置 |
|---|---|---|---|
| S0 | 固定基准 | 原站 | 基准 |
| S1 | 可调整 | 原站 | 基准 |
| S2 | 固定基准 | 可迁移 | 基准 |
| S3 | 可调整 | 可迁移 | 基准 |
| S4 | 可调整 | 可迁移 | 全天总台时不超过基准 |

NoAC 关闭规划期反馈，保留执行校核与回退。NoPrice 同时关闭碳价和节点引导，仍保留小权重的系统排放项。Risk 根据经验场景低分位调整日前风光预测。4 月 10 日另设取消台时上限的 Uncapped 与在此基础上将货币项权重提高 100 倍的 Cost100。诊断组不参加五策略择优。

### 2.3 调度和执行校核

日前采用直流网络近似、分段线性发电成本和预测风光，日内固定日前排班并滚动求解。节点按有功平衡，线路潮流按相角差除以电抗并换算至 MW，约束线路、机组出力及爬坡。令 \(Q\) 为弃电（MWh），\(C\) 为发电、服务器、储能、搬运四项费用之和（元），\(E\) 为系统排放（t CO₂），\(\widehat E_{\rm DC}\) 为按给定节点信号估计的站点责任。常规目标为

\[
\min Q+10^{-6}[C+\lambda(E+\widehat E_{\rm DC})]+2\times10^{-6}E
 +10s_{\rm C}+10\sum s_{\rm AC}+50\sum s_{\rm drop}.\tag{3}
\]

末三项对应碳预算、交流反馈松弛和未交付量的惩罚，仅对启用的变量生效。主实验采用价格引导，未设硬碳预算。常规碳价为 150 元/t CO₂。弃电权重相对货币项的比值为每 MWh 对应 100 万元，这一设定表达优化偏好，不能用作弃电的市场价值。日前迭代更新碳信号，最多三轮，新旧信号各占一半。主实验日内读取剩余时段的场景实际风光与基础负荷，具有完美预见。执行后按当小时实际潮流重算归属。

每小时依次完成以下步骤。

1. 取剩余时段计划中的当前小时，记录首轮可行候选。检查交流电压和线路限额，据此更新站点负荷上界、风光出力上界或线路限制，反馈至多 10 轮。记录反馈后的当前小时，必要时执行回退。
2. 对执行轨迹固定各站净负荷和风光出力。以节点复电压 \(V\) 和导纳矩阵 \(Y\) 求解 \(S_i=V_i\overline{(YV)_i}\)，计及有功网损。检查机组有功、无功、相邻小时有功爬坡、母线电压及支路两端视在功率。平衡机无功限制为 0 至 10 Mvar。
3. 若需要修正，在冻结负荷和风光的条件下搜索可行的发电有功与电压给定值。局部搜索最小化有功和发电节点电压的标幺偏离平方和，必要时尝试机组间有功转移。对候选重新求解交流潮流。机组上下限和爬坡容差为 \(10^{-6}\)，电压和负载率容差为 \(10^{-9}\)，功率平衡残差容差为 \(10^{-5}\) MW 或 Mvar。首时段不加跨日爬坡。
4. 保存校核后的逐机有功、无功与电压给定值，重算发电成本、系统排放和站点归属。任一小时未得到合格解则整日退出配对，记录原因。局部搜索失败只说明本次未找到合格解。该校核不重新优化全日机组组合。

### 2.4 评价指标

系统排放按 \(E=\sum_{gt}e_gP_{gt}\Delta t\) 计量，五台机组排放因子依次为 0.95、0.55、0.45、0.20、0.05 t CO₂/MWh。按受端进口功率矩阵 \(F\) 和节点总流入 \(P^{\rm in}\)，由 \([\operatorname{diag}(P^{\rm in})-F]w=r\) 求节点归属强度。取 \(r\) 为节点发电排放率或接纳的风光功率，分别得到碳强度和风光比例。网损单列。站点绿电量按逐时归属比例乘以站点用电量加总，占比以站点总用电量为分母。消费侧碳责任不与发电侧排放重复相加。报告的运行成本不含另列的碳价和违约罚金。

令 \(Q_i^k\) 为策略 \(i\) 在阶段 \(k\) 的日弃电量，即逐小时可用风光与实际接纳量之差的总和。阶段 \(a,b,e\) 分别对应首轮候选、反馈后计划和执行。只累加每次滚动的当前小时。令 \(\Delta Q^k=Q_4^k-Q_0^k\)，负值表示少弃电。于是

\[
\Delta Q^e=\Delta Q^a+(\Delta Q^b-\Delta Q^a)+(\Delta Q^e-\Delta Q^b).\tag{4}
\]

当 \(\Delta Q^a<0\) 时，候选优势保留的充要条件为后两项之和小于 \(-\Delta Q^a\)。式（4）是事后核算关系，不提供调度前预测。固定排班时，时间与空间的交互项为 \(Q_3^e-Q_1^e-Q_2^e+Q_0^e\)。随后开放排班的顺序差为 \(Q_4^e-Q_3^e\)，同时包含台时变化、排班位置调整与发储重调。

完成率为已交付有效计算量除以原始需求，按期率为窗内足额交付的原始作业数除以全部原始作业数。全部作业按期、交互无缺额、未因日内求解失败复用日前结果、无未分配站点削减且轨迹完整并通过交流校核，方可比较。首次等待为首次执行超过 \(10^{-12}\) MWh 的时段与到达时段之差。另报告累计交付达到 10% 所在时段与到达时段之差，P95 按日以作业为单位线性插值。

## 3 算例、求解与合格分母

IEEE 14 节点的母线 3、4、9、13、14 接入五座数据中心，交互负荷合计 $interactive MWh/日。合成主工况每批有效作业电量为 $synth MWh。线路容量、发电排放因子和部分站点参数采用替代值。公开作业和合成作业分层统计。气象日使用经 Open-Meteo 获取的再分析数据，日前风光误差采用一阶自回归扰动，相关系数 0.6，风电与光伏扰动参数分别为 0.10 和 0.06。公开作业输入共核对 $checked 个气象与规模组合。

主实验使用 Gurobi $solver 单线程求解，目标相对间隙 $gap，日前和日内时限分别为 $da 和 $intraday 秒。$limits。限时可行解仅作为已获得的候选。$power 表 2 分列未执行与轨迹未通过的方案。

**表 2　五站实验的记录状态**

$failure_table

$job_note 这些计数按方案累计，同一原始作业在不同调度方案中会重复出现。

## 4 结果

### 4.1 同一风光渗透率下的网络条件

风光渗透率指可用风光电量相对基础电网负荷电量的比例。表 3 保持合成作业和风光不变，只调整编号为 $branches 的线路限额。$stage

**表 3　风光 80% 工况的 S4 与 S0 对照，电量单位 MWh**

$stage_table

![图 1　$sign。左图比较各策略的执行弃电差，右图按式（4）分解。负值表示减少。](figures/fig1_stages.png)

### 4.2 站点用电、系统消纳与排放

$decomposition$energy_note 表 4 的未合格项只列状态。

**表 4　合成主工况的系统和站点结果**

$main_table

### 4.3 公开作业与天气变化

$head_stats$weather_note 表 5 只取同一日期双方合格的轨迹。以日期为配对单元有放回重抽 50,000 次，随机种子 2026，取均值的 2.5% 和 97.5% 分位数。各指标按对应表列单位以 \(10^{-6}\) 为持平容差。共享作业样本限制了区间的外推范围。

**表 5　气象日内 S4 减 S0 的配对结果**

$stat_table

![图 2　$fig2。中图取绝对弃电差不超过样本上四分位数或数值容差的日期。右图各象限只统计两指标均超过持平容差的日期。](figures/fig2_weather.png)

$risk 尾部指标按降序取最差 5% 样本质量，边界日按比例计入。

### 4.4 调度规则与服务限制

$screen_note 表 6 按已执行方案逐日筛选，每种策略都与当日 S0 比较。日期可能在不同策略间重叠，最后一列每天最多记一次。任一策略达到条件是回看全部轨迹后得到的上界。

**表 6　成本不增加且弃电严格下降时，分策略满足减排和等待上限的日期数**

$service_table

### 4.5 规模、线路、时窗与碳价

$grid_note。表 7 将无固定基准与其他未配对情况分列。时窗扫描保持到达和工作量不变，以最大延迟确定截止时间并截断到最后一个时段。迁移比例按固定随机顺序逐步扩大候选集合。每个扫描点只比较该点共同合格的两种策略，无法据此确定连续阈值。

**表 7　四类离散扫描的弃电方向与配对分母**

$grid_table

![图 3　$grid_note。各热图独立标尺，缺表示无固定基准，未表示其他未配对，约零表示在数值容差内。碳价面板只绘制合格点。](figures/fig3_conditions.png)

### 4.6 日前限额与执行结果的区别

$frontier_note。用相同服务器工时上限求固定与灵活作业的日前最小弃电候选，用各自的可行值和对偶界给出潜力区间。以最低成本候选的 1、1.05、1.2、1.5 倍作为成本上限，在最低排放候选与最低成本候选对应的排放之间取五档排放上限，逐点最小化弃电。表 8 的限时次数包括四个参考点和二十个限额点。未返回可行解的点保留求解状态。该前沿使用日前直流网络与分段线性成本，不能抵作执行收益。

**表 8　日前最小弃电与潜力边界，电量单位 MWh**

$frontier_table

![图 4　$frontier_note。另绘灵活参考点。黑边表示样本内非支配点，白色加号表示限时可行值，倍数表示近似同坐标的记录数，色标取重合点中的最小弃电。](figures/fig4_frontier.png)

### 4.7 六站扩展的交付检查

IEEE 39 节点扩展单列其原生流程的执行和服务指标。表 9 不把六站资格并入五站的逐时有功、无功恢复统计，也不跨网架比较绝对弃电量。

**表 9　六站扩展的交付与回退记录**

$ext_table

$sensitivity

## 5 适用范围与结论

$corridor$sign。评价消纳效果时应同时保留两个基准下的绝对弃电量、反馈增量及服务交付。减少空闲服务器用电可以降低站点总用电，但对系统弃电的作用取决于用电在受限时段和节点上的变化。

本研究采用小时级、可间断执行的计算量模型。带宽按小时汇总，无法证明真实传输先于同一小时内的计算完成。功率和搬运量估计、站点设备聚合、储能末态下界和主实验的日内完美预见均限制工程解释。要用调度前信息预测收益，还需在更多未用于选例的天气、作业批次与网架上检验。

## 参考文献

[1] Liu T, et al. [Harnessing dynamic carbon intensity for energy-data co-optimization in internet data centers](https://doi.org/10.1016/j.renene.2025.124626). Renewable Energy, 2026, 256, 124626.

[2] Song C, et al. [Bi-timescale distributionally robust optimization for power-computing-carbon coordination in multi-microgrids with data centers](https://doi.org/10.1016/j.apenergy.2026.128602). Applied Energy, 2026, 128602.

[3] Ye Y, et al. [Harvesting spatial-temporal load migration flexibility of data centers: A chance-constrained bi-level optimization model with endogenously formed risk-reflective locational prices](https://doi.org/10.1016/j.apenergy.2025.126971). Applied Energy, 2026, 402, 126971.

[4] Chen X, Sun A, Shi W, Li N. [Carbon-Aware Optimal Power Flow](https://arxiv.org/abs/2308.03240). arXiv 2308.03240v4, 2025.

[5] Yang Y, et al. [Power-energy profiling of AI data center workloads reveals objective-specific grid flexibility and coordination risks](https://doi.org/10.1016/j.adapen.2026.100322). Advances in Applied Energy, 2026, 100322.

[数据、图件与复核说明](README.md)

<!-- abstract_en -->
# Renewable curtailment and service delays under AC network constraints in data center scheduling

We examined when reductions in renewable curtailment persisted after AC network checks. We held the physical inputs fixed within each pair and varied job timing, execution site and server schedules across policies. We checked active and reactive generation limits, voltage, branch loading and hourly ramp rates on a 14-bus network with five data centers. $grid_en The separate weather study used ${workload_count} trace-derived jobs totaling ${unit_kwh} kWh per day. $weather_en $service_en The main intraday scheduler had perfect foresight of renewable output and base demand for the rest of the day. The estimates apply to the sampled weather days and workload.
