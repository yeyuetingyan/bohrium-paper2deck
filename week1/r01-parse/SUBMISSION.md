# SUBMISSION.md

> 本文件按题面「好任务 / 好作品 / 好效果」三段说明（题面 §4 的要求形态）。

## 好任务

- 把科研 PDF 解析成**带页码锚点**的结构化 Markdown，并逐条回答 `output_contract`（每题带 page + 逐字 quote）。
- 适用：文献文档解析、PDF 转结构化、章节/表格/图表/参考文献提取。
- 不做：扫描件 OCR。

## 好作品

| 部分 | 职责 |
|---|---|
| `scripts/paperkit.py` | PDF 解析原语（页/块/表格/标题层级/页眉页脚剔除） |
| `scripts/parse_document.py` | 产出 `document.md` + `blocks.json`（块级页码索引） |
| `scripts/answer_case.py` | 按合同作答 + 7 项核验 + 双状态 |

**主要判断规则**：

1. 引用逐字命中（允许相邻页续接并标注）
2. 数字必须在引用里；表格答案要求 row/column/value 一致
3. 答不出来写 `missing_information` + `blocked` + rc2，不填 null 不猜

## 好效果

- 自检 19 项全过（含伪造引用 / 无来源数字 / 缺答 / 页码越界 四组反例 + 3 条降级）；平台成绩 **64.67**。
- 每条交付都附核验明细（`verification.json` / `check.json`），核验项逐条 pass / fail，而不是只在说明里自称「已验证」。
- 缺料 / 读不出 / 字段无从映射 → 直接 `blocked` + 退出码 2，不静默成功、不填 null。

**仍会失败或有限制的地方**（如实写）：

- 扫描件只标注
- 图表内容按题注与页内文字定位
- 以上结论来自合成样例与自检脚本；换输入分布时需重跑自检。
