# RUNBOOK · trendscan-research-frontier（T4）

- 题目：`challenge-073af7d3` 研究前沿与趋势分析（科研调研）
- 包目录：`bohrium\p3\t4-trendscan\`
- 版本：2026-12-23（自检 18/18；纯标准库）
- 目标：从给定材料产出时间趋势、主题演化、代表性工作、研究空白四类可检查产物 + 证据矩阵 + 三态/冲突/缺失显式记录，并按可复算统计检查。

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
| `work/checks.json` | 12 项检查逐条结果（8 硬 + 4 软）与 `hard_failed`/`soft_failed` |
| `work/stats.json` | `yearly_counts`、`topic_counts`、`topic_year`、`year_range`、`growth`、`stages`、缺年份/缺来源 id |

### 核心 schema

- `records.json`：`records[{record_id,title,year,year_basis,topics,venue,citations,inclusion,reason,source{doc_id,locator,quote}}]`，`excluded[]`。`excluded[]` 成员无论是否写 `inclusion` 都强制按 excluded 处理；`records[]` 缺 `inclusion` 视为 included；未知非空 `inclusion` 会标记 `invalid` 并由 `records_present_and_valid` 拦截。
- `analysis.json`：`question,scope{time_range,inclusion_rules,exclusion_rules},search_protocol,trends[],topic_evolution[],representative_works[],gaps[],conflicts[],uncertainty[]`。
  - 三态：`directly_supported`（材料直接支持）/ `reasonable_inference`（合理推断）/ `cannot_determine`（无法确定）。
  - 趋势条目：`trend_id,statement,state,evidence[]`；演化：`evolution_id,topic,stage,statement,state,evidence[]`；代表作：`rep_id,record_id,stage,selection_basis,state,evidence[]`；空白：`gap_id,statement,state,search_scope,evidence[],exclusion_evidence[]`。

## 3. 关键方法

1. `ts_prep.py` 按路径排序分配 `doc_id`（如 D001）并按标题切节、空行切段；每段有唯一 `para_id/locator`、`section` 与逐字文本。
2. `ts_compute.py` 只统计 `inclusion=included` 且年份为整数的记录；输出年度分布、主题计数（`topic_counts` 同样只统计有效年份纳入记录）、主题×年份、首末年增长、三分位阶段；缺年份/缺来源单列 id。`excluded[]` 强制 excluded（不依赖是否写 `inclusion`）。
3. `ts_check.py` 独立从原始 `records.json` 重算 normalized 与统计并核验：四类产物存在、三态合法、所有证据回原文逐字命中、冲突有空且逐字证据、空白有排除证据与检索范围、代表作关联纳入 record 且 `selection_basis` 非“只按总被引”、缺失输入在 uncertainty 点名（软失败→partial）、合同已声明。
4. 空白判据：必须同时有“问题被提出的证据”和“已有排除/缺口证据”（`exclusion_evidence` + `search_scope`）；不能仅凭“没检索到”宣称空白。
5. 证据/结论分离：Agent 负责读材料写判断与三态，脚本只核验结构、逐字定位与统计可复算，不自动补造年份/引用。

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
| `representative_works_valid` 失败 | 代表作必须指向纳入 `record_id`，补 `stage` 与阶段/方法依据；禁止只写 highest_citations |
| `stats_reproducible` 失败 | 重跑 `ts_compute.py`；不要手改 `stats.json` 或统计表 |
| `missing_inputs_flagged` 失败（软） | 把 miss 文件路径写入 `analysis.uncertainty` 并说明影响；软失败会使 assemble 为 partial |
| `ts_check.py` 非零 | 读 `work/checks.json` 点名项修复后重跑 compute→check→assemble；不得改小检查 |
| `ts_assemble.py` rc=2 | 缺 `checks.json` 或硬伤；按顺序补齐 |

## 6. 自查

```powershell
D:\Python\python.exe -B tests\selftest.py
# 期望：18/18 checks passed，rc=0
D:\Python\python.exe -B scripts\gain_compare.py --out-dir evidence-gain
```

真实输入检查：`result.json.status`（ok/partial/blocked）与 `work/checks.json`（blocked 为硬失败；partial 还需结合 `missing_inputs`/软失败）口径一致；`evidence_matrix` 每行 `quote_verified=true`；`records` 表含纳排理由与比较字段；`missing_inputs`/`conflicts`/`uncertainty` 均可在 `report.md` 找到；`stats.yearly_counts` 与 `records_normalized.json` 可手算复核。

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
