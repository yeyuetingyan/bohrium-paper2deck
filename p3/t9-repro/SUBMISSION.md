# SUBMISSION · 论文复现与方法验证（t9-repro）

## 好任务

论文复现常坏在“找不齐、跑不对、对不上、讲不清”：代码/数据/参数来源缺失被默默跳过，环境随手设置，指标差异没有事前容差，超差也说不清原因；实际任务还可能携带一份资料库修复工单（别名合并、行政版本备注、检索问题、删除恢复、索引重建）。本作品先接工单，再面向“参数/代码/指标验算与差异归因”子场景，将材料定位、环境快照、参数复原、实际运行、容差比较与归因分级做成可复核的 Skill。

## 好作品

官方环境中一条零参数命令：

```bash
python /skills/weekly-skill/scripts/run_all.py
```

第一步读取 case.json/task.md 的 workorder，逐条生成 `workorder_completion`（`done/partial/not_done` + 证据回链）；若输入提供 `aliases.json`/`version_notes.json`/`queries.json`/删除日志，则执行本地别名合并、版本备注保留、检索回答（带来源定位）、恢复与 `index.json` 重建，空/损坏文件诚实 `partial`。随后自动读取 case.json/task.md 与输入中的候选代码、数据、论文/README 文本；在临时副本目录实际执行候选方法，输出 `result.json`（`阅读/解析结果`、`证据与边界`、`运行状态`、`workorder_completion`、`corpus_digest`、`quality_scorecard`、`contract_fields`、`comparison_table`、`attribution`、`reproduction_conclusion`、`selection_basis`、`omissions`、`reproducible_basis` 及全部 output_contract 字段）、`corpus_digest.json`、`manifest.json`（六维每文件字段）、`verify_report.json`（独立 `reproduce_all.py`，rc 0/1）、`answer.md`（默认，支持 `--answer-file`）、`comparison.json`、`comparison.csv`、`reproduction_report.md`、`trace.jsonl` 及工单产物。关键约束：expected/容差按材料，缺失保持 null 并标假设；不接受事后放宽容差；参数冲突、运行失败、缺失观测与未覆盖来源均如实记录。

## 好效果

作者自检 60/60 与独立盲验覆盖：候选在容差内/超差/运行失败（missing_observation）、参数论文/代码冲突、数据均值/极值实际复算、环境快照、空输入 insufficient_materials、负向注入与变异检测；新增 9 文档工单夹具验证 2 条别名合并、2 条行政版本备注、2 个本地检索答案、1 个删除恢复与索引重建、空/损坏文件 partial，并在同一夹具上仍实际执行候选得到 reproducible；复盲发现的 metadata 污染已修；六维 manifest、corpus digest、verify 独立复核及篡改 sha 失败、`--answer-file`、contract_fields、quality_scorecard 已加。**不写实测分数或与基础 Agent 对比数字**；结论限于提供的材料与环境，可逐行按 comparison/attribution 与工单 evidence 复核。

## 运行合同对齐

- 零参数默认 `/input`/`/app/work`/`/app/output`，兼容显式参数；异常不抛栈、诚实 partial/failed。
- 纯文本标准库，无网络、无凭证；原输入不修改（候选在临时副本中运行；工单恢复文件写入输出目录）。
