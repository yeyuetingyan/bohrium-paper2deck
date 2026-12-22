# RUNBOOK · citation-fact-check（T2）

- 适用任务：`challenge-cbe96f01` 引用与事实核验
- 包目录：`bohrium\p3\t2-citecheck\`
- 版本：2026-12-22 返修版（自检 30/30；包体检查通过）
- 目标：对稿件逐条产出**位置 / 原文 / 判定 / 严重度 / 修改建议**清单，明确区分**引用存在**与**引用支持**，可判**六类问题**（事实核验 · 引用支持 · 方法设计 · 统计报告 · 论证链 · 学术规范），证据定位落到**页码 + 逐字原文**。

## 1. 适用条件

- 输入为一份稿件（Markdown/TXT/JSON/LaTeX 文本；PDF 需 PyMuPDF 可读文本层）+ 来源资料（`sources.json`、独立 text/md/pdf、或 `case.json` 内 sources）。
- 支持引用标记：`[S1]`、`[S1, p. 2]`、`@S1`、`(Author, 2024)`、中文作者-年；引用键必须能与来源 `id`/`key` 对上。
- 不适用：联网核对 DOI/撤稿/元数据、需要 OCR 的扫描 PDF、需要语义推理而非文本证据的论断；这些只能 `not_verified` 或标为题录级线索。

## 2. 完整调用步骤

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
# 1) 解析稿件为 claims、索引来源（按页保存全文/哈希）
python -B scripts\cite_prep.py --input /input --work /app/work
# 2) 逐条核验引用存在性、支持度、页码、逐字引文、数字
python -B scripts\cite_verify.py --work /app/work
# 3) 独立一致性检查（非零必须修复）
python -B scripts\cite_check.py --work /app/work
# 4) 组装
python -B scripts\cite_assemble.py --input /input --work /app/work --out /app/output
```

- 最小示例（**示例，非正式案例结果**）见 `examples/minimal/README.md`。
- 输入缺稿件/缺来源时 `cite_prep.py` 返回 2，后续状态必须 `blocked`，在 `uncertainty` 写明缺口。

## 3. 输入输出解释

### 输入

| 文件 | 说明 |
|---|---|
| `case.json` | `case_id`、`output_contract`；可含 `claims`（显式 claim 列表，支持 `category/categories` 六类标注）与 `sources/references` |
| 稿件 | 自动发现或 `case.json.manuscript` 指定；按段落/句子切 claims，保留 `locator{path,paragraph,char_start,char_end}` |
| 来源 | `sources.json` 等列表/字典条目：`id/key/title/authors/year/doi/pages[{page,text}]` 或独立文本/PDF；只有题录没有全文时 `full_text_available=false` |

### 输出（`/app/output/`）

| 文件 | 内容 |
|---|---|
| `result.json` | `case_id`、`status`、`summary`（verdict/issue/六类 `category_counts`、`citation_exists_vs_supports`）、`claims`、`findings`、`itemized_checklist`、`categories`、`evidence`、`sources`、`uncertainty`、`checks` |
| `claims_checklist.json` | 完整 checklist（findings + claims + summary + thresholds） |
| `report.md` | 逐条表（位置/原文/类别/判定/严重度/引用存在/引用支持/问题类型/来源页码逐字引文/修改建议）、六类计数、需要处理的问题、口径与边界 |

单条 finding / checklist 条目字段：

- `location`：`{path, paragraph, char_start, char_end, line}`；`original_text`：claim 原文；`verdict`：`supported` / `partially_supported` / `not_supported` / `not_verified`；`severity`：`none` / `low` / `medium` / `high`；`suggestion`：修改建议。
- `category` / `categories`：六类官方分类（见下）；`issue_type`：`none`、`fabricated_citation`、`page_mismatch`、`quote_mismatch`、`numeric_missing`、`weak_support`、`unsupported_claim`、`source_text_missing`、`no_citation`。
- `citation_exists`（来源是否存在于输入资料/参考文献表）与 `citation_supports`（该来源原文是否真正支持论断）**分开**；`support_level` 同 verdict。
- `page`、`verbatim_quote`（= `quote`）、`evidence.matched_page/matched_quote/source_found/source_path/source_sha256/numbers_claimed/numbers_missing`。

六类问题（`summary.categories` 固定包含全部键，`summary.category_counts` 给计数）：

| 键 | 中文 | 典型触发 |
|---|---|---|
| `fact_check` | 事实核验 | 数字/单位/事实陈述与来源不符或数字缺失 |
| `citation_support` | 引用支持 | 编造引用、弱支持/不支持、页码/逐字引文不匹配 |
| `method_design` | 方法设计 | 方法/实验设计/样本/对照等描述缺证据 |
| `statistical_reporting` | 统计报告 | p 值/置信区间/显著性、均值/标准差、百分比等 |
| `argument_chain` | 论证链 | therefore/thus/表明/因此 等推断链缺依据 |
| `academic_norms` | 学术规范 | DOI/期刊/参考文献/署名/伦理等规范问题 |

分类优先采用 claim 显式 `category`/`categories`（可中文或英文别名），否则由问题类型 + 确定性关键词规则给出；一个 finding 可多类。

## 4. 关键方法

1. 引用存在性：按 `source_id`/metadata key/参考文献 key/作者-年（仅当姓与年同时匹配）查找；查不到 → `fabricated_citation`、`citation_exists=false`。
2. 引用支持：有显式 quote 时先逐字定位（含跨页拼接），定位页码与引用页码比对；无显式 quote 时取词面支持度最高句作为候选，阈值 `SUPPORT_THRESHOLD=0.55`、`PARTIAL_THRESHOLD=0.30`；数字/单位必须出现在来源文本中（`number_present`）。
3. `cite_check.py` 独立检查：claim 覆盖、官方字段与六类键、verdict 词表、编造引用无来源、supported 必须有真实来源与无 issue、quote/page 可复算（跨页支持）、claim findings 完整性、claim 级 verdict/issue/severity 聚合一致、负面样例标签诚实。
4. 证据定位要求：supported/partially_supported 必须有可回查 `page` + 逐字 `quote`/`matched_quote`；fabricated 引用不伪造页码/哈希。

## 5. 适用场景与限制

- 适用：投稿前自检、审稿意见核对、课题组内部引用审计；需要逐条给出“引用存在≠引用支持”的清单。
- 限制：词面相似度不等于语义蕴含（同义改写、反讽、跨段综合需人工复核）；不联网核 DOI/期刊/撤稿；扫描 PDF 无文本层需先 OCR；复杂引用格式（如 `[1,2]` 多键、`[S1, pp. 2-3]` 部分格式）可能识别不全或归为数字，需人工复核；六类分类是确定性规则+显式标注，不是领域专家判定。

## 6. 失败处理

| 症状 / 退出 | 处理 |
|---|---|
| `cite_prep: missing materials` / 返回 2 | `/input` 无稿件/无 claims；补输入或 `case.json.claims`，状态记 `blocked` |
| `cite_prep` 有 `sources_not_found` | 检查来源文件名（`sources*.json`/`references*.json`/独立文本/PDF）或 `case.json.sources`；无来源不得声称支持 |
| `page_mismatch` | 把 `page` 改为 `evidence.matched_page` 并说明原页码 |
| `quote_mismatch` | 逐字回原文核对；不得把改写当逐字引文 |
| `fabricated_citation` | 删去或换成资料库可核验来源；不得伪造哈希/页码 |
| `numeric_missing` | 核对数字/单位/样本量是否在来源；缺失则改文或删结论 |
| `source_text_missing` / `not_verified` | 来源仅题录/无全文；保持 not_verified，在 limitations 写明缺什么 |
| `cite_check` 非零 | 按 `FAIL <check> :: <detail>` 点名修复 claim/finding 后重跑；不得改小检查 |
| `result.status=partial/blocked` | 读 `uncertainty.limitations` 与 `not_verified_finding_ids`，不要当完整成功交付 |

## 7. 自查方法

```powershell
D:\Python\python.exe -B tests\selftest.py          # 必须 30/30 checks passed, rc=0
D:\Python\python.exe -B scripts\gain_compare.py --out-dir evidence-gain   # 复跑增益对照
```

任意真实输入检查：`work/checks.json.status == "pass"`、`hard_failures == []`；`findings[]` 每条带 `location/original_text/verdict/severity/suggestion/category/categories/citation_exists/citation_supports/verbatim_quote`；`summary.category_counts` 含六类键；`report.md` 点名负面 claim；`not_verified` 的每条都有原因。

## 8. 脚本资源表

| 资源 | 版本 | 安装方式 | 路径 | 来源 | 使用条件 |
|---|---|---|---|---|---|
| `scripts/common.py` | 2026-12-22 | 包内文本，无需安装 | `scripts/common.py` | 本包原创 | Python 3.10+（实测 3.14.6）；标准库 |
| `scripts/cite_prep.py` | 2026-12-22 | 同上 | `scripts/cite_prep.py` | 本包原创 | 标准库；PDF 文本层需 PyMuPDF（可选） |
| `scripts/cite_verify.py` | 2026-12-22 | 同上 | `scripts/cite_verify.py` | 本包原创 | 标准库；需 `materials.json` |
| `scripts/cite_check.py` | 2026-12-22 | 同上 | `scripts/cite_check.py` | 本包原创 | 标准库；需 `materials.json` + `checklist.json` |
| `scripts/cite_assemble.py` | 2026-12-22 | 同上 | `scripts/cite_assemble.py` | 本包原创 | 标准库；需 prep/verify/check |
| `scripts/gain_compare.py` | 2026-12-22 | 同上 | `scripts/gain_compare.py` | 本包原创（基线内嵌） | 标准库；读取 `examples/minimal`，在临时目录运行，不联网 |
| `tests/selftest.py` | 2026-12-22 | 同上 | `tests/selftest.py` | 本包原创 | 标准库；临时夹具，无二进制入包 |
| `examples/minimal/` | 2026-12-22 | 文本示例 | `examples/minimal/` | 本包原创（示例，非正式案例结果） | 仅文本输入 |
| `references/verdict-rules.md` | 2026-12-22 | 文本参考 | `references/verdict-rules.md` | 本包原创 | 仅阅读 |
| PyMuPDF（`fitz`） | 可选 | `python -m pip install pymupdf` | 运行时外部依赖 | 第三方（MuPDF） | PDF 文本层读取；缺失时明确记 `pymupdf_unavailable`，不猜内容 |
