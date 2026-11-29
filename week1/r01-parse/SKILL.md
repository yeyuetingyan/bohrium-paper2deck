---
name: paper-parse-md
description: 把科研 PDF 解析成带页码锚点的结构化 Markdown，并逐条回答 case.json 里的 output_contract（每题带 page + 逐字 quote，脚本回原文核验）。当任务要求"文献文档解析""PDF 转 Markdown/结构化""提取章节、表格、图表与页码定位""按合同回答问题并给依据"时使用。
---

# PaperParse：文献文档解析（PDF → 可回溯 Markdown + 可核验答案）

一页 PDF「读出来了」要同时满足四件事：**提得全**（不漏行、不把页眉页脚混进正文）、**排得对**（双栏按栏序、跨栏分段）、**拆得清**（标题层级、表格行列）、**核得回**（每块能指回页码、每条答案能指回原文）。本 Skill 只做这四件事，不解释论文的科学含义。

两条硬规矩，写在最前面：

1. **状态由校验决定，不由乐观决定。**`parse.status`（文档能不能读）和 `case_status`（合同答没答完）是两个独立状态；骨架一律 `incomplete`，缺答案写 `missing_information` 并记 `blocked`，只有全部必填字段通过引用核验才允许 `complete`。
2. **首次动作是逐条读 `output_contract`**，抠出确切的字段名、列名、JSON key，再决定怎么答。不要凭领域标签猜字段语义。

## 何时使用

- 输入是论文 PDF，要求转 Markdown / 纯文本 / 结构化 JSON / 可继续加工的文档；
- 要求保留章节层级、表格、图注、页码定位；
- 要求"回答问题并给出依据"——合同字段要按题作答，而不是只给一堆解析产物；
- 评测环境提供 `/input/case.json`（含 `paper_path`、`max_pages`、`output_contract`）与 `task.md`。

## 输入

| 文件 | 说明 |
|---|---|
| `/input/case.json` | `paper_path` / `pdf` / `input.paper` 任一路径都认；`max_pages` 限页数；`output_contract` 是要回填的字段表（dict 或 list，值可能带 `question`/`default`） |
| `/input/task.md` | 题面；与 case.json 冲突时以 task.md 为准 |
| `/input/*.pdf` | 没有 case.json 时取第一个 PDF |

**不要**依据 case.json 里的领域标签推断论文内容，只读实际文件。

## 输出（写到 `/app/output/`）

```
output/
├── document.md        # 结构化 Markdown：<!-- page N --> 锚点、标题层级、段落、GFM 表格、图表
├── blocks.json        # 块级锚点：id / page / kind / quote / hash
├── figures/           # 图与"结构不可靠表格"的页面渲染图（PNG）
├── check.json         # 解析自检：逐页块数、空页、表格可用性、扫描页、题名与作者
├── answers.json       # （Agent 写）每条合同字段一条 value + page + quote
├── result.json        # 最终结果：parse / case_status / answers / verification / document_structure
└── verification.json  # 7 项核验的逐条 pass/fail（与 result.json.verification 同源）
```

## Workflow

1. **看合同**：读 `/input/case.json` 的 `output_contract`，把每个字段名和它的 `question`/`default` 记下来；同时读 `task.md` 的任务边界（问什么、不要什么）。

2. **解析**（确定性，一次调用完成版面分析、表格重建、自检）：

   ```bash
   SKILL=/skills/weekly-skill          # 本仓库根目录亦然
   python "$SKILL/scripts/parse_document.py" --case /input/case.json --out /app/output
   ```

   | 参数 | 默认 | 说明 |
   |---|---|---|
   | `--case` | `/input/case.json` | 不存在时退化到 `--pdf` 或 `/input` 下首个 PDF |
   | `--pdf` | 由 case 解析 | 直接指定论文 |
   | `--out` | `/app/output` | 输出目录 |
   | `--max-pages` | 60 | 超出截断并在 `warnings` 记录 |

   产物：`document.md`、`blocks.json`、`check.json`、`figures/`。

3. **按合同作答**：逐条读 `document.md`（配合 `blocks.json` 的 `page`+`quote` 做定位），为**每个**合同字段写一条答案到 `/app/output/answers.json`：

   ```json
   {"answers": [
     {"key": "answer", "value": "…回答原文能支撑的结论…", "page": 3, "quote": "原文里逐字出现的一段"},
     {"key": "table_value", "value": "23.75", "page": 5, "quote": "同一行的原文片段",
      "table": {"row": 2, "column": "R@10"}}
   ]}
   ```

   - `value` 只写材料里能支撑的内容；答案里出现的每个数字都必须能在 `quote` 里找到。
   - 表格类字段额外给 `table.row` / `table.column`，与 `value` 三者一致。
   - **答不出来就明说**：`"value": null, "missing_information": "object_not_in_material"`（或 `text_not_reported` / `parse_failed`），状态会被记成 `blocked`，绝不猜。

4. **核验并出结果**（确定性，回原文逐字比对）：

   ```bash
   python "$SKILL/scripts/answer_case.py" --case /input/case.json \
       --work /app/output --answers /app/output/answers.json --out /app/output
   ```

   它会：把结构类字段（title/authors/abstract/sections/tables/figures/references/pages/blocks/markdown）用规则补齐；对每条答案做页码、逐字引用、数字溯源、表格行列四项核验；写出 `result.json`（含 `parse`、`case_status`、`document_structure`、`verification`，并把合同字段在根上镜像一份）与 `verification.json`。

   退出码：`0` = `complete`/`incomplete`；`2` = `blocked`/`failed`（原因写在 `uncertainty`）。

5. **没有 Agent 答案时**（只用确定性解析交付）：`python "$SKILL/scripts/answer_case.py" --case … --work /app/output --auto --out /app/output`。此时 `case_status` 通常是 `blocked`——这是**诚实**结果，不要改字段骗成 `complete`。

6. **自查一遍再收工**：`python "$SKILL/tests/selftest.py"`（19 项，含伪造引用、数字无来源、缺答案、页码越界四个反例）。

## Validation（每次交付前逐条过）

| # | 检查 | 通过标准 |
|---|---|---|
| 1 | 必填字段齐 | 合同里每个 key 都在 `result.json` 根上，且非 `null`，或显式写了 `missing_information` |
| 2 | 合同覆盖 | `verification.contract_coverage` 为 pass（n/n 字段已答） |
| 3 | 页码范围 | 每条答案的 `page` 在 `1..pages` 内 |
| 4 | 逐字引用 | 每条答案的 `quote` 能在该页文本里逐字找到（去空白、忽略大小写后比对） |
| 5 | 数字溯源 | 答案里的每个数字都出现在它自己的 `quote` 里（页码除外） |
| 6 | 表格行列 | 表格类答案 `row`/`column`/`value` 三者一致，且 `column` 在引用里 |
| 7 | 缺失声明 | 未答字段都有 `missing_information` 原因，状态不是 `complete` |

## Failure modes

| 症状 | 动作 |
|---|---|
| `result.json.status=failed` + `reason=encrypted_pdf` | 加密 PDF：不生成占位内容，报失败并说明原因 |
| 某些页 `scanned_pages` 有值、文字层 < 40 字符 | `parse.status=partial`，在 `uncertainty` 写明页码与"需 OCR，本 Skill 不伪造内容" |
| 表格重建不可靠（列数、空单元、拆开的小数点、跨行括号） | 改出该页渲染图 + 题注 + 说明，`check.json.tables_as_image` 计数；绝不输出可能改写数值的表格 |
| 合同字段找不到依据 | `value: null` + `missing_information`，`case_status=blocked`，退出码 2 |
| 引用找不到 / 页码越界 | `answer_case.py` 判 fail，`case_status` 降为 `incomplete`/`blocked`；**回头改引用，不要改检查器** |
| 页数超限 | 截断并记 `warnings`，`status=partial` |
| `case.json` 缺失 | 退化到 `/input` 首个 PDF；仍找不到则 `status=failed` |
| 双栏误判 | 单页栏数判定要求每栏至少 3 行，不足按整页 y 序输出 |
| 运行时报 `ModuleNotFoundError: fitz` | `pip install pymupdf>=1.23`（其余仅 stdlib） |

## 解析规则（做对的细节）

1. **栏序**：以行中线判定左右栏；整宽行（>72% 页宽）作为分带边界，带内先左栏后右栏。跨栏标题与通栏图不会串栏。
2. **页眉页脚**：跨页重复出现且位于页面上/下 8% 的行、纯页码行判为版式信息剔除，条数记入 `check.json.running_head_lines_dropped`。
3. **标题层级**：编号（`3.1`）决定层级；`Abstract/Introduction/...` 等规范词为一级；加粗短行（不含邮箱、符号、冒号结尾）为候选标题；章节号独立成行时与下一行合并。
4. **表格**：先用 PyMuPDF 定位表格几何，再**按单元格矩形回收原文词序**重建单元格（`23.75` 不会被拆成 `23` 与 `.`）。无横线的三线表若一格压多行，按基线拆行。
5. **图表**：过滤图标级小图（<90×60 pt），按题注邻近关系绑定编号；题注折行按"未以句末标点结束"续接。
6. **页锚点**：每页起始写 `<!-- page N -->`，配合 `blocks.json` 的 `page + block id` 定位到块。
7. **诚实边界**：无文字层的页记入 `uncertainty`，不伪造内容；加密 PDF 直接 `status=failed`。

## 预算与边界

- 一次解析 + 一次核验两条命令即可完成；预算参考：900 秒 / 64 次模型请求（解答 3 个案例绰绰有余）。
- 产物全部是 UTF-8 文本（`document.md`/`*.json`），`figures/` 里的 PNG 属运行期产物。
- 数学公式按文本原样保留（上下标可能降级为普通字符），不做 LaTeX 还原。
- 无框线且列宽随内容变的表格可能被判不可靠，此时给渲染图而非重排——**位置对、数值对，比"看起来像表格"重要**。

## 最小示例

仓库不放二进制样例（平台预检只接受 UTF-8 文本资源），演示 PDF 现场生成：

```bash
python examples/make_sample_pdf.py examples/sample.pdf
python scripts/parse_document.py --case examples/example_case.json --out /tmp/demo
python scripts/answer_case.py --case examples/example_case.json --work /tmp/demo --auto --out /tmp/demo
```

生成物为两页合成论文（虚构数据），用于核对标题、段落、表格、页锚点与核验链路。示意输出见 `examples/expected_shape.json`（**示例数据，不是正式案例结果**）。
