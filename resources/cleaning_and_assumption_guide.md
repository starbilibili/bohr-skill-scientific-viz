# 从原表到样本

逐列核对 data_profile.json 的 scale、cardinality、缺失、边界、批次和单位候选。优先使用字典覆盖。
每表选择共同必需列，包含所有图的 x、y 和 pairing_col。其他字段仍保留值与标志。
每行写入带 _row、_status、列标志和序数索引的 CSV。统计只读取 KEEP。原始行见 row_changes.jsonl。
应满足 input_rows = kept + dedup_merged + missing_excluded + invalid_quarantined。
图内再过滤或仅取完整配对会使图中 n 小于保留行数。重复测量的 n_valid 是聚合后的观测数，另报每个条件的独立受试者数。

保留真实零，ND、低于检测限、空值或哨兵、非法值分别记录。Na 按化学符号保留，例外需数据字典的明确原句。
同键相同记录只计一次，冲突隔离。物理越界隔离。IQR 围栏只标记，另算排除后的敏感性，批次混杂时不能归因。
单位按 Decimal 28 位运算，单位列保留原始文本，结果单位以映射为准。温差不加偏移。浓度和计数不可为负。
序数写出 ordinal_levels。禁止把 Stage III 按字符串或任意浮点编码排序。

|design_type|默认路径|
|---|---|
|descriptive_only|不检验，误差线仍按定义计算|
|two_independent / k_independent|先做 Shapiro-Wilk 和中位数 Levene，按 0.05 阈值选 Student、Welch、ANOVA 或秩检验|
|paired_two / k_repeated|同一 pairing_col 内先求均值，只取完整配对。配对差 t、符号秩或 Friedman|
|regression|OLS，检查残差、秩亏与 R²，显示均值带|
|contingency|期望数、卡方或 2×2 Fisher，使用名义结局|

正态性未拒绝不能确认假设。全 ties 的 H=0、p=1 为退化保护。遇样本不足、秩亏或空筛选，说明不可估。
同 family 的主检验和事后比较共同校正，默认 all，图用 Holm，另存 BH。敏感性结果单列。
效应区间见各检验结果，部分为固定种子百分位 bootstrap。不能替代复杂抽样、混合效应或生存分析。
