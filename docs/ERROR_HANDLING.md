# 异常处理表

三类异常分开处理：**材料层**（读不到论文）→ **转换层**（抽得不好）→ **交付层**（排不下、渲染不出）。
每一行都写明"识别信号 → 处置 → 交付里怎么记"。

## A. 材料层：论文本身读不出来

| 情况 | 识别信号 | 处置 | 交付记录 |
|---|---|---|---|
| PDF 加密 | `extract_paper.py` 返回 `status=error, reason=encrypted_pdf` | 停。不生成任何页 | `status=failed`，`uncertainty` 写"PDF 加密无法读取" |
| PDF 损坏/非 PDF | 同上，`reason=unreadable_pdf` | 停 | 同上 |
| 扫描件（无文字层） | `paper.json` 的 `page_text` 全为空或极少 | 不冒充抽取成功；若有 OCR 工具先用 OCR，否则停 | `status=failed`，写明"需 OCR" |
| 论文路径在 `case.json` 里对不上 | 文件不存在 | 在 `/input` 下找唯一 `.pdf`；仍找不到则停 | `status=failed`，列出实际找到的文件 |
| 领域标签与正文不符 | —— | **以正文为准**，标签只用于选叙事范式 | `uncertainty` 记一行 |

## B. 转换层：抽得到但抽得不好

| 情况 | 识别信号 | 处置 | 交付记录 |
|---|---|---|---|
| 抽到 0 张图（矢量图论文） | `paper.json.figures` 为空，但正文有"图 1" | 已按"图形簇 + 图注邻接区域"渲染；仍为 0 则改用要点页 | `uncertainty` 写"该论文图为矢量绘制，未抽出位图" |
| 图裁切框偏大/偏小 | 预览里图带进正文行 | 用 `clip` 调裁切框重跑 `extract_paper.py` | `warnings` 记一次 |
| 正文词被粘成一串 | `GPTusedthesame…` | 已按字符盒间隙补空格，通常无需人工 | —— |
| 表格解析错列 | 单元格内容错位 | **不要"修正"**，改用表格渲染图 `tab_*.png` 放 `figure` 页 | `uncertainty` 写"表 N 使用渲染图，未结构化" |
| 表注定位不到 | `paper.json.tables[i]` 无 `caption_page` | 跳过该表页（不可核验的表页比缺页更糟） | `assist.json.warnings` 说明 |
| 章节切分过粗 | `sections` 少且长 | 按页码手工划段，或直接依据 `page_text` 取证据 | `uncertainty` 记一行 |
| 公式为图片 | `equations` 为空但正文有公式号 | 用页图承载，不写 LaTeX 猜测 | `uncertainty` 记一行 |

## C. 交付层：内容有但排不下 / 打不开

| 情况 | 识别信号 | 处置顺序 |
|---|---|---|
| 要点溢出文本框 | `check.json` 的 overflow 项 | ① 减要点 → ② 改短文案 → ③ 降字号（不低于 9pt） |
| 标题过长压到版心 | `check.json` | 缩短标题，`short_title` 供页眉使用 |
| 页数超限 | `plan.slides` 数 > `max_slides` | 合并次要页，保"问题-方法-结果-局限"四段；不要删证据页 |
| 某页无证据 | `validate_plan.py` fail | 补 evidence 页码；补不出就把该页改成 `section` 页或删掉 |
| 某页无讲稿 | `check.json` 的 notes 项 | 补 `notes`（过渡 + 强调 + 可能被追问的补充） |
| 模板占位符不足 | `build_deck.py` 的 `warnings` | 回退内置版式，并在 `uncertainty` 说明 |
| 模板替换后配色/页脚被改 | 目视预览 | 立即停止使用该模板路径，改用占位符填充；改母版等于作废交付 |
| 字体缺失导致换行崩坏 | 预览里字距异常、行数变多 | 正文统一 Arial / Noto Sans CJK SC，重渲染后再看一遍 |
| 无渲染器 | `render.json.status=no_renderer` | 保留 `deck.pptx`，`status` 降 `partial`，**不要伪造预览图** |
| 导出 PDF 失败但 PPTX 正常 | `render.json.status=error` | 同上，写明"PDF 未生成" |

## D. 四条"不要做的事"

1. 不要为了凑页数编造证据页码——`verify_evidence.py` 会当场拆穿，且声明 `evidence pass` 就成了假证。
2. 不要把示意图当实验数据陈述；他人的结果不得写成"本文结果"。
3. 不要在加密/损坏 PDF 上生成占位内容——那是伪造科学数据。
4. 不要把"渲染没跑"写成"渲染通过"；`status=partial` 比假 `ok` 便宜得多。

## 退出码约定

| 码 | 含义 | 谁返回 |
|---|---|---|
| 0 | 成功（含带 `warnings`） | 全部脚本 |
| 1 | 校验未通过（`plan` 或 `check` fail） | `validate_plan.py` / `check_deck.py` / `verify_evidence.py`（semantic fail） |
| 2 | 输入不可用（缺文件、加密、空材料）——不产生半成品 | `extract_paper.py` / `plan_assist.py` |
| 3 | 环境问题（无渲染器、字体缺失） | `render_preview.py` |
