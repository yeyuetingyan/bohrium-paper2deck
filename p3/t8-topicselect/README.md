# t8-topicselect（科研选题与创新性评估）

## 调用

官方 Skill 安装在 `/skills/weekly-skill` 时，一条零参数命令：

```bash
python /skills/weekly-skill/scripts/run_all.py
```

默认 `/input`、`/app/work`、`/app/output`；兼容 `--input/--work/--out` 与本地环境变量 `TOPICSELECT_INPUT/WORK/OUT`。

## 输入与输出

- 输入：`case.json`（research_question/question、topic、innovation_claims/claims、feasibility、resources、workorder、output_contract）、`task.md`、文献记录 JSON/JSONL/CSV（title/authors/year/venue/doi/abstract/method/data/evaluation/conclusion/stance/locator/quote 等）。
- 可选工单资料库输入：`aliases.json`、`version_notes.json`、`queries.json`、`deleted_log.json`/`recovery_*.json`、`metadata/`、`files/`。
- 输出：`result.json`（含 `workorder_completion`、`corpus_digest`、`quality_scorecard`、`contract_fields`）、`corpus_digest.json`、`manifest.json`（六维每文件字段）、`verify_report.json`、`answer.md`（默认，支持 `--answer-file`）、`evidence_matrix.json`、`evaluation_report.md`、`trace.jsonl`；有工单时另写 `workorder_audit.json`、`aliases.json`、`version_notes.json`、`metadata_audit.json`、`queries.json`、`recovery_log.json`、`index.json`、`search_index.json`、`workorder_operations.jsonl`、`recovered/`。

## 方法与适用条件

五步流程：先解析 `case.json`/`task.md` 的 workorder，逐条执行本地资料库修复（别名合并、行政版本备注保留、本地检索、恢复与索引重建）并写 `workorder_completion`（`done/partial/not_done` + evidence）；再盘点材料 → 五要素问题定义（缺项诚实）→ 证据矩阵与纳排 → 已有工作比较/创新覆盖（仅提供材料边界）→ 可行性前提与冲突证据汇总；最后生成 omissions/uncertainty 与可复算依据。适用于选题立项前的快速、可核验评估；不替代系统综述、实时检索或实验验证。

## 版本与依赖

`1.2-2026-12-30`，Python 3 标准库，无第三方依赖；脚本 `scripts/common.py`、`scripts/workorder.py`、`scripts/engine.py`、`scripts/run_all.py`、`scripts/verify_evaluation.py`；自检 `tests/selftest.py`（54 项，含 9 文档工单夹具与负向注入）。

## 最小示例

`examples/minimal/` 提供合成示例输入与说明（显式 example，不是正式案例结果）。
