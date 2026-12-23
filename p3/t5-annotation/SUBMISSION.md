# SUBMISSION · T5 阅读批注与知识沉淀（annotation）

## 好任务

科研阅读产物散落在 PDF 高亮、页边批注、手写标记与临时笔记里；一旦离开原文件，页码、上下文、批注类型和颜色含义就丢失，笔记也没有结构、无法检索。本题要求把阅读批注与笔记整理成**可复用、可检索的知识条目**：每条论断能指回原文具体页/段/逐字片段，批注类型与颜色保留，重复/版本/冲突/缺失显式记录，并能按关键词、标签、主题真实检索；同时保留文件哈希、权限与操作记录供复跑。

## 好作品

- 入口：`SKILL.md` 规定四条硬规矩（批注逐条回原文、保留类型与颜色、条目有证据、重复/冲突/缺失显式化）与四步 + 检索流程；`## 适用条件`/`## 异常处理` 覆盖空/缺文件、批注定位失败、类型越界、重复文件/批注、版本、冲突、无证据 claim 与检索无命中。
- 脚本：`an_prep.py` 盘点文件（path/type/size/sha256/mode/readable、页/段定位）并解析批注；`an_build.py` 解析 `annotation_ids`/直接证据、构建条目/关联/冲突/重复/缺失与检索索引；`an_check.py` 独立 13 项检查（12 硬 + 1 软）逐字回原文核验锚点与 claim 证据、重复/缺失覆盖、索引一致性；`an_assemble.py` 输出 `result.json`（合同字段在根上）、`knowledge_entries.json/csv`、`annotations.csv`、`search_index.json`、`report.md`；`an_search.py` 支持 query/tag/topic。
- 输入/输出：输入 `/input/case.json`、`task.md`、`materials/*`，可选 `annotations.json`、`notes.json`；中间 `work/library.json`、`work/notes.json`、`work/entries.json`、`work/index.json`、`work/checks.json`；最终 `/app/output/` 六类文件。
- 配套：`RUNBOOK.md`（调用/输入输出/关键方法/限制/失败处理/资源表）、`EVIDENCE-GAIN.md`（同输入可复跑对照）、`examples/minimal/`（**example，非正式案例结果**）、`probe.md`（官方评分表抄录）。

## 好效果

- 自检 `tests/selftest.py`：**18/18 checks passed，rc=0**。自造 4 个夹具实例/3 类场景：正常完整流程（4 种批注类型/颜色、2 条目/3 claims 逐字证据、1 关联、6 输出、英文与中文检索命中 K1）、缺失+冲突+重复+重复文件边界（空文件进 `missing`、冲突 CF1 保留双方证据、重复批注 A3/A5 与重复文件组显式标记、`status=partial` 且 checks/result 一致）、批注引文注入与坏证据引文（分别点名 `annotation_anchors_verbatim`/`A1` 与 `entry_evidence_verbatim`/`C3`）；变异测试把 `REQUIRE_EVIDENCE_QUOTE` 改为 False 后同一坏引文夹具由 rc1 转 rc0，证明断言非永绿。
- 同输入对照（`EVIDENCE-GAIN.md`，确定性无 Skill 基线，非平台分数）：能力覆盖 **+100.0 pp**、批注类型召回 **+100.0 pp**、条目证据召回 **+100.0 pp**、重复组标注 **+100.0 pp**、检索 Top-1 **+100.0 pp**；人工返工 **−16 条**、重跑 **−1 轮**；墙钟为单次测量开销（见 `evidence-gain/t5-gain.json` 与 `EVIDENCE-GAIN.md`）。原始输出在 `evidence-gain/t5-{base,skill,gain}.json`。
- 可靠性与边界：`an_prep.py` 不静默丢缺失/未解析批注；`an_assemble.py` 对硬伤给 `status=blocked` + rc=2，对缺失/未解析/`notes.missing` 给 `partial`（`checks.json.status` 一致）；重复条目/重复批注/重复文件自动检测并显式标注；`an_search.py` 支持中文 n-gram 与英文检索；`report.md` 保留冲突/重复/缺失/不确定性；不联网、不伪造原文或页码。
- 已知限制：PDF 仅文本层可选解析，扫描件 OCR 与坐标漂移校正未内置；无 page 标记时页字段为 null；批注类型/笔记语义由输入/Agent 判断；详见 `RUNBOOK.md`。

## 公开作品链接

**评审无需登录即可打开：** https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t5-annotation

（需 lead 将本包同步到 `repo-sync\p3\t5-annotation` 并推送；本包作者未修改 `repo-sync\`，未执行任何提交。）
