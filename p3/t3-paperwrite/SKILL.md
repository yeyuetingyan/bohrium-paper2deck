---
name: evidence-anchored-paper-writing
description: 依据给定科研材料、数据与文献完成可编辑的章节稿：先建材料索引，再按章节骨架写段落，把每条事实论断绑定到材料定位/引用页码/数字，未支持论断标红点名，缺页缺数据标 not_verified，绝不补造数据或引用。
---

# evidence-anchored-paper-writing

## 这个包解决什么

学术写作的失败往往不在“写得不顺”，而在**写得太顺却无处回查**：摘要里出现材料没有的数字，讨论里给了一个查不到的引用，方法里把缺失页补成确定步骤。本包把写作拆成有证据锚点的四步：

1. `pw_prep.py`：读取 `/input` 的 `case.json`、`task.md` 与材料，建立 `materials.json`（每条材料 id、文本、页码/段落/行定位、可抽出的数字、SHA-256；每条文献 key/title/year/doi/page/quote；所有缺失页/缺失数据进 `missing_inputs`）。
2. `pw_draft.py`：Agent 读完材料后把写作计划写到 `work/plan.json`（章节 → 段落 → claims + `evidence_ids` + `citations` + `numbers`），脚本解析 inline `[S1]`/`[S1, p. 2]` 标记并生成可编辑 `manuscript.md` 与 `draft.json`。没有 plan 时只从模板生成骨架并标 `partial`。
3. `pw_check.py`：逐条 claim 核验：证据/引用是否存在且可读、数字 token 是否真的出现在证据或引文文本、保守词面支持度是否过阈；不支持的 claim 以 `status=unsupported` + `severity=red` **点名**列入 `unsupported_claims`；缺页/缺数据/缺全文以 `not_verified` 记录；若草稿把未支持项标成 `verified=true`，硬失败退出 1。
4. `pw_assemble.py`：输出 `result.json`（镜像 `case.json.output_contract`）、`manuscript.md`、`report.md`；后者包含“红色未支持论断（不得作为结论）”、not_verified 清单和逐条定位表。

## Workflow

1. **只读输入**：先看 `/input/case.json`、`task.md` 和全部材料文件；不要依据文件名/领域标签假设内容。若 `/input` 有 `materials.json`/`evidence.json` 则按其中 `materials`/`citations`/`missing` 解析；没有时 `pw_prep.py` 会把文本/CSV 切成段落级材料（保留段落号或行号），不会替材料补页码。
2. **建材料索引**：
   ```bash
   python scripts/pw_prep.py --input /input --work /app/work
   ```
   产出 `work/materials.json` 与 `work/plan_template.json`。确认 `materials[].available=false` 的条目都进入 `missing_inputs`，记下 `material.id` 与 `citation.key`。
3. **写计划**：按 `case.json` 的 `sections`/`outline`（或 `plan_template.json`）建立 `work/plan.json`。每个段落写 `text`（可直接写 `[S1]` 或 `[S1, p. 2]` 引用标记），每个事实性 claim 写：
   - `claim_id`、`text`
   - `evidence_ids`（材料 id 列表；来自 `materials.json`）
   - `citations`（`{key, page, quote?}`；引文/页码必须来自材料）
   - `numbers`（把正文中的数字/单位/样本量显式列出，如 `"25%"`, `"n = 40"`, `"p = 0.01"`）
   只写材料支持的内容；材料缺页/缺数据时引用该材料并在 `evidence_ids` 保留它，让检查标 `not_verified`；不要为了“完整”补不存在的数字或文献。结构见 `references/plan-schema.md`。
4. **渲染草稿**：
   ```bash
   python scripts/pw_draft.py --work /app/work
   ```
   写出 `work/draft.json` 与 `work/manuscript.md`。段落文字保持可编辑；每条 claim 已解析出 `evidence`、`citations`、`number_tokens`。
5. **证据核验**：
   ```bash
   python scripts/pw_check.py --work /app/work
   ```
   查看 `work/checks.json`：`unsupported_claims`（`severity=red`）逐条点名，`not_verified` 记录缺页/缺数据/缺全文；正常 review findings 不阻止退出，但若 `draft.json` 把未支持 claim 标成 `verified=true`，会以非零退出并点名。
6. **组装交付**：
   ```bash
   python scripts/pw_assemble.py --input /input --work /app/work --out /app/output
   ```
   输出 `/app/output/result.json`、`manuscript.md`、`report.md`。若存在红色项或 not_verified，`result.status` 如实为 `partial`，在 `uncertainty` 与报告保留；修复后重跑 2–6 才能把状态提升为 `ok`。
7. **人工复核**：逐条处理 `unsupported_claims`（删除、收窄、补真实证据）与 `not_verified`（补页/数据/全文）；不要把红色项或 not_verified 改写成确定结论，也不要改小校验阈值绕过。

## Validation

1. `python tests/selftest.py` 必须打印 `32/32 checks passed` 且 `rc=0`；夹具含 1 条 supported（C1）、1 条**数字缺失的未支持 claim**（C2，红）、1 条**缺页**（C3，not_verified missing_page）、1 条**缺数据**（C4，not_verified data_missing）、1 条**编造引用**（C5，红 fabricated_citation）、1 条弱支持（C6，红 weak_support）、1 条方括号数字不被误删的 C7（红 number_not_in_materials）。
2. 断言结果 JSON 与报告点名红色项：`unsupported_claims` 至少包含 C2/C5/C6 且 `severity=red`；`report.md` 含 `RED C2`、`RED C5`；C3/C4 的 reasons 分别含 `missing_page`/`data_missing`，`not_verified` 同时含输入缺口与 claim 级记录；inline 引用页码 `[S1, p. 2]` 不得被当成正文数字，而 `[90%]` 等普通方括号数字必须保留并被数字核对抓到（C7）；`fact_consistency` 含样本量 `n = 40`、统计量 `p = 0.01`、DOI 来源落点，`material_index` 每行含 supports/redundancy/conflict/missing，稿件保留 `###` 子标题、`**Figure 1.**`、`**Table 1.**` 与 `citation_format`。
3. 断言 C1 被标 `supported` 且带 material/citation 定位；`manuscript.md` 为可编辑 Markdown，含 `## Results` 与数字；`result.json` 镜像 `case.json.output_contract` 字段（额外未映射字段列入 `contract.unresolved`）；伪造 plan quote 与错误 citation page 均被红色点名（`quote_mismatch`/`citation_page_mismatch`）。
4. 负向注入：在临时副本把 C2 的 `verified` 改成 `true` 后运行 `pw_check.py`，必须非零退出、点名 `verified_flags_match_checks` 与 `C2`；自检另验证伪造 quote 与错误页码的 probe 夹具均被抓。
5. 变异测试：把临时副本 `pw_check.py` 的 `SUPPORT_THRESHOLD = 0.35` 改为 `0.0`，C6（无数字、低词面重叠）必须从 `unsupported(red)` 翻成 `supported`，证明阈值断言有效；C2 因数字缺失仍保持红色。
6. 自检检查包体：≤50 文件、单文件 ≤500 KB、总量 ≤2 MB、纯文本（无 png/pdf/pptx/docx/pyc）、无 `__pycache__`。
7. 任意真实输入核查 `work/checks.json`：`status=pass`、无 `hard_failures`；逐条看 `unsupported_claims` 与 `not_verified` 是否都有定位/原因；无证据的句子不得进入结论段。

## 适用条件

- 输入有可用的材料文本/表格/JSON（`materials.json`/`evidence.json` 或原始文件），含可用/缺失、页码/段落/行定位、引用元数据与可选 DOI。
- Agent 能按材料写 `work/plan.json`（章节、段落、claims、evidence_ids、citations、numbers；可选 figures/tables 与 citation_format）。
- 需要输出可继续编辑的章节稿（保留章节层级、图注/表注编号、引用格式）+ 事实一致性表（数值/单位/样本量/DOI 来源）+ 材料索引（支撑/冗余/冲突/缺失）。
- 不适用：联网核验文献元数据、Word/PDF 排版、领域语义审稿、无任何材料的开放式创作；缺页/缺数据必须保留 `not_verified`。

## 异常处理

- `pw_prep.py`：非法/缺失材料文件、空路径记 warnings 与 `missing_inputs`；不补造页码/全文。
- `pw_draft.py`：无 plan 时写模板并 `partial`；plan 引用的 evidence/citation 找不到时保留 id 并在 `pw_check.py` 标红/缺失，不静默替换。
- `pw_check.py`：硬失败（`verified=true` 与检查冲突、supported 无 locator、0 claim）非零退出并点名；按 `FAIL <check>` 修 plan/材料后重跑。
- 数字/单位：`number_not_in_materials` 红；缺页/缺数据/缺全文：`not_verified`（amber）并写明 `missing_page`/`data_missing`/`citation_*` 原因。
- 引用：plan 自带 quote 不能替代输入 quote；伪造 quote / 错误 page / 缺 key 分别标 `quote_mismatch` / `citation_page_mismatch` / `fabricated_citation`。
- `pw_assemble.py`：缺 `checks.json` 返回 2；请先跑检查；输出目录不可写/参数错误则非零退出并在 `RUNBOOK.md` 失败处理表定位。
- 任何无法核验的项写入 `uncertainty`/`not_verified`，不得为了 `status=ok` 删除缺口。

## Failure modes

| 症状 | 动作 |
|---|---|
| `no_evidence_anchor`（红） | 该 claim 既无 `evidence_ids` 也无 `citations`；补材料定位/引用，或删去/改为明确的作者推断（不能当事实结论）。 |
| `number_not_in_materials`（红） | 正文数字/单位/样本量在被引证据或引文中找不到；核对数字与单位，改回材料里的值，不能保留“大概对”的数字。 |
| `weak_support`（红） | 证据文本与论断词面支持度低于阈值或方向不一致；收窄论断、换直接证据，或补充材料定位；不要靠同义词堆叠过阈值。 |
| `fabricated_citation`（红） | `citations[].key` 在材料文献库找不到；删除该引用或换成材料中真实条目，不能编造作者/年份/DOI。 |
| `evidence_not_found`（红） | `evidence_ids` 指向不存在的材料 id；回到 `materials.json` 核对 id，不要猜。 |
| `missing_evidence` + `missing_page` / `data_missing`（not_verified） | 材料页/数据未提供；保留 `not_verified`，在稿件中明确标缺口，不补页、不造表。 |
| `citation_page_missing` / `citation_fulltext_missing` / `citation_quote_missing`（not_verified） | 文献只有题录或没有页码/引文；只能标 not_verified，不把题录当作已读全文。 |
| `verified_flags_match_checks` 硬失败 | 草稿声明 `verified=true` 但检查未支持；以检查结果为准，降级/删除该 claim，不能改脚本或阈值绕过。 |
| `plan_missing_used_empty_template` | 还没有写 `work/plan.json`；按 `plan_template.json` 与 `references/plan-schema.md` 补齐章节/段落/证据后再跑。 |
| `pw_check` 非零但无 RED | 查看 `FAIL <check>`：多半是 `verified=true` 与未支持冲突或 supported claim 缺少 locator；修数据后重跑。 |
| 材料超长/多文件 | 先只索引与任务相关材料，但保留文件清单与缺失声明；不要把未读到的内容写成事实。 |
