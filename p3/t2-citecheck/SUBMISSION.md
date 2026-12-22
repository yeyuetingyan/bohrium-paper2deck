# SUBMISSION · citation-fact-check

## 好任务

科研稿件里“有一个引用”和“引用支持这句话”是两件事。审稿人和作者每天都要逐条回查：页码是否对应、逐字引文是否被改写、正文里的百分比/样本量是否真出现在被引段落中。现有通用 Agent 容易把“引用存在”当成“引用支持”，或给出看似合理但无法回原文的总体评价。本题要的是一个**逐条可回查**的引用与事实核验 Skill。

## 好作品

本包把核验拆成可复算的四步：`cite_prep.py` 抽取 claims 与按页来源、`cite_verify.py` 逐条给出四态 verdict 与 issue_type、`cite_check.py` 独立复核引文/页码/数字/聚合一致性、`cite_assemble.py` 输出 `result.json`（含 `{claim, source, page, quote, verdict, evidence}` 清单）与 `report.md`。

- 输入：`/input` 下的 `case.json`、`task.md`、稿件与 `sources.json`/文本/PDF 来源。
- 输出：逐条 finding + `claims_checklist.json` + `report.md` + `work/checks.json`；每条 finding 含官方条目化清单字段【位置 `location` / 原文 `original_text` / 判定 `verdict` / 严重度 `severity` / 修改建议 `suggestion`】、六类问题（事实核验 `fact_check` · 引用支持 `citation_support` · 方法设计 `method_design` · 统计报告 `statistical_reporting` · 论证链 `argument_chain` · 学术规范 `academic_norms`）、`citation_exists` 与 `citation_supports` 分列、页码 + 逐字 `verbatim_quote`；真实来源 finding 带来源路径、SHA-256、页码/匹配句与数字核对结果（找不到的引用键明写 `source_found=false`，不伪造哈希）。
- 硬约束：找不到引用键 → `not_verified` + `fabricated_citation`；逐字引文不在来源 → `quote_mismatch`；引文在另一页 → `page_mismatch` 并给出 `actual_page`；来源仅题录/无全文 → `source_text_missing`；绝不编造原文、页码或数字。

适用条件：可机读的稿件文本（Markdown/TXT/JSON）和带页面文本的来源资料；扫描 PDF 需先 OCR，否则明确标为不可读。

## 好效果

- 自检 `tests/selftest.py`：30/30 通过、rc=0；自造夹具含 1 条支持、1 条**编造引用**、1 条**页码错位**、1 条不支持，以及 sources.json 仅题录（不得读成 JSON 容器全文）与 `@key` 句末标点回归；断言逐条点名 C2/C3/C4；另断言官方清单字段、`citation_exists`/`citation_supports` 区分、六类问题计数（六类显式夹具全部可判）、内联来源 container path/SHA 与 claim severity 漂移被 `claim_verdict_consistent` 抓到。
- 使用增益对照（`EVIDENCE-GAIN.md`，可复跑 `scripts/gain_compare.py`，原始输出 `evidence-gain/t2-*.json`）：同输入下问题召回 +100.0 pp、定位召回 +100.0 pp，误判支持 −2、概念混淆 −2、字段完成度 +90.0 pp；人工返工 −34 条、重跑轮次 −1，墙钟 +0.6163 s（base 为确定性无 Skill 基线，非平台分数）。
- 负向注入：把 C2 改判 supported、清空 C1 quote、把 C1 supported quote 移到错误页码、删除 C2 编造 finding 后，`cite_check.py` 均非零退出并点名 C1/C2（`claim_findings_complete`、`reported_page_not_where_quote_occurs` 等）；变异测试把支持阈值降为 0 后，C4 从 `not_supported` 翻为 `supported`，证明断言不是“永远绿”。
- 对使用者：把逐条回查变成可排序、可筛选、可复核的 checklist；每条结论都能按 `evidence.locator` 回到来源页码与匹配句，减少重复翻查与“看起来像模像样但无法进流程”的审查结论。
- 边界透明：不联网、不据标题补全文；语义支持度是保守筛查，复杂改写留给人工复核并在 `uncertainty` 写明。
- 交付标准补齐：`RUNBOOK.md`（调用步骤/输入输出/关键方法/适用条件/限制/失败处理/自查/脚本资源表）、`examples/minimal/`（**示例，非正式案例结果**）。

## 公开作品链接

**评审无需登录即可打开：** https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t2-citecheck

（若仓库尚未同步本返修版，以 lead 发布到 `repo-sync\p3\t2-citecheck` 后的内容为准；本包作者未修改 `repo-sync\`。）
