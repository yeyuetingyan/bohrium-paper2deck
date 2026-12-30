---
name: docclass
description: Organize research document libraries and execute the input workorder first: parse task.md/case.json requirements, then inventory, metadata, tags, dedupe/version chains, alias merge, administrative version notes, local queries with source locators, recovery/index rebuild, deterministic rename/copy and rollback. Use when /input contains a workorder plus mixed papers, preprints, theses, supplements, datasets or metadata/alias/version-note/query/recovery files.
---

# 文献与资料自动分类

在官方环境中执行（无需先读任何文件）：

```bash
python /skills/weekly-skill/scripts/run_all.py
```

**运行顺序：先读 `/input/task.md` 与 `/input/case.json` 的工单，逐条解析后再执行本地资料库修复与整理。** 结果写入 `/app/output/`：`result.json`（含 `corpus_digest`、`quality_scorecard`、`contract_fields`、`workorder_completion`）、`corpus_digest.json`、`manifest.json`（每文件 name/ext/size/dir_tier/perm_octal/sha256/dup_group/version_lineage）、`verify_report.json`、`answer.md`（默认最终答复，支持 `--answer-file`）、`workorder_audit.json`、`operations.jsonl`、`rollback.json`、`report.md`、`trace.jsonl`，以及按工单生成的 `aliases.json`、`version_notes.json`、`metadata_audit.json`、`queries.json`、`recovery_log.json`、`index.json`、`search_index.json`、`workorder_operations.jsonl`、`recovered/`；并在 `/app/output/library/` 生成按类别组织的副本（恢复件也进入 `library/`）。原 `/input` 不修改、不删除。返回码 0 = 已产出（含诚实的 `partial`）；只有什么也写不出来才非 0。

独立复核：`scripts/verify_library.py --input /input --out /app/output` 重算输入/副本哈希、六维 manifest、corpus digest 与工单 evidence 锚点，写 `verify_report.json`（rc 0/1），与 selftest 分开。

## 适用条件

- 输入为 `/input/case.json`、`task.md`（含工单要求）、可选的 `environment/resources.yaml`，以及 `/input` 下的一批资料文件与可选 metadata/catalog（JSON/JSONL/CSV/TSV）。
- 工单支持（本地离线、按实际输入执行）：`aliases.json`/alias 字段合并到主记录并保留 `alias_of` 与来源定位；`version_notes.json` 行政版本备注逐条写入 `version_relations`/`notes`（不丢条）；`queries.json` 本地检索并给出带来源定位的答案；按删除日志恢复文件并重建 `index.json`；元数据缺失如实标注；空/损坏文件诚实 `partial`。
- 支持 PDF（优先 `pdftotext`，失败时按可读文本回退）、txt/md 等文本资料；代码文件不纳入资料整理并记为跳过。
- 适合“批量分类、标签、命名、去重与版本区分、别名/版本备注/检索/恢复、回滚清单”的资料管理任务；不做外网检索、全文翻译或写作润色。

## 工单与字段约定

- 工单来源：优先 `case.json` 的 `workorder`/`workorder_items`，否则解析 `task.md` 中 “Workorder/工单/Requirements” 小节的编号条目；每条抽取 `id`、`requirement`（原句）、`verb`、`object`、`capabilities`、`source_locator`。
- `result.json` 顶层固定含 `workorder_completion`：每条 `{id, requirement, verb, object, status, evidence, uncertainty, capability_checks}`；`status` 只用 `done` / `partial` / `not_done`，做不了就写 `not_done` + 原因；`evidence` 回链到具体文件/序号（如 `aliases.json#A001 + workorder_operations.jsonl#alias_merge`），不伪造。
- `result.json` 顶层固定含 `case_id`、`status`、`summary`、`资料结果`、`操作证据`、`失败与恢复`、`selection_basis`、`omissions`、`reproducible_basis`、`sources`、`uncertainty`、`change_records`，并镜像全部 `output_contract` 声明字段（缺失值 `null` + `contract.unresolved`，不补造）。
- `资料结果`：`文件清单`、`目录结构`、`元数据`、`版本关系`、`version_relations`、`notes`、`aliases`、`重复文件`、`知识结构`、`索引`。
- `操作证据`：`哈希`、`来源`、`权限`、`变更`、`日志`、`回滚`、`工单操作日志`。
- `失败与恢复`：`跳过`、`冲突`、`无权限`、`缺失文件`、`已恢复`、`恢复记录`、`重复`、`恢复`、`失败记录`。
- 分类规则：显式 category/type 优先；其次预印本标记、补充材料、学位论文、综述、会议、数据集、期刊论文（DOI/journal）、其他资料。
- 标签：显式 tags/keywords + 受控词表（方法/材料/研究对象/综述/实验），最多 8 个，同义去重。
- 命名模板：`{first_author}-{year}-{title_slug}-{sha8}{ext}`；缺失字段降级为 `unknown-author` / `unknown-year`，不猜测不补造。
- 去重与版本：sha256 完全相同进 `_duplicates` 保留副本；DOI/arXiv/title+year+first_author 聚类为版本链，优先正式版为 canonical。
- `omissions` 至少覆盖空窗口、无结果、来源未覆盖（仅本地输入、无实时外部检索）、权限失败、接口失败；`selection_basis.candidates` 覆盖每个条目并给出 `relevance_reason` / `filter_reason`。

## 异常处理

- 单个文件读取/复制失败不终止全流程：记入 `失败与恢复` 与 `uncertainty`，状态诚实写 `partial`，仍输出其余文件的结果与回滚清单。
- 输入为空文件、损坏 JSON/不可解码文本时：保留记录、标注 `empty`/`corrupt` 与具体原因，`status=partial`，不补造内容。
- 工单要求做不了（无 aliases/version_notes/queries/删除日志等）：对应条目写 `not_done`（或 `partial`）与原因/证据，不把未完成写成完成；条件性要求（“如有…”）在没有输入时可按条件完成并写明。
- 元数据引用了不存在的源文件时只登记元数据（`indexed_only_missing_file`），不伪造文件，不计算虚假哈希；若删除日志提供内容则恢复并回链 `recovery_log.json`。
- 整批为空时输出 `status=partial` 与空窗口 omissions，不声称已完成整理。
- 顶层异常由 `run_all.py` 捕获，不向调用方抛栈；即使失败也尽量写 `result.json` 与空的 `workorder_completion`。

## 边界

- 只整理 `/input` 提供的本地文件和元数据；不访问 Zotero/出版商/外部数据库，不声称覆盖未提供的资料。
- 分类与标签是基于显式元数据与可解释关键词的保守规则，边界文档需要人工复核；缺失作者/年份/DOI 一律保留为空并标注。
- 复制到 `/app/output/library/` 是新增副本，原作者文件不被移动或删除；回滚通过 `rollback.json` 仅移除生成副本。
- 工单证据仅基于实际读取/写入/检索/恢复结果；不联网、不编造别名目标、版本备注、检索命中或删除日志内容。

## 最小示例

见 `examples/minimal/`（显式示例数据，不是正式案例或固定答案）：含 `case.json`、`task.md`、`catalog.json` 与 `files/` 文本示例；README 给出调用方式与示意输出说明。工单能力由 `tests/selftest.py` 在临时目录生成的同型 9 文档夹具（4 条要求）验证。
