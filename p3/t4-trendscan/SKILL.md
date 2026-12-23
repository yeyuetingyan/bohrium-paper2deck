---
name: trendscan-research-frontier
description: 从给定科研材料与文献记录中做研究前沿与趋势分析：产出时间趋势、主题演化、代表性工作、研究空白四类可检查产物，附证据矩阵（文献 + 段落 + 逐字引文）、三态标注（直接支持/合理推断/无法确定）、冲突与缺失记录，并用可复算统计脚本核验。用于“研究前沿/趋势分析/领域综述/选题评估”等任务；不用于联网检索全文、论文润色或凭标题补造年份/引用。
---

# trendscan-research-frontier

## 四条硬规矩（先读）

1. **四类产物齐全且可检查**：`trends`（时间趋势/前沿判断）、`topic_evolution`（主题演化）、`representative_works`（代表性工作）、`gaps`（研究空白）缺一不可；趋势与空白还必须给出可回查 `stats.json` 的 `stat_basis[]`。
2. **每条判断有证据落点**：证据必须是 `doc_id + locator/para_id + 逐字 quote`，脚本回原段落逐字核验；没有证据的判断不写成直接结论。
3. **三态必须显式**：`directly_supported`（材料直接支持）/ `reasonable_inference`（合理推断）/ `cannot_determine`（无法确定）。年份缺失、材料缺失、证据冲突要写入 `uncertainty`/`conflicts`，不得把“材料没写”写成“领域空白”。
4. **空白必须有排除证据**：每个 gap 必须给 `exclusion_evidence`（已有材料说明缺失/局限的逐字片段）与 `search_scope`；代表作不能只按总被引排序（`selection_basis` 要说明阶段覆盖/方法首创等依据）。
5. **五种官方常见错误是硬门**：`ts_check.py` 的 `anti_pattern_guards` 对“前 N 条当前沿”“关键词热度当趋势”“换术语当新兴主题”“引用数最高当代表作”“没检索到当空白”逐一判失败并点名 pattern（含自然中文/英文变体与 `canonical_topic` 必填，不回落 `topic`；这是词面+结构硬门，不替代领域语义审查）；`statistical_support` 对 `stat_basis` 与 `stats.json` 不一致硬失败。

## 适用条件

- 输入为 `/input/case.json`、`task.md` 与 `materials/` 下的文本材料（Markdown/TXT/CSV/JSON；PDF 仅有可用文本层时可选解析）；材料可以是论文摘要、笔记、综述片段或结构化 `records.json`。
- 需要回答“这个方向做到哪、往哪走、哪里还空着”，并交付可复核的年度分布、主题归并、阶段代表作与空白判据。
- 允许 Agent 阅读材料后写 `work/records.json`（纳入/排除记录及来源）与 `work/analysis.json`（四类产物与证据）；脚本负责标定/统计/逐字校验，不替 Agent 推断语义。
- 不适用：需要联网检索数据库/全文、需要全文 PDF 无文本层 OCR、需要替代领域专家判断创新性或统计正确性的任务。

## 流程（四步，第 1/3/4 步确定性）

1. **盘点材料与预处理**：

```bash
python scripts/ts_prep.py --input /input --work /app/work
```

写出 `work/corpus.json`（文件清单、sha256、可用性、段落定位）、`work/plan.json`、记录/分析模板；若输入含 `records.json` / `analysis.json` 会先复制为候选文件。缺失/空文件/无法解析文件进入 `missing_inputs`，不静默跳过。

2. **Agent 读材料后写两个文件**：
   - `work/records.json`：`records[]`（`record_id,title,year,year_basis,topics,venue,citations,inclusion,reason,source{doc_id,locator,quote}`）与 `excluded[]`；每条纳入记录必须有来源逐字片段；`excluded[]` 无论是否写 `inclusion` 都强制排除；年份缺失保留并标 `year_basis=not_reported`。
   - `work/analysis.json`：`question,scope{time_range,inclusion_rules,exclusion_rules},search_protocol,trends[],topic_evolution[],representative_works[],gaps[],conflicts[],uncertainty[]`。四类产物的必填字段见 `work/analysis_template.json`：趋势写 `trend_basis ∈ {yearly_counts,topic_counts,topic_year,growth,stages}` 与 `stat_basis[{metric,selector,reported,slice}]`；演化写 `canonical_topic,merge_basis,stage_basis`；代表作写 `record_id,stage,selection_basis`；空白写 `gap_basis ∈ {explicit_limitation,unresolved_conflict,method_failure,evidence_gap}`、`search_scope`、`stat_basis[]` 与 `exclusion_evidence[]`。每条证据写 `{doc_id,locator,quote}`；缺失/空输入必须写进 `uncertainty`。

3. **确定性统计与核验**：

```bash
python scripts/ts_compute.py --work /app/work
python scripts/ts_check.py --work /app/work
```

`ts_compute.py` 生成 `work/records_normalized.json` 与 `work/stats.json`（年度分布、主题计数、主题×年份、增长、阶段划分、缺年份/缺来源 id）。`ts_check.py` 运行 16 项检查（12 硬 + 4 软），含 `statistical_support`（逐条回算 `stat_basis`）、`anti_pattern_guards`（五种官方常见错误红断言）、`protocol_and_scope_present` 与 `representative_stage_coverage`；硬失败返回 rc=1 并在 `checks.json` 点名检查与 detail（命令行输出 JSON 摘要），同时把 `corpus/records/records_normalized/stats/analysis` 的哈希写入 `checks.json.input_hashes`；`ts_assemble.py` 校验这些哈希，发现 check 后改动即返回 rc=2/`stale_checks`；不要修改检查或阈值来绕过。

4. **组装交付**：

```bash
python scripts/ts_assemble.py --work /app/work --out /app/output
```

写出 `/app/output/result.json`（合同字段在根上）、`evidence_matrix.csv/json`、`trends.json`、`topic_evolution.json`、`representative_works.json`、`gaps.json`、`report.md`；`status` 为 `ok` / `partial`（有软伤或 `missing_inputs`）/ `blocked`（硬伤，rc=2）。

## 输入输出

- **输入**：`/input/case.json`（`case_id`、`output_contract`）、`task.md`、`materials/*`；可选输入级 `records.json` / `analysis.json`（示例与自检用，正式运行由 Agent 写 work）。
- **核心输出**：
  - `result.json`：`case_id,status,question,scope,products,stats,records,evidence_matrix,conflicts,uncertainty,missing_inputs,sources,checks,failed_hard,failed_soft,change_records`，并镜像合同字段。
  - `evidence_matrix.csv/json`：每行 `claim_id/product/statement/state/doc_id/doc_path/section/para_id/quote/quote_verified/why`，并带文献级 `record_id/title/year/year_basis/venue/citations/inclusion/reason/topics/comparison_fields`；`records` 表覆盖全部记录（含无来源的排除记录），有逐字来源的记录另有 `record_screening` 行，冲突有 `conflict` 行。
  - 四类产物分别落盘，`report.md` 含三态标签、统计口径、冲突/缺失与检查明细。
- **三态中文对照**：`directly_supported`=材料直接支持；`reasonable_inference`=合理推断；`cannot_determine`=无法确定。

## 关键方法

- **年份口径**：每条记录显式记录 `year_basis`（建议 `online`/`print`/`preprint`/`not_reported`）；`ts_compute.py` 只对有效整数年份的纳入记录计入年度分布与 `topic_counts`/`topic_year`，缺年份列入 `missing_year_ids` 并在 `uncertainty` 保留。
- **时间切片**：`analysis.scope.time_range`、`search_protocol` 与纳排规则必须显式，`protocol_and_scope_present` 硬失败拦截缺失/非法切片；趋势 `stat_basis.slice` 写明所用统计口径，`statistical_support` 按 `metric+selector+reported` 与 `stats.json` 精确比对（支持 `yearly_counts/topic_counts/topic_year/growth/stages/year_range/n_records/n_included/n_excluded/years/missing_year_ids/source_missing_ids/duplicate_record_ids`）。
- **主题归并**：`records[].topics` 由 Agent 按受控主题词写入；演化的 `canonical_topic` 必须出现在纳入记录的 topics 中，`merge_basis` 必须写明可复算的归并依据，`stage_basis` 取 `yearly_counts/topic_counts/topic_year/evidence_review`；`anti_pattern_guards` 拦截仅凭别名/换术语造“新兴主题”（`term_rename_topic`）。
- **时间趋势**：年度分布 + 首末年差值/比值 + 三分位阶段；趋势主张须绑定证据并标三态。
- **代表性与空白**：代表作写 `stage` 与 `selection_basis`（禁止只写总被引/前 N 条），且 `representative_stage_coverage` 要求统计阶段 `stats.stages` 每一阶段至少有 1 条代表作；空白必须有 `exclusion_evidence` 与 `search_scope`，`gap_basis` 只能取证据化口径（不得 `no_results`），`ts_check.py` 对缺排除证据直接硬失败。
- **可复核**：`ts_check.py` 从原始 `records.json` 独立重算 normalized 与统计并与 `stats.json` 比较；`stat_basis` 与统计表逐项回算；证据逐字回原文；`ts_assemble.py` 只读校验后的 work，不重写判断。
- **五种常见错误（必红）**：前 N 条当“前沿”（`first_n_frontier`）、关键词热度当趋势（`keyword_hotness_trend`）、换术语当新兴主题（`term_rename_topic`）、引用数最高当代表作（`highest_citations_rep`）、“没检索到”当空白（`no_results_gap`）；`anti_pattern_guards` 逐项点名并阻断。

## 异常处理

- **缺材料/空文件/PDF 无解析器/缺 case.json 或 task.md**：`ts_prep.py` 记入 `missing_inputs`（含路径与原因），不崩溃；`ts_assemble.py` 自动 `status=partial`；必须在 `analysis.uncertainty` 显式提及，否则 `missing_inputs_flagged` 软失败（`failed_soft` 非空，assemble 仍为 `partial`，不阻断但需修复）。
- **`records.json` 缺年份/缺来源/非法 inclusion**：`ts_compute.py` 保留记录并标 `year_basis=not_reported`/`source_missing_ids`；`ts_check.py` 对纳入记录缺来源硬失败，缺年份进 uncertainty，不补造；非法 `inclusion` 由 `records_present_and_valid` 硬失败点名；`excluded[]` 强制 excluded。
- **证据定位不存在/引文不逐字**：`evidence_locators_verbatim` / `record_sources_verbatim` 硬失败，点名 item id、doc_id、locator、`locator_not_found`/`quote_not_verbatim`；按原文复制修正后重跑。
- **证据互相冲突**：在 `analysis.conflicts[]` 写 `conflict_id,statement,evidence[]`，至少一条非空逐字证据；材料给出双方引文时全部保留，不得只留一方或静默合并；`conflicts_schema` 要求每条冲突有非空 `evidence[]`，`evidence_locators_verbatim` 要求冲突证据逐字可回查，冲突证据进入 `evidence_matrix`（`product=conflict`）。
- **四类产物缺失/三态越界/代表作只按被引**：`required_products_present`、`three_state_labels_valid`、`representative_works_valid` 点名；补齐后重跑 `ts_compute → ts_check → ts_assemble`。
- **切片/协议缺失或格式错误**：`protocol_and_scope_present` 硬失败，点名 `search_protocol`、`scope.time_range`、`inclusion_rules`、`exclusion_rules`；补全后再算统计。
- **统计依据与统计表不一致**：`statistical_support` 硬失败并给出 `product/id/metric/selector/why/actual`；趋势条目必须有 `trend_basis` 与 `stat_basis[]`，空白必须有允许的 `gap_basis` 与 `stat_basis[]`；`anti_pattern_guards` 对五种常见错误及 `missing_or_unknown_trend_basis` 点名阻断。
- **阶段代表作覆盖不全**：`representative_stage_coverage` 硬失败并列出未覆盖阶段；按 `stats.stages` 每阶段补至少一条纳入 record 的代表作。
- **空白没有排除证据**：`gap_exclusion_evidence` 硬失败并点名 `gap_id`；补 `exclusion_evidence` 与 `search_scope`，或把空白降级为 `cannot_determine` 并说明检索边界。
- **`ts_check.py` 非零**：读 `work/checks.json` 的 `hard_failed` 与 detail；不得跳过检查或改小脚本。
- **check 后改动 work**：`ts_check.py` 写 `checks.json.input_hashes`，`ts_assemble.py` 发现 `corpus/records/records_normalized/stats/analysis` 任何一个与记录不一致时返回 rc=2/`stale_checks` 并列出变更文件；按顺序重跑 `ts_compute → ts_check → ts_assemble`，不要手改 `checks.json`。
- **无 `checks.json`/参数错误**：`ts_assemble.py` 返回 rc=2；按 `RUNBOOK.md` 顺序重跑。

## Validation

1. `python tests/selftest.py` 必须打印 **31/31 checks passed** 且 `rc=0`；覆盖 3 组自造夹具（正常 16 项检查全过 / 缺失+冲突+excluded 无 inclusion 边界 / 引文注入与缺空白排除证据）、11 个反模式/统计负向用例、1 个 stale checks 拦截用例与 1 个变异副本。
2. 正常夹具：prep→compute→check→assemble 全 rc=0，`status=ok`，16/16 checks pass；四类产物存在、`evidence_matrix` 每行 `quote_verified=true`、合同根字段镜像、统计年度/增长重算一致、`protocol_and_scope_present` 与 `representative_stage_coverage` 通过。
3. 边界夹具：一个空文件进入 `missing_inputs`，`uncertainty` 点名该路径，冲突 `C1`（含非空逐字 evidence）保留，`excluded[]` 中缺 `inclusion`/`source` 的 `S1` 强制排除且不污染 2019 年度/主题统计，`status=partial`，缺失/冲突/排除检查不误报。
4. 负向注入：把 `T1` 证据引文的 `18%` 改为 `19%` → `ts_check.py` rc=1、`ts_assemble.py` rc=2/`status=blocked`，点名 `evidence_locators_verbatim` 与 `T1`（`quote_not_verbatim`）。
5. 负向注入/变异：空白条目去掉 `exclusion_evidence` → 原 `ts_check.py` rc=1 点名 `gap_exclusion_evidence`/`G1`；把临时副本 `ts_check.py` 的 `REQUIRE_GAP_EXCLUSION=True` 改为 `False` 后同一夹具 rc=0（`gap_exclusion_evidence` 不再失败），证明断言不是永绿。
6. 五种官方常见错误逐项注入（含自然中文/英文变体）：`first_n_hits`/“前N条当前沿”、`keyword_frequency`、`alias_only`/“用新术语替换旧称”/空 `canonical_topic`、`highest_citations`/“被引次数最高”、`no_results`+“检索不到结果”/`evidence_gap`+“未检索到相关文献”，以及 `reported` 统计值篡改，均使 `ts_check.py` rc=1、`ts_assemble.py` rc=2/`blocked`，并在 `checks.json` 点名 `anti_pattern_guards` 或 `statistical_support` 及对应 pattern/marker。
7. stale checks 注入：正常夹具 check 通过后把 `work/analysis.json` 的 `trend_basis` 改为 `first_n_hits` 再只跑 `ts_assemble.py` → rc=2/`stale_checks` 并点名 `analysis.json`，不产出“假通过”结果。
7. 包体自检：≤50 文件、单文件 ≤500KB、总量 ≤2MB、纯文本（无 png/pdf/docx/pptx/zip/pyc）、无 `__pycache__`。

## Failure modes

| 症状 | 动作 |
|---|---|
| `corpus_has_docs` 失败 | 检查 `/input/materials` 是否有可读文本文件；无材料时不要伪造记录 |
| `records_present_and_valid` 失败 | 每个纳入 record 需有 `record_id/title/topics`；补全后再算统计 |
| `record_sources_verbatim` 失败 | 记录 `source` 的 doc_id/locator 必须存在且 quote 逐字命中；从 `corpus.json` 复制原句 |
| `required_products_present` 失败 | 四类产物与 `question` 不可为空；先读 `analysis_template.json` |
| `three_state_labels_valid` 失败 | 只能取 `directly_supported`/`reasonable_inference`/`cannot_determine` |
| `evidence_locators_verbatim` 失败 | 按点名 id 修正 doc_id/locator/quote；不要用转述代替逐字引文 |
| `gap_exclusion_evidence` 失败 | 每个 gap 必须有 `exclusion_evidence[]` + `search_scope`；或改为 `cannot_determine` 并解释检索边界 |
| `statistical_support` 失败 | 按 detail 的 `product/id/metric/selector/why/actual` 修 `stat_basis`（`slice` 不得空；`reported` 必须等于 `stats.json` 重算值） |
| `anti_pattern_guards` 失败 | 按 pattern 改 `trend_basis/merge_basis/selection_basis/gap_basis/search_scope`；不得用前 N 条、关键词热度、换术语、总被引或“没检索到” |
| `protocol_and_scope_present` 失败 | 补 `search_protocol`、`scope.time_range=[起,止]`、`inclusion_rules`、`exclusion_rules` |
| `representative_stage_coverage` 失败 | 按 `stats.stages` 每阶段补代表作，`stage` 与阶段名一致 |
| `representative_works_valid` 失败 | 代表作必须关联纳入 record、写阶段与 `selection_basis`，禁止只写 highest_citations |
| `stats_reproducible` 失败 | `ts_compute.py` 重跑；不要手改 `stats.json` |
| `missing_inputs_flagged` 失败（软） | 把 `corpus.missing_inputs` 的路径写入 `analysis.uncertainty` 并说明影响；软失败使 assemble 为 partial |
| `ts_check.py` 非零 | 按 `work/checks.json` 的 `hard_failed` 点名修 `records/analysis` 后重跑 |
| `ts_assemble.py` rc=2 | 缺 `checks.json`、硬伤，或 `checks.json` 的哈希与当前 work 不一致（`stale_checks`）；按顺序重跑并检查 `failed_hard` |
