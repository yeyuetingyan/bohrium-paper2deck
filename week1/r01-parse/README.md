# PaperParse：文献文档解析 Skill

把科研 PDF 还原成**可回溯的结构化 Markdown**（标题层级、段落顺序、GFM 表格、图表题注与图片、页码锚点），并**按 `output_contract` 逐条作答且核验到原文**。属于玻尔产品周赛北化分站赛第一期「阅读01｜文献文档解析」参赛作品，只含 Skill 与运行资源，不含预制案例答案。

设计主线是一句话：**状态由校验决定，不由乐观决定**——`parse.status`（文档能不能读）与 `case_status`（合同答没答完）分离，骨架一律 `incomplete`，缺答案记 `missing_information`/`blocked`，只有全部必填字段通过「页码 + 逐字引用 + 数字溯源 + 表格行列」四项核验才允许 `complete`。

## 1. 适用条件

- 输入是文本型论文 PDF（期刊、会议、预印本），要求转 Markdown / 结构化文本；
- 关注双栏顺序、页眉页脚、章节层级、表格行列、图表题注、逐块定位；
- 需要"回答问题并给出依据"：合同字段要按题作答，答案必须能指回原文页码与逐字片段；
- 不适用：扫描件（需 OCR）、公式 LaTeX 还原、跨文献比较。


## 2. 依赖

| 组件 | 版本 | 用途 |
|---|---|---|
| Python | ≥ 3.9 | 运行 |
| PyMuPDF（`pymupdf`/`fitz`） | ≥ 1.23（实测 1.28/2.1） | 文本层、词框、表格几何、页面渲染 |
| 字体 | 无要求 | 仅输出 PNG 与 Markdown，不排版 |

```bash
python -m pip install pymupdf
```

无网络调用、无外部服务；只在输出目录写文件。

## 3. 调用

```bash
# ① 解析
python scripts/parse_document.py --case /input/case.json --out /app/output
# ② 作答（Agent 写 answers.json：每个合同字段一条 value + page + quote）
python scripts/answer_case.py --case /input/case.json --work /app/output \
    --answers /app/output/answers.json --out /app/output
# ②' 没有 Agent 答案时，只用确定性规则填结构类字段（结果通常为 blocked，这是诚实结果）
python scripts/answer_case.py --case /input/case.json --work /app/output --auto --out /app/output
# ③ 自查
python tests/selftest.py
```

`case.json` 字段容错：`paper_path` / `pdf` / `input.paper` 均可；`max_pages` 限页；`output_contract` 的每个 key 都会出现在 `result.json` 根上（有答案填值，无答案填 `null` + `missing_information`）。

`answers.json` 形态：

```json
{"answers": [
  {"key": "answer", "value": "…", "page": 3, "quote": "原文逐字片段"},
  {"key": "table_value", "value": "23.75", "page": 5, "quote": "同行原文",
   "table": {"row": 2, "column": "R@10"}}
]}
```

## 4. 产物

| 文件 | 说明 |
|---|---|
| `document.md` | 正文 Markdown，页起始 `<!-- page N -->`，表格为 GFM，不可靠表格为图片 + 说明 |
| `blocks.json` | 块级锚点（`p3b12` 形式），含 page / kind / quote / hash |
| `figures/*.png` | 图与不可靠表格的页面渲染图（180 dpi） |
| `check.json` | 逐页块数、空页、表格可用性、扫描页、题名/作者、被剔除的版式行数 |
| `answers.json` | （Agent 写）合同字段的答案与引用 |
| `result.json` | `parse`/`case_status`/`primary_result`/`document_structure`/`answers`/`verification`/`evidence`/`uncertainty`，合同字段在根上镜像一份 |
| `verification.json` | 7 项核验逐条 pass/fail（与 `result.json.verification` 同源） |
| `tests/selftest-report.json` | 19 项自检的真实运行报告 |

7 项核验：`required_fields_present` / `contract_coverage` / `page_range` / `quote_verbatim` / `number_traceable` / `table_cell_consistency` / `missing_declared`。

## 5. 示例复现

仓库不放二进制样例（平台预检只接受 UTF-8 文本资源），演示 PDF 由脚本现场生成：

```bash
python examples/make_sample_pdf.py examples/sample.pdf      # 纯标准库，两页合成论文
python scripts/parse_document.py --case examples/example_case.json --out /tmp/demo
python scripts/answer_case.py --case examples/example_case.json --work /tmp/demo --auto --out /tmp/demo
```

生成物是合成文本（虚构的稀疏注意力实验），仅用于验证标题、段落、表格、页锚点是否正确还原，不参与评分。

## 6. 方法要点

1. **行 → 段**：PyMuPDF 按 span 取字并保留空白 span（否则单词间空格丢失），再按行距与列归属聚段；
2. **栏序**：整宽行切分带，带内左栏在前右栏在后；单页需两栏各≥3 行才判双栏，避免误切；
3. **版式噪声**：跨页重复的短行、页边纯页码、出版方声明（permission/copyright/arXiv 戳记）剔除并计数；
4. **表格**：表格几何来自 `page.find_tables()` 的单元格矩形，**单元格文本按原文词框重建**，再逐格做可靠性判定；不可靠即降级为渲染图，宁缺不错；
5. **锚点**：每块记录页码与内容哈希，`quote` 取前 160 字符，供人工或下游程序回查。

## 7. 限制与已知边界

- 数学公式保留为文本，上标/希腊字母可能与原文形式不同（例如 `d2` 实为 `d²`），这类差异写入 `uncertainty` 的通用说明而不逐条列；
- 无框线、列宽随内容浮动的表格多数会降级为图片；有横线的三线表通常可还原；
- 参考文献按 `[n]` 编号起条，跨页续行可能合并为一条，需抽查；
- 中文 PDF 的栏序判定同样适用，但中西文混排的行内空格可能与原版面略有差异；
- 仅实测于英文 arXiv 论文（Attention Is All You Need, 15 页，双栏、4 表 2 图），其他版式需按 `check.json` 复核。

## 8. 自查

跑完先看 `check.json`：`empty_pages` 应为空、`scanned_pages` 应为空、`tables_markdown + tables_as_image` 等于表数；再看 `verification.json` 的 7 项是否全 pass（只要有一项 fail，`case_status` 就不是 `complete`）；然后看 `document.md` 的标题列表是否与论文目录一致；最后抽查 3 个 `blocks.json` 条目，按页码回原文核对 `quote`。

想连核验链路一起验：`python tests/selftest.py` —— 19 项断言，真跑「解析 → 作答 → 核验 → 降级」四段，含四个反例（伪造引用、数字无来源、缺必填答案、页码越界）必须被抓到，报告写到 `tests/selftest-report.json`。

## 9. 维护

- 版本 `paperkit/1.0`（2026-11-25）；解析内核在 `scripts/paperkit.py`，任务入口在 `scripts/parse_document.py`；
- 新增版式支持只需扩展 `PDFDoc.ordered()/paragraphs()`，不改调用接口；
- 已知用例：arXiv:1706.03762（15 页，双栏，4 表 2 图，311 块，29 个标题，1 表可还原、3 表降级为图）。

> 状态口径说明：parse.status 只描述文档能否读出结构；case_status 描述输出合同是否被逐条答完并核验通过。两者独立，互不推断。

## 30 秒演示（现场抓错）

```bash
python demos/fail_demo.py
```

真跑一遍自检（不是录像）：先跑正常路径，再把"故意改坏"的反例逐条打出来 ——
每个反例都对应一个核验项，证明**这套东西会自己发现错**，而不是等评审替它发现。

想看更狠的手工版：把 `examples/` 里某个数字改掉、或删掉一段必须保留的内容，
按上面的流程再跑一次交付脚本，就会看到 `blocked` + 退出码 2。
