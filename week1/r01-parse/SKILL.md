---
name: paper-parse
description: 把科研 PDF 解析成可核验的结构化结果——正文按版面顺序逐字提取、章节层级、表格行列、公式编号、图表题注与参考文献都带页码与区块定位；再按 output_contract 逐条作答，每条答案给出原文页码与逐字引用，答不出来的显式声明缺失而不是猜。
---

# 文献文档解析（PDF → 结构化结果 + 按合同作答）

一个可被 Agent 调用的 Skill：把一份科研 PDF 变成**能指回原文**的结构化结果，并按 `case.json` 的
`output_contract` 逐条作答、逐条核验。

## 何时使用 / 不适用

- 用：需要把论文 PDF 变成结构化数据（章节树、表格、题注、参考文献、页码定位），或要回答关于论文内容的
  具体问题且答案必须能回到原文。
- 用：多栏论文串栏、页眉页脚混入正文、跨页续接、表格合并单元格这类"读起来像全文、其实对不齐"的情况。
- 不用：要理解图表或公式的科学含义（本 Skill 只做结构识别）；要求 OCR 的纯扫描件（会如实标记
  `scanned_pages` 并返回 `partial`，不做猜测性补字）。

## 一条命令

```bash
python scripts/run_parse.py --case /input/case.json --out /app/output
```

默认在 `/app/work` 里读材料、往 `/app/output` 写产物。参数：

| 参数 | 默认 | 说明 |
|---|---|---|
| `--case` | `/input/case.json` | 案例说明：材料路径、页数上限、`output_contract` |
| `--out` | `/app/output` | 产物目录 |
| `--pdf` | 按 case 找 | 直接指定 PDF |
| `--answers` | 无 | Agent 写的 `answers.json`（判断类字段） |
| `--max-pages` | `60` | 页数上限 |

不到一分钟跑完 3 页论文；60 页约 10 秒。退出码 `0` = `complete`/`incomplete`，`2` = `blocked`/`failed`。

只运行其中一步也可以：

```bash
python scripts/parse_document.py --case /input/case.json --out /app/output   # 只解析
python scripts/answer_case.py  --case /input/case.json --work /app/output    # 只作答+核验
```

## 产物

| 文件 | 内容 |
|---|---|
| `result.json` | **主交付**：`parse`（`status/pages/blocks/empty_pages/scanned_pages`）、`case_status`、`document_structure`（标题/作者/摘要/章节树{heading,page,block}/图表{tables,figures}/公式编号/参考文献/页眉页脚剔除/扫描页）、`answers`、`verification`、`evidence`、`uncertainty`，以及 `tables`/`figures`/`pages`/`blocks`/`markdown` 的完整数据；`output_contract` 的每个字段都在根上镜像一份真实内容 |
| `verification.json` | 7 项核验逐条 `result: pass/fail` + 明细 |
| `document.md` | 按版面顺序重排的正文（页眉页脚已剔除，跨页段落已接续，页间以 `（p<N>）` 标记） |
| `blocks.json` | 每个文字区块：页、栏、坐标、字号、是否加粗、文本（表格区块带行列结构） |
| `check.json` | 解析自检：页数、块数、空页、扫描页、标题/作者、告警 |
| `figures/` | 抽出的图表图片（有图时才生成） |

`answers.json` 是**输入**（Agent 写的判断类答案），不是产物。

## 改进（Agent 的工作）

结构类字段（标题、作者、章节、块数、表格、图表、参考文献、页数）由确定性规则填，**已经在
`result.json` 里带页码与逐字引用**。需要你写的是**判断类字段**——`output_contract` 里出现
`answer / question / claim / conclusion / finding / compare / reason / explain / judge / verdict`
这类字样的字段：

1. 读 `document.md`（必要时看 `blocks.json` 的页号）找到答案所在的句子；
2. 写 `answers.json`：

```json
{"answers": [
  {"key": "main_conclusion", "value": "PEAI 处理使 T80 从 300 h 提升到 1000 h",
   "page": 2, "quote": "T80 increased from 300 h to 1000 h after PEAI treatment"}
]}
```

3. 重跑一条命令（会自动带上 `--answers`）。

规则（核验会逐条查，不通过就降级）：

- `quote` 必须是**原文逐字**片段（去空白、去标点比对），允许跨相邻页续接；
- 答案里出现的**每个数字**都必须出现在该引用里（页码本身不算）；
- 表格类答案要给 `table: {row, column}`，且 `column` 名要出现在引用里；
- 答不出来就**别写**：留空会让 Skill 记 `missing_information` 并把 `case_status` 记为 `blocked`，
  这比编一个答案得分高。

## 两个状态

| 字段 | 取值 | 含义 |
|---|---|---|
| `parse_status` | `ok` / `partial` / `failed` | PDF 是否被完整解析（有扫描页或读不出的页 → `partial`） |
| `case_status` | `complete` / `incomplete` / `blocked` / `failed` | 合同字段是否都被**有依据**地答完（缺必填答案 → `blocked`） |

规则：两个状态都由核验结果决定，不由乐观决定。只要 `case_status != complete`，`result.json` 的
`uncertainty` 里一定写明缺什么、为什么缺。

## 交付层核验（7 项，逐条写进 `verification.json`）

| 检查 | 通过条件 |
|---|---|
| `required_fields_present` | `output_contract` 的每个字段都有值或显式 `missing_information` |
| `contract_coverage` | 被作答的合同字段数 / 合同字段总数 |
| `page_range` | 每个答案的页码都落在 `1..pages` |
| `quote_verbatim` | 每条答案的引用都能在所引页（或相邻页）逐字找到 |
| `number_traceable` | 答案里的数字都能在该条引用里找到 |
| `table_cell_consistency` | 表格答案的 `row` / `column` / `value` 与解析表格一致 |
| `missing_declared` | 未答字段都写了 `missing_information` 原因（`object_not_in_material` / `answer_requires_reading_judgement`） |

## 失败模式

| 症状 | 原因 | 动作 |
|---|---|---|
| `{"status":"failed","reason":"parse_failed"}`（退出码 2） | PDF 打不开 / 加密 / 无文字层 / `case.json` 缺失 | 换 `--pdf`、确认材料路径与 `--case`；扫描件会返回 `parse_status=partial` 而不是猜字 |
| `result.json` 里 `"status":"failed"` | 解析阶段没拿到可用文字层 | 同上；此时不产出 `answers` |
| `case_status=blocked`（退出码 2） | 有判断类（`answer/question/claim/conclusion/...`）字段没答 | 补 `answers.json` 后重跑同一条命令 |
| `case_status=incomplete` | 有字段答不出来但已声明缺失 | 看 `uncertainty`，别硬填 |
| `quote_verbatim` 失败 | 引用被改写/截断 | 复制原文原句；跨页续接会被识别为 `quote_on_neighbour_page` |
| `number_traceable` 失败 | 答案里的数字引用里没有 | 换一条含该数字的原文引用（页码本身豁免） |
| `table_cell_consistency` 失败 | 行列名与解析结果不一致 | 用 `result.json` 里 `tables` 的真实列名 |

## 依赖与限制

- Python 3.10+，仅需 `pymupdf`（`requirements.txt`）；无需网络、无需模型调用。
- 结构与逐字提取是确定性的（同一 PDF 结果一致）；判断类答案依赖调用方 Agent。
- 已知限制：扫描件只做标记不做 OCR；竖排/手写公式不保证；跨页表格按"续表"合并而非猜测列对应。

## 最小示例

```bash
python examples/make_sample_pdf.py /app/work/sample.pdf
python scripts/run_parse.py --case examples/example_case.json \
    --out /app/work/out --pdf /app/work/sample.pdf
# → {"parse_status":"ok","case_status":"complete","checks_passed":7,"checks_total":7,...}
```
