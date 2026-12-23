# RUNBOOK · annotation-knowledge-pipeline（T5）

- 题目：`challenge-c050aaed` 阅读批注与知识沉淀（资料管理）
- 包目录：`bohrium\p3\t5-annotation\`
- 版本：2026-12-23（自检 23/23；纯标准库）
- 目标：把阅读批注/笔记沉淀成有来源落点、可检索、可复用的知识条目；显式保留批注类型/颜色/页/段、目录层级/元数据/权限/来源、重复/版本差异、冲突与缺失，并留下可复跑闭环操作记录。

## 1. 完整调用步骤

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
# 1) 盘点文件/目录树/元数据/权限/来源、切页/段、sha256/mode、解析批注锚点与重复/版本差异
D:\Python\python.exe -B scripts\an_prep.py --input /input --work /app/work
# 2) Agent 读 work/library.json，写 work/notes.json（entries/links/conflicts/duplicates/missing）
D:\Python\python.exe -B scripts\an_build.py --work /app/work
# 3) 独立核验（18 项：17 硬 + 1 软）
D:\Python\python.exe -B scripts\an_check.py --work /app/work
# 4) 组装交付 + 复跑校验 + 检索
D:\Python\python.exe -B scripts\an_assemble.py --work /app/work --out /app/output
D:\Python\python.exe -B scripts\an_replay.py --input /input --work /app/work --out /app/output
D:\Python\python.exe -B scripts\an_search.py --work /app/work --query "关键词"
```

- 最小示例（**example，非正式案例结果**）见 `examples/minimal/README.md`。
- 正式平台运行时 `audit_prep` 类脚本是确定性的，Agent 只写 `notes.json`；不要把作者示例当固定答案。
- `work/checks.json` 与 `work/annotations_source.json` 是中间文件；`result.json.status` 与 `checks.json.status` 均按“硬失败 blocked / 缺失或软失败 partial / 否则 ok”计算。

## 2. 输入 / 输出解释

### 输入

| 文件 | 说明 |
|---|---|
| `/input/case.json` | `case_id`、`output_contract`（合同字段镜像到 `result.json` 根上） |
| `task.md` | 任务说明 |
| `materials/*` | 原文/笔记文件（md/txt/csv/tsv/json/yaml/yml/log；html/htm 标准库抽文本；docx 标准库 zip+XML 抽文本）；页标记支持 `--- page N ---`、`<!-- page N -->`、`## Page N` |
| `annotations.json`（可选） | 批注列表：`annotation_id,doc,page,quote,type,color,note,tags`；无则由 Markdown `> 引文` 回退抽取 highlight（`annotation_source` 记录来源格式/哈希） |
| `notes.json`（可选） | Agent 写的结构化笔记（模板见 `notes_template.json`）；无则空模板；`missing[]` 非空会降级 `partial` |
| 不可读/空/权限不足/不支持类型/PDF 无解析器 | 进入 `missing_inputs`/`unresolved_annotations`/`failures`/`recoveries`，不崩溃 |

### 输出（`/app/output`）

| 文件 | 内容 |
|---|---|
| `result.json` | `case_id,status,library,annotations,entries,links,conflicts,duplicates,missing,closed_loop,operation_log,search_index,sources,checks,failed_hard,failed_soft,uncertainty,change_records` + 合同字段 |
| `knowledge_entries.json` | 条目、claims、证据落点、关联、冲突、重复、缺失 |
| `knowledge_entries.csv` | 条目/claim/证据定位/逐字引文/`quote_verified` 表 |
| `annotations.csv` | 批注 id/doc/页/段/类型/颜色/tags/引文/锚点是否通过/source/source_file |
| `search_index.json` | 可复跑的 postings 与 topics/tags/entities facets |
| `library_manifest.json` | 目录树/平表、完整文件元数据/权限/来源、版本组与 diff、重复/跳过/未解析/缺失、覆盖率摘要 |
| `operation_log.json` | `extract/structure/check/assemble` 四阶段（脚本哈希、起止时间、计数、产物哈希）、`closed_loop` 四步、`skipped/failures/conflicts/recoveries` 与 `replay`（命令、输入/脚本/输出哈希） |
| `report.md` | 目录层级与文件清单（权限/来源）、版本/重复/跳过、批注、条目证据、关联/冲突/重复/缺失、闭环/操作记录、检索与检查 |
| `work/checks.json`（中间文件） | 18 项检查逐条结果（17 硬 + 1 软）、`failed_hard`/`failed_soft` 与 `status`（与 `result.json.status` 一致） |
| `work/annotations_source.json`（中间文件） | prep 阶段批注源元数据快照，供检查比对 type/color/quote 与快照成员完整性 |

### notes.json schema（摘要）

```json
{
  "entries": [{"entry_id":"K1","title":"...","summary":"...","topics":["..."],"tags":["..."],"entities":["..."],
    "status":"supported|inference|unresolved",
    "claims":[{"claim_id":"C1","text":"...","annotation_ids":["A1"],"evidence":[],"status":"supported"}]}],
  "links": [{"link_id":"L1","from":"K1","to":"K2","basis":"shared_annotation|shared_topic|explicit_note|shared_document","evidence":[{"annotation_id":"A1"}]}],
  "conflicts": [{"conflict_id":"CF1","statement":"...","entry_ids":["K1","K2"],"evidence":[{"annotation_id":"A3"}]}],
  "duplicates": [{"duplicate_id":"DUP1","annotation_ids":["A3","A6"],"reason":"..."}],
  "missing": [{"missing_id":"M1","path":"...","reason":"..."}]
}
```

## 3. 关键方法

1. **批注抽取与锚点**：`an_prep.py` 保留页标记、切节/段、`para_id`；每条批注用 `doc + quote` 回原文，给出 page 则核页；`unresolved_annotations`/`anchor_ok` 明确失败原因（`quote_not_verbatim`、`page_mismatch`、`doc_not_found`）。
2. **目录/元数据/权限/来源**：递归盘点输入目录（含空目录），输出 `directory_tree`（根 depth=0，子目录 depth 递增，文件 depth=路径段数）与 `directories`；每个文件记录 `type/extension/size/sha256/mode/permission{readable,writable,is_symlink}/source{input_rel,relative_path}/metadata{mtime,...}/mtime_utc/directory/depth`；`all_input_files` 覆盖含控制/示例/隐藏文件，`skipped_files` 逐项记原因；`annotation_source` 记录批注源格式/哈希/条数（Markdown 回退带 `doc_hashes`）；读不出内容的文件保留元数据/权限/来源但 `sha256=null`、`readable=false`、原因 `permission_denied|empty_or_unreadable`，流程不崩溃，状态降级 `partial`。
3. **类型/颜色/元数据**：`type` 受控词表 `highlight/underline/margin/handwriting/other`，`color` 字段即使为空也保留键；`an_check.py` 对照 `annotations_source.json` 检查 type/color/quote 未在后续步骤被改动，且快照缺成员硬失败。
4. **条目与证据**：`an_build.py` 把 `annotation_ids` 与直接 `evidence` 统一解析成 `doc_path/page/locator/quote/quote_verified`；每条 claim 必须至少一条证据；`an_check.py` 独立回 `library.json` 逐字核验并重算重复/缺失覆盖；`closed_loop_complete` 要求批注→claim→关联→索引链路完整且计数一致。
5. **重复/版本差异/冲突**：重复批注按同文档 + 规范化引文分组、重复文件按 sha256、重复条目按同规范化标题/摘要；自动重复组与 `notes.duplicates` 合并显式输出，`duplicates_flagged` 要求每个组全部成员被覆盖；版本组保留不合并，并计算 `versions[]`（sha/大小/mtime/行段字符数）与 `diffs[]`（`identical_copy`/`content_changed`、增删行、字符差、preview）；`conflicts[]` 保留双方证据，不自动裁决。
6. **关联依据**：`an_build.py` 计算每条关联 `basis_ok/basis_reason`：`shared_topic` 需共享 topic/tag、`shared_document` 需共享文档且证据落在共享文档、`shared_annotation` 需共享被引批注、`explicit_note` 需已验证证据；`links_explainable` 要求 basis 合法、`basis_ok=true` 且 evidence 非空可解析。
7. **检索**：`an_build.py` 建立英文词/数字与中文 2–4 字 n-gram 的 postings 及 facets（词项排序保证确定性）；`an_search.py` 支持中英文关键词、`--tag`、`--topic`，返回命中条目、匹配词与证据；中文长词可能因部分 n-gram 带出相关条目（按匹配项数排序），单字不保证命中；无命中给出“召回不足/检查缺失”提示而非“不存在”结论。
8. **操作记录与复跑**：各脚本用 `an_common` 写入/替换 `work/operation_log.json` 阶段记录（脚本哈希、起止时间、计数、产物哈希）；assemble 汇总 `closed_loop`、跳过/失败/冲突/恢复与 replay（4 条命令、输入哈希、脚本哈希、7 个确定性输出哈希）；`an_replay.py` 先核对四阶段齐全/顺序正确与各阶段产物哈希，再核对输入/脚本/输出哈希并在临时目录重跑四脚本逐文件比对，篡改或非确定性会失败点名。

## 4. 适用场景与限制

- 适用：阅读批注/高亮/页边/手写笔记的整理、知识条目化、来源回链、目录/权限/来源盘点、重复下载/版本差异、冲突记录、本地检索与按记录复跑；需要他人按哈希与日志复跑核对的场景。
- 限制：不联网核验文献真实性；PDF 仅当 PyMuPDF 可读文本层时解析，扫描件/OCR 未内置（无 OCR 置信度校正）；DOCX/HTML 仅抽取可见文本层，不解析批注对象/坐标；无 page 标记的文本解析后 `page=null`（输入显式给的页只保存在 `page_reported`，不冒充文件页码）；批注类型/颜色/笔记语义由输入/Agent 判断，脚本只核结构、锚点与逐字；中文检索用 2–4 字 n-gram，长词可能带出只匹配部分子串的条目（按匹配项数排序），单字查询不保证命中，需结合证据筛选；颜色/类型/引文一致性相对 `work/annotations_source.json` 核验（该快照缺失时检查硬失败；若全部中间文件被同步改写需重跑 prep）；`an_replay.py` 的 `script_hash_mismatch` 说明记录与当前脚本版本不一致，需重跑全流程生成新记录；不负责文献阅读内容判断、写作或长期归档制度。

## 5. 失败处理

| 症状 | 动作 |
|---|---|
| `library_has_docs` 失败 | 检查 `/input/materials` 是否有可读文本；无材料时不要伪造批注/条目 |
| `inventory_integrity` 失败 | 重跑 `an_prep.py`；确认文件清单有 sha256/size/mode/readable |
| `directory_tree_complete` 失败 | 检查目录树/平表是否覆盖所有输入文件且 depth/role 正确；重跑 prep |
| `metadata_permission_coverage` 失败 | 每文件补 permission/source/metadata/mtime/directory/depth；批注补 source_file；检查 annotation_source |
| `version_diffs_recorded` 失败 | 确认同 version_stem 组有 versions[] 和 diffs[]；检查 `_v2/copy/final` 命名或重跑 prep |
| `operation_log_recorded` 失败 | 阶段字段缺、产物哈希不符或 replay 缺口；从 prep 起按顺序重跑，不手改日志 |
| `closed_loop_complete` 失败 | 补 claim 的 `annotation_ids` 引用已抽取批注，确认 entries/index 一致后重跑 build/check |
| `annotation_types_preserved` 失败 | 用受控类型；未知类型不自动改写，需改为 `other`；核对 type/color/quote 是否与 `annotations_source.json` 一致；保留 `color` 键与 `tags` 列表 |
| `annotation_anchors_verbatim` 失败 | 按 `annotation_id` 修 quote/page/doc 映射；跨段引文拆条；查看 `unresolved_annotations` |
| `entries_structured` 失败 | 补 `entry_id/title/summary/claims`；没有可写的条目就保留空并说明，不伪造 |
| `entry_states_valid` 失败 | 改为 `supported/inference/unresolved`；不确定用 `unresolved` |
| `entry_evidence_verbatim` 失败 | 按 claim id 修 `annotation_ids`/`evidence`；从原文复制逐字片段 |
| `links_explainable` 失败 | 修 `from/to/basis` 或补关联证据；每条关联必须有非空可解析 evidence 且 `basis_ok=true`（shared_topic/shared_document/shared_annotation/explicit_note 依据须实际成立） |
| `conflicts_flagged` 失败 | 补 `statement/evidence`；保留双方原文，不要只留一方 |
| `duplicates_flagged` 失败 | 运行 `an_build.py` 自动列出或手写 `duplicates[]`；每个重复批注/文件/条目组的全部成员都要覆盖；不得静默合并 |
| `missing_flagged` 失败 | 把缺失文件/未解析批注写入 `missing[]` 与 uncertainty；`notes.missing` 非空会降级 partial |
| `an_check.py` 非零 | 按 `work/checks.json` 点名项修 notes/annotations/输入后重跑 prep→build→check→assemble |
| `an_replay.py` rc=1 | 按 mismatches 区分阶段/产物被改（`stage_missing`/`stage_artifact_mismatch`/`output_hash_mismatch`）、输入被改（`input_hash`）、脚本与记录版本不一致（`script_hash`，需重生成记录）、重跑结果不一致（`replay_output`，查确定性/清理 work） |
| `an_assemble.py` rc=2 | 缺 checks.json 或硬伤；按顺序重跑 |

## 6. 自查

```powershell
D:\Python\python.exe -B tests\selftest.py          # 23/23 checks passed, rc=0
D:\Python\python.exe -B scripts\gain_compare.py --out-dir evidence-gain
D:\Python\python.exe -B scripts\an_replay.py --input <input> --work <work> --out <out>
D:\Python\python.exe -B scripts\an_search.py --work <work> --query "关键词"
```

真实输入检查：`result.json.status` 与 `checks.json.status` 一致（缺文件/`notes.missing`/软失败→`partial`，硬失败含未解析批注→`blocked`）；每个 annotation 的 `anchor_ok`（无页标记 `page=null`，原输入页见 `page_reported`）、每条 claim 的 `evidence[].quote_verified`；`directory_tree` 覆盖全部输入与目录层级（含空目录），每个文件有 permission/source/metadata；版本组有 versions/diffs；`duplicates` 覆盖所有重复批注/文件/条目组全部成员；`conflicts`/`missing` 在 `report.md` 可见；`search_index.entry_count == len(entries)`；中文查询可命中正文 n-gram（如 `钙钛矿`）；`operation_log.json` 四阶段/closed_loop 四步/跳过/失败/冲突/恢复齐全，`an_replay.py` rc=0（四阶段与 7 个确定性输出均核对）。

## 7. 资源表

| 资源 | 版本 | 安装方式 | 路径 | 来源 | 使用条件 |
|---|---|---|---|---|---|
| Python | 3.14.6（实测；需 ≥3.8） | 平台自带 | 运行时 | 平台容器 | 仅标准库 |
| `scripts/an_common.py` | 2026-12-23 | 包内文本 | `scripts/an_common.py` | 本包原创 | 被全部脚本导入 |
| `scripts/an_prep.py` | 2026-12-23 | 包内文本 | `scripts/an_prep.py` | 本包原创 | 需 `--input --work` |
| `scripts/an_build.py` | 2026-12-23 | 包内文本 | `scripts/an_build.py` | 本包原创 | 需 `library.json`/`notes.json`/`annotations.json` |
| `scripts/an_check.py` | 2026-12-23 | 包内文本 | `scripts/an_check.py` | 本包原创 | 需 prep/build 产物；硬失败 rc=1 |
| `scripts/an_assemble.py` | 2026-12-23 | 包内文本 | `scripts/an_assemble.py` | 本包原创 | 需 `checks.json` |
| `scripts/an_search.py` | 2026-12-23 | 包内文本 | `scripts/an_search.py` | 本包原创 | 需 `index.json`；支持 query/tag/topic |
| `scripts/an_replay.py` | 2026-12-23 | 包内文本 | `scripts/an_replay.py` | 本包原创 | 需 `operation_log.json` 与输入/输出目录；标准库子进程 |
| `scripts/gain_compare.py` | 2026-12-23 | 包内文本 | `scripts/gain_compare.py` | 本包原创（基线内嵌） | 标准库；临时目录运行，不联网 |
| `tests/selftest.py` | 2026-12-23 | 包内文本 | `tests/selftest.py` | 本包原创 | 标准库；临时夹具、复跑与变异副本 |
| `examples/minimal/` | 2026-12-23 | 文本示例 | `examples/minimal/` | 本包原创（示例，非正式案例结果） | 需将 `annotations.json`/`notes.json` 带入 work（`an_prep` 自动复制） |
| PyMuPDF（可选） | 本机实测 2.1；平台未锁定 | `python -m pip install pymupdf` | 运行时外部依赖 | 第三方 | 仅 PDF 文本层读取；缺失时记 `missing_inputs`，不猜内容 |
