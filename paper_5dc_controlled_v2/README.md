# 五站对照实验与交流校核

[中文稿](manuscript_zh.md) · [英文摘要](abstract_en.md)

实验入口为 [新版实验目录](../results/controlled_5dc_v2)。完成全量求解、审计、出力复核和统计后，在项目根目录运行 `python -m v70_lcc_v4.publish_rectified`。本次实验协议 SHA-256 为 9f83eed09b0e479852bcc6da368b3c1a1bbca8645a86f471cae36705d7fbc4f9。

表格中 group、case、treatment 唯一定位方案，slot 从 0 开始。[原始记录](tables/raw_summary.csv) 和 [校核结果](tables/summary.csv) 保留全部状态。若出力恢复失败，原数值仅供诊断。分析以 eligible 为真且双方都有完整轨迹为准。具体缺失原因见 [资格表](tables/eligibility.csv) 和 [逐时复核](tables/power_hourly.csv)。AC 恢复失败的出力属于未通过的候选，禁止作为已交付结果引用。

图 1、3 使用 [固定基准对照](tables/policy_pairs.csv)，图 2 使用 [气象日逐日对照](tables/weather_days.csv)，图 4 使用 [日前限额扫描](tables/frontier.csv)。[逐项作业电量](tables/gpu_energy.csv)、[原尺度和各倍率核查](tables/capacity_inputs.csv)、[服务与用电分解](tables/job_service.csv)、[按策略筛选](tables/service_by_policy.csv)、[统计区间](tables/weather_statistics.csv) 支持独立核对。首次达到 10% 的等待从作业到达算至累计执行跨过 10% 的那个小时的起点。双向充放电按站点设备时计，阈值 10⁻⁶ MW。所有图另存同名 PDF。

policy_pairs.csv 中各效应列均为 after 减 before，match 是比例差。weather_statistics.csv 的 base_spill 和 policy_spill 是各自绝对量。其他表若采用避免弃电贡献，则正号代表减弃电。表格空白不表示零。无基准、未求解与未过校核应分别计数。
