# STATUS · T5 annotation（2026-12-23）

- 任务：`challenge-c050aaed` 阅读批注与知识沉淀（资料管理赛道；`TASK-P3-WAVE2-INDEX-2026-12-23.md` / `TASK-T5-annotation-2026-12-23.md`）
- 状态：**三轮盲验完成：技术项与包体通过，第三轮结论为有条件通过（唯一提交阻塞：GitHub 链接当前 404，需 lead 同步推送）；自检 18/18 rc=0；未提交（不得由作者提交）**
- 目录：`bohrium\p3\t5-annotation\`

## 新增文件清单

| 路径 | 作用 |
|---|---|
| `SKILL.md` | 主体（四条硬规矩 / 适用条件 / 四步+检索流程 / 输入输出 / 异常处理 / Validation / Failure modes） |
| `EVIDENCE-GAIN.md` + `evidence-gain/t5-{base,skill,gain}.json` + `scripts/gain_compare.py` | 同输入对照证据与原始输出 |
| `RUNBOOK.md` | 完整调用、输入输出、关键方法、限制、失败处理、自查、资源表 |
| `examples/minimal/` | `README.md`、`sample_output.md`、`case.json`、`task.md`、`materials/article.md`、`materials/article_copy.md`、`annotations.json`、`notes.json`（**example，非正式案例结果**） |
| `scripts/` | `an_common.py`、`an_prep.py`、`an_build.py`、`an_check.py`、`an_assemble.py`、`an_search.py`、`gain_compare.py` |
| `tests/selftest.py` | 4 个夹具实例/3 类场景 + 负向注入 + 变异 + 包体卫生 |
| `probe.md` | 官方题面评分维度与交付要求抄录 |
| `SUBMISSION.md` / `GITHUB_URL.txt` / `README.md` | 提交说明（含“评审无需登录即可打开”+链接）、链接文件、目录说明 |

## 验收结果

- **自检**：`tests/selftest.py` → **18/18 checks passed，rc=0**。
  - 夹具 A（正常）：prep/build/check/assemble rc=0、status=ok、13/13 checks pass、批注类型/颜色保留（highlight/underline/margin/handwriting）、2 条目/3 claims 证据逐字通过、1 关联、6 输出文件、合同根字段镜像、英文 `efficacy` 与中文 `小鼠` 检索均返回 K1。
  - 夹具 B（边界：缺失+冲突+重复+重复文件）：空文件 `materials/z_extra.txt` 进 `missing`，冲突 `CF1` 保留双方证据，重复批注 `A3/A5` 与重复文件组显式标记，`status=partial` 且 `checks.json.status=partial`，检查全 pass。
  - 夹具 C（负向注入）：把批注 A1 引文 `45%` 改为 `46%` → `an_check` rc=1、`an_assemble` rc=2/`blocked`，点名 `annotation_anchors_verbatim` + `A1`（并连带 `entry_evidence_verbatim` 点名 C1）；保留 `missing` 未解析批注。
  - 变异：坏证据引文夹具原 `entry_evidence_verbatim` 硬失败（点名 C3）；把 `REQUIRE_EVIDENCE_QUOTE=True` 改为 `False` 的临时副本后 rc=1→rc=0。
- **第一轮盲验发现已修**：`checks.json.status` 与 `result.json.status` 统一（缺失/未解析/软失败/`notes.missing`→partial）；重复条目按规范化标题/摘要自动检测，`duplicates_flagged` 要求重复批注/文件/条目组全部成员覆盖；`annotations_source.json` 快照用于独立核验 type/color/quote；中文 2–4 字 n-gram 索引与检索（`钙钛矿`/`小鼠` 可命中）；`shared_topic` 等所有 link 必须有可解析证据；unknown type 文档改为“检查硬失败、改为 other”；`materials/README.md` 不再被跳过；PyMuPDF 资源表按本机 2.1 标注；`t5-skill.json` 已重生成。
- **增益对照**（确定性无 Skill 基线，非平台分数）：能力覆盖 **+100.0 pp**、批注类型召回 **+100.0 pp**、条目证据召回 **+100.0 pp**、重复组标注 **+100.0 pp**、检索 Top-1 **+100.0 pp**；人工返工 **−16 条**、重跑 **−1 轮**；墙钟 **+0.7978 s**（单次测量；base 0.0 s vs skill 0.7978 s）。
- **包体预检**：**27 文件 / 总 148268 B / 最大 15,077 B（evidence-gain/t5-skill.json）**；≤50 / 单文件 ≤500KB / 总 ≤2MB / 纯文本 / `__pycache__` 0 / 无二进制/符号链接/NUL/非 UTF-8。
- **官方五样对齐**：SKILL.md（含适用条件、异常处理）✔ · EVIDENCE-GAIN.md（可复跑命令+结果表+原始输出）✔ · RUNBOOK.md（含资源表）✔ · examples/minimal（显式标注示例）✔ · scripts + tests/selftest.py（rc=0、注入、变异）✔ · GITHUB_URL.txt（第一行链接）✔ · probe.md ✔ · SUBMISSION.md ✔。

## 已知边界与待办

- **三轮盲验**：`BLIND-T5-annotation-2026-12-23.md`（初验，有条件通过并指出状态/重复/颜色/中文检索等）→ `BLIND-T5-annotation-2026-12-23-r2.md`（复审，第一轮项关闭，新指出摘要重复、快照删除等）→ `BLIND-T5-annotation-2026-12-23-r3.md`（第三轮，18/18、27 文件、摘要重复自动检测、快照缺失/部分覆盖/重复组部分成员均点名、中文检索与文档一致；技术项通过）。三轮均未修改被审包、未提交。
- **剩余风险（第三轮）**：`annotations_source.json` 为 `[]` 或漏成员时无法发现未覆盖 ID 的颜色改动（正常 prep 生成完整快照；删除/`{}` 会硬失败）；中文 2–4 字 n-gram 长词过召回、单字多数不命中（RUNBOOK 已披露）；`--tag`/`--topic` 与 query 并用为并集加分而非过滤；墙钟单次测量不可逐位复现；平台隐藏案例/真实 LLM 增益/平台容器未验证。
- **GitHub 链接**：`https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t5-annotation` 第三轮匿名实测仍 404（仓库根 200）；需 lead 同步推送后未登录复测；本包不触碰 `repo-sync\`。
- GitHub 链接 `https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t5-annotation` 当前匿名访问仍 404；需 lead 同步 `repo-sync` 并推送后以未登录窗口复测，本包不触碰 `repo-sync\`。
- PDF 仅当文本层可读时可选解析，扫描件 OCR/坐标漂移校正未内置；无页标记时 page=null；批注类型/笔记语义由输入/Agent 判断；不联网核验文献；颜色/类型/引文一致性只能相对 `work/annotations_source.json` 核验（若全部中间文件被同步改写需重跑 prep）。
- 本包未触碰 `repo-sync\`、`bohrium\p2\` 与已交付 p3 包，未执行任何提交。
