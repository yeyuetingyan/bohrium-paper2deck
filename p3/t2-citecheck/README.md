# citation-fact-check

对稿件中的每条论断与引用逐条核验的轻量 Skill：先把稿件切成 claim 并抽取引用标记，再到被引来源中查找全文、页码和逐字引文，输出带 `{claim, source, page, quote, verdict, evidence}` 的清单与人工可读复核报告。

## 做什么 / 不做什么

- **做**：引用支持判定（supported / partially_supported / not_supported / not_verified）、页码与逐字引文核对、关键数字是否出现在被引来源、编造引用识别、逐条证据落点与复核清单。
- **不做**：论文润色、综述写作、数据建模、联网查新或替作者判断研究结论；不联网核对 DOI 元数据/撤稿状态（只依据输入材料文本）。
- **硬边界**：资料库与稿件参考文献表中找不到的引用写 `not_verified` + `fabricated_citation`；只有题录没有全文的来源写 `not_verified` + `source_text_missing`；不编造来源、页码、引文或数字。

## 怎么跑

```bash
# 1) 读取输入并抽取 claims / 来源（默认 /input -> /app/work）
python scripts/cite_prep.py --input /input --work /app/work

# 2) 逐条核验
python scripts/cite_verify.py --work /app/work

# 3) 独立一致性复核（失败时非零退出并点名）
python scripts/cite_check.py --work /app/work

# 4) 组装 result.json / claims_checklist.json / report.md
python scripts/cite_assemble.py --input /input --work /app/work --out /app/output
```

最小示例（纯文本示意，不是正式案例）：

```bash
python scripts/cite_prep.py --input examples/demo --work /tmp/citecheck-work
python scripts/cite_verify.py --work /tmp/citecheck-work
python scripts/cite_check.py --work /tmp/citecheck-work
python scripts/cite_assemble.py --input examples/demo --work /tmp/citecheck-work --out /tmp/citecheck-out
```

`examples/demo/manuscript.md` 故意包含一条编造引用 `[S404]` 和一条页码错位的 `[S2, p. 1]`；运行后可看到 `result.json` 点名这两条，输出仅作接口示意。

## 输入

- `/input/case.json`：可为空对象；识别 `case_id`、`task`、`sources`/`references`、`claims` 与 `output_contract`。
- `/input/task.md`（或 `task.txt` / `requirements.md`）：任务说明；读不到会记录警告。
- 稿件：`manuscript.md` / `draft.md` / `paper.json`（含 `claims` 列表）等；引用标记支持 `[S1]`、`[S1, p. 2]`、`(Author, 2024)`、`（作者，2024）`、`@key`。
- 来源：`sources.json` / `references.json`（条目含 `id`、`title`、`pages`/`text`、`doi`、`path` 等），或 `source*.md/txt/pdf`；PDF 有 PyMuPDF 时按页抽取，无 PyMuPDF 或扫描 PDF 记 `full_text_available=false`。

## 输出

- `result.json`：`case_id`、`status`、`summary`、`claims`、`findings`（每条含 `claim`、`claim_id`、`citation`、`source`、`page`、`quote`、`verdict`、`issue_type`、`severity`、`evidence`、`suggestion`）、`sources`、`uncertainty`、`checks`、`change_records`、`contract`。
- `claims_checklist.json`：完整逐条 checklist，便于二次程序处理。
- `report.md`：逐条表格 + 需要处理的问题 + 方法口径 + 未验证边界。
- `work/checks.json`：9 项独立一致性检查（引用存在性、字段、verdict 词表、quote/page 可复算、claim findings 完整性、claim 判定聚合、反向样例标签等）。

## 判定与阈值

- `supported`：有直接原文支持（逐字引文命中且页码一致，或保守词面支持度 ≥ 0.55 且数字齐全）。
- `partially_supported`：只部分支持、页码错位、数字缺失或词面支持度 0.30–0.55。
- `not_supported`：来源存在但不支撑（逐字引文找不到、支持度低于 0.30）。
- `not_verified`：来源找不到（`fabricated_citation`）、来源只有题录/全文不可读（`source_text_missing`）、没有引用标记（`no_citation`）或来源文本缺失。
- 问题类型：`fabricated_citation` / `page_mismatch` / `quote_mismatch` / `numeric_missing` / `weak_support` / `unsupported_claim` / `source_text_missing` / `no_citation` / `none`。详见 `references/verdict-rules.md`。

## 边界

- 词面支持度是保守筛查，不替代领域专家对语义的最终判断；同义改写、跨段推论、反讽需要人工复核。
- 只读取输入材料，不联网检索、不据标题补全文；PDF 文本层质量差时如实记录。
- 输入多份稿件/多个来源时按文件顺序处理；复杂引用格式若未识别，会作为 `no_citation` 明确暴露，而不是猜来源。

## 返修版新增（2026-12-22）

- 官方清单对齐：逐条含 `location / original_text / verdict / severity / suggestion`，六类问题 `fact_check / citation_support / method_design / statistical_reporting / argument_chain / academic_norms` 固定计数，`citation_exists` 与 `citation_supports` 分列，`verbatim_quote` + 页码定位。
- `RUNBOOK.md`：完整调用/输入输出/关键方法/适用条件/限制/失败处理/自查/脚本资源表。
- `EVIDENCE-GAIN.md` + `evidence-gain/`：同输入 base vs Skill 可复跑对照与原始输出；`scripts/gain_compare.py`。
- `examples/minimal/`：最小调用示例（**示例，非正式案例结果**）。
