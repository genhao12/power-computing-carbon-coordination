# 5-DC 数值速查（全部由 `results/paper_5dc/` 现算，勿手改）

本文件由 `v70_lcc_v4/assemble_paper_5dc.py` 生成；任何数字改动都应重跑该脚本而不是直接编辑。

## 1. 算例口径

| 项目 | 值 |
|---|---|
| 网架 | IEEE 14（同 exp1_main），5 座数据中心 |
| 站点 | DC-NW@Bus3、DC-N@Bus4、DC-C@Bus9、DC-S@Bus13、DC-E@Bus14 |
| 交互式负荷 | 150 MWh/day（25+35+30+30+30） |
| 批任务 | 30（5×6） |
| 服务器上限 | 6,400（1200+1400+1400+1200+1200） |
| EES / ISAC | 19 MW / 76 MWh；9.5 MW / 57 MWh |
| 碳价 / 碳口径 | λ_c = 150 CNY/t，system_plus_dc |
| 求解器 | MIPGap = 1e-3，threads = 1，heat.enabled = false |

## 2. 常规日（base）M0–M4

| Mode | Curtailment MWh | Emissions t | DC carbon t | Green % | Cost CNY | Completion % | SLA | AC-insecure |
|---|---|---|---|---|---|---|---|---|
| M0_benchmark | 49.55 | 3291.0 | 404.8 | 43.65 | 152273 | 100.00 | met | 0 |
| M1_fixed_task | 27.19 | 1185.1 | 140.5 | 42.77 | 222544 | 100.00 | met | 0 |
| M2_no_carbon | 2.55 | 3294.8 | 396.8 | 46.92 | 150600 | 100.00 | met | 0 |
| M3_no_ac_fb | 30.33 | 1164.7 | 112.1 | 44.02 | 200157 | 95.84 | unmet | 0 |
| M4_linked | 26.35 | 1130.9 | 117.2 | 43.46 | 203869 | 100.00 | met | 0 |

## 3. 拥堵日（stress）M1/M3/M4

| Mode | Curtailment MWh | Emissions t | DC carbon t | Green % | Cost CNY | Completion % | SLA | AC-insecure |
|---|---|---|---|---|---|---|---|---|
| M1_fixed_task | 24.07 | 1186.1 | 139.4 | 42.80 | 213043 | 100.00 | met | 0 |
| M3_no_ac_fb | 33.94 | 1287.8 | 150.2 | 41.29 | 195174 | 96.59 | unmet | 0 |
| M4_linked | 23.34 | 1193.8 | 139.8 | 41.75 | 197074 | 100.00 | met | 0 |

## 4. 四维敏感性（exp2_5dc_sensitivity，105 运行）

- 南部走廊容量 ×1.0 → ×0.6：弃电 26.35 → 30.73 MWh，排放 1130.9 → 1328.1 t（+17.4%），完成率 100.00% → 100.00%，AC 越限均为 0/0。
- 碳价 0 → 300 CNY/t：排放 3294.8 → 1132.2 t，DC 碳责任 396.76 → 108.52 t，0 元档等价于关闭碳信号。
- 风光渗透率 20% → 80%：弃电 20.74 → 324.53 MWh，排放 1747.3 → 649.9 t，绿电匹配 17.64% → 65.79%。
- 延迟 × 可迁移比例（M4 排放）：最优 1122.7 t（delay_migratable_maxdelay=8h_migratable=50pct），最差 1170.1 t（delay_migratable_maxdelay=2h_migratable=0pct）。
- 0 h / 1 h 零时延窗探针：delay=0 h feasible=False、delay=1 h feasible=False（`status=NO_SOLUTION_4`），因此扫描覆盖 2–8 h。

## 5. 50 日 ERA5 风险场景（exp3_5dc_risk_50d，200 运行）

| Mode | Cost mean | Cost CVaR95 | Emissions mean | Emissions CVaR95 | Curtailment mean | DC carbon mean | SLA days | AC days |
|---|---|---|---|---|---|---|---|---|
| M1_fixed_task | 235267 | 270803 | 1532.4 | 1903.2 | 98.47 | 71.50 | 50/50 | 0 |
| M2_no_carbon | 175545 | 205850 | 4611.9 | 5315.7 | 6.42 | 253.32 | 50/50 | 0 |
| M4_linked | 234820 | 269130 | 1530.6 | 1899.6 | 98.28 | 64.57 | 50/50 | 0 |
| M5_risk_aware | 233715 | 268934 | 1528.6 | 1899.7 | 97.66 | 63.66 | 50/50 | 0 |

## 6. IEEE 39 节点 6-DC 扩展性（exp4_ieee39，只读复制）

### IEEE39-base

| Mode | Curtailment MWh | Emissions t | DC carbon t | Green % | Cost CNY | Completion % | SLA | AC-insecure |
|---|---|---|---|---|---|---|---|---|
| M1_fixed_task | 2.92 | 31997.8 | 1836.5 | 26.67 | 3942010 | 100.00 | met | 0 |
| M3_no_ac_fb | 41.86 | 33203.7 | 1751.4 | 25.78 | 3822391 | 98.33 | unmet | 0 |
| M4_linked | 4.91 | 31754.4 | 1605.2 | 26.79 | 3881789 | 100.00 | met | 0 |

### IEEE39-stress

| Mode | Curtailment MWh | Emissions t | DC carbon t | Green % | Cost CNY | Completion % | SLA | AC-insecure |
|---|---|---|---|---|---|---|---|---|
| M1_fixed_task | 2403.61 | 36842.9 | 2237.9 | 23.56 | 4010689 | 95.94 | unmet | 0 |
| M3_no_ac_fb | 13184.57 | 49031.9 | 2121.0 | 14.38 | 4560401 | 74.20 | unmet | 0 |
| M4_linked | 2550.66 | 36917.8 | 2039.7 | 23.48 | 3966878 | 97.86 | unmet | 0 |

## 7. 图与表索引

| 编号 | 文件 | 内容 |
|---|---|---|
| Fig.1 | `figures/fig1_ieee14_5dc_regular.*` | 常规日 M1 vs M4：DC 负荷/风光、逐时弃电、跨站迁移、绿电匹配 |
| Fig.2 | `figures/fig2_ieee14_5dc_congested.*` | 拥堵日 M3 vs M4：支路负载率、回退削减、累计完成率、5 站点完成率 |
| Fig.3 | `figures/fig3_5dc_sensitivity.*` | 四维敏感性 2×2 |
| Fig.4 | `figures/fig4_5dc_risk_50d.*` | 50 日箱线图 + CVaR95 |
| Fig.5 | `figures/fig5_ieee39.*` | IEEE39 6-DC 扩展性 |
| Fig.6 | `figures/fig6_5dc_spatiotemporal_dispatch.*` | 5 站点时空调度（电力平衡 + M1/M4 算力） |
| Fig.7 | `figures/fig7_5dc_nodal_carbon_migration.*` | 节点碳强度、5 站碳责任、迁移流向 |
| Table 1 | `tables/table1.*` | 5-DC base+stress M0–M4 指标与消融 |
| Table 2 | `tables/table2.*` | 5-DC 50 日统计 |
| Table 3 | `tables/table3.*` | IEEE14 5-DC vs IEEE39 6-DC |

