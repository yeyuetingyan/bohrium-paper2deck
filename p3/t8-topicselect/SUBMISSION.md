# SUBMISSION · 科研选题与创新性评估（t8-topicselect）

## 好任务

科研立项前需要同时回答：问题能否检验、别人做到哪一步、自己的增量在哪里、现有条件能否做成。常见 Agent 输出看似完整却把“检索不到”写成“尚无人研究”、把旧方法当创新、可行性只给一句“可行”；实际任务还可能携带一份资料库修复工单（别名合并、行政版本备注、检索问题、删除恢复、索引重建）。本作品先接工单，再把五要素问题定义、证据矩阵、材料边界内的创新覆盖、条件化可行性与冲突证据组织成可复核的结构化产物。

## 好作品

官方环境中一条零参数命令：

```bash
python /skills/weekly-skill/scripts/run_all.py
```

第一步读取 case.json/task.md 的 workorder，逐条生成 `workorder_completion`（`done/partial/not_done` + 证据回链）；若输入提供 `aliases.json`/`version_notes.json`/`queries.json`/删除日志，则执行本地别名合并、版本备注保留、检索回答（带来源定位）、恢复与 `index.json` 重建，空/损坏文件诚实 `partial`。随后自动读取 case.json/task.md/文献记录，输出 `result.json`（含 `研究产物`/`证据矩阵`/`不确定性`、`workorder_completion`、`corpus_digest`、`quality_scorecard`、`contract_fields`、`selection_basis`、`omissions`、`reproducible_basis`、case_id 与全部 output_contract 字段）、`corpus_digest.json`、`manifest.json`（六维每文件字段）、`verify_report.json`（独立 `verify_evaluation.py`，rc 0/1）、`answer.md`（默认，支持 `--answer-file`）、`evidence_matrix.json`、`evaluation_report.md`、`trace.jsonl` 及工单产物。关键约束：缺失要素/字段为 null 并列 missing；创新覆盖只限提供材料、不宣称全球新颖性；冲突证据单列；可行性逐项列前提与失败风险。

## 好效果

作者自检 54/54 与独立盲验覆盖：支持/相反证据、无关文献排除、缺失元数据、未覆盖创新陈述、缺失可行性前提、空输入、负向注入与变异检测；新增 9 文档工单夹具验证 2 条别名合并、2 条行政版本备注、2 个本地检索答案、1 个删除恢复与索引重建、空/损坏文件 partial 与负向删除 evidence/伪造锚点/伪造条目指名变红；复盲发现的中文 workorder-only 误判研究问题已修；六维 manifest、corpus digest、verify 独立复核及篡改 sha 失败、`--answer-file`、contract_fields、quality_scorecard 已加。**不写实测分数或与基础 Agent 对比数字**；平台对照与评分由组织方生成。可核验性体现在每条判断都有 evidence_locator/quote 与 source_file/sha256 回链，工单每条要求都有 status/evidence，缺失与冲突单列。

## 运行合同对齐

- 零参数默认 `/input`/`/app/work`/`/app/output`；兼容显式参数，异常不抛栈、诚实 partial/failed。
- `result.json` 镜像全部 `output_contract` 字段（null + `contract.unresolved`），含 `workorder_completion`、`sources`、`uncertainty`、`change_records`；纯文本标准库，无外部网络、无凭证。
