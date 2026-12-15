# 五座数据中心的配对实验与论文材料

[中文研究稿](manuscript_zh.md) · [可编辑 Word 版](manuscript_zh.docx) · [英文摘要](abstract_en.md) · [逐项核查](tables/audit.json) · [出力复核](tables/power_audit.json) · [统计结果](tables/statistics.json)

## 阅读顺序

1. [逐方案结果](tables/summary.csv) 中的 `group`、`case`、`treatment` 是试验唯一标识。以 `main/regular/S0` 为例，逐时出力、任务、节点碳强度和求解记录位于 [对应目录](../results/controlled_5dc/main/regular/S0)。每个工况的 S0 目录还保存输入、作业时窗和固定排班。
2. [成对差值](tables/paired.csv) 使用后者减前者。负的 `spill` 代表减少弃电。三个阶段分别看 `candidate`、`feedback` 与 `spill`。反馈与执行对差值的增量分别为 `ac_change` 和 `execution_change`。
3. [分项贡献](tables/contributions.csv) 使用 S0 减 S4，正数代表避免的弃电。每一行均满足时间、空间、二者交互与排班四项相加等于总收益。
4. [风险统计](tables/risk.csv) 同时列出求解日和合格日。[执行限额表](tables/execution_limits.csv) 按日期、减排要求和成本溢价分别统计合格策略数。`available` 为达到成本和排放要求的数量，`improved` 还须减少弃电，`improved_wait_1h` 进一步要求首次执行等待时间的第 95 百分位数不超过 1 小时。汇总天数时每天至多计一次。成本不含碳价和违约罚金。各阶段的原始数据都保留在 [实验目录](../results/controlled_5dc)。
5. [日前约束扫描](../results/controlled_5dc/frontier) 的每张 CSV 包含 4 个参考解和 20 组排放及运行成本上限。仅在有可行解的点间识别非支配点。限时可行解不代表求得全局最优，未找到解也不等于证明不可行。日前调度按线性化电网与分段线性成本计算，实际排放根据日内执行后的机组出力计算。
6. [IEEE 39 节点六站扩展](tables/ieee39.csv) 单列 12 个方案。历史版与本版采用的服务器和迁移约束不同。使用本表对照常规与收紧线路工况。
7. [时间匹配率](tables/temporal_match.csv) 使用一套满足作业守恒与原站服务器限制的联合分配，逐时轨迹见 [overlap](../results/controlled_5dc/analysis/overlap)。零弃电日期不计算比率。时间匹配量和日前最小弃电量使用不同约束，前者不预测潮流结果。
8. [逐时配对](tables/weather_path.csv) 逐小时对照气象日 S0、S4 的候选、反馈、执行弃电和用电量。[固定基准缺口](tables/reference_deficits.csv) 列出每个不可配对点中缺口最大的原站时窗及作业编号。只累计完整时窗落在该区间内的任务，扣除交互负荷后按全部服务器在线计算容量。CSV 时段从 0 开始编号，论文正文从第 1 个时段起计。
9. [发电侧分解](tables/generation.csv) 逐台列出常规日 S0、NoPrice 和 S4 的发电量及排放因子。最后两列分别用 S4 减去 S0 和 NoPrice，按机组加总得到系统减排差值。
10. [有功上下限复核](tables/power_check.csv) 与 [逐时更正](tables/power_corrections.csv) 单列原交流潮流中平衡机组出力越界的问题。复核保持风光出力、任务和负荷不变，重新求解交流潮流，不直接把负出力截断。五站汇总、图表和统计均采用复核后的排放、成本、碳责任及绿电电量。[复核后的配对值](tables/power_pairs.csv) 和 [等待条件筛选](tables/power_screen.csv) 用于交叉检查。[原始汇总](tables/raw_summary.csv) 与实验目录内的原始逐时出力相对应，使用新口径时需按组、工况、方案与时段将更正表合入原始数据。爬坡检查覆盖日内相邻时段，不包含跨日初始条件。六站扩展仍对应原始模型，不能解读为涵盖全部发电约束的安全最优潮流结果。

## 对照规则

- S0 至 S3 复用满足原始作业时窗的固定服务器配置。S4 解锁排班，服务器总工时受 S0 限制。每个作业选定一个站点，按原始编号核算。合成作业和公开轨迹分层统计。
- 主工况 2 组，各 8 种方案。天气 50 天，各 7 种方案，4 月 10 日另做两次排班诊断。参数扫描 97 个点，各 2 种方案。合计 562 个位置，另有 96 次日前优化。缺少可行固定基准的参数点保留状态，不启动该点的策略配对求解。
- `executed` 表示已有执行轨迹，`eligible` 才表示可以纳入同等服务配对。无基准、无解、AC 未通过、服务不足与缺少数据分开处理。缺少数据或审计失败会阻止生成正式稿。
- `NoAC` 关闭规划反馈但保留执行回退，`NoPrice` 关闭碳价与动态碳信号，`Risk` 使用经验场景备用。4 月 10 日的 `Uncapped` 和 `Cost100` 是额外诊断，不能混入正式五组统计。
- 模型中每项计算作业具有固定工作量。系统排放除以完成的批任务电量只是一种归一化指标，不宜当作单个作业的因果排放因子。数据中心碳责任已分摊自系统排放，不重复计入总排放。

## 复现

在仓库根目录运行 `.\run_controlled_5dc.ps1 -Workers 10`。使用 `-Reuse` 只运行测试、校验和写作流程，重用已完成的实验。Python 默认路径为 `D:\Anaconda\python.exe`，可用 `-Python` 覆盖。需要 Gurobi 许可证、项目 Python 依赖、本地 ERA5 缓存、公开作业 CSV 和备用场景数据。

主脚本生成 Markdown、图和表。要同步更新 Word 版，使用安装了 python-docx 和 lxml 的 Python 运行 `python tools/controlled_docx.py --helpers "<documents 技能目录>/scripts"`，该目录需包含用于写入脚注的 insert_note.py。每次生成 Word 后会在 [校验清单](manifest.json) 中更新对应的 SHA-256 值。

本批计算期间修复了安全回退时批任务重复扣减及罚金汇总的问题。[变更记录](../results/controlled_5dc/provenance) 保存了修复前后的版本摘要和复核记录。五站 562 条记录均未受到该问题的影响，保留原始版本信息。正式稿使用 [完整审计目录](../results/controlled_5dc/analysis)、日前扫描和六站扩展，不使用 `preview` 中的阶段性结果。出力审计文件中的 SHA-256 键名对应实验目录，`summary.csv` 与 `verified_summary.csv` 在论文材料中分别对应 `tables/raw_summary.csv` 和 `tables/summary.csv`。

旧稿 [paper](../paper) 和 [五站旧写作包](../paper_5dc) 保留原来的任务规则与统计，不能将其中的 M 组数值代替本包 S 组。新稿未补作者、投稿格式和完整文献综述。
