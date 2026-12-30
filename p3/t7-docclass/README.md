# t7-docclass（文献与资料自动分类）

## 调用

官方 Skill 安装在 `/skills/weekly-skill` 时，无需先读文件，一条零参数命令：

```bash
python /skills/weekly-skill/scripts/run_all.py
```

默认输入 `/input`、工作 `/app/work`、输出 `/app/output`；兼容 `--input/--work/--out`，本地测试可用环境变量 `DOCLASS_INPUT` / `DOCLASS_WORK` / `DOCLASS_OUT` 覆盖。

## 输入

- `/input/case.json`（`case_id`、可选 `query/topic/title`、`workorder`、`output_contract`）
- `/input/task.md`（任务说明；可含 “Workorder/工单/Requirements” 编号要求）
- 可选 `/input/environment/resources.yaml`
- `/input` 下资料文件（PDF/txt/md 等）与可选 catalog（JSON/JSONL/CSV/TSV，记录 filename/path/title/authors/year/journal/doi/arxiv_id/category/tags 等）
- 可选工单文件：`aliases.json`（别名→主记录）、`version_notes.json`（行政版本备注）、`queries.json`（本地检索问题）、`deleted_log.json`/`recovery_*.json`（删除日志与备份）、`metadata/`（资料元数据）

## 输出（`/app/output`）

| 文件 | 内容 |
|---|---|
| `result.json` | `case_id`、全部 `output_contract` 字段、`contract_fields`、`workorder_completion`、`corpus_digest`、`quality_scorecard`、`资料结果`、`操作证据`、`失败与恢复`、`selection_basis`、`omissions`、`reproducible_basis`、`sources`、`uncertainty`、`change_records` |
| `corpus_digest.json` | 全语料摘要：文档数、类型分布、关键字段覆盖、可复算统计、输入哈希 |
| `manifest.json` | 六维每文件清单：name/ext/size/dir_tier/perm_octal/sha256/dup_group/version_lineage |
| `verify_report.json` | `verify_library.py` 独立复核报告（哈希/锚点/产物，rc 0/1） |
| `answer.md` | 人类可读最终答复（工单逐条 status/evidence；`--answer-file` 可改路径） |
| `workorder_audit.json` | 工单原句/动词/对象/能力、每条完成状态与证据、质量检查与输入哈希 |
| `aliases.json` | 别名→主记录映射（含 `alias_of`/来源定位/未解析项） |
| `version_notes.json` | 逐条保留的行政版本备注与 `version_relations`/`notes_by_record` |
| `metadata_audit.json` | 每条元数据、缺失字段、可选修正的原值→新值+依据 |
| `queries.json` | 本地检索问题、答案、命中与来源定位（不联网） |
| `recovery_log.json` | 删除日志识别、恢复动作、恢复文件哈希/路径与未恢复原因 |
| `index.json` / `search_index.json` | 重建后的资料索引与本地词项索引 |
| `workorder_operations.jsonl` | 工单操作（alias_merge/version_note_retain/metadata_read/query_answer/recover/reindex） |
| `manifest.json` | 文件清单、重复组、版本组、目录结构、工单完成摘要 |
| `operations.jsonl` | 每个复制/改名/恢复副本操作（源/目标/哈希/回滚动作） |
| `rollback.json` | 仅移除生成副本的回滚清单（原文件未修改） |
| `report.md` | 人读报告（含工单完成情况） |
| `trace.jsonl` | 四步轨迹（prep/classify/organize/assemble）及产物定位 |
| `library/` | 按类别组织的实际副本，重复件在 `library/_duplicates/`，恢复件在对应类别目录 |
| `recovered/` | 按删除日志恢复出的原始内容 |

## 方法

0. **先接工单**：从 `case.json`（优先）或 `task.md` 小节解析每条要求，抽取 `id/requirement/verb/object/capabilities`；逐条执行并用 `workorder_completion` 回链证据。做不了写 `partial/not_done`，不伪造。
1. 盘点 `/input`，跳过控制文件；读取 metadata/catalog 与物理文件并计算 sha256；空/损坏文件标 `empty/corrupt`。
2. 合并 `aliases.json` 到主记录并保留 `alias_of`/来源；保留 `version_notes.json` 每条备注到 `version_relations`/`notes`；元数据缺失字段如实标注。
3. 按 `queries.json` 在本地检索（词项匹配/摘录式答案+来源定位）；按删除日志恢复文件（无内容则诚实不恢复）；重建 `index.json`/`search_index.json`。
4. 每份文件生成分类依据、受控标签、缺失字段清单；不补造作者/年份/DOI。
5. sha256 判重、DOI/arXiv/title+year+author 建版本链；副本保留不删除。
6. 按 `{first_author}-{year}-{title_slug}-{sha8}{ext}` 命名并复制到 `library/<category>/`（恢复件也复制），写操作与回滚清单。
7. 汇总题面要求的三块结果与必填字段；记录 omissions、uncertainty 与默认/规则性变更。

## 适用条件与限制

- 面向资料管理（分类、标签、命名、去重、版本、别名、行政版本备注、本地检索、恢复与索引、回滚）；不做外网检索、单篇精读/翻译或写作。
- 仅读取本地 `/input`，不发起网络；PDF 文本提取依赖本机 `pdftotext`，不可用时回退读取可解码文本并诚实记录。
- 输出副本不修改原输入；缺失元数据与失败项如实标注，边界分类需人工复核。
- 工单条目解析依赖 `case.json` 的 `workorder` 字段或 `task.md` 中明确编号的要求；没有明示要求时按 `task.md` 首个可执行句生成一条并把无法落地的能力标 `partial/not_done`。

## 版本与依赖

- 脚本版本：`1.2-2026-12-30`；Python 3 标准库，无第三方依赖（`pdftotext` 为可选系统工具）。
- 脚本：`scripts/common.py`、`scripts/workorder.py`、`scripts/engine.py`、`scripts/run_all.py`、`scripts/verify_library.py`；自检：`tests/selftest.py`。

## 最小调用示例（示意）

见 `examples/minimal/`；示例数据明确标注为示例，运行方式：

```bash
python scripts/run_all.py --input examples/minimal/input --work /tmp/docclass/work --out /tmp/docclass/out
```

`examples/minimal/README.md` 说明预期结构与示意输出，不是正式案例结果或固定答案。
