# SUBMISSION · 文献与资料自动分类（t7-docclass）

## 好任务

科研资料库混杂期刊论文、预印本、学位论文、补充材料、数据集与扫描件，人工整理容易在分类、改名、去重和预印本/正式版区分上出错，且改名/删除常不可逆。本作品把“盘点—分类—标签—命名—去重与版本—批量整理—回滚清单”做成可被 Agent 零参数调用的 Skill，产出可逐项核对的清单与实际副本操作记录。

## 好作品

官方环境中只需一条命令：

```bash
python /skills/weekly-skill/scripts/run_all.py
```

脚本自动读取 `/input/case.json`、`task.md`、可选 `environment/resources.yaml` 与全部资料/metadata，输出 `result.json`、`manifest.json`、`operations.jsonl`、`rollback.json`、`report.md`、`trace.jsonl` 以及按类别组织的 `library/` 副本。核心规则：显式元数据优先的分类、显式+受控词表标签、确定性命名（缺失字段降级不补造）、sha256 判重、DOI/arXiv/title+year+author 版本链、仅复制不改原文件、回滚只删生成副本；失败与缺失字段写入 `失败与恢复`/`uncertainty`，状态诚实（`ok`/`partial`/`failed`）。适用条件与边界见 `SKILL.md`。

## 好效果

目前完成作者自检与独立盲验，覆盖多文件、重复件、预印本→正式版、缺失元数据、缺失源文件、空输入、负向注入与变异检测；**不宣称任何实测分数或与基础 Agent 对比数字**（平台对照与评分由组织方生成）。效果以可复核产物为准：每份文件的归属、哈希、命名、复制前后对照与回滚映射均可在 `/app/output` 独立检查。

## 运行合同对齐

- 零参数单入口：默认 `/input`、`/app/work`、`/app/output`，兼容显式参数。
- `result.json` 含 `case_id`、全部 `output_contract` 字段（缺失值 null + `contract.unresolved`，不伪造）、题面要求的 `资料结果`/`操作证据`/`失败与恢复`，并含 `selection_basis`/`omissions`/`reproducible_basis`、`sources`、`uncertainty`、`change_records`。
- 纯文本包、标准库实现、无外部网络调用；不写任何账号凭证或 API Key。
