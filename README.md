# 支撑绿电消纳的电–算–碳协同联动机制

**六角色研究团队**　[分工和用法](research_team/README.md) · [运行入口](run_research_team.ps1) · [Codex 角色配置](.codex/agents)

团队统一使用 GPT-6.3 Astra。运行 `.\run_research_team.ps1 -Case main/regular -Task "核对 S0 与 S4 的等待时间"` 按需分工，运行 `.\run_research_team.ps1 -Smoke` 核验全部六个角色。默认只读，普通数值实验无需模型调用。

**五站配对实验**　[研究稿与数据索引](paper_5dc_controlled/README.md) · [运行入口](run_controlled_5dc.ps1) · [实验设计](v70_lcc_v4/controlled.py)

本轮在 IEEE 14 节点五站模型中分离任务时间调整、空间迁移和服务器排班。常规与拥堵工况只改变线路限额，按作业原始编号统计交付。使用 `.\run_controlled_5dc.ps1 -Reuse` 校核已有结果并生成稿件。原有 M 组、A/B/C 组与新版 S 组各自独立。

以数据中心（算力）负荷为柔性资源，研究**电力–算力–碳**三者的双向联动：日前 MILP 联合优化服务器容量、
批任务时空迁移、储能/蓄冰与风光消纳，日内滚动重优化并接收 AC 潮流校核反馈（越限灵敏度 → 负荷/新能源调整量
→ 回送 MILP），碳排放流（CEF）按节点碳强度承担负荷碳责任，系统碳预算约束绿电消纳与碳排放。

本仓库是该研究项目的工作区：机制复建的模型代码与算例结果、两篇相关论文的独立复现、论文稿件与过程文档。

## 目录结构

| 路径 | 说明 |
|---|---|
| `v70_lcc_v5/` | **A/B/C 分组实验包**（实现《数据中心电—算—碳协同实验设计》的 E1–E6）：固定排班的日前 MILP、分环节弃电、实验驱动、汇总统计与报告 |
| `v70_lcc_v4/` | 上一版模型包（IEEE 14 节点机制复建 + WGAN-GP 场景、Wasserstein 鲁棒备用、电–算–热扩展），21 项单元测试 |
| `v70_lcc/`、`v70_lcc_v2/`、`v70_lcc_v3/` | 历史版本，保留用于版本对照 |
| `results/v70_lcc_v5/` | A/B/C 实验输出（`E1_2023-03-27`、`E2_2023-12-19`、`E3_50days`、`E4_line_scan`、`E5_carbon_budget`、`E6_wait`、`analysis`） |
| `results/v70_lcc_v4/` | v4 算例输出（`heat_case`、`wgan_stress`、`robust_gan`、`dro_*` 等试验） |
| `repro_idc_dci/` | 论文 *Harnessing dynamic carbon intensity for energy-data co-optimization in internet data centers*（Renewable Energy 2026）的独立复现：源码、测试、文档、结果图 |
| `repro_bt_dro_pcc/` | 论文 *Bi-timescale distributionally robust optimization for power-computing-carbon coordination…*（Applied Energy 2026）的机制级复现：DRCC、ADMM、SAC 日前配置、Shapley 结算 |
| `paper/` | 论文稿件（中/英 Markdown 与 docx）、公式、图表、投稿材料与内部评审记录 |
| `docs/`、`docs_v2/`、`docs_v3/`、`docs_v4/` | 研究文档、参数替代登记、验收校核、方法说明与方法升级草稿 |
| `docs_v5/` | 《实验设计与列表》实施报告、图、原文与 v5 说明 |
| `data_processed/` | 场景与任务目录等中间数据（`wgan_scenarios_v4.*`、`alibaba_v2020_24h.csv` 等） |
| `acceptance/`、`acceptance_package_v70_lcc_v2/` | 验收包与验收记录 |
| `交付说明_v70.md`、`交付说明_v70_lcc_v2.md`、`版本审计与交付版本确认.md`、`修改文件清单.md` | 交付说明与版本审计 |
| `run_all.ps1` | 一键复现：单元测试 → 主算例 → 压力算例 → 验收 → 逐时权衡分析 |

## 数据说明

以下内容体积大或涉及第三方版权，**未纳入版本库**（见 `.gitignore`）：

- `data_raw/`（约 5 GB）：Alibaba Cluster Trace GPU v2020 的开源压缩包与解压表（`pai_instance_table.csv` 1.8 GB 等），
  单个 CSV 远超 GitHub 100 MB 单文件上限。复现需自行从 Alibaba Cluster Trace 项目获取原始压缩包并按 `data_raw/` 目录结构解压。
- `data_processed/alibaba_v2020_job_catalog.csv`（约 134 MB）：由上述原始轨迹派生的任务目录，可由 `repro_idc_dci/scripts` 下的构建脚本重新生成。
- `论文/`、`中文/`：第三方已发表文献 PDF，仅用于本地研读，不随仓库分发。
- `repro_idc_dci/data/raw/`：论文正文/补充材料的网页抓取件与 PDF。

## 环境与依赖

- Windows + Python 3.9（`run_all.ps1` 默认解释器 `D:\Anaconda\python.exe`，可用 `-Python` 参数覆盖）
- `gurobipy` 10.0.1（Gurobi 10.0.1，需有效许可证）
- `numpy`、`scipy`、`pandas`；`repro_bt_dro_pcc` 另需 `pytest`、`torch`（SAC 部分）
- 无外部服务依赖；随机种子固定，场景可重建

## 快速开始

```powershell
git clone <this-repo-url>
cd <repo>

# A/B/C 实验（v70_lcc_v5）：E1–E6 全部实验 + 汇总 + 报告 + 验收
& "D:\Anaconda\python.exe" -m v70_lcc_v5.exp_runner e1e2
& "D:\Anaconda\python.exe" -m v70_lcc_v5.exp_runner e3 --with-c --shard 0 --shards 4
& "D:\Anaconda\python.exe" -m v70_lcc_v5.exp_runner e4
& "D:\Anaconda\python.exe" -m v70_lcc_v5.exp_runner e5
& "D:\Anaconda\python.exe" -m v70_lcc_v5.exp_runner e6
& "D:\Anaconda\python.exe" -m v70_lcc_v5.analysis_v5
& "D:\Anaconda\python.exe" -m v70_lcc_v5.report_v5
& "D:\Anaconda\python.exe" -m v70_lcc_v5.acceptance_v5

# 主模型（v70_lcc_v4）：单元测试 + 主算例 + 压力算例 + 验收 + 分析
.\run_all.ps1

# 单元测试
& "D:\Anaconda\python.exe" -m unittest discover -s v70_lcc_v5/tests -v
& "D:\Anaconda\python.exe" -m unittest discover -s v70_lcc_v4/tests -v

# 独立复现包
& "D:\Anaconda\python.exe" -m pytest repro_bt_dro_pcc/tests -q
```

更细的运行入口、文件职责、指标口径见 [`v70_lcc_v5/README.md`](v70_lcc_v5/README.md)、
[`v70_lcc_v4/README.md`](v70_lcc_v4/README.md)、
[`repro_idc_dci/README.md`](repro_idc_dci/README.md)、[`repro_bt_dro_pcc/README.md`](repro_bt_dro_pcc/README.md)。

## 主要结论与边界

- A/B/C 分组实验（v5）：A 固定任务、B 灵活任务（复用 A 组日前服务器排班）、C 完整联动；
  主实验为 50 个 ERA5 气象日上 A 与 B 的逐日配对（100 组），并补充 E1/E2 典型日诊断、
  E4 线路反馈对照、E5 碳预算对照、E6 等待时间边界。实施细节与全部结果见
  [`docs_v5/实验实施报告_v5.md`](docs_v5/实验实施报告_v5.md)。
- 主算例：固定负荷基准 vs 完整联动（linked）vs 无线路反馈（no_line_feedback）vs 无碳预算（no_carbon_budget）四方案对照，
  输出逐时弃电、任务未完成量、线路越限、碳排放与成本。
- 压力算例（受限线路）：完整联动系统运行成本增量 +1.19%（不含 SLA），计入 SLA 罚金后 +5.84%。
- 两篇复现均为**机制级（B 级）复现**：原文未公开的测试系统与参数按量级标定并以 `[SUBSTITUTE]`/`[ASSUMPTION]` 登记，
  **不声称复现原文数值**，只比较相对趋势。
- 未建模：日前能量–碳联合市场出清、储能碳足迹、无功优化、N-1、绿证/输电权交易。

## 许可

未声明开源许可证；如需引用或复用，请先联系作者。
