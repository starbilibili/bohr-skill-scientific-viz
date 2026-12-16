# 选图与编码

先说明比较目标。组内分布用 boxplot_with_jitter，显示原始点、四分位框和中位线，无额外须线。均值精度用 grouped_mean_ci_dotplot。禁用掩盖分布的裸柱。
时间趋势用 line_trend_with_error_band，横坐标按实际间隔布点，可用数字、day_7 或 ISO 日期。不连接无序类别。

|问题|编码|限制|
|---|---|---|
|总量排名|horizontal_sorted_bar，从零起|aggregate 仅 sum 或 count。top_k 保留前 K，末条 Other 为其余合计|
|成分|stacked_proportion_bar，x 为组、y 为名义类别|按组内记录数算百分比，最多八类，按编号辨色，不按角度比较|
|线性关联|scatter_regression_with_ci_and_residuals|一个连续 x。带为均值置信区间，残差图共用 x 尺度。原尺度拟合，对数坐标仅变换显示|
|多组分布|faceted_small_multiples|共享量程，每行至多三面板。增大 height_mm 或改双栏|

每个图写 rejected_charts，包括被拒的 chart_type 和与数据有关的 reason。
单位差异大时拆图。禁用无说明双轴、面积和透视效果。log10、log2、ln 需要正值，跨零区间退线性。
颜色取 config/chart_encoding_and_journal_specs.yaml。Okabe-Ito、Viridis、Cividis、Tol 可覆盖。
线性 sRGB 模拟三类完全色觉缺陷，按 D65 的 Lab 欧氏距离和原灰度 L* 差比较。
默认预警阈值为 10 和 12，属本地经验值。若未开启 redundant_encoding 则拦截。
可用类别位置、文字和堆叠编号复核。模拟无法替代按栏宽试印。
