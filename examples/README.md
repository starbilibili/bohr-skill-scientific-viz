# 合成演练

在包根运行以下命令，默认自动清理临时输入和产物。

~~~sh
python3 -B examples/run_minimal_demo.py
python3 -B examples/run_minimal_demo.py --stdlib-only
python3 -B examples/run_minimal_demo.py --keep-out /tmp/viz-demo-out
~~~

`--keep-out DIR` 把全部产物保留到 DIR，并打印状态摘要与 3 张 SVG、报告、统计 CSV 的绝对路径；不带该参数时保持临时目录清理与 JSON stdout。

minimal_case_replay.json 只用于演示 plan、引句更新、解读和草稿。运行时从协议原句查找锚点。
cohort_biomarker_gb18030.csv 为 GB18030 与 UTF-8 兼容的 ASCII 子集，采用 CRLF。
timeseries_and_categories.csv 含 UTF-8 BOM、LF、逗号分隔；运行时同样支持 TSV 输入，静态包内不附带 TSV。
第一张表的负浓度触发隔离。第二张表比较时间趋势和类别汇总。

sample_outputs 为完整结构示意：`expected_viz_report_excerpt.md` 展示 6 节报告、交付快览、清洗/统计表、6 要素图注与被拒图型；`expected_result_example.json` 展示 charts、statistics、row_accounting、artifacts、uncertainty、change_records 字段骨架，与真实运行输出字段一一对应。两者均带 `_example_notice`，不是正式案例答案；SVG 是运行期产物，静态包没有预制图件。
