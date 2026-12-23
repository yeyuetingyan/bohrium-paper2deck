# STATUS · T5 annotation（2026-12-23）

- 任务：`challenge-c050aaed` 阅读批注与知识沉淀（资料管理赛道；`TASK-P3-WAVE2-INDEX-2026-12-23.md` / `TASK-T5-annotation-2026-12-23.md`）
- 状态：**第四轮盲验完成并修复：r4 指出的权限文件/四阶段日志校验/diff_truncated/空目录/无页标记/空关联/回退源元数据等缺口均已关闭；r4b 独立复核通过，自检 23/23 rc=0；公开链接已 200 但远端 README 仍是旧版，需 lead 同步推送当前包；未提交（不得由作者提交）**
- 目录：`bohrium\p3\t5-annotation\`

## 新增文件清单

| 路径 | 作用 |
|---|---|
| `SKILL.md` | 主体（六条硬规矩 / 适用条件 / 四步+检索+复跑流程 / 输入输出 / 异常处理 / Validation / Failure modes） |
| `EVIDENCE-GAIN.md` + `evidence-gain/t5-{base,skill,gain}.json` + `scripts/gain_compare.py` | 同输入对照证据与原始输出 |
| `RUNBOOK.md` | 完整调用、输入输出、关键方法、限制、失败处理、自查、资源表 |
| `examples/minimal/` | `README.md`、`sample_output.md`、`case.json`、`task.md`、`materials/article.md`、`materials/article_copy.md`、`annotations.json`、`notes.json`（**example，非正式案例结果**） |
| `scripts/` | `an_common.py`、`an_prep.py`、`an_build.py`、`an_check.py`、`an_assemble.py`、`an_search.py`、`an_replay.py`、`gain_compare.py` |
| `tests/selftest.py` | 4 个夹具实例/3 类场景 + 负向注入 + 变异 + 复跑篡改 + 包体卫生 |
| `probe.md` | 官方题面评分维度与交付要求抄录 |
| `SUBMISSION.md` / `GITHUB_URL.txt` / `README.md` | 提交说明（含“评审无需登录即可打开”+链接）、链接文件、目录说明 |

## 验收结果

- **自检**：`tests/selftest.py` → **23/23 checks passed，rc=0**。
  - 夹具 A（正常）：prep/build/check/assemble rc=0、status=ok、18/18 checks pass、批注类型/颜色保留（highlight/underline/margin/handwriting）、2 条目/3 claims 证据逐字通过、1 关联 `basis_ok=true`、8 输出文件（含 `library_manifest.json`、`operation_log.json`）、目录树/权限/来源/replay 字段齐全、合同根字段镜像、英文 `efficacy` 与中文 `小鼠` 检索均返回 K1；`an_replay.py` rc=0。
  - 夹具 B（边界：缺失+冲突+重复+重复文件+双版本+空目录）：空文件 `materials/z_extra.txt` 进 `missing`，冲突 `CF1` 保留双方证据，重复批注 `A3/A5` 与重复文件组显式标记，`article.md`/`article_copy.md`/`article_v2.md` 版本组含 `identical_copy` 与 `content_changed` diff，空目录 `materials/empty_dir` 进入目录树（depth=2、file_count=0）；`status=partial` 且 `checks.json.status=partial`，18 项检查全 pass；操作日志四阶段与 skipped/failures/conflicts/recoveries 均记录；`an_replay.py` rc=0 且篡改 `knowledge_entries.json` 后点名 `stage_artifact_mismatch:assemble:knowledge_entries.json` 与 `output_hash_mismatch`。
  - 夹具 C（负向注入）：把批注 A1 引文 `45%` 改为 `46%` → `an_check` rc=1、`an_assemble` rc=2/`blocked`，点名 `annotation_anchors_verbatim` + `A1`（并连带 `entry_evidence_verbatim` 点名 C1）；保留 `missing` 未解析批注（硬失败为 `blocked`，不是 `partial`）。
  - 夹具 D（变异）：坏证据引文夹具原 `entry_evidence_verbatim` 硬失败（点名 C3）；把 `REQUIRE_EVIDENCE_QUOTE=True` 改为 `False` 的临时副本后 rc=1→rc=0。
- **本轮新增（用户最新口径）**：`an_prep.py` 增加目录树/层级（含空目录）、文件类型/元数据/权限/来源、跳过文件、批注源格式/哈希（Markdown 回退带 `doc_hashes`）、版本组 `versions[]`+`diffs[]`（`diff_truncated` 按预览条数正确计算）、`coverage`，权限不足/打开失败文件 `readable=false`+`sha256=null` 保持 `partial`；`an_build.py` 增加 `links[].basis_ok/basis_reason` 与阶段记录；`an_check.py` 新增 `directory_tree_complete`/`metadata_permission_coverage`/`version_diffs_recorded`/`operation_log_recorded`/`closed_loop_complete` 五个硬检查（多条目时不得全空关联）并强化 `links_explainable`/`annotations_source` 快照成员校验，共 18 项（17 硬 + 1 软）；`an_assemble.py` 输出 8 文件（新增 `library_manifest.json`、`operation_log.json`），记录四阶段、closed_loop 四步、跳过/失败/冲突/恢复与 replay；新增 `an_replay.py` 核对四阶段顺序/各阶段产物与输入/脚本/输出哈希并重跑 7 个确定性输出；自检由 18/18 扩至 23/23，增益对照能力项扩至 10 项、checks 18/18。
- **第四轮盲验（r4）发现与修复**：r4 确认 23/23、28 文件、自造藻类夹具 18/18、目录/元数据/版本/闭环/四阶段齐全、四类合法 link 均 `basis_ok=true`、坏批注/坏证据/`REQUIRE_EVIDENCE_QUOTE=False` 变异/输出篡改均命中。已修：权限不足文件改记 `readable=false`/`sha256=null` 并降级 `partial`（不再硬失败）；`an_replay.py` 强制核对四阶段顺序/存在性/各阶段产物哈希（改 check/assemble 哈希或删空 stages 会失败）；`diff_truncated` 按实际预览行数算；空目录进入目录树/平表；无页标记文本 `page=null` 且输入页只留 `page_reported`；多条目全空关联由 `closed_loop_complete` 硬失败、blocked 时闭环步骤标 `blocked`；Markdown 回退 `annotation_source` 带 `doc_hashes`；文档状态口径统一。剩余：远端 README 仍未同步当前版本。
- **第一轮盲验发现已修**：`checks.json.status` 与 `result.json.status` 统一（缺失/未解析/软失败/`notes.missing`→partial）；重复条目按规范化标题/摘要自动检测，`duplicates_flagged` 要求重复批注/文件/条目组全部成员覆盖；`annotations_source.json` 快照用于独立核验 type/color/quote；中文 2–4 字 n-gram 索引与检索（`钙钛矿`/`小鼠` 可命中）；`shared_topic` 等所有 link 必须有可解析证据；unknown type 文档改为“检查硬失败、改为 other”；`materials/README.md` 不再被跳过；PyMuPDF 资源表按本机 2.1 标注；`t5-skill.json` 已重生成。
- **增益对照**（确定性无 Skill 基线，非平台分数）：能力覆盖 **+100.0 pp**（10 项，含版本差异/目录权限来源/闭环操作记录/replay）、批注类型召回 **+100.0 pp**、条目证据召回 **+100.0 pp**、重复组标注 **+100.0 pp**、检索 Top-1 **+100.0 pp**；核验 **0/18 → 18/18**；人工返工 **−20 条**、重跑 **−1 轮**；墙钟 **+1.2444 s**（单次测量；base 0.0 s vs skill 1.2444 s，见 `evidence-gain/t5-gain.json`）。
- **包体预检（最终）**：**28 文件 / 总 275613 B / 最大 54,791 B（evidence-gain/t5-skill.json）**；≤50 / 单文件 ≤500KB / 总 ≤2MB / 纯文本 / `__pycache__` 0 / 无二进制/符号链接/NUL/非 UTF-8。
- **官方五样对齐**：SKILL.md（含适用条件、异常处理、六条硬规矩与闭环/复跑）✔ · EVIDENCE-GAIN.md（可复跑命令+结果表+原始输出）✔ · RUNBOOK.md（含资源表）✔ · examples/minimal（显式标注示例）✔ · scripts + tests/selftest.py（rc=0、注入、变异、复跑篡改）✔ · GITHUB_URL.txt（第一行链接）✔ · probe.md ✔ · SUBMISSION.md ✔。

## 已知边界与待办

- **盲验历史**：`BLIND-T5-annotation-2026-12-23.md`（初验，有条件通过并指出状态/重复/颜色/中文检索等）→ `BLIND-T5-annotation-2026-12-23-r2.md`（复审，第一轮项关闭，新指出摘要重复、快照删除等）→ `BLIND-T5-annotation-2026-12-23-r3.md`（第三轮，18/18、27 文件、摘要重复自动检测、快照缺失/部分覆盖/重复组部分成员均点名、中文检索与文档一致；技术项通过）→ `BLIND-T5-annotation-2026-12-23-r4.md`（第四轮，23/23、28 文件/266895 B、自造藻类夹具 18/18、7 个确定性输出 replay 一致、四类合法 link 通过、坏批注/坏证据/变异/输出篡改命中；指出 8 项缺口）→ `BLIND-T5-annotation-2026-12-23-r4b.md`（聚焦复核，23/23、28 文件/275049 B、自造完整夹具 18/18；空目录入树、`diff_truncated` 正确、无页文本 `page=null`/`page_reported`、Markdown 回退 `doc_hashes`、四阶段篡改/删空 stages 被 replay 点名、多条目空关联硬失败且 blocked 闭环状态正确、ACL 拒绝读文件降级 `partial` 均通过；指出 `operation_log_recorded` 仍只核 extract/structure 属设计分工并已补文档说明）。五轮均未修改被审包、未提交。
- **剩余风险**：中文 2–4 字 n-gram 长词过召回、单字多数不命中（RUNBOOK 已披露）；`--tag`/`--topic` 与 query 并用为并集加分而非过滤；墙钟单次测量不可逐位复现；无页标记时显式输入页仅存 `page_reported`；Markdown 回退源以 `doc_hashes` 记录来源文档；权限不足/空文件/不支持类型按 `partial` 降级但仍保留原因；平台隐藏案例/真实 LLM 增益/平台容器未验证；`an_replay.py` 需保留输入与 work 目录以核对全部阶段产物哈希。
- **GitHub 链接**：`https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t5-annotation` 本轮匿名返回 200（不再 404），但公开 README 仍是旧版（未含 23/23、`an_replay`、`library_manifest` 等本轮内容）；需 lead 将当前包同步到 `repo-sync\p3\t5-annotation` 并推送后复测；本包未触碰 `repo-sync\`。
- PDF 仅当文本层可读时可选解析，扫描件 OCR/坐标漂移校正未内置；无页标记时 page=null；批注类型/笔记语义由输入/Agent 判断；不联网核验文献；颜色/类型/引文一致性只能相对 `work/annotations_source.json` 核验（若全部中间文件被同步改写需重跑 prep）。
- 本包未触碰 `repo-sync\`、`bohrium\p2\` 与已交付 p3 包，未执行任何提交。
