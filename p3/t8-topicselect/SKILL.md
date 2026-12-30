---
name: topicselect
description: Evaluate research topic selection and innovation, and execute the input workorder first: parse task.md/case.json requirements and complete local library repair (aliases, administrative version notes, local queries, recovery/index) before the five-element problem definition, evidence matrix, prior-work comparison, material-bounded novelty coverage, feasibility conditions and conflict evidence. Use when /input provides a research question, proposal claims and literature records, optionally with a workorder and library-repair files.
---

# 科研选题与创新性评估

在官方环境中执行（无需先读任何文件）：

```bash
python /skills/weekly-skill/scripts/run_all.py
```

**运行顺序：先读 `/input/task.md` 与 `/input/case.json` 的工单，逐条解析并回链证据，再完成选题评估。** 结果写入 `/app/output/result.json`（含 `corpus_digest`、`quality_scorecard`、`contract_fields`、`workorder_completion`）、`corpus_digest.json`、`manifest.json`（六维每文件字段）、`verify_report.json`、`answer.md`（默认，支持 `--answer-file`）、`evidence_matrix.json`、`evaluation_report.md`、`trace.jsonl`；有工单/资料库时另写 `workorder_audit.json`、`aliases.json`、`version_notes.json`、`queries.json`、`recovery_log.json`、`index.json` 等工单产物。返回码 0 = 已产出（含诚实的 `partial`）；只有什么也写不出来才非 0。

独立复核：`scripts/verify_evaluation.py --input /input --out /app/output` 重算 manifest/证据哈希、corpus digest、contract_fields 与工单锚点，写 `verify_report.json`（rc 0/1），与 selftest 分开。

## 适用条件

- 输入为 `/input/case.json`（研究问题/创新陈述/可行性材料/可选 workorder）、`task.md` 与文献记录（JSON/JSONL/CSV/TSV）；可选 `environment/resources.yaml`。
- 可选工单资料库：`aliases.json`、`version_notes.json`、`queries.json`、删除日志、`metadata/` 与 `files/`；当这些输入存在时，先按工单完成别名合并、行政版本备注保留、本地检索、恢复与索引重建，再把状态/证据写入 `workorder_completion`。
- 适合“研究问题定义、已有工作比较、创新点识别、可行性判断、证据回链与冲突证据”的选题评估；不要求覆盖整个领域，不做实时数据库检索。

## 工单与字段约定

- 工单来源：优先 `case.json` 的 `workorder`/`workorder_items`，否则解析 `task.md` 中 “Workorder/工单/Requirements” 小节的编号条目；每条抽取 `id/requirement/verb/object/capabilities/source_locator`。
- `result.json` 顶层固定含 `workorder_completion`：每条 `{id, requirement, verb, object, status, evidence, uncertainty, capability_checks}`；`status` 只用 `done` / `partial` / `not_done`；`evidence` 回链到具体文件/序号；做不了写 `not_done` + 原因，不伪造。
- `result.json` 顶层含 `case_id`、`status`、`summary`、`研究产物`、`证据矩阵`、`不确定性`、`selection_basis`、`omissions`、`reproducible_basis`、`sources`、`uncertainty`、`change_records`，并镜像全部 `output_contract` 字段（缺失值 null + `contract.unresolved`，不补造）。
- `研究产物`：`问题定义`（object/variables/baseline/expected_conclusion/falsifiable_conditions，缺项保持 null/空并列入 missing_elements）、`已有工作比较`（task/method/data/evaluation/conclusion 矩阵、closest_works、不可比原因）、`创新点识别`（逐条 claim 与提供材料比对，`covered_in_provided_materials`/`not_found_in_provided_materials`，不宣称全球新颖性）、`可行性判断`（数据/算力/实验/时间/人员前提逐项 provided 或 missing + failure_risks + 条件结论）、`研究空白`、`综合结论`。
- `证据矩阵`：每条文献含 source_file/sha256、evidence_locator/quote、纳排理由、缺失字段；冲突证据单列 `stance=contradicts/mixed`，不静默删除。
- `不确定性`：冲突证据、偏倚、空白、无法确定项、limitations、failures、missing_fields。
- `omissions` 覆盖空窗口/无结果/来源未覆盖/权限失败/接口失败；`selection_basis` 每个候选有 relevance_reason/filter_reason/rank/score/included；`reproducible_basis` 含检索问题、纳排标准、评分公式与输入哈希。

## 异常处理

- 单文件读取/解析失败不终止全流程：写入 `不确定性.failures` 与 `omissions`，状态诚实写 `partial`，仍输出其余材料结果。
- 文献记录缺失字段（作者/年份/DOI/方法/数据等）保留 null 并列入 missing_fields；不补造文献或页码。
- 工单要求做不了（无 aliases/version_notes/queries/删除日志或没有可恢复内容）：对应条目写 `not_done/partial` + 原因；空/损坏文件在工单质量检查中标注并保持 `status=partial`，不补造内容。
- 研究问题要素缺失、无文献记录或没有显式创新陈述时输出明确边界与 `insufficient_claims`/空值，不把“未提供”写成“尚无人研究”。
- 顶层异常由 `run_all.py` 捕获，不抛栈；仍尽量写 `result.json` 与空的 `workorder_completion`。

## 边界

- 仅使用 `/input` 提供的材料；未做实时数据库/全文检索，不声称全球完整性、全球新颖性或已完成实验。
- 可行性结论是条件性的材料核对结果，缺失前提一律标为风险；创新覆盖判断是词项/陈述级比对，需结合领域专家复核。
- 事实、推断与假设在 `source`/`missing_fields`/`boundary` 中区分，不越过证据范围扩展结论。
- 工单产物仅基于本地输入和实际恢复/检索结果；不联网、不编造别名目标、版本备注、检索命中或删除日志内容。

## 最小示例

见 `examples/minimal/`（显式示例数据，不是正式案例或固定答案）。工单能力由 `tests/selftest.py` 在临时目录生成的同型 9 文档夹具（4 条要求）验证。
