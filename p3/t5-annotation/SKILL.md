---
name: annotation-knowledge-pipeline
description: 把阅读批注与笔记整理成可复用、可检索的知识条目：保留文档来源与页/段/逐字片段定位，区分高亮/划线/页边/手写等批注类型与颜色，支持条目-批注-文献关联、重复文件/批注与版本关系、冲突/缺失显式标注及确定性检索。用于“阅读批注/知识沉淀/文献笔记整理/笔记入库”任务；不用于联网文献检索、论文润色或凭印象补写原文。
---

# annotation-knowledge-pipeline

## 六条硬规矩（先读）

1. **批注逐条回原文**：每条批注必须有文档 + 页（如有）+ 段定位 + 逐字 `quote`；找不到原文或页码不符的批注不静默丢弃，标 `unresolved`/`missing`。
2. **保留批注类型与颜色**：`highlight` / `underline` / `margin` / `handwriting` / `other` 与颜色、标签分别记录，不能混成一类或抹平颜色含义。
3. **条目有证据**：知识条目的每条 claim 必须绑定至少一条原文证据（直接证据或 `annotation_ids` 解析），脚本逐字回原文核验；判断不了用 `status=unresolved` 并说明。
4. **重复/冲突/缺失显式化**：同文重复批注、重复下载文件、同主题不同版本、互相冲突的批注/笔记、缺失文件或缺失来源都要单列，不静默合并、不把未完成写成完成。
5. **完整性必须逐项覆盖**：文件类型、元数据（大小/哈希/时间/页数）、目录层级（树 + depth）、重复文件、版本差异（versions + diff）、权限（mode/readable/writable）与来源（source/annotation_source）均须有结构化字段并通过硬检查。
6. **闭环与复跑可核验**：必须完成“批注抽取 → 笔记结构化 → 关联 → 入库索引”四步并写入 `operation_log.json` 的 `closed_loop`、四个阶段（extract/structure/check/assemble）、`skipped/failures/conflicts/recoveries` 与 replay 记录；`an_replay.py` 按记录核对输入/脚本/输出哈希并重跑比对。

## 适用条件

- 输入为 `/input/case.json`、`task.md` 与 `materials/` 下的文件（Markdown/TXT/CSV/TSV/JSON/YAML/LOG；HTML/HTM 用标准库抽取文本；DOCX 用标准库 zip+XML 抽取文本；PDF 仅有可用文本层时通过可选 PyMuPDF 解析）；支持 `annotations.json`（结构化批注列表）或 Markdown 中 `> 引文` 的简单回退。
- 批注需能映射到文件与原文片段；文档可用 `--- page N ---`、`<!-- page N -->` 或 `## Page N` 标记页码，未标记时 `page=null` 并在报告中说明。
- 需要产出目录树/文件元数据/权限来源清单、版本差异、批注清单、知识条目、关联、冲突/重复/缺失记录、可检索索引与可复跑操作记录。
- 不适用：需要联网检索文献、PDF 无文本层 OCR、把批注转成新实验数据、对文献真实性作外部核验。

## 流程（四步 + 检索）

1. **盘点文件与批注（确定性）**：

```bash
python scripts/an_prep.py --input /input --work /app/work
```

写出 `work/library.json`（文件清单含 path/type/extension/size/sha256/mode/permission/source/metadata/mtime/directory/depth/readable，解析后的页/段，批注锚点，`directory_tree` 与 `directories` 目录层级，`all_input_files`/`skipped_files`，`annotation_source`，`duplicate_files`，`duplicate_annotations`，带 `versions` 与 `diffs` 的 `version_groups`，`missing_inputs`，`unresolved_annotations`，`coverage`）、`work/annotations.json`、`work/annotations_source.json`（批注源元数据快照，供检查比对类型/颜色/引文是否被改动）、`work/notes.json`（若输入提供 `notes.json` 则复制，否则空模板）、`work/plan.json` 与 `work/operation_log.json`（阶段/输入哈希/replay 骨架）。缺文件/空文件/权限不足/不支持类型/PDF 解析失败只入 `missing_inputs`/`failures`/`recoveries`，不崩溃。

2. **Agent 读 `work/library.json` 后写 `work/notes.json`**：
   - `entries[]`：`entry_id,title,summary,topics,tags,entities,status,claims[]`；每条 claim 写 `claim_id,text,annotation_ids[]` 或 `evidence[{doc_id,locator,page,quote}]`，`status` 取 `supported`/`inference`/`unresolved`。
   - `links[]`：`link_id,from,to,basis`（`shared_annotation`/`shared_document`/`explicit_note`/`shared_topic`）+ `evidence[]`（所有关联都必须给可回查证据，且依据须能成立：`shared_topic` 需两条目共享 topic/tag，`shared_document` 需共享文档且证据落在共享文档，`shared_annotation` 需共享被引批注，`explicit_note` 需有已验证证据）；`conflicts[]`：`conflict_id,statement,entry_ids,evidence[]`；`duplicates[]`、`missing[]` 可补充显式记录（未列出的自动重复仍会由脚本列出）。
   - 字段模板见 `work/notes_template.json`；批注 ID 来自 `library.json`。条目 claim 的 `annotation_ids` 必须引用已抽取批注，形成“批注→笔记”链路。

3. **构建条目与索引（确定性）**：

```bash
python scripts/an_build.py --work /app/work
```

解析 claim 证据（`annotation_ids` → 文档/页/段/逐字片段），构建 `work/entries.json`（条目、关联、冲突、重复、缺失、`links[].basis_ok`）与 `work/index.json`（词项 postings 与 topics/tags/entities facets）；任何无法解析的锚点保留在 `build_errors` 而不静默改写；同时写入 `operation_log.json` 的 `structure` 阶段（结构/关联/索引计数与产物哈希）。

4. **独立核验与组装**：

```bash
python scripts/an_check.py --work /app/work
python scripts/an_assemble.py --work /app/work --out /app/output
python scripts/an_replay.py --input /input --work /app/work --out /app/output
python scripts/an_search.py --work /app/work --query "关键词" [--tag 标签] [--topic 主题]
```

`an_check.py` 运行 18 项检查（17 硬 + 1 软）：文件清单完整性、目录树完整性（`directory_tree_complete`）、元数据/权限/来源覆盖（`metadata_permission_coverage`）、版本差异（`version_diffs_recorded`）、批注类型/颜色保留（对照 `annotations_source.json`，快照缺成员也硬失败）、批注锚点逐字、条目结构与状态、claim 证据逐字、关联依据与证据（`basis_ok` + 可解析 evidence）、冲突/重复/缺失标注、索引存在、操作记录与产物哈希一致（`operation_log_recorded` 核对 prep/build 已存在阶段字段与产物哈希，check/assemble 后的四阶段完整校验由 `an_replay.py` 承担）、闭环四步完整（`closed_loop_complete`）、合同声明；硬失败 rc=1。`an_assemble.py` 输出 `result.json`（合同字段在根上）、`knowledge_entries.json/csv`、`annotations.csv`、`search_index.json`、`library_manifest.json`、`operation_log.json`、`report.md`；`status=ok/partial/blocked`，`checks.json.status` 与 `result.json.status` 口径一致（文件缺失/`notes.missing`/软失败为 `partial`，硬失败含未解析批注为 `blocked`）。`an_replay.py` 先核对四阶段（extract/structure/check/assemble）顺序与各阶段产物哈希，再核对输入/脚本/输出哈希并在临时目录重跑四步比对 7 个确定性输出。

## 输入输出

- **输入**：`case.json`（`case_id`/`output_contract`）、`task.md`、`materials/*`、可选 `annotations.json`/`notes.json`（示例与自检用；正式运行由 Agent 写 work）。
- **输出核心字段**：
  - `result.json`：`library`（files/documents/directories/directory_tree/all_input_files/skipped_files/annotation_source/duplicate_files/version_groups/duplicate_annotations/unresolved_annotations/missing_inputs/coverage）、`annotations`（含 `type/color/page/locator/quote/source/source_file/anchor_ok`）、`entries`、`links`（含 `basis_ok/basis_reason`）、`conflicts`、`duplicates`、`missing`、`closed_loop`、`operation_log`、`search_index`、`sources`（含 permission/source/metadata）、`checks`、`failed_hard/failed_soft`、`uncertainty`、`change_records`。
  - `knowledge_entries.csv`：entry/claim/证据定位/逐字引文/`quote_verified`；`annotations.csv`：批注类型/颜色/页/段/锚点是否通过/来源文件；`search_index.json`：可复跑的 postings 与 facets。
  - `library_manifest.json`：目录树、完整文件元数据/权限/来源、版本组与差异、重复/跳过/未解析/缺失清单与覆盖率摘要。
  - `operation_log.json`：`extract/structure/check/assemble` 四阶段（脚本哈希、起止时间、计数、产物哈希）、`closed_loop` 四步、`skipped/failures/conflicts/recoveries` 与 `replay`（命令、输入/脚本/输出哈希）。
  - `report.md`：目录层级与文件清单（权限/来源）、版本/重复/跳过、批注清单、知识条目与证据、关联/冲突/重复/缺失、闭环与操作记录、检索与检查明细。

## 关键方法

- **锚点对齐**：按 `--- page N ---`/`<!-- page N -->`/`## Page N` 切页，再按标题/空行切段，给唯一 `para_id`；批注按 `doc` + `quote` 找段，若给 page 则核对页码；找不到即 `quote_not_verbatim`/`page_mismatch`，保留在 `unresolved_annotations` 与 `missing`。无页标记的文本解析后 `page=null`（输入显式给的页保留在 `page_reported` 供核对，但不冒充文件页码）。
- **类型与元数据**：保留 `type/color/tags/note/source`；输出统计 `annotation_types` 计数；`an_check.py` 对照 `annotations_source.json` 检查类型/颜色/引文未被改动（快照缺失会硬失败）；受控词表外的类型不自动改写，由 `annotation_types_preserved` 硬失败点名，需改为 `other` 或修正输入。
- **目录/元数据/权限/来源**：`an_prep.py` 递归盘点输入目录（含空目录），输出 `directory_tree`（根 depth=0，子目录 depth 递增，文件 depth=路径段数）与 `directories` 平表；每个文件记录 type/extension/size/sha256/mode/permission{mode,readable,writable,is_symlink}/source{kind,input_rel,relative_path,symlink}/metadata{mtime,permission_mode,...}/mtime_utc/directory/depth；`all_input_files` 含全部输入文件（含被跳过的控制/示例/隐藏文件并标明原因），`skipped_files` 记录跳过原因。权限不足/打开失败的文件保留 `readable=false`、`reason=permission_denied|empty_or_unreadable` 与元数据，不中断流程、状态降级 `partial`。
- **重复与版本差异**：按 sha256 找完全重复文件，按 `version_stem`（去掉 `_v1/final/copy/副本` 等后缀）列版本组；每组输出 `versions[]`（路径、sha、大小、mtime、可读性、行/段/字符数）与 `diffs[]`（`same_sha256`、`relationship=identical_copy/content_changed`、增删行数、字符差、行数差、`diff_preview`、`diff_truncated` 按预览条数正确计算）；按同文档 + 规范化引文归并重复批注，输出重复组与 `action`，不静默丢条目；`version_diffs_recorded` 硬校验版本差异字段。
- **关联依据**：`an_build.py` 不仅解析关联证据，还为每条关联计算 `basis_ok/basis_reason`；`shared_topic` 要求两条目共享 topic/tag，`shared_document` 要求共享文档且证据落点属于共享文档，`shared_annotation` 要求共享被引批注，`explicit_note` 要求证据逐字通过；`links_explainable` 对 `basis_ok=false` 硬失败。
- **操作记录与复跑**：各脚本向 `work/operation_log.json` 追加/更新阶段并记录脚本哈希与产物哈希；`an_assemble.py` 汇总 `closed_loop` 四步、跳过/失败/冲突/恢复与 replay（4 条命令、输入哈希、脚本哈希、7 个确定性输出哈希）；`an_replay.py` 先核对四阶段（extract/structure/check/assemble）顺序与各阶段产物哈希、输入/脚本/输出哈希，再在临时目录重跑四脚本逐文件比对；任一阶段、记录或产物被改即失败点名（如 `stage_artifact_mismatch:check:checks.json`、`output_hash_mismatch:knowledge_entries.json`）。
- **证据与索引**：`an_build.py` 把 `annotation_ids` 与直接 evidence 统一解析成带 `doc_path/page/locator/quote/quote_verified` 的证据；`an_search.py` 基于标题/摘要/主题/标签/实体/claim/引用文本建词项，支持 query/tag/topic 检索并返回证据。

## 异常处理

- **文件缺失/空文件/不支持类型/权限不足/PDF 无解析器**：`an_prep.py` 记入 `missing_inputs`/`files`（`readable=false`，原因保留为 `permission_denied`/`empty_or_unreadable`/`unsupported_file_type` 等；读不出内容的文件 `sha256=null` 但仍保留元数据/权限/来源字段）与 `operation_log.failures`/`recoveries`，不崩溃；`an_assemble.py` 自动 `status=partial`（无硬失败时）；必须能在 `result.missing`/`uncertainty` 找到路径。`notes.missing` 非空同样使 `checks.json.status` 与 `result.status` 为 `partial`。
- **目录/元数据/权限/来源缺失**：`directory_tree_complete` 硬失败点名缺失/错层的目录或文件；`metadata_permission_coverage` 硬失败点名缺 `permission/source/metadata/annotation_source` 的文件或批注；修 `an_prep.py` 输入或重跑，不手改 `library.json`。
- **版本差异缺失或错误**：`version_diffs_recorded` 硬失败点名版本组/差异字段；确认同一 `version_stem` 下每份文件有 sha/size/mtime/行数/段数，差异含 `same_sha256/relationship/lines_added/lines_removed/diff_preview`。
- **批注找不到原文或页码不符**：`an_prep.py` 标 `anchor_ok=false` 与 `unresolved_annotations`（`quote_not_verbatim`/`page_mismatch`）；`an_check.py` 硬失败点名 `annotation_id`（状态 `blocked`，不是 `partial`）；修正引文/页码后重跑。
- **批注类型越界/颜色标签缺失/颜色被改动**：`annotation_types_preserved` 硬失败并点名；未知类型改为 `other` 或修正输入；颜色/类型/引文与 `annotations_source.json` 不一致也会被点名，快照缺成员也硬失败；保留原始颜色说明。
- **claim 无证据/证据引文不逐字**：`entry_evidence_verbatim` 硬失败，点名 claim 与 `quote_not_verbatim`/`doc_not_found`；从 `library.json` 复制原文或补 annotation_id。
- **重复批注/重复文件/重复条目**：输出 `duplicates[]`（`kind=annotation_duplicate/file_duplicate/entry_duplicate` 或显式条目）与 `version_groups`；`an_build.py` 自动检测同文档规范化引文、同 sha256 文件、同规范化标题/摘要条目；`duplicates_flagged` 要求每个重复组的所有成员 ID 都被某个 duplicates 条目覆盖（只列部分成员会失败）；不得静默合并或丢弃副本。
- **批注/笔记冲突**：写入 `conflicts[]`（`conflict_id,statement,entry_ids,evidence[]`），保留双方证据；`conflicts_flagged` 检查结构并保留在报告/result，不做单向裁决。
- **关联无依据/过度连接**：`links_explainable` 要求 `basis` 合法、`from/to` 存在于条目、`basis_ok=true`（依据实际成立）且每条关联都必须给非空且可解析的 `evidence[]`（`shared_topic` 也不例外），否则修改 basis/补证据或删除关联。
- **闭环断裂/操作记录缺失/产物被改**：`closed_loop_complete` 要求批注→claim→关联→索引链路完整且计数与阶段记录一致（多条目时不得缺失全部关联）；`operation_log_recorded` 核对已存在阶段字段与 prep/build 产物哈希；任一阶段产物哈希不符即点名 `artifact_hash_mismatch`。
- **按记录复跑不一致**：运行 `an_replay.py --input <input> --work <work> --out <out>`；先核对四阶段齐全且顺序正确、各阶段产物哈希、输入/脚本/输出哈希，再重跑比对；不符分别报 `stage_missing`/`stage_artifact_mismatch`/`input_hash_mismatch`/`script_hash_mismatch`/`output_hash_mismatch`/`replay_output_mismatch`；需从原输入重新跑 `an_prep→an_build→an_check→an_assemble` 生成一致记录，不得手改操作日志或产物。
- **`notes.json` 为空/缺字段**：`an_build.py` 产出空条目并由 `entries_structured` 硬失败；按 `notes_template.json` 补条目与 claims 后重跑。
- **`an_check.py` 非零**：读 `work/checks.json` 的 `failed_hard` 与 detail 修复；不得改小检查或绕过。
- **`an_assemble.py` rc=2**：缺 `checks.json` 或存在硬伤；按顺序重跑 prep→build→check→assemble。

## Validation

1. `python tests/selftest.py` 必须打印 **23/23 checks passed** 且 `rc=0`；覆盖 4 个自造夹具实例/3 类场景（正常完整流程 / 缺失+冲突+重复+重复文件+双版本边界 / 批注引文注入与坏证据引文）与 1 个变异副本。
2. 正常夹具：prep→build→check→assemble 全 rc=0，`status=ok`，18/18 checks pass；4 种批注类型与颜色保留，2 个条目/3 条 claim 证据逐字通过，1 条关联 `basis_ok=true`，8 个输出文件齐全，目录树/权限/来源/操作记录/replay 字段齐全，合同根字段镜像，英文 `efficacy` 与中文 `小鼠` 检索均返回 K1；`an_replay.py` rc=0 且 7 个确定性输出逐一相同。
3. 边界夹具：空文件进入 `missing`/`missing_inputs`，冲突 `CF1` 保留双方证据，重复批注 `A3/A5` 与重复文件组标为自动检测重复，`article.md`/`article_copy.md`/`article_v2.md` 版本组含 `identical_copy` 与 `content_changed` diff（增删行 >0），空目录 `materials/empty_dir` 进入目录树（depth=2、file_count=0）；`status=partial` 且 `checks.json.status` 同为 `partial`，检查全 pass；`operation_log` 四阶段齐全且 `skipped/failures/conflicts/recoveries` 均非空。
4. 负向注入：把批注 `A1` 的 `quote` 中 `45%` 改为 `46%` → `an_check.py` rc=1、`an_assemble.py` rc=2/`blocked`，点名 `annotation_anchors_verbatim` 与 `A1`（并保留 `missing`）。
5. 负向注入/变异：直接证据引文写成不存在的句子 → `entry_evidence_verbatim` rc=1 点名 `C3`；把临时副本 `an_check.py` 的 `REQUIRE_EVIDENCE_QUOTE=True` 改为 `False` 后同一夹具 rc=0（不再把该引文记为失败），证明断言不是永绿。
6. 复跑负向注入：把边界夹具输出 `knowledge_entries.json` 追加一个换行后运行 `an_replay.py` → rc=1 并点名 `stage_artifact_mismatch:assemble:knowledge_entries.json` 与 `output_hash_mismatch:knowledge_entries.json`；把交付日志阶段哈希改为 `deadbeef` 或删空 `stages` 也会分别被 `stage_artifact_mismatch`/`stage_missing` 抓到；证明按记录复跑能抓到产物与操作日志篡改。
7. 包体自检：≤50 文件、单文件 ≤500KB、总量 ≤2MB、纯文本（无 png/pdf/docx/pptx/zip/pyc）、无 `__pycache__`。

## Failure modes

| 症状 | 动作 |
|---|---|
| `library_has_docs` 失败 | `/input/materials` 无可读文本；无材料时不要伪造批注/条目 |
| `inventory_integrity` 失败 | 文件清单需含 sha256/size/mode/readable；重跑 `an_prep.py` |
| `directory_tree_complete` 失败 | 目录树/平表缺目录、文件 depth 错层或 role/included_in_inventory 不一致；重跑 `an_prep.py`，不手改树 |
| `metadata_permission_coverage` 失败 | 每文件需有 permission/source/metadata/mtime/directory/depth，批注需有 source_file，`annotation_source` 需有 format 与 hash；重跑 prep |
| `version_diffs_recorded` 失败 | 版本组需有 versions[] 与 diffs[]（identical_copy/content_changed 与增删行数）；检查 version_stem/输入后重跑 prep |
| `operation_log_recorded` 失败 | 阶段/产物哈希/replay 命令或输入哈希不一致；从 prep 起按顺序重跑，不手改 operation_log.json |
| `closed_loop_complete` 失败 | 批注→claim→关联→索引链路断裂或计数不一致；确认 claim 的 `annotation_ids` 引用已抽取批注并重跑 build/check |
| `annotation_types_preserved` 失败 | 检查批注 `type` 是否在受控词表、`color` 字段是否存在、`tags` 是否列表 |
| `annotation_anchors_verbatim` 失败 | 按 `annotation_id` 修 `quote`/`page` 或文档映射；跨段引文拆成两条批注 |
| `entries_structured` 失败 | 条目需有 id/title/summary/claims；按 `legacy_templates` 补全 `work/notes.json` |
| `entry_states_valid` 失败 | 只能用 `supported`/`inference`/`unresolved`；拿不准的用 `unresolved` 并写原因 |
| `entry_evidence_verbatim` 失败 | 按 `claim_id` 修 `annotation_ids`/`evidence`；quote 从 `library.json` 逐字复制 |
| `links_explainable` 失败 | 修 `from/to/basis` 或补关联证据；每条关联都必须有非空可解析 evidence 且 `basis_ok=true`（共享主题/文档/批注/显式笔记须实际成立） |
| `conflicts_flagged` 失败 | 冲突条目需 `conflict_id/statement/evidence`；把双方批注保留在同一冲突记录 |
| `duplicates_flagged` 失败 | 给重复批注/文件组写 `duplicates[]`（或让 `an_build.py` 自动列出）；不得静默合并 |
| `missing_flagged` 失败 | 把缺失文件/未解析批注写进 `missing[]` 并在报告/`uncertainty` 保留 |
| `search_index_present` 失败 | 重跑 `an_build.py`；确认 `index.json` 的 entries 与条目数一致 |
| `an_replay.py` rc=1 | 看 `mismatches`：`input_hash_mismatch` 检查输入是否被改；`script_hash_mismatch` 说明代码/记录版本不一致，重跑全流程生成新记录；`output_hash_mismatch` 产物被改，重跑 assemble；`replay_output_mismatch` 说明非确定性或状态污染，查排序/时间戳/未清理 work |
| `an_check.py` 非零 | 按 `work/checks.json` 点名项修复后重跑 build→check→assemble；不得改小检查 |
