# SUBMISSION · T5 阅读批注与知识沉淀（annotation）

## 好任务

科研阅读产物散落在 PDF 高亮、页边批注、手写标记与临时笔记里；一旦离开原文件，页码、上下文、批注类型和颜色含义就丢失，笔记也没有结构、无法检索。本题要求把阅读批注与笔记整理成**可复用、可检索的知识条目**：每条论断能指回原文具体页/段/逐字片段，批注类型与颜色保留，重复/版本/冲突/缺失显式记录，并能按关键词、标签、主题真实检索；同时保留文件哈希、权限与操作记录供复跑。

## 好作品

- 入口：`SKILL.md` 规定六条硬规矩（批注逐条回原文、保留类型与颜色、条目有证据、重复/冲突/缺失显式化、完整性覆盖文件类型/元数据/目录层级/重复/版本差异/权限来源、闭环与复跑可核验）与四步+检索+复跑流程；`## 适用条件`/`## 异常处理` 覆盖空/缺文件、权限不足、批注定位失败、类型越界、重复文件/批注、版本差异、冲突、无证据 claim、闭环断裂、操作日志/产物被改与复跑不一致。
- 脚本：`an_prep.py` 盘点目录树、文件（type/extension/size/sha256/mode/permission/source/metadata/mtime/directory/depth、页/段定位）、批注来源、重复/版本差异（versions + diffs）并解析批注；`an_build.py` 解析 `annotation_ids`/直接证据、计算 `links[].basis_ok`、构建条目/关联/冲突/重复/缺失与检索索引；`an_check.py` 独立 18 项检查（17 硬 + 1 软，含目录树/元数据权限来源/版本差异/操作记录/闭环四步/关联依据/逐字证据/索引一致性）；`an_assemble.py` 输出 `result.json`（合同字段在根上）、`knowledge_entries.json/csv`、`annotations.csv`、`search_index.json`、`library_manifest.json`、`operation_log.json`、`report.md`（含 closed_loop 四步与跳过/失败/冲突/恢复记录）；`an_replay.py` 按记录核对输入/脚本/输出哈希并重跑比对；`an_search.py` 支持 query/tag/topic。
- 输入/输出：输入 `/input/case.json`、`task.md`、`materials/*`（md/txt/csv/tsv/json/yaml/log/html/docx/PDF 文本层），可选 `annotations.json`、`notes.json`；中间 `work/library.json`、`work/notes.json`、`work/entries.json`、`work/index.json`、`work/operation_log.json`、`work/checks.json`；最终 `/app/output/` 8 类文件。
- 配套：`RUNBOOK.md`（调用/输入输出/关键方法/限制/失败处理/资源表）、`EVIDENCE-GAIN.md`（同输入可复跑对照）、`examples/minimal/`（**example，非正式案例结果**）、`probe.md`（官方评分表抄录）。

## 好效果

- 自检 `tests/selftest.py`：**23/23 checks passed，rc=0**。自造 4 个夹具实例/3 类场景：正常完整流程（4 种批注类型/颜色、2 条目/3 claims 逐字证据、1 关联 `basis_ok=true`、8 输出、目录/元数据/权限/来源、replay rc=0、英文与中文检索命中 K1）、缺失+冲突+重复+重复文件+双版本边界（空文件进 `missing`、冲突 CF1 保留双方证据、重复批注 A3/A5 与重复文件组显式标记、`article.md`/`article_copy.md`/`article_v2.md` 版本组含 `identical_copy` 与 `content_changed` diff、`status=partial` 且 checks/result 一致、操作记录四类事件齐全）、批注引文注入与坏证据引文（分别点名 `annotation_anchors_verbatim`/`A1` 与 `entry_evidence_verbatim`/`C3`）；变异测试把 `REQUIRE_EVIDENCE_QUOTE` 改为 False 后同一坏引文夹具由 rc1 转 rc0；复跑篡改测试修改 `knowledge_entries.json` 后被 `an_replay.py` 点名 `stage_artifact_mismatch:assemble:knowledge_entries.json` 与 `output_hash_mismatch:knowledge_entries.json`；修改状态检查阶段哈希/删空阶段也会被 `stage_artifact_mismatch`/`stage_missing` 抓到。
- 同输入对照（`EVIDENCE-GAIN.md`，确定性无 Skill 基线，非平台分数）：能力覆盖 **+100.0 pp**（10 项含版本差异/目录权限来源/闭环操作记录/replay）、批注类型召回 **+100.0 pp**、条目证据召回 **+100.0 pp**、重复组标注 **+100.0 pp**、检索 Top-1 **+100.0 pp**；核验通过 **0/18 → 18/18**；人工返工 **−20 条**、重跑 **−1 轮**；墙钟为单次测量开销（见 `evidence-gain/t5-gain.json` 与 `EVIDENCE-GAIN.md`）。原始输出在 `evidence-gain/t5-{base,skill,gain}.json`。
- 可靠性与边界：`an_prep.py` 不静默丢缺失/未解析批注，目录/权限/来源/版本差异全部结构化（空目录也入树，权限不足/打开失败文件保留元数据并按 `partial` 降级）；`an_assemble.py` 对硬伤给 `status=blocked` + rc=2，对缺文件/`notes.missing` 给 `partial`（`checks.json.status` 一致）；重复条目/重复批注/重复文件自动检测并显式标注；`an_search.py` 支持中文 n-gram 与英文检索；`report.md` 保留冲突/重复/缺失/版本/操作记录/不确定性；不联网、不伪造原文或页码（无页标记 `page=null`）。
- 已知限制：PDF 仅文本层可选解析，扫描件 OCR 与坐标漂移校正未内置；DOCX/HTML 仅抽文本不解析批注对象/坐标；无 page 标记时页字段为 null；批注类型/笔记语义由输入/Agent 判断；`an_replay.py` 依赖记录中的脚本/输入哈希；详见 `RUNBOOK.md`。

## 公开作品链接

**评审无需登录即可打开：** https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t5-annotation

（需 lead 将本包同步到 `repo-sync\p3\t5-annotation` 并推送；本包作者未修改 `repo-sync\`，未执行任何提交。）
