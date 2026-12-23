# RUNBOOK · trendscan-research-frontier（T4）

- 题目：`challenge-073af7d3` 研究前沿与趋势分析（科研调研）
- 包目录：`bohrium\p3\t4-trendscan\`
- 版本：2026-12-23（自检 31/31；纯标准库）
- 目标：从给定材料产出时间趋势、主题演化、代表性工作、研究空白四类可检查产物 + 证据矩阵 + 三态/冲突/缺失显式记录，并按可复算统计检查；五种官方常见错误为硬红断言。

## 1. 完整调用步骤

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
# 1) 盘点材料、切段、sha256、缺失输入（确定性）
D:\Python\python.exe -B scripts\ts_prep.py --input /input --work /app/work
# 2) Agent 读 work/corpus.json 后写：
#    work/records.json  （纳入/排除记录 + year/topics/source 逐字证据）
#    work/analysis.json （四类产物 + 证据 + 三态 + conflicts + uncertainty）
# 3) 统计与独立核验
D:\Python\python.exe -B scripts\ts_compute.py --work /app/work
D:\Python\python.exe -B scripts\ts_check.py --work /app/work
# 4) 组装交付
D:\Python\python.exe -B scripts\ts_assemble.py --work /app/work --out /app/output
```

- 最小示例（**example，非正式案例结果**）见 `examples/minimal/README.md`。
- 平台运行可用 `python` 代替 `D:\Python\python.exe`；路径参数显式给出，不依赖个人目录。

## 2. 输入 / 输出解释

### 输入

| 文件 | 说明 |
|---|---|
| `/input/case.json` | `case_id`、`output_contract`（合同字段镜像到 `result.json` 根上） |
| `task.md` | 任务说明；无则记入 `missing_inputs`（control_file_missing），不猜任务 |
| `materials/*` | 文本材料（md/txt/csv/tsv/json；PDF 文本层可选）；`materials/README.md` 等材料内 README 会作为文档纳入，只有输入根目录的示例 README/sample_output 被跳过 |
| 文件可用性 | 空文件/不可读/无文本层 PDF → `missing_inputs[{path,doc_id,reason}]`，不崩溃 |

### 输出（`/app/output`；`work/` 为中间文件）

| 文件 | 内容 |
|---|---|
| `result.json` | `case_id,status,question,scope,products,stats,records,evidence_matrix,conflicts,uncertainty,missing_inputs,sources,checks,failed_hard,failed_soft,change_records` + 合同字段 |
| `evidence_matrix.csv/json` | 每条证据一行：`claim_id/product/statement/state/doc_id/doc_path/section/para_id/quote/quote_verified/why`，另附文献纳排/比较字段 `record_id/title/year/year_basis/venue/citations/inclusion/reason/topics/comparison_fields`；含 record_screening 与 conflict 行（如适用） |
| `trends.json` / `topic_evolution.json` / `representative_works.json` / `gaps.json` | 四类产物分别落盘 |
| `report.md` | 人类可读报告：四类产物、代表作 record_id/stage/selection_basis、记录纳排与比较字段、三态、完整统计口径、冲突/缺失、检查明细 |
| `work/checks.json` | 16 项检查逐条结果（12 硬 + 4 软）与 `hard_failed`/`soft_failed` |
| `work/stats.json` | `yearly_counts`、`topic_counts`、`topic_year`、`year_range`、`growth`、`stages`、缺年份/缺来源/重复 id |

### 核心 schema

- `records.json`：`records[{record_id,title,year,year_basis,topics,venue,citations,inclusion,reason,source{doc_id,locator,quote}}]`，`excluded[]`。`excluded[]` 成员无论是否写 `inclusion` 都强制按 excluded 处理；`records[]` 缺 `inclusion` 视为 included；未知非空 `inclusion` 会标记 `invalid` 并由 `records_present_and_valid` 拦截。
- `analysis.json`：`question,scope{time_range,inclusion_rules,exclusion_rules},search_protocol,trends[],topic_evolution[],representative_works[],gaps[],conflicts[],uncertainty[]`。
  - 三态：`directly_supported`（材料直接支持）/ `reasonable_inference`（合理推断）/ `cannot_determine`（无法确定）。
  - 趋势条目：`trend_id,statement,state,trend_basis,stat_basis[],evidence[]`；`trend_basis ∈ {yearly_counts,topic_counts,topic_year,growth,stages}`，`stat_basis[]` 每项含 `{metric,selector,reported,slice}`。
  - 演化条目：`evolution_id,topic,canonical_topic,merge_basis,stage,stage_basis,statement,state,evidence[]`；`canonical_topic` 必须在纳入记录 `topics` 中出现，`merge_basis` 写归并依据，`stage_basis ∈ {yearly_counts,topic_counts,topic_year,evidence_review}`。
  - 代表作条目：`rep_id,record_id,stage,selection_basis,state,evidence[]`；`stage` 覆盖 `stats.stages` 各阶段，`selection_basis` 不得只写总被引或前 N 条。
  - 空白条目：`gap_id,statement,state,gap_basis,search_scope,stat_basis[],evidence[],exclusion_evidence[]`；`gap_basis ∈ {explicit_limitation,unresolved_conflict,method_failure,evidence_gap}`，不得写 `no_results`。

## 3. 关键方法

1. `ts_prep.py` 按路径排序分配 `doc_id`（如 D001）并按标题切节、空行切段；每段有唯一 `para_id/locator`、`section` 与逐字文本。
2. `ts_compute.py` 只统计 `inclusion=included` 且年份为整数的记录；输出年度分布、主题计数（`topic_counts` 同样只统计有效年份纳入记录）、主题×年份、首末年增长、三分位阶段；缺年份/缺来源单列 id。`excluded[]` 强制 excluded（不依赖是否写 `inclusion`）。
3. `ts_check.py` 独立从原始 `records.json` 重算 normalized 与统计并核验 16 项：四类产物存在、三态合法、`search_protocol/scope` 与切片口径显式、所有证据回原文逐字命中、冲突有空且逐字证据、空白有排除证据与检索范围、代表作关联纳入 record 且阶段覆盖、`statistical_support` 逐条回算趋势与空白的 `stat_basis`、缺失输入在 uncertainty 点名（软失败→partial）、合同已声明。
4. `anti_pattern_guards` 以枚举/词面模式/结构校验对五种官方常见错误硬失败并点名：前 N 条当前沿（`first_n_frontier`，含中文“前N条”）、关键词热度当趋势（`keyword_hotness_trend`）、换术语当新兴主题（`term_rename_topic`，要求 `canonical_topic` 显式且来自纳入记录 topics，不回落 `topic`，并检查 `merge_basis` 非别名/术语替换/换说法借口）、引用数最高当代表作（`highest_citations_rep`，含“被引次数/引用次数/h-index/高被引”等自然表述）、“没检索到”当空白（`no_results_gap`，含“未检索到/未检索/查不到/no result found”等）；`statistical_support` 对趋势/空白 `stat_basis` 与 `stats.json` 不一致硬失败；`stage_basis` 非法单独点名 `missing_or_unknown_stage_basis`，代表作指向未纳入记录点名 `representative_record_not_included`。这些是词面+结构硬门，不替代领域语义审查。
5. 空白判据：必须同时有“问题被提出的证据”和“已有排除/缺口证据”（`exclusion_evidence` + `search_scope`），并用 `gap_basis` 说明空白类型（显式局限/未决冲突/方法失效/证据缺口）；不能仅凭“没检索到”宣称空白。
6. 证据/结论分离：Agent 负责读材料写判断与三态，脚本只核验结构、逐字定位与统计可复算，不自动补造年份/引用。

## 4. 适用场景与限制

- 适用：给定文献/笔记集合上的时间趋势、主题演化、阶段代表工作、研究空白与选题评估；需要把判断回链到原文并可复核统计的场景。
- 限制：不联网检索数据库/全文；PDF 无文本层或未安装 PyMuPDF 时只记 `missing_inputs`；支持级别/主题归并/创新性判断依赖 Agent 阅读，脚本不判断语义正确性；年度样本量小或年份口径不一（online/print/preprint）时统计只能描述材料内分布，不能外推领域总体；`conflict` 只核验显式声明与证据，不自动发现所有隐式矛盾。

## 5. 失败处理

| 症状 | 动作 |
|---|---|
| `corpus_has_docs` 失败 | 检查 `/input/materials` 是否有可读文本；无材料时输出 blocked，不伪造记录 |
| `record_sources_verbatim` 失败 | 按 detail 的 record id/why 修 `source`：doc_id/locator 要存在，quote 从原段逐字复制 |
| `required_products_present` 失败 | `trends/topic_evolution/representative_works/gaps` 至少各一条且填写 `question` |
| `three_state_labels_valid` 失败 | 改为三态受控值；拿不准的用 `cannot_determine` 并在 uncertainty 写原因 |
| `evidence_locators_verbatim` 失败 | 修改对应 item id 的证据 doc_id/locator/quote；跨段证据拆成多条 |
| `gap_exclusion_evidence` 失败 | 每个 gap 补 `exclusion_evidence[]` 与 `search_scope`；不得把检索遗漏写成空白 |
| `statistical_support` 失败 | 按 `product/id/metric/selector/why/actual` 修 `stat_basis`；`slice` 不能空，`reported` 必须与 `stats.json` 重算值一致 |
| `anti_pattern_guards` 失败 | 按 pattern 修改 `trend_basis/merge_basis/selection_basis/gap_basis/search_scope`；五种官方错误不得作为依据 |
| `protocol_and_scope_present` 失败 | 补 `search_protocol`、`scope.time_range=[起,止]` 与纳排规则 |
| `representative_stage_coverage` 失败 | 按 `stats.stages` 每阶段至少补 1 条纳入 record 的代表作 |
| `representative_works_valid` 失败 | 代表作必须指向纳入 `record_id`，补 `stage` 与阶段/方法依据；禁止只写 highest_citations |
| `stats_reproducible` 失败 | 重跑 `ts_compute.py`；不要手改 `stats.json` 或统计表 |
| `missing_inputs_flagged` 失败（软） | 把 miss 文件路径写入 `analysis.uncertainty` 并说明影响；软失败会使 assemble 为 partial |
| `ts_check.py` 非零 | 读 `work/checks.json` 点名项修复后重跑 compute→check→assemble；不得改小检查 |
| `ts_assemble.py` rc=2 | 缺 `checks.json`、硬伤，或 `checks.json` 的 `input_hashes` 与当前 `analysis/records/stats` 不一致（`stale_checks`）；按顺序重跑 check→assemble |

## 6. 自查

```powershell
D:\Python\python.exe -B tests\selftest.py
# 期望：31/31 checks passed，rc=0
D:\Python\python.exe -B scripts\gain_compare.py --out-dir evidence-gain
```

真实输入检查：`result.json.status`（ok/partial/blocked）与 `work/checks.json`（blocked 为硬失败；partial 还需结合 `missing_inputs`/软失败）口径一致；`checks` 中 `statistical_support`/`anti_pattern_guards`/`protocol_and_scope_present`/`representative_stage_coverage` 均 pass；`evidence_matrix` 每行 `quote_verified=true`；`records` 表含纳排理由与比较字段；`missing_inputs`/`conflicts`/`uncertainty` 均可在 `report.md` 找到；`stats.yearly_counts` 与 `records_normalized.json` 可手算复核。

## 7. 资源表

| 资源 | 版本 | 安装方式 | 路径 | 来源 | 使用条件 |
|---|---|---|---|---|---|
| Python | 3.14.6（实测；需 ≥3.8） | 平台自带，无需安装 | 运行时 | 平台容器 | 仅标准库，无第三方依赖 |
| `scripts/ts_common.py` | 2026-12-23 | 包内文本 | `scripts/ts_common.py` | 本包原创 | Python 标准库；被 prep/compute/check/assemble 导入 |
| `scripts/ts_prep.py` | 2026-12-23 | 包内文本 | `scripts/ts_prep.py` | 本包原创 | 需 `--input --work`；可读文本输入 |
| `scripts/ts_compute.py` | 2026-12-23 | 包内文本 | `scripts/ts_compute.py` | 本包原创 | 需 `corpus.json`/`records.json` |
| `scripts/ts_check.py` | 2026-12-23 | 包内文本 | `scripts/ts_check.py` | 本包原创 | 需 prep/compute 产物；硬失败 rc=1 |
| `scripts/ts_assemble.py` | 2026-12-23 | 包内文本 | `scripts/ts_assemble.py` | 本包原创 | 需 `checks.json` |
| `scripts/gain_compare.py` | 2026-12-23 | 包内文本 | `scripts/gain_compare.py` | 本包原创（内嵌基线） | 标准库；临时目录运行，不联网 |
| `tests/selftest.py` | 2026-12-23 | 包内文本 | `tests/selftest.py` | 本包原创 | 标准库；临时夹具与变异副本 |
| `examples/minimal/` | 2026-12-23 | 文本示例 | `examples/minimal/` | 本包原创（示例，非正式案例结果） | 需按 README 复制 `records.json`/`analysis.json` 至 work |
| PyMuPDF（可选） | 本机实测 2.1；平台未锁定 | `python -m pip install pymupdf` | 运行时外部依赖 | 第三方 | 仅用于 PDF 文本层读取；未安装时记 `missing_inputs`，不猜内容 |
