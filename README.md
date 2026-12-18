# Research data visualization audit

从包根运行，Python 3.9+。核心只需标准库，无网络安装步骤。

~~~sh
python3 -B examples/run_minimal_demo.py --keep-out /tmp/viz-demo-out
python3 -B scripts/self_check.py --stdlib-only
python3 -B scripts/self_check.py
~~~

`--keep-out DIR` 把图件与报告留在 DIR 并打印绝对路径；不带该参数时临时目录自动清理。

## 接入实际任务

按 SKILL.md 每个代码块独立设置 S、I、W、O，使用互不重叠的新工作目录和输出目录。输入保持只读。
无跨回合 shell 状态，每条命令自带 export 与 "$S/" 包内路径。

~~~sh
export S=/skills/weekly-skill I=/input W=/app/work O=/app/output
python3 -B "$S/scripts/viz_data_inventory.py" --work "$W" --input "$I" --case "$I/case.json" --output "$O"
python3 -B "$S/scripts/inspect_viz_materials.py" --work "$W" --list --limit 8 --max-chars 2400
python3 -B "$S/scripts/chart_spec_and_clean_planner.py" --work "$W" --plan "$W/clean_and_viz_plan.json"
python3 -B "$S/scripts/assumption_and_stats_engine.py" --work "$W"
python3 -B "$S/scripts/viz_code_and_integrity_auditor.py" --work "$W" --output "$O"
python3 -B "$S/scripts/viz_code_and_integrity_auditor.py" --work "$W" --rollback-verify
python3 -B "$S/scripts/viz_reconciler.py" --work "$W" --payload "$W/viz_reconcile_payload.json"
python3 -B "$S/scripts/contract_compiler.py" --work "$W" --case "$I/case.json" --output "$O" --append-missing-claims
python3 -B "$S/scripts/consistency_auditor.py" --work "$W" --case "$I/case.json" --output "$O"
~~~

**config/*.yaml 采用 JSON 子集写法，可用 json.loads 解析；修改后须重新锁定和计算。**
计划和对账字段见 schemas。方法、限制和图注见 resources。跨环境复核使用输出目录中的独立脚本。

~~~sh
python3 -B "$O/repro_viz.py" "$W/new_replay"
~~~

## 3 步替换成自己的输入数据

1. 把本案数据表、case.json、task.md、字典与协议放进只读输入目录 I。
2. 运行盘点生成 $W/plan_skeleton.json，按研究问题用小补丁写成 $W/clean_and_viz_plan.json。
3. 依次执行计算、出图、对账与签发；用 --keep-out 或输出目录查看图件与报告。

## 输出

|文件|用途|
|---|---|
|result.json|保留 case_id 和契约字段，未通过时保留候选结果|
|viz_report.md|交付快览、来源、清洗、方法、图注与限制|
|chart_selection_and_audit.csv|选型、否决理由与几何误差|
|statistical_summary_table.csv|分组统计、前提与比较|
|tool_trace.json|脱敏命令和阶段校验摘要|
|final_reply_brief.md|含关键数字的活简报，失败时以 gate_report.json 为准|

charts/ 有可编辑 SVG，cleaned_tables/ 与 row_changes.jsonl 保留行去向。stats_frozen.json 含图点、预测与残差。
repro_viz.py 内含私有数据快照及代码，在新目录复算并校验核心 SVG，不能公开传播。
--projection 接受 JSON 文件以补充额外契约字段。仅支持本地引用和常用 Schema 子集，不解析远程引用。
失败时查工作目录 *_errors.json、gate_report.json 和输入材料，最多修复两次。门禁失败退出 2，不删除已算成果。
同一批次按顺序执行。重跑新案例换空目录。不要在输入或包目录中写图件。

## 依赖与边界

可选 SciPy 做只读交叉检查，Matplotlib 3.6+ 供 PNG、PDF、附加 SVG。环境版本见 env_requirements.json。
PDF 可选 PyMuPDF、Poppler pdftotext、pypdf、pdfminer.six、pdfplumber。无外部库时只读未加密文字层，不含 OCR。
SQLite 数据库按只读快照查询，需完整提交已落盘数据库。工作簿只读已有值，不执行宏或重算公式。
运行时可盘点 CSV、TSV、JSON 行、HTML 表、Markdown 数据表和 XLSX；静态包只随附 CSV，不含 TSV。
minimal_case 的 cohort_biomarker_gb18030.csv 为 GB18030 兼容 ASCII、CRLF；timeseries_and_categories.csv 含 UTF-8 BOM、LF、逗号分隔。
无法识别的单位、无依据的填补、空样本与未满足的导出要求须显式报告。配色检查不能检验所有字形碰撞。
MIT 授权，统计与文档解析基于 Statistical Analysis Skill 和 Literature Watch 的 MIT 实现。更新以双模式自检和合成回归为准。
