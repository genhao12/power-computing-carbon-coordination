# 审查证据与复现说明

[审查报告](审查报告.md) · [网页版](审查报告.html) · [六角色原始意见](six_roles.md) · [调度记录](run.json)

## 审查边界

2026 年 12 月 13 日，项目的只读动态调度器按统筹、实验、算力、电网碳、出版、验收六个角色完成一轮审查。六次调用均使用 gpt-6.3-astra，三个专业角色并行，出版汇总，验收独立核对。调度记录显示 passed，指审查交付通过。原始意见只依据调度器交接的材料。主审随后完成逐时、逐作业、统计与单位复核，并将新增的换算问题交验收角色独立复核。该补充复核不在第一次调度记录内。

| 原始意见中的待核事项 | 本轮闭合证据 |
|---|---|
| 无功与储能 | [逐时潮流重放](ac_replay.csv)、[逐方案核对](arm_checks.csv)、[两条额外修正](extra_corrections.csv) |
| 作业守恒、同小时搬运、待机能耗 | [502 组逐方案检查](jobs.csv) |
| 29 天交集、27 与 13 天的策略归属 | [逐日对照](weather.csv)、[策略分列](service.csv) |
| 线路反转与六站扩展 | [两种容量对照](corridor.csv)、[六站原始有功及爬坡](check39.csv) |
| 公开负荷量纲 | [30 项作业](gpu_units.csv)、[85 份输入](affected_inputs.csv) |
| 版本、误差、统计、用词 | [复算摘要](checks.json)、[文本扫描](text_scan.json) |

六角色调度输出保留原文，综合报告以主审补充验证后的判断为准。图 1–4 是原稿 PDF 缩略图，只供核对。原稿、实验代码和原始输出未改动。压缩包不含整个工作区、论文原文和原始实验树，解压回同一项目的 reviews/2026-12-13_5dc 目录即可访问相对路径。

## 重放方式

从项目根目录使用 PowerShell，在有项目运行环境和完整气象缓存的机器上执行。脚本只更新本次审查目录。测试环境为 Python 3.9.13、NumPy 1.24.4、pandas 2.3.3，依赖工程现有模块。先完成两份底表再汇总。网页生成另需 Python Markdown 与 BeautifulSoup。

~~~powershell
$python = 'D:\Anaconda\python.exe'
$review = 'reviews/2026-12-13_5dc'
& $python "$review/units.py"
& $python "$review/jobs.py"
& $python "$review/replay.py"
& $python "$review/review.py"
& $python "$review/package_review.py"
~~~

- units.py 使用表列 GPU·h 和 W，检查量纲与原始输入映射，构造原站均分计划。只考察服务器容量，不改变项目数据，不标定 GPU 功率。
- jobs.py 以 S0/input.json 定义作业，对照各策略的 tasks.csv、execution.csv、dispatch.csv 及 slots.csv。开始阈值 10⁻⁹ MWh，P95 使用 NumPy 默认线性插值。容量为原模型的可分计算电量上限，链路按有向站点对逐小时检查，迁移电量按到达时刻和目的站重建。迁移审查不包含真实网络传输测量。六站只检查归档有功与相邻爬坡。
- replay.py 读取原始时序和 power_corrections.csv，调用项目同一交流潮流及碳流内核。按有功、最小和最大电压、最大负载率与原记录逐项比对，绝对误差容差 10⁻⁶。对未记录电压给定的时段先试默认值，再查项目给定值列表。用机组表的无功区间做额外判断，容差 10⁻⁴ Mvar。同一设备充、放功率均大于 10⁻⁶ MW 才记双向，设备时按站点与小时计。slot 从 0 开始。脚本中的 q1 表示平衡机无功，单位 Mvar。
- review.py 检查论文包 30 项 SHA-256 及四份出力审计映射。论文表 raw_summary.csv 对应审计原 summary.csv，论文表 summary.csv 对应 verified_summary.csv。重放发电成本和碳流，运行总成本用重算发电成本加归档非发电分项。候选、反馈和执行弃电取归档值，同时独立核对可用风光与执行出力。逐日值、统计和筛选均在原稿口径下计算，q_pass 另列平衡机条件。weather.csv 中 ef_t 为系统排放差，dc_t 为消费侧责任差，dc_green_matching_rate 是比例差，loo 为去掉该日的其余日期均差。所有时段长度均为 1 h。
- package_review.py 检查链接、角色与主要数字，生成 HTML、审查文件校验清单和同级 ZIP。相对路径需要保留工作区层次。归档仅供本地查阅，调度记录含会话标识，外发前请另行清理。

## 解释限制

使用归档解和原项目潮流内核，未以独立求解器验证最优性，未重新训练或重跑全套优化。未核对原始 GPU 传感器测量、初始时刻以前的爬坡或连续跨日调度。单位修正后的新弃电、排放、服务结果尚未知。数值一致表明归档值可追溯，不能消除输入量纲错误与建模假设对结论的影响。
