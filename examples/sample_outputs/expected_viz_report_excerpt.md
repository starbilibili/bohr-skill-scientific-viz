{"_example_notice": "ILLUSTRATIVE_SYNTHETIC_EXAMPLE_ONLY"}

# Scientific visualization audit — 示意节选（字段与真实运行一一对应，非正式案例结果）

## 交付物快览

| 项目 | 值 |
|---|---|
| 图件数 | 3 |
| 保留行数 | 65 |
| 门禁状态 | complete (8 gates) |
| 最大几何误差 | 2.84e-14 |

## 1. Sources

- A02_2243412 cohort_biomarker_gb18030.csv (data_table)；A05_eeba7de timeseries_and_categories.csv (data_table)。真实报告逐资产列出 relpath、role 与 sha256。

## 2. Cleaning

| table_id | input_rows | kept | missing_excluded | invalid_quarantined | dedup_merged |
|---|---|---|---|---|---|
| T01 | 21 | 15 | 4 | 1 | 1 |
| T02 | 50 | 50 | 0 | 0 | 0 |

## 3. Assumptions and methods

| chart_id | design_type | method | n_valid | p_adj |
|---|---|---|---|---|
| F1 | k_independent | one_way_anova | 15 | 0.000610633 |
| F2 | descriptive_only | descriptive_only | 50 | None |
| F3 | descriptive_only | descriptive_only | 50 | None |

## 4. Figures

F1 · Stage distribution — value (mg/L) by stage (1). individual dots, median, quartiles. Scales linear/linear. median / IQR. n=15; Stage I: n=5; Stage II: n=5; Stage III: n=5. one_way_anova, Holm p_adj=0.000610633. Dots show individual measurements. Association only. 85 mm, 300 dpi target.

F2 · Daily response — response (mV) by day (d). connected estimates and interval band. Scales linear/linear. mean / SE. n=50; day_0: n=10; day_14: n=10; day_21: n=10; day_28: n=10; day_7: n=10. descriptive_only, no inference. The band depicts uncertainty of the mean. Association only. 85 mm, 300 dpi target.

F3 · Category totals — response (mV) by category (1). length from zero, sum. Scales linear/linear. n=50; G1: n=5; G2–G10 每组同为 n=5. descriptive_only, no inference. Other pools remaining categories. Association only. 85 mm, 300 dpi target.

被拒图型：F1 bar_chart（每组观测少，应展示离散度）；F2 grouped_bar（连续时间需要间距）；F3 pie_chart（10 类角度比较困难）。SVG 为运行期产物，静态包不含图件。

## 5. Interpretation
[C1] The observed trend cannot prove causality. (F2)

## 6. Limits and replay
- Observational comparison only. F2:nonzero_baseline_possible. Associations cannot establish causation. Check sampling independence and source units.
- 复算命令：python3 -B repro_viz.py new_directory（私有环境运行，报告末尾附 Core 指纹供核对）。
