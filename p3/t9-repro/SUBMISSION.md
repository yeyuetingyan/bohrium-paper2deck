# SUBMISSION · 论文复现与方法验证（t9-repro）

## 好任务

论文复现常坏在“找不齐、跑不对、对不上、讲不清”：代码/数据/参数来源缺失被默默跳过，环境随手设置，指标差异没有事前容差，超差也说不清原因。本作品面向“参数/代码/指标验算与差异归因”子场景，将材料定位、环境快照、参数复原、实际运行、容差比较与归因分级做成可复核的 Skill。

## 好作品

官方环境中一条零参数命令：

```bash
python /skills/weekly-skill/scripts/run_all.py
```

自动读取 case.json/task.md 与输入中的候选代码、数据、论文/README 文本；在临时副本目录实际执行候选方法，输出 `result.json`（`阅读/解析结果`、`证据与边界`、`运行状态`、`comparison_table`、`attribution`、`reproduction_conclusion`、`selection_basis`、`omissions`、`reproducible_basis` 及全部 output_contract 字段）、`comparison.json`、`comparison.csv`、`reproduction_report.md`、`trace.jsonl`。关键约束：expected/容差按材料，缺失保持 null 并标假设；不接受事后放宽容差；参数冲突、运行失败、缺失观测与未覆盖来源均如实记录。

## 好效果

作者自检与独立盲验覆盖：两个候选一个在容差内、一个超差、一个运行失败（missing_observation）、参数论文/代码冲突、数据均值/极值实际复算、环境快照、空输入 insufficient_materials、负向注入与变异检测。**不写实测分数或与基础 Agent 对比数字**；结论限于提供的材料与环境，可逐行按 comparison/attribution 复核。

## 运行合同对齐

- 零参数默认 `/input`/`/app/work`/`/app/output`，兼容显式参数；异常不抛栈、诚实 partial/failed。
- 纯文本标准库，无网络、无凭证；原输入不修改（候选在临时副本中运行）。
