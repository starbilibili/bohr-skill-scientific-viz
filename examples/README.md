# 合成演练

在包根运行以下命令，脚本自动清理临时输入和产物。

~~~sh
python3 -B examples/run_minimal_demo.py
python3 -B examples/run_minimal_demo.py --stdlib-only
~~~

minimal_case_replay.json 只用于演示 plan、引句更新、解读和草稿。运行时从协议原句查找锚点。
CSV 为 GB18030 与 UTF-8 兼容的 ASCII 子集，采用 CRLF。TSV 含 UTF-8 BOM。
第一张表的负浓度触发隔离。第二张表比较时间趋势和类别汇总。
sample_outputs 只示意字段和图注。没有正式案例或预制图件。
