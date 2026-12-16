# Research data visualization audit

从包根运行，Python 3.9+。核心只需标准库，无网络安装步骤。

~~~sh
python3 -B examples/run_minimal_demo.py
python3 -B scripts/self_check.py --stdlib-only
python3 -B scripts/self_check.py
~~~

## 接入实际任务

按 SKILL.md 的 run 函数设置 S、I、W、O，使用互不重叠的新工作目录和输出目录。输入保持只读。
先盘点，再查字段，参照 examples/minimal_case_replay.json 的结构另写本案计划。
下面的命令接续 SKILL.md 中的 shell 环境。先确认计划和对账对象来自本案。

~~~sh
run viz_data_inventory --input "$I" --case "$I/case.json" --output "$O"
run inspect_viz_materials --list
run chart_spec_and_clean_planner --plan "$W/clean_and_viz_plan.json"
run assumption_and_stats_engine
run viz_code_and_integrity_auditor --output "$O"
run viz_code_and_integrity_auditor --rollback-verify
run viz_reconciler --payload "$W/viz_reconcile_payload.json"
run contract_compiler --case "$I/case.json" --output "$O" --append-missing-claims
run consistency_auditor --case "$I/case.json" --output "$O"
~~~

tool_runner.py --work "$W" wc 文件名 仅允许读取快照，日志保存在工作目录。
计划和对账字段见 schemas。两个 YAML 配置采用 JSON 子集，修改后须重新锁定和计算。
方法、限制和图注见 resources。跨环境复核使用输出目录中的独立脚本。

~~~sh
python3 -B "$O/repro_viz.py" "$W/new_replay"
~~~

## 输出

|文件|用途|
|---|---|
|result.json|保留 case_id 和契约字段，未通过时保留候选结果|
|viz_report.md|来源、方法、真实图件链接与图注|
|chart_selection_and_audit.csv|选型、否决理由与几何误差|
|statistical_summary_table.csv|分组统计、前提与比较|
|tool_trace.json|脱敏命令和阶段校验摘要|
|final_reply_brief.md|回复要点，失败时以 gate_report.json 为准|

charts/ 有可编辑 SVG，cleaned_tables/ 与 row_changes.jsonl 保留行去向。stats_frozen.json 含图点、预测与残差。
repro_viz.py 内含私有数据快照及代码，在新目录复算并校验核心 SVG，不能公开传播。
--projection 接受 JSON 文件以补充额外契约字段。仅支持本地引用和常用 Schema 子集，不解析远程引用。
失败时查工作目录 *_errors.json、gate_report.json 和输入材料，最多修复两次。门禁失败退出 2，不删除已算成果。
同一批次按顺序执行。重跑新案例换空目录。不要在输入或包目录中写图件。

## 依赖与边界

可选 SciPy 做只读交叉检查，Matplotlib 3.6+ 供 PNG、PDF、附加 SVG。环境版本见 env_requirements.json。
PDF 可选 PyMuPDF、Poppler pdftotext、pypdf、pdfminer.six、pdfplumber。无外部库时只读未加密文字层，不含 OCR。
SQLite 数据库按只读快照查询，需完整提交已落盘数据库。工作簿只读已有值，不执行宏或重算公式。
CSV、TSV、JSON 行、HTML 表、Markdown 数据表和 XLSX 均可盘点。宽表每图指定一个响应，复杂连接和宽转长需另行记录。
无法识别的单位、无依据的填补、空样本与未满足的导出要求须显式报告。配色检查不能检验所有字形碰撞。
MIT 授权，统计与文档解析基于 Statistical Analysis Skill 和 Literature Watch 的 MIT 实现。更新以双模式自检和合成回归为准。
