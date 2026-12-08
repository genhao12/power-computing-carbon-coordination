# 调研笔记: "Liu 基准"论文 + IEEE 14-bus 权威数据

> **调研对象**：Liu et al., *Harnessing dynamic carbon intensity for energy-data co-optimization in internet data centers*, **Renewable Energy** 256 (2026) Part H, 124626.
> **调研时间**：2026-12-07（Asia/Shanghai），纯网络调研（web_search / web_fetch）。
> **调研结论（一句话）**：论文真实存在、书目信息完整可核实，但**属完全闭源（closed access，无任何 OA/预印本副本）**；公开可见的信息**仅有摘要**（约 200 词）。
> 除摘要中的 4 个整体性数字外，**模型结构细节、IEEE 14-bus 改造方案、全部参数、时间尺度、逐项结果均不可得**。
> IEEE 14-bus 数据已从 MATPOWER 官方仓库获取并完成独立潮流校验（见 §7）。

---

## 1. 书目事实（全部可核实）

### 1.1 核心书目

| 项目 | 内容 |
|---|---|
| 标题（出版商原题） | Harnessing dynamic carbon intensity for energy-data co-optimization in internet data centers |
| 标题（Semantic Scholar 版本） | Harnessing Dynamic Carbon Intensity for Energy-Data Co-Optimization in Internet Data Centers |
| 作者 | Tianhao Liu; Rujing Yan; Jing Zhang; Junqiu Fan; Genglong Yan; Pei Li |
| 期刊 | Renewable Energy (Elsevier BV), ISSN 0960-1481 / 1879-0682 |
| 卷 | 256 |
| 期/分册 | Part H（Crossref `special_numbering: "PH"`；RePEc issue = `PH`；NSTL 著录 "Jan. Pt.H"） |
| 起止页 | 无传统页码，采用文章编号制：`124626`（正文 20 页；NSTL 著录 "1.1～1.20, 共20页"） |
| 出版年 | **2026**（纸本/正刊：`published-print 2026-01`） |
| 在线首发 | 2025-10-15（Crossref `created`；OpenAlex `publication_date: 2025-10-15`） |
| DOI | 10.1016/j.renene.2025.124626 |
| Elsevier PII | S0960148125022906 |
| Scopus EID | 2-s2.0-105018859101（据 ORCID 记录转载，二手） |
| 参考文献数 | 45（Crossref `reference-count`） |
| 语言 | 英文 |
| 版权 | © 2025 Published by Elsevier Ltd. |
| 出版模式 | 混合期刊；APC list 4460 USD（OpenAlex 元数据），但本文 **未 OA** |

> ⚠️ **年卷对应注意**：DOI 里的 `2025` 是注册年份，**正式引用年应为 2026**（Vol. 256, 2026）。
> Semantic Scholar 把 `year` 记作 2025（在线首发年），OpenAlex `publication_year` 也写 2025 — 二者均为元数据口径差异，**不是**两个不同文献。

### 1.2 作者与机构（据 OpenAlex + Crossref，二手元数据）

| # | 作者 | 机构 | 备注 |
|---|---|---|---|
| 1 | Tianhao Liu（刘天浩，音译） | 贵州大学 电气工程学院（The Electrical Engineering College, Guizhou University, Guiyang, Guizhou 550025, China） | 第一作者；ORCID 0000-0002-2997-906X |
| 2 | Rujing Yan（鄢如静，音译） | 清华大学 电机工程与应用电子技术系 + 贵州大学电气工程学院 | **通讯作者**；ORCID 0009-0001-5646-6526 |
| 3 | Jing Zhang | 贵州大学 电气工程学院 | **通讯作者** |
| 4 | Junqiu Fan（樊俊秋，音译） | 贵州大学 电气工程学院 | |
| 5 | Genglong Yan | 贵州大学 电气工程学院 | |
| 6 | Pei Li | 贵州大学 电气工程学院 | |

> 该团队（Rujing Yan / Jing Zhang / Junqiu Fan 组）长期做综合能源系统、数据中心柔性调度，代表性相关文献见 §4。

### 1.3 关键词（5 个，出版商官方）

1. Internet data centers
2. Energy-data co-optimization
3. Dynamic carbon intensity
4. Cross-regional complementarity of renewables
5. Carbon emission responsibility

### 1.4 资助

| 资助方 | 编号 |
|---|---|
| National Natural Science Foundation of China（国家自然科学基金） | 52406227 |
| Guizhou University（贵州大学） | [2022]-48 |
| Guizhou Provincial Science and Technology Department（贵州省科技厅） | [2025] general 021 |

（Crossref `funder` 字段与 OpenAlex `awards` 双重一致）

### 1.5 获取状态（重要）

| 检查项 | 结果 |
|---|---|
| Unpaywall | `is_oa: false`, `oa_status: "closed"`, `oa_locations: []` → **无任何合法 OA 副本** |
| Semantic Scholar | `openAccessPdf.status: null`, `abstract: null` → 无摘要、无 PDF |
| OpenAlex | `has_fulltext: false`, `abstract_inverted_index: null`, `oa_url: null` |
| ScienceDirect 正文页 | HTTP **403**（Cloudflare / "Are you a robot?" 验证码） |
| ResearchGate / OUCI / colab.ws / scholar.archive.org | 全部被 bot 防护拦截（403 / CAPTCHA） |
| **摘要** | ✅ 已从 **RePEc/IDEAS** 完整取得（见 §2） |

**结论：全文不可得，任何声称"读过原文"的说法都不可信。所有模型细节只能标注为"不可得"或"由参考文献表推断"。**

### 1.6 来源 URL 清单

| 用途 | URL |
|---|---|
| 摘要全文（主要来源，含完整 Abstract） | [IDEAS/RePEc 著录页](https://ideas.repec.org/a/eee/renene/v256y2026iphs0960148125022906.html) |
| 摘要（同源镜像，纯文本） | [EconPapers 摘要页](https://econpapers.repec.org/scripts/a/abstract.pf?h=repec:eee:renene:v:256:y:2026:i:ph:s0960148125022906) |
| 权威书目元数据（45 条参考文献表、资助、版权、分册） | [Crossref API](https://api.crossref.org/works/10.1016/j.renene.2025.124626) |
| 作者/机构/ORCID/关键词 | [OpenAlex API](https://api.openalex.org/works/doi:10.1016/j.renene.2025.124626) |
| 作者名（规范）、无 OA 确认 | [Semantic Scholar API](https://api.semanticscholar.org/graph/v1/paper/DOI:10.1016/j.renene.2025.124626?fields=title,abstract,authors,year,externalIds,openAccessPdf) |
| 闭源状态核验 | [Unpaywall API](https://api.unpaywall.org/v2/10.1016/j.renene.2025.124626?email=research@example.org) |
| 出版商正文（403，仅摘要预览） | [ScienceDirect S0960148125022906](https://www.sciencedirect.com/science/article/abs/pii/S0960148125022906) |
| 中文著录（页码/页数/被引） | [NSTL 国家科技图书文献中心检索页](https://hrb.nstl.gov.cn/search.html?t=JournalPaper&q=5py65p6E77yaVGhlIEVsZWN0cmljYWwgRW5naW5lZXJpbmcgQ29sbGVnZSBHdWl6aG91IFVuaXZlcnNpdHk) |
| 二手著录（Principe/Primo 发现系统） | [RMIT Library 记录](https://rmitlibraryvn.rmit.edu.vn/discovery/fulldisplay?docid=cdi_crossref_citationtrail_10_1016_j_renene_2025_124626&context=PC&vid=84RVI_INST:84RVI&lang=en) |

---

## 2. 摘要全文（原文逐字，来源：RePEc/IDEAS）

> Internet data centers (IDCs) possess inherent spatiotemporal regulation capabilities, positioning them as flexible resources within the power grid to enhance the integration of renewables and reduce emissions. However, conventional dispatch methods for grids with IDCs primarily emphasize economic optimization, often neglecting the carbon intensity fluctuations induced by variable renewables and data loads. This study addresses the gap by proposing a spatiotemporally coupled two-stage energy-data co-optimization method that incorporates dynamic carbon intensity. The method leverages the complementary capabilities of electrical energy storage and ice-storage air-conditioner, the spatiotemporal flexibility of interactive and batch data, and a dynamic carbon intensity feedback mechanism to jointly optimize operating costs, renewable utilization, and carbon emissions. The proposed method is validated on the IEEE 14-bus power system. Results show that energy-data co-optimization reduces IDC operating costs by 19.778 %, lowers the renewable curtailment rate from 5.996 % to 1.210 %, and reduces the carbon emission responsibility from 40.896 tCO2 to 11.448 tCO2, respectively. Furthermore, the carbon-aware load migration facilitates the transfer of data loads to regions with abundant low-carbon electricity, achieving cross-regional complementarity between wind and photovoltaic generation, with the complementarity metric increased from 0.449 to 0.465.

### 2.1 摘要中文直译（便于写作引用，非官方译文）

> 互联网数据中心（IDC）本身具有时空调节能力，可作为电网中的灵活性资源，促进可再生能源消纳并降低排放。然而，含 IDC 的电网传统调度方法主要侧重经济性优化，往往忽略了由波动性可再生能源和数据负荷引起的碳强度波动。本研究针对这一空白，提出一种**时空耦合的两阶段"能-算"协同优化方法**，并将**动态碳强度**纳入其中。该方法利用**电储能**与**冰蓄冷空调**的互补能力、**交互型与批处理型数据**的时空灵活性，以及**动态碳强度反馈机制**，联合优化**运行成本、可再生能源利用率与碳排放**。所提方法在 **IEEE 14 节点电力系统**上验证。结果表明：能-算协同优化使 **IDC 运行成本降低 19.778 %**、**弃可再生率从 5.996 % 降至 1.210 %**、**碳排放责任从 40.896 tCO₂ 降至 11.448 tCO₂**。此外，**碳感知的负荷迁移**将数据负荷转移至低碳电力富集区域，实现**风电与光伏的跨区互补**，**互补性指标从 0.449 提升至 0.465**。

---

## 3. 从摘要可**确证**的内容（证据等级：A — 原文摘要）

### 3.1 方法框架（仅有骨架，无细节）

| 要素 | 摘要原文依据 | 可确证程度 |
|---|---|---|
| **两阶段**（two-stage） | "spatiotemporally coupled **two-stage** energy-data co-optimization method" | 只知"两阶段"，**不知两阶段各自决策什么**（详见 §6.1-6） |
| **时空耦合**（spatiotemporal coupling） | "spatiotemporally coupled" | 空间维度 = 跨母线/跨区；时间维度 = 多时段 |
| **动态碳强度**（dynamic carbon intensity） | 标题 + "incorporates dynamic carbon intensity" + "dynamic carbon intensity **feedback mechanism**" | 有反馈机制 → 说明是**迭代/双层**结构，碳强度作为信号进入优化后再回代 |
| **电力储能** | "electrical energy storage" | 存在，参数未知 |
| **冰蓄冷空调** | "**ice-storage** air-conditioner" | ✅ 确认有冰蓄冷，非普通蓄冷/水蓄冷 |
| **数据中心负荷分类** | "**interactive and batch** data" | ✅ 确认交互型 + 批处理型两类负荷 |
| **数据处理灵活性** | "spatiotemporal flexibility of interactive and batch data" | 含时间平移（批处理）+ 空间迁移（跨区） |
| **优化目标（多目标/加权）** | "jointly optimize operating costs, renewable utilization, and carbon emissions" | 三目标：成本 + 可再生利用率 + 碳排放 |
| **测试系统** | "IEEE 14-bus power system" | ✅ 唯一算例 |
| **碳感知负荷迁移** | "carbon-aware load migration" | 迁移的驱动信号是碳强度 |
| **跨区风光互补** | "cross-regional complementarity between wind and photovoltaic generation" | 系统内有风电 + 光伏，且分区 |

### 3.2 数值结果（**摘要中全部的数字，无遗漏**）

| 指标 | 基准（conventional dispatch） | 本文方法（energy-data co-optimization） | 变化 |
|---|---|---|---|
| IDC 运行成本 | *未给出绝对值* | *未给出绝对值* | **−19.778 %** |
| 可再生弃电率 | **5.996 %** | **1.210 %** | 降低 4.786 个百分点（占基准 79.8 %） |
| 碳排放责任 | **40.896 tCO₂** | **11.448 tCO₂** | 降低 29.448 tCO₂（−72.0 %） |
| 风光互补性指标 | **0.449** | **0.465** | +0.016（+3.56 %） |

> 🔒 **这 4 组数字是全文唯一公开的定量结果。**
> ⚠️ **量纲陷阱（务必注意）**：`40.896 tCO₂` 的量级极小。若调度周期为**1 天**，则 40.9 tCO₂/日 ≈ 1.7 tCO₂/h，对应约 1–2 MW 平均排放强度量级（合理，匹配 IEEE 14-bus 的 259 MW 负荷规模下"部分时段/部分机组"的口径）；若周期为**1 年**则完全不成立。
> 但**摘要未说明 tCO₂ 对应的统计周期**（也未说明是全系统还是仅 IDC 承担的份额），因此**不能反推功率、不能反推碳强度、不能反推时段长度**。
> 同理 `19.778 %` 的分母（"IDC operating costs" 的绝对基数）未公开 → 无法反推成本数值。

### 3.3 明确的**否定性**信息（摘要中没说什么）

- ❌ 没有说明**哪几条母线**接入数据中心
- ❌ 没有说明**几个**数据中心
- ❌ 没有说明**时间尺度**（24 h? 96 点? 全年 8760 h?）
- ❌ 没有说明**两阶段的分工**（day-ahead vs intraday/real-time 只是常规猜测，摘要未言明）
- ❌ 没有出现 "carbon emission flow"（碳排放流）字样 —— **这是推断，不是原文表述**（见 §4）
- ❌ 没有出现 "MILP / MISOCP / 二阶锥 / Gurobi" 等求解信息
- ❌ 没有出现任何 IEEE 14-bus 参数（发电机、支路、负荷、风光装机）

---

## 4. 从**参考文献表**推断的方法学线索（证据等级：C — 二手推断，**未经原文确认**）

> Crossref 完整返回了 45 条参考文献。下面是**由引用文献反推**的方法学血缘关系。这些推断**合理但不确定**，复现时**必须标注为"推测"**，不可当作论文原文写入报告。

| 推断项 | 支撑参考文献（Crossref 原始条目） | 推断强度 |
|---|---|---|
| **"动态碳强度"很可能基于碳排放流 / 节点碳势（nodal carbon intensity）** | ref 41: Wu, *A distributed computing algorithm for electricity carbon emission flow and carbon emission intensity*, **Protection and Control of Modern Power Systems** 9(2):138, 2024, DOI 10.23919/PCMP.2023.000379<br>ref 33: Chen, ***Carbon-aware optimal power flow***, IEEE Trans. Power Syst. 40(4):3090, 2025, DOI 10.1109/TPWRS.2024.3514516<br>ref 34: Chen, *Contributions of individual generators to nodal carbon emissions*, ACM e-Energy 2024, p.415<br>ref 32: Yang, *Mechanism and analytical methods for carbon emission-exergy flow distribution in heat-electricity integrated energy system*, Appl. Energy 352:121980, 2023 | **强**（4 篇碳流/节点碳势文献集中出现） |
| **排放口径可能是"边际排放"而非平均排放** | ref 31: Holland et al., *Why marginal CO₂ emissions are not decreasing for US electricity*, **PNAS** 119(8):2116632119, 2022, DOI 10.1073/pnas.2116632119 | 中（边际 vs 平均之争的经典文献） |
| **数据中心负荷曲线可能来自阿里巴巴集群实测 trace** | ref 43: Cheng, ***Characterizing Co-located Datacenter Workloads: an Alibaba Case Study***, 2018 | 中强 |
| **风光互补性指标可能采用 Hajou 2024 的 solar–wind complementarity index** | ref 42: Hajou et al., *A new solar-wind complementarity index: an application to the climate of Morocco*, Renew. Energy 227:120490, 2024, DOI 10.1016/j.renene.2024.120490 | **强**（"complementarity metric" 数值 0.449/0.465 落在 [0,1]，与该指标的归一化形式相符） |
| **碳感知计算 / 时空负荷平移的方法论来源** | ref 29: Radovanović, *Carbon-aware computing for datacenters*, IEEE Trans. Power Syst. 38(2):1270, 2023<br>ref 30: Riepin, *Spatio-temporal load shifting for truly clean computing*, Adv. Appl. Energy 17:100202, 2025 | 强 |
| **"两阶段/多时间尺度"结构可能沿用 Bao 2015、Dong 2024、Yan 2022 的范式** | ref 39: Bao, *A multi time-scale and multi energy-type coordinated microgrid scheduling solution — part I: model and methodology*, IEEE Trans. Power Syst. 30(5):2257, 2015<br>ref 17: Dong, *A two-stage stochastic collaborative planning approach for data centers and distribution network ...*, J. Clean. Prod. 451:141482, 2024<br>ref 46: Yan, *A two-stage stochastic-robust optimization for a hybrid renewable energy CCHP system ...*, Energy 247:123498, 2022 | 中（只能说明"两阶段"属于该学派传统，**不能**推出具体分工） |
| **同组前作很可能复用了同一套"储能+数据中心+任务调度"建模** | ref 38: Fan et al., *Stochastic optimization of combined energy and computation task scheduling strategies of hybrid system with multi-energy storage system and data center*, Renew. Energy 242:122466, 2025, DOI 10.1016/j.renene.2025.122468（同组，第 4 作者）<br>ref 16: Zhou, *Dual-drive coordinated operation strategy for internet data centers by exploiting spatiotemporal flexibility*, J. Clean. Prod. 450:141741, 2024<br>ref 36/37: Yin et al., IEEE TSTE 2024 / IEEE TSG 2023（IDC 作为产消者、CHP-数据中心联合调度）<br>ref 45: 中文《电力系统自动化》2024, 48(18):56（多数据中心虚拟电厂低碳经济调度） | 中强（**这是追原文细节最可行的间接路径**，见 §9.5） |

> **建议**：若后续拿不到全文，可通过 **ref 38（Fan et al., Renew. Energy 242, 2025）** 与 **ref 16/36/37** 了解该团队的数据中心建模惯例，用"同组文献 + 明确标注"的方式构造替代模型。**但不得声称等同于 Liu 2026 的模型。**

---

## 5. 论文在文献中的位置（二手，仅供写作参考）

- **被引情况**：OpenAlex `cited_by_count = 34`（2025 年 5 次、2026 年 29 次）；Crossref `is-referenced-by-count = 26`；NSTL 显示被引 8（口径不同，均截至 2026-12）。OpenAlex `citation_normalized_percentile ≈ 0.972`（前 3 % 以内），FWCI 5.62 → 高影响力新文。
- **已引用的下游文献（Crossref/RePEc 可查）**，可作为"论文被如何理解"的旁证：
  - Sun & Jiang, *Quantifying the integrated contribution of short-term energy storage under increasing energy decarbonisation and meteorological uncertainty*, Appl. Energy 415, 2026
  - Jiao et al., *Multidimensional evaluation of a wind farm–data center hybrid energy storage system considering full life cycle carbon emissions*, Energy 349, 2026
  - Lv et al., *Multi-time scale optimal scheduling of green energy data centers considering Carnot batteries*, Renew. Energy 257, 2026
- **同主题平行工作（可作场景与参数来源）**：
  - Fu et al., *Stochastic optimization of photovoltaic-integrated data centers with hybrid cooling and waste heat recovery*, Renew. Energy 256(PD), 2026
  - Zhou et al., *Data center load modeling through optimal energy consumption characteristics*, Appl. Energy 393, 2025
  - Zhang et al., *Integration and interaction of next-generation AI-focused data centers with smart grids and district energy systems*, Renew. Sustain. Energy Rev. 224, 2025

---

## 6. 复现所需的参数清单：**每一项都未公开**

> 下面按"要跑起来就必须有值"的顺序穷举。**"不可得"= 摘要与任何公开二手源均未给出**。
> 这些值必须由我们自己设定，并在报告中**逐项列表标注为"自设（substitute）"**。

### 6.1 电力系统侧（IEEE 14-bus 改造）

| # | 参数 | 可得性 | 说明 |
|---|---|---|---|
| 1 | **接入数据中心的母线编号** | ❌ 不可得 | 摘要完全未提；需自设（建议 3 个 IDC，如 bus 3/6/14） |
| 2 | **数据中心数量** | ❌ 不可得 | 需自设 |
| 3 | **各 IDC 的 IT 负荷额定功率 (MW)** | ❌ 不可得 | 需自设（应使总 IDC 负荷与 case14 的 259 MW 负荷同量级或明显高于它，否则看不出效果） |
| 4 | **原 IEEE14 负荷是否保留 / 如何缩放** | ❌ 不可得 | 需自设 |
| 5 | **风电场接入母线 + 装机容量 (MW)** | ❌ 不可得 | 需自设 |
| 6 | **光伏电站接入母线 + 装机容量 (MW)** | ❌ 不可得 | 需自设 |
| 7 | **风电/光伏出力曲线**（数据来源、地区、季节、典型日还是全年） | ❌ 不可得 | 需自设（建议公开数据集：PVWatts / NREL / 中国某省典型日 / 自建场景法） |
| 8 | **时间分辨率**（1 h? 15 min?）与**调度周期**（24 h? 一周? 8760 h?） | ❌ 不可得 | 需自设 |
| 9 | **两阶段各自的决策变量与前置时间**（DA 定什么、ID/RT 修正什么） | ❌ 不可得 | **这是复现的最大结构性空白**，只能按常规范式自设并声明 |
| 10 | **支路容量 (rateA/rateB/rateC)** | ❌ 不可得（**且 case14 原始全为 0**，见 §8） | 必须自设，否则无阻塞、无弃电 |
| 11 | **机组是否保留原 5 台 / 是否新增机组** | ❌ 不可得 | 需自设 |
| 12 | **各机组碳排放因子 (tCO₂/MWh) 与燃料类型** | ❌ 不可得 | 需自设（煤/气典型值） |
| 13 | **机组燃料成本曲线**（是否沿用 case14 的 gencost: 0.043/0.25/0.01/0.01/0.01 二次项系数 + 20/20/40/40/40 一次项） | ❌ 不可得（MATPOWER 自带值**不是**论文值） | 需自设或沿用并声明 |
| 14 | **分时电价曲线 / 输电成本 / 网损成本** | ❌ 不可得 | 需自设 |
| 15 | **碳价 (元/tCO₂ 或 $/tCO₂)，以及是否真的用了碳价** | ❌ 不可得 | 需自设；摘要只说优化"碳排放"未说碳交易 |
| 16 | **电压安全限值**（case14 缺省 0.94–1.06 p.u.，是否放宽） | ❌ 不可得 | 需自设 |

### 6.2 数据中心 / 算力侧

| # | 参数 | 可得性 | 说明 |
|---|---|---|---|
| 17 | **IDC 的 PUE / PUE 随负荷与温度的变化** | ❌ 不可得 | 需自设 |
| 18 | **IT 设备功率、制冷负荷占比、机房热惯性模型** | ❌ 不可得 | 需自设 |
| 19 | **交互型 vs 批处理型负荷的比例** | ❌ 不可得 | 需自设 |
| 20 | **批处理负荷的可延迟窗口（最晚完成时限）** | ❌ 不可得 | 需自设 |
| 21 | **跨区迁移的时延/带宽约束、迁移能耗与迁移成本** | ❌ 不可得 | 需自设；摘要只说"carbon-aware load migration" |
| 22 | **业务服务质量（QoS）约束的定义** | ❌ 不可得 | 需自设 |

### 6.3 储能与冰蓄冷

| # | 参数 | 可得性 | 说明 |
|---|---|---|---|
| 23 | **电储能：功率 (MW)、容量 (MWh)、充放效率、自放电、SOC 上下限、循环寿命/衰减成本** | ❌ 不可得 | 需自设 |
| 24 | **冰蓄冷：蓄冰容量 (MWh_th 或 RTh)、制冷机额定制冷量/COP、充冰/融冰效率、蓄冷热损、投资与运维成本** | ❌ 不可得 | 需自设 |
| 25 | **冰蓄冷与电储能的联合运行约束（是否互补/互斥）** | ❌ 不可得 | 摘要只说"complementary capabilities"，无约束式 |

### 6.4 碳与指标侧

| # | 参数 | 可得性 | 说明 |
|---|---|---|---|
| 26 | **"动态碳强度"的具体算法**：碳流法? 节点碳势? 平均 vs 边际? 时间分辨率? | ❌ 不可得（仅可推断，见 §4） | **复现的核心算法空白** |
| 27 | **碳排放责任分摊规则**（谁承担：负荷侧按节点碳势? 发电机侧? 按电量比例?） | ❌ 不可得 | 摘要只说 "carbon emission responsibility"，无规则 |
| 28 | **"可再生弃电率"的分子/分母定义**（弃电/可用发电? 是否含储能释放?） | ❌ 不可得 | 直接影响能否与 5.996 % 对照 |
| 29 | **互补性指标的具体公式**（推断为 Hajou 2024 的 solar–wind complementarity index，需核实） | ⚠️ 仅推断 | 见 §4 |
| 30 | **"基准方案（conventional dispatch）"的准确定义** | ❌ 不可得 | **没有它就无法解释 −19.778 % 的分母** |

### 6.5 结果层（全部不可得）

| # | 项目 | 可得性 |
|---|---|---|
| 31 | 基准方案的绝对运行成本（元/日 或 元/年） | ❌ |
| 32 | 基准方案的绝对弃电量 (MWh) | ❌ |
| 33 | 优化后各机组出力、储能/冰蓄冷充放曲线 | ❌ |
| 34 | 各 IDC 负荷迁移量、迁移方向、迁移时刻 | ❌ |
| 35 | 节点碳强度/碳势的时序曲线 | ❌ |
| 36 | 灵敏度分析（碳价、储能容量、迁移成本、PUE…） | ❌ |
| 37 | 算法收敛性（迭代次数、求解时间、gap） | ❌ |
| 38 | 全部图表数据点 | ❌ |

> **总结：可复现的只有"骨架 + IEEE14 网架"，其余 30+ 项输入全部需要自设。任何"复现出 19.778 %"的说法都是不可能的。**

---

## 7. IEEE 14-bus 权威数据（Task B 结果）

### 7.1 数据获取与来源

| 项目 | 内容 |
|---|---|
| **保存路径** | `D:\Temp\lcc_prep\case14.m` |
| **下载 URL** | <https://raw.githubusercontent.com/MATPOWER/matpower/master/data/case14.m> |
| **下载时间** | 2026-12-07（Asia/Shanghai） |
| **文件大小** | 4 597 bytes / 129 行 |
| **SHA-256** | `2FFC4E1B734AE6C5E92DBE68B4E36010ED695A4BBCC4D065C74C4FBC39FCF3C1` |
| **仓库分支** | `MATPOWER/matpower` @ `master` |
| **仓库最新发布** | **MATPOWER 8.1**（2025-07-13，tag `8.1`；Zenodo 总 DOI `10.5281/zenodo.3236535`，v8.1 专用 DOI `10.5281/zenodo.15871662`） |
| **数据原始出处** | IEEE Common Data Format `ieee14cdf.txt`，UW ARCHIVE，日期 `08/19/93`，`100.0 MVA`，注释 `1962 W IEEE 14 Bus Test Case` |
| **转换工具** | `cdf2matp, rev. 2393`，转换日期 `15-Oct-2014` |
| **风格版本** | `mpc.version = '2'` |

**一致性核验**：下载文件与 MATPOWER 官方文档 [matpower.org case14 参考页](https://matpower.org/docs/ref/matpower6.0/case14.html)（v6.0 生成的源码清单）**逐行逐字一致**（含注释与 20 条转换警告）。
→ 说明 case14 数据自 6.0 至 8.1 **稳定未变**，可安全引用为"MATPOWER 官方 case14"。

**原始 CDF 核验**：另取 [UW PSTCA `ieee14cdf.txt`](https://labs.ece.uw.edu/pstca/pf14/ieee14cdf.txt) 逐字段比对，母线 Vm/Va、Pd/Qd、Pg/Qg，以及 20 条支路的 r/x/b/ratio **与 case14.m 完全对应**（CDF 中支路 MVA 限额字段确实为 `0`，印证 §8 的警告）。

### 7.2 数据结构概览

| 对象 | 数量 | 说明 |
|---|---|---|
| 母线 (bus) | 14 | 1 平衡节点(type 3: bus 1)、4 个 PV 节点(type 2: bus 2, 3, 6, 8)、9 个 PQ 节点 |
| 发电机 (gen) | 5 | bus 1 / 2 / 3 / 6 / 8 |
| 支路 (branch) | 20 | 其中 **3 条变压器支路**：4–7 (tap 0.978)、4–9 (tap 0.969)、5–6 (tap 0.932)，r = 0 |
| 并联补偿 (shunt) | 1 | bus 9, `Bs = +19` MVAr@1.0 p.u.（容性） |
| 负荷区 (load zone) | 1 | "IEEE 14 BUS" |
| 系统基准 | baseMVA = 100 | 电压限值统一 0.94 – 1.06 p.u. |
| 区域 (area) | 全部 area = 1 | 单区域 |

**发电机参数（原始）**

| bus | Pg | Qg | Qmax | Qmin | Vg | Pmax | Pmin |
|---|---|---|---|---|---|---|---|
| 1 | 232.4 | −16.9 | 10* | 0* | 1.06 | 332.4 | 0 |
| 2 | 40.0 | 42.4 | 50 | −40 | 1.045 | 140 | 0 |
| 3 | 0.0 | 23.4 | 40 | 0 | 1.01 | 100 | 0 |
| 6 | 0.0 | 12.2 | 24 | −6 | 1.07 | 100 | 0 |
| 8 | 0.0 | 17.4 | 24 | −6 | 1.09 | 100 | 0 |

\* bus 1 的 CDF 中 Qmax = Qmin = 0，`cdf2matp` 自动改为 `Qmax = Qmin + 10 = 10`（文件末尾警告已注明）。这是**原始数据缺陷**，做无功优化时必须另行设定。

**发电机成本（gencost，多项式型 type 2）**：`[c2, c1, c0]` = `[0.0430292599, 20, 0]`（bus 1）、`[0.25, 20, 0]`（bus 2）、`[0.01, 40, 0]`（bus 3/6/8）。**这是 MATPOWER 示例值，不是论文值。**

### 7.3 标准 AC 潮流解（校验基准）

> 说明：MATPOWER 文档**未单独给出潮流解表格**；但 `case14.m` 的 `Vm`/`Va` 两列初始值**直接取自 IEEE CDF 的已解潮流结果**（已逐字段核对，见 §7.1）。因此这两列即 IEEE 官方公布的潮流解，可直接作为校验基准。精度为 Vm 3 位小数、Va 2 位小数。

| bus | Vm (p.u.) | Va (°) | Pd (MW) | Qd (MVAr) |
|---|---|---|---|---|
| 1 | 1.060 | 0.00 | 0.0 | 0.0 |
| 2 | 1.045 | −4.98 | 21.7 | 12.7 |
| 3 | 1.010 | −12.72 | 94.2 | 19.0 |
| 4 | 1.019 | −10.33 | 47.8 | −3.9 |
| 5 | 1.020 | −8.78 | 7.6 | 1.6 |
| 6 | 1.070 | −14.22 | 11.2 | 7.5 |
| 7 | 1.062 | −13.37 | 0.0 | 0.0 |
| 8 | 1.090 | −13.36 | 0.0 | 0.0 |
| 9 | 1.056 | −14.94 | 29.5 | 16.6 |
| 10 | 1.051 | −15.10 | 9.0 | 5.8 |
| 11 | 1.057 | −14.79 | 3.5 | 1.8 |
| 12 | 1.055 | −15.07 | 6.1 | 1.6 |
| 13 | 1.050 | −15.16 | 13.5 | 5.8 |
| 14 | 1.036 | −16.04 | 14.9 | 5.0 |

**发电机注入（公布值）**：bus 1 = 232.4 MW / −16.9 MVAr；bus 2 = 40.0 / 42.4；bus 3 = 0.0 / 23.4；bus 6 = 0.0 / 12.2；bus 8 = 0.0 / 17.4。

**由数据直接求和的派生校核量**（本次核算）：

| 量 | 值 |
|---|---|
| ΣPd | **259.0 MW** |
| ΣQd | **73.5 MVAr** |
| ΣPg | **272.4 MW** |
| ΣQg | **78.5 MVAr** |
| **网损（有功）** | **13.4 MW**（= 272.4 − 259.0） |
| ΣPmax（总装机上限） | 772.4 MW |
| bus 9 并联在 V=1.056 时的无功注入 | ≈ 21.19 MVAr |

### 7.4 本次独立潮流复算（校验证据）

用 numpy 自行实现极坐标 Newton–Raphson（Ybus 按 MATPOWER `makeYbus` 约定：变压器 tap 置于 **from** 侧；`Yff = (ys + jb/2)/tap²`、`Yft = −ys/conj(tap)`、`Ytf = −ys/tap`、`Ytt = ys + jb/2`；bus 9 并联 `+j0.19`）：

- **3 次迭代收敛**，最大功率失配 9.1e−15 p.u.
- **Vm 最大偏差 1.3e−3 p.u.**（bus 4: 1.0177 vs 1.019）
- **Va 最大偏差 0.017°**（bus 4: −10.313° vs −10.33°）
- **有功完全吻合**：bus 1 = 232.393 MW、bus 2 = 40.000 MW、bus 3/6/8 = 0.000 MW
- **网损 = 13.393 MW**，与 §7.3 的 13.4 MW 独立吻合 ✅
- ⚠️ **无功不完全吻合**：ΣQg 复算 82.44 MVAr vs 公布 78.50 MVAr（差 ≈ 3.9 MVAr，4.9 %）。原因：1993 年 CDF 只保留 Vm 3 位、Va 2 位、支路 r/x 4–5 位小数，数据并非完全自洽。
- ✅ **结论：用 Vm/Va 作为潮流校验目标；不要用 Qg 作为校验目标。**
- 交叉验证：若把变压器 tap 误置于 **to** 侧，则 max|dVm| = 3.1e−2 p.u.、max|dVa| = 0.38°，且 Qg 严重偏离 → **可反证 from 侧处理是正确的**。

---

## 8. ⚠️ IEEE 14-bus 数据的**关键陷阱**（做消纳/碳流研究必读）

| # | 陷阱 | 影响 | 处理建议 |
|---|---|---|---|
| **T1** | **20 条支路的 `rateA/rateB/rateC` 全为 0**（CDF 未给出 MVA 限额，`cdf2matp` 全部置 0，文件末尾 20 条警告逐条列明） | **原版 case14 无任何热稳定极限**。若不设容量，则永不会出现线路阻塞，也就**不可能复现"弃电率 5.996 % → 1.210 %"** —— 弃电在当前论文语境下必然来自**网络阻塞 + 系统调节能力不足** | **必须自设 rateA**。常用做法：按基准潮流结果的 1.5–2 倍，或统一设 100 MVA；并在报告中明确声明"支路容量为自设值，非 IEEE 原始参数" |
| **T2** | bus 1 的 `Qmax = Qmin = 0`（CDF 缺陷），MATPOWER 自动改为 Qmax=10/Qmin=0 | 平衡机无功范围异常窄 | 做无功/电压研究时自设，如 ±100 MVAr |
| **T3** | 3 条变压器支路 `r = 0`、`tap ≠ 1`（0.978 / 0.969 / 0.932），是**理想变压器** | 若 tap 方向搞错，潮流解错（§7.4 已量化） | 必须按 **from 侧** 处理（已验证正确） |
| **T4** | bus 4 的 `Qd = −3.9` MVar（**负无功负荷**，等效电容器） | 直接影响电压水平 | 不要"修正"成正数 |
| **T5** | bus 9 并联 `Bs = +19`（容性，正值 = 向系统注入无功） | 若符号取反，全网无功偏差约 ±40 MVAr | 保持 `+19` |
| **T6** | 全部电压限值 0.94–1.06；5 台机中 3 台 Pmax=100、1 台 140、1 台 332.4 | 若新增风光装机远超 259 MW 负荷，则必须新增机组或允许弃电作为唯一泄压口 | 自设改造时统一考虑 |
| **T7** | 无风、无光、无储能、无数据中心、无碳数据 | 论文的所有"新颖性组件"都需**从零搭建** | 见 §9 |
| **T8** | 单区域（area 全 1）、单负荷区 | 论文的"跨区风光互补"要求在 case14 上**人为划分区域/分区** | 需明确"分区"定义（如按母线子集或按地理标注） |

---

## 9. 复现策略建议（可忠实复现 vs 必须替代）

### 9.1 ✅ 可**高保真忠实复现**的部分（仅限骨架）

| 项目 | 依据 | 可信度 |
|---|---|---|
| IEEE 14-bus 网架、线路/变压器/发电机原始参数、标准潮流基准 | MATPOWER 官方 + IEEE CDF（§7） | **100 %** |
| AC 潮流方程与安全约束形式 | 标准 OPF 理论 | 100 % |
| 碳排放流 / 节点碳强度的**计算范式**（用公开方法实现） | §4 推断（ref 41/33/34/32） | 高（但**算法细节仍是我们的选择**） |
| 数据中心负荷"交互型 + 批处理型"二分结构 | 摘要明确 | 高（结构）+ 低（参数） |
| "电储能 + 冰蓄冷"两类灵活性资源并存 | 摘要明确 | 高（结构）+ 低（参数） |
| 三目标（成本 / 可再生利用率 / 碳排放）的度量定义 | 摘要明确 | 高 |
| 跨区负荷迁移 + 风光互补指标 | 摘要明确 | 高（概念）+ 中（公式） |
| 两阶段框架的**存在性** | 摘要明确 | 高（存在）+ **零（分工）** |

### 9.2 🔁 必须**替代**并**明确标注**的部分

> **标注规范（强烈建议采用）**：在论文/报告的参数表中加一列 `Source`，取值 `[PAPER]` / `[SUBSTITUTE]` / `[IEEE14]`。全部自设值只能标 `[SUBSTITUTE]`，并在正文写明"因 Liu et al. (2026) 为闭源，下列参数为依据公开文献设定的替代值，数值结果不可与其直接对标"。

| 参数组 | 替代方案（建议） | 标注 | 风险 |
|---|---|---|---|
| IDC 接入母线 & 数量 | 选 3 条负荷较重母线（如 4、9、14），或按地理分 2 区（区 1: bus 1–5；区 2: bus 6–14） | `[SUBSTITUTE]` | 中（影响阻塞与弃电格局） |
| IDC IT 功率 & PUE | PUE 取 1.3–1.5；IT 功率使 IDC 总负荷与 259 MW 同量级或略大 | `[SUBSTITUTE]` | 中 |
| 风光装机与出力曲线 | 建议用公开数据集（NREL PVWatts / NSRDB / 中国某省典型日）；容量取 300–600 MW 使弃电率落在 1 %–10 % 区间 | `[SUBSTITUTE]` | **高**（直接决定弃电率数值） |
| 支路容量 | 基准潮流 × 1.5，或统一 100 MVA | `[SUBSTITUTE]` | **高**（无容量则无弃电） |
| 碳排因子 | 煤 0.85–1.0、气 0.35–0.45 tCO₂/MWh | `[SUBSTITUTE]` | 中 |
| 燃料成本曲线 | 沿用 case14 `gencost` 或改公开煤/气成本 | `[SUBSTITUTE]` | 中 |
| 储能（电） | 功率 20–50 MW、容量 2–4 h、效率 0.90–0.95 | `[SUBSTITUTE]` | 中 |
| 冰蓄冷 | 蓄冰 50–200 MWh_th、制冷 COP 4–6、充/融冰效率 0.85–0.95 | `[SUBSTITUTE]` | 中高 |
| 交互/批处理比例 | 交互 40–60 %，批处理 40–60 %；批处理可延迟 2–8 h | `[SUBSTITUTE]` | 中高 |
| 迁移约束 | 单次迁移量 ≤ 该 IDC 负荷 30 %，迁移成本 5–20 元/MWh | `[SUBSTITUTE]` | 中 |
| 分时电价 | 峰 0.9–1.2 / 平 0.6–0.7 / 谷 0.25–0.35 元/kWh | `[SUBSTITUTE]` | 中 |
| 碳价 | 50–100 元/tCO₂（仅在需要碳交易项时） | `[SUBSTITUTE]` | 低 |
| 时间尺度 | DA: 24 h / 1 h 步长；ID: 4 h 滚动 / 15 min 步长 | `[SUBSTITUTE]` | **高**（结构性） |
| 两阶段分工 | DA 定机组启停+储能/冰蓄冷日前计划+批处理基线；ID 定滚动修正+负荷迁移+实时弃电 | `[SUBSTITUTE]` | **高**（结构性） |
| 基准方案定义 | 自设 Case-0：仅成本优化、无碳反馈、无负荷迁移、储能与冰蓄冷仍可用 | `[SUBSTITUTE]` | **最高**（−19.778 % 的分母就是这个） |
| 动态碳强度算法 | 碳流法（Carbon Emission Flow）求节点碳势，逐时段更新，替代值 | `[SUBSTITUTE]` | 高 |
| 碳责任分摊 | 负荷侧按节点碳势 × 用电量 | `[SUBSTITUTE]` | 高 |
| 互补性指标 | 采用 Hajou et al. (2024) 指标（Renew. Energy 227:120490） | `[SUBSTITUTE]`（但来源可引） | 中 |

### 9.3 ❌ **不可复现 / 不可对标**的部分

| 项目 | 原因 |
|---|---|
| **−19.778 % 运行成本降低** | 依赖未公开的基准方案定义与全部成本参数 |
| **5.996 % → 1.210 % 弃电率** | 依赖未公开的风光容量/曲线与支路容量（后者 case14 根本没有） |
| **40.896 → 11.448 tCO₂** | 依赖未公开的碳强度算法、排放因子、统计周期 |
| **0.449 → 0.465 互补性指标** | 依赖未公开的风光曲线与分区方案 |
| 任何逐时曲线、灵敏度、收敛数据 | 全文闭源，摘要无 |

> **写作纪律**：可以在报告中写"Liu et al. (2026) 在 IEEE 14 节点系统上报告了运行成本降低 19.778 %、弃电率 5.996 %→1.210 %、碳责任 40.896→11.448 tCO₂、互补性 0.449→0.465"，并注明"数据来源：论文摘要（全文闭源）"。
> **绝不能**写"我们复现了 Liu 的 19.778 %"。正确表述是"我们的自建算例在方向与量级上与之相容/不一致，主要差异源于替代参数 X、Y、Z"。

### 9.4 建议的最小明晰复现路线（labelled reproduction）

1. **网架**：`D:\Temp\lcc_prep\case14.m`（MATPOWER 8.1）原封不动导入，先跑基准潮流，核对 ΣPg=272.4 MW、网损≈13.4 MW（§7.4 已验证）。
2. **改造（全部标 `[SUBSTITUTE]`）**：加 3 个 IDC（bus 4/9/14）、2 个风场（bus 3/6）、2 个光伏（bus 5/13）、1 组电储能、每 IDC 配冰蓄冷；**自设 20 条支路 rateA**。
3. **两阶段**：DA（24 h, 1 h）→ 机组组合 + 储能/冰蓄冷日前计划 + 批处理基线；ID（4 h 滚动, 15 min）→ 碳强度更新 + 负荷迁移 + 实时修正。
4. **动态碳强度**：碳流法节点碳势，逐时段反馈（对应摘要的 "dynamic carbon intensity feedback mechanism"）。
5. **对照工况（至少 4 个）**：
   - C0 仅成本优化（对应"conventional dispatch"）
   - C1 C0 + 动态碳强度反馈
   - C2 C1 + 冰蓄冷 + 电储能
   - C3 C2 + 跨区负荷迁移（完整方法）
6. **报告口径**：所有参数列表带 `Source` 列；结果只报自建数字；把 Liu 的 4 个数字作为"文献参照"单列一表并注明不可对标。
7. **敏感性**：至少对 **支路容量倍率**、**风光装机**、**碳价**、**批处理可延迟窗口** 做扫描——这四项是结果最敏感的旋钮。

### 9.5 若必须贴近原文：唯一可行的间接路径

1. **申请原文**：通过机构图书馆的 ScienceDirect 订阅 / 文献传递 / 联系通讯作者（Rujing Yan, ORCID 0009-0001-5646-6526；Jing Zhang, 贵州大学电气工程学院）。这是唯一能拿到真实参数的方式。
2. **读同组前作**（开放度可能更高，可推断建模惯例）：
   - Fan, Yan, He, Zhang, Zhao, Liu, An, Ma, *Stochastic optimization of combined energy and computation task scheduling strategies of hybrid system with multi-energy storage system and data center*, **Renew. Energy** 242:122466, 2025 — DOI [10.1016/j.renene.2025.122468](https://doi.org/10.1016/j.renene.2025.122468)
   - Zhou et al., *Dual-drive coordinated operation strategy for internet data centers by exploiting spatiotemporal flexibility*, **J. Clean. Prod.** 450:141741, 2024 — DOI [10.1016/j.jclepro.2024.141741](https://doi.org/10.1016/j.jclepro.2024.141741)
   - Yin et al., *Exploiting internet data centers as energy prosumers in integrated electricity-heat system*, IEEE TSG 14(1):167, 2023 — DOI [10.1109/TSG.2022.3197613](https://doi.org/10.1109/TSG.2022.3197613)
   - Yin et al., *Combined heat and power dispatch against cold waves utilizing responsive internet data centers*, IEEE TSTE 15(2):819, 2024 — DOI [10.1109/TSTE.2023.3306529](https://doi.org/10.1109/TSTE.2023.3306529)
3. **核实互补性指标**：Hajou et al., Renew. Energy 227:120490, 2024 — DOI [10.1016/j.renene.2024.120490](https://doi.org/10.1016/j.renene.2024.120490)，确认其指标是否落在 0.4–0.5 区间（与 0.449/0.465 吻合）。

---

## 10. 引用格式（可直接复制）

**BibTeX**

```bibtex
@article{Liu2026HarnessingDCI,
  author  = {Liu, Tianhao and Yan, Rujing and Zhang, Jing and Fan, Junqiu and Yan, Genglong and Li, Pei},
  title   = {Harnessing dynamic carbon intensity for energy-data co-optimization in internet data centers},
  journal = {Renewable Energy},
  volume  = {256},
  number  = {Part H},
  pages   = {124626},
  year    = {2026},
  month   = jan,
  issn    = {0960-1481},
  doi     = {10.1016/j.renene.2025.124626},
  note    = {Article number 124626}
}
```

**GB/T 7714—2015**

> LIU T, YAN R, ZHANG J, et al. Harnessing dynamic carbon intensity for energy-data co-optimization in internet data centers[J]. Renewable Energy, 2026, 256(Part H): 124626. DOI: 10.1016/j.renene.2025.124626.

**APA 7**

> Liu, T., Yan, R., Zhang, J., Fan, J., Yan, G., & Li, P. (2026). Harnessing dynamic carbon intensity for energy-data co-optimization in internet data centers. *Renewable Energy, 256*(Part H), 124626. https://doi.org/10.1016/j.renene.2025.124626

---

## 11. 搜索与访问日志（可追溯性）

| 尝试 | 结果 |
|---|---|
| `web_search` 标题 / DOI | ✅ 命中 RePEc、OpenAlex 间接结果 |
| `web_fetch` RePEc/IDEAS 页 | ✅ **成功，取得完整摘要** |
| `web_fetch` EconPapers 纯文本摘要 | ✅ 同源冗余 |
| `web_fetch` Crossref API | ✅ 完整元数据 + 45 条参考文献 |
| `web_fetch` OpenAlex API | ✅ 作者/机构/关键词/资助/被引 |
| `web_fetch` Semantic Scholar API | ✅ 作者名；❌ `abstract: null` |
| `web_fetch` Unpaywall API | ✅ 确认 `closed`，无 OA 副本 |
| `web_fetch` ScienceDirect PII 页 | ❌ 403 Cloudflare |
| `web_fetch` `r.jina.ai` 代理 ScienceDirect | ❌ "Are you a robot?" CAPTCHA |
| `web_fetch` OUCI 页 | ❌ 403 / Cloudflare |
| `web_fetch` ResearchGate | ❌ CAPTCHA |
| `web_fetch` colab.ws | ❌ DDoS-Guard |
| `web_fetch` scholar.archive.org | ❌ 反爬验证（且 IA Scholar 仅索引 OA，本文无 OA） |
| `web_fetch` X-MOL 检索 | ⚠️ 返回空壳页（前端渲染，无数据） |
| `web_fetch` MATPOWER master `case14.m` | ✅ 4 597 B 已保存 |
| `web_fetch` matpower.org case14 参考页 | ✅ 逐行比对一致 |
| `web_fetch` MATPOWER GitHub release | ✅ 最新 8.1 |
| `web_fetch` UW PSTCA `ieee14cdf.txt` | ✅ 原始 CDF，交叉核对通过 |
| 本地 Newton–Raphson 潮流复算 | ✅ 3 次迭代，Vm 误差 1.3e−3 p.u. |

**结论：摘要相关的公开信息已穷尽；无进一步合法网络渠道可获取全文。**

---

*文件生成：2026-12-07 · 调研人：liu-research（subagent） · 输出目录：`D:\Temp\lcc_prep\`*
