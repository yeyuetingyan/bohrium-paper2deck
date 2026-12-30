# SUBMISSION · 文献与资料自动分类（t7-docclass）

## 好任务

科研资料库混杂期刊论文、预印本、学位论文、补充材料、数据集与扫描件，人工整理容易在分类、改名、去重和预印本/正式版区分上出错，且改名/删除常不可逆；实际任务还常常带着一份工单（别名合并、行政版本备注、检索问题、删除恢复、索引重建）。本作品先接工单、再干活：把工单要求逐条落到可复核产物，同时完成盘点—分类—标签—命名—去重与版本—批量整理—回滚清单。

## 好作品

官方环境中只需一条命令：

```bash
python /skills/weekly-skill/scripts/run_all.py
```

脚本第一步读取 `/input/case.json`/`task.md` 的工单，逐条生成 `workorder_completion`（`done`/`partial`/`not_done` + 证据回链），然后执行本地资料库修复：`aliases.json` 别名合并到主记录并保留 `alias_of`/来源定位；`version_notes.json` 行政版本备注逐条写入 `version_relations`/`notes`（一条不丢）；`queries.json` 本地检索并给出带来源定位的答案（不联网）；按删除日志恢复文件并重建 `index.json`；空/损坏文件诚实 `partial`。同时输出 `result.json`、`corpus_digest.json`（全语料摘要）、`manifest.json`（每文件 name/ext/size/dir_tier/perm_octal/sha256/dup_group/version_lineage 六维字段）、`verify_report.json`（独立 `verify_library.py` 重算哈希/锚点，rc 0/1）、`answer.md`（默认最终答复，支持 `--answer-file`）、`operations.jsonl`、`rollback.json`、`report.md`、`trace.jsonl`、`aliases.json`、`version_notes.json`、`queries.json`、`recovery_log.json`、`index.json` 以及按类别组织的 `library/` 副本；`result.json` 含 `contract_fields` 汇总与 `quality_scorecard`。核心规则：显式元数据优先、确定性命名（缺失字段降级不补造）、sha256 判重、DOI/arXiv/title+year+author 版本链、仅复制不改原文件、回滚只删生成副本；失败与缺失字段写入 `失败与恢复`/`uncertainty`，状态诚实（`ok`/`partial`/`failed`）。适用条件与边界见 `SKILL.md`。

## 好效果

作者自检 55/55（含 9 文档工单夹具：2 条别名合并、2 条行政版本备注保留、2 个本地检索答案、1 个删除恢复与索引重建、空/损坏文件 partial、负向删除 evidence/伪造锚点/伪造条目指名变红、六维 manifest、corpus digest、verify 独立复核及篡改 sha/自哈希失败、`--answer-file`、contract_fields、quality_scorecard、幂等与包体预检）；独立盲验 rev2/rev2B/rev2C 发现均已修，rev3 独立盲验见 `bohrium/status/BLIND-W5-REV3-2026-12-30.md`。**不宣称任何实测分数或与基础 Agent 对比数字**（平台对照与评分由组织方生成）。效果以可复核产物为准：工单每条要求的 `status/evidence`、每份文件的归属/哈希/命名/复制前后对照与回滚映射均可在 `/app/output` 独立检查。

## 运行合同对齐

- 零参数单入口：默认 `/input`、`/app/work`、`/app/output`，兼容显式参数。
- `result.json` 含 `case_id`、全部 `output_contract` 字段（缺失值 null + `contract.unresolved`，不伪造）、`workorder_completion`、题面要求的 `资料结果`/`操作证据`/`失败与恢复`，并含 `selection_basis`/`omissions`/`reproducible_basis`、`sources`、`uncertainty`、`change_records`。
- 纯文本包、标准库实现、无外部网络调用；不写任何账号凭证或 API Key。
