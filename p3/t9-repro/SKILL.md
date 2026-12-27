---
name: repro
description: Verify reproduction of computational papers: locate materials, snapshot the actual environment, align parameters/expected metrics, execute candidate methods, compare within pre-declared tolerance and attribute differences. Use when /input provides candidate code/data/paper claims for parameter/code/metric verification.
---

# 论文复现与方法验证

在官方环境中执行（无需先读任何文件）：

```bash
python /skills/weekly-skill/scripts/run_all.py
```

结果写入 `/app/output/result.json`、`comparison.json`、`comparison.csv`、`reproduction_report.md`、`trace.jsonl`；返回码 0 = 已产出（含诚实的 `partial`）；只有什么也写不出来才非 0。

## 适用条件

- 输入为 `/input/case.json`（候选 methods/candidates、expected/paper metrics、parameters、tolerance、可选 paper_environment/data_sha256）、`task.md`、`environment/resources.yaml`，以及候选 `.py` 代码、数据 CSV/JSON/JSONL/TSV、论文/README/日志文本。
- 聚焦“参数/代码/指标验算与差异归因”子场景：实际运行输入中的候选方法，核对来源、环境与事前容差；不声称未提供原始仓库/原始数据/全量实验的复现。

## 判定与字段约定

- `result.json` 含 `case_id`、`status`、`summary`、题面三块 `阅读/解析结果`（参数表/冲突、expected metrics 及来源）、`证据与边界`（来源与 sha256、定位、缺失/未报告项、不确定性）、`运行状态`（status、reproduction_grade、候选运行），以及 `reproduction_checklist`、`environment_snapshot`、`parameter_table`、`data_summary`、`run_log`、`comparison_table`、`attribution`、`differences`、`reproduction_conclusion`、`selection_basis`、`omissions`、`reproducible_basis`、`sources`、`uncertainty`、`change_records`，并镜像全部 `output_contract` 字段。
- expected metrics：仅取 case.json 的 expected/paper/reported/reference/target metrics 或论文文本中带来源定位的指标行；缺失不补造。
- 容差：取自 case.json 的 `tolerance`/`tolerances`/`atol`/`rtol`/`abs_tol`/`rel_tol`；未给出时按 0.0 并记录假设，绝不事后放宽。
- 指标比较：`within_tolerance` / `outside_tolerance` / `missing_observation` / `missing_expected`；逐行保留 expected、observed、abs/rel diff、tolerance 与来源定位。
- 差异归因：按运行失败（实现/环境错误）、环境快照差异、参数冲突、数据版本差异、阈值超差/材料不足归因，证据写入 `attribution` 与 `differences`。
- 复现分级：`reproducible` / `partially_reproducible` / `not_reproducible` / `insufficient_materials`，附理由与指标计数；`within_tolerance` 仅当全部比较行在容差内。

## 异常处理

- 候选代码在临时副本目录实际运行（超时 25s/候选），捕获 rc/stdout/stderr 与指标文件；失败不抛栈，记入 `run_log`/`differences`/`uncertainty`，其余候选继续。
- 未产生指标 → `missing_observation`；无 expected metrics → `missing_expected`；无候选或无 expected → `insufficient_materials` 与 `status=partial`。
- 输入读取/解析失败写入 `证据与边界.failures` 与 `omissions`；顶层异常由 `run_all.py` 捕获并尽量写出诚实结果。
- 缺失原始仓库/数据/全文时明确列为未覆盖/缺失，不伪造材料或结果。

## 边界

- 仅验证 `/input` 提供的代码、数据与声明；不访问外部网络/原作者仓库，不代表原作者全量实验复现。
- 环境快照是当前机器实际值，不伪造 GPU/依赖/驱动；环境与论文声明差异如实记录。
- 数据摘要（均值/极值/std）是对输入数据的实际复算，仅用于核对，不替代论文全部指标。

## 最小示例

见 `examples/minimal/`（显式示例，不是正式案例或固定答案）。
