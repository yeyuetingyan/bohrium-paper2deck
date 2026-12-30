# t9-repro（论文复现与方法验证）

## 调用

官方 Skill 安装在 `/skills/weekly-skill` 时，一条零参数命令：

```bash
python /skills/weekly-skill/scripts/run_all.py
```

默认 `/input`、`/app/work`、`/app/output`；兼容 `--input/--work/--out` 与本地环境变量 `REPRO_INPUT/WORK/OUT`。

## 输入

`case.json`：`methods/candidates`（name、script/code_path、args、timeout、expected_metrics）、`expected_metrics/paper_metrics`、`parameters`、`tolerance/tolerances/atol/rtol`、可选 `paper_environment`/`data_sha256`/`workorder`；`task.md`；候选 `.py`、数据 CSV/JSON/JSONL/TSV、论文/README/日志文本；可选 `environment/resources.yaml`。可选工单资料库：`aliases.json`、`version_notes.json`、`queries.json`、删除日志、`metadata/`、`files/`。

## 输出

`result.json`（题面 `阅读/解析结果`、`证据与边界`、`运行状态` + 比较/归因/分级/`workorder_completion`/`corpus_digest`/`quality_scorecard`/`contract_fields`/`selection_basis`/`omissions`/`reproducible_basis`）、`corpus_digest.json`、`manifest.json`（六维每文件字段）、`verify_report.json`、`answer.md`（默认，支持 `--answer-file`）、`comparison.json`、`comparison.csv`、`reproduction_report.md`、`trace.jsonl`；有工单时另写 `workorder_audit.json`、`aliases.json`、`version_notes.json`、`metadata_audit.json`、`queries.json`、`recovery_log.json`、`index.json`、`search_index.json`、`workorder_operations.jsonl`、`recovered/`。

## 方法与条件

0. **先接工单**：解析 `case.json`/`task.md` 的 workorder；若输入提供别名/版本备注/检索问题/删除日志，执行本地别名合并、备注保留、检索（带来源定位）、恢复与索引重建，并把每条要求写进 `workorder_completion`（`done/partial/not_done` + evidence）；空/损坏文件诚实 partial。
1. 盘点输入并记录 source_file + sha256。
2. 解析论文/文本/代码默认参数（带行号），检测参数冲突；抽取带来源的 expected metrics。
3. 记录当前 Python/平台/包版本环境快照；对输入数值数据复算 n/mean/min/max/std。
4. 在临时副本目录实际执行每个候选方法（超时保护），解析 stdout/指标 JSON。
5. 按事前容差逐指标比较，对超差/缺失/运行失败归因，输出 `reproducible`/`partially_reproducible`/`not_reproducible`/`insufficient_materials` 与诚实限制。

适用条件：输入提供候选代码/数据/指标声明；不访问外部网络、未提供仓库/数据不补造。

## 版本与依赖

`1.2-2026-12-30`，Python 3 标准库，无第三方依赖；脚本 `scripts/common.py`、`scripts/workorder.py`、`scripts/engine.py`、`scripts/run_all.py`、`scripts/reproduce_all.py`；自检 `tests/selftest.py`（60 项，含 9 文档工单夹具与负向注入）。

## 最小示例

见 `examples/minimal/`（合成示例，显式 example）。
