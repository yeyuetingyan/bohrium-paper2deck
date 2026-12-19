# plan.json 规范

`build_deck.py` 的输入。所有字段大小写敏感，路径相对 `plan.json` 所在目录。
机器可读版本见 `schema/plan.schema.json`（JSON Schema 2020-12）。

> 也可以先用 `plan_assist.py <paper.json> --out plan.json` 生成一份**已通过校验的骨架**，再让模型改写措辞、补 `notes`。骨架里的要点都在写入前用"去空白近似匹配"回查过页文本，查不到的不产出；`assist.json` 会列出 `next_steps` 与 `warnings`（例如某章未识别、某表注定位不到）。

## deck

| 字段 | 类型 | 说明 |
|---|---|---|
| `short_title` | str | 页脚左端文字，建议 ≤ 56 字符（按词边界截断） |
| `kicker` | str | 标题页顶部小字，如"组会汇报" |
| `max_slides` | int | 页数上限；**产物实际页数**另由 `build_deck` 的 `output_pages` 报告 |
| `slide_count` | int | 可选；固定页数（多页硬错；少页由 `build_deck --case/--plan-out` 自动补页并写回） |
| `template` | str/null | 模板路径；命令行 `--template` 优先 |
| `starting_deck` | str/null | **起始稿件**路径；命令行 `--starting-deck` 优先。给出则走**就地编辑**模式 |
| `audience` / `duration_min` | str/int | 写入 result.json，供评审对照 |
| `number_exceptions` | list | 可选；声明式数字例外 `[{"token":"2026","reason":"模板页脚年份","slides":[1]}]`，`reason` 必填（≥4 字），供 `audit_numbers.py` 识别非测量值数字 |

> `max_slides` 只是上限。题面里的 `fixed slide count` 是**硬约束**，核的是
> "产物实际页数 == 计划页数"，由 `check_deck` 的 `slide_count_matches_plan` 判。
> 案例给出的固定页数（`case.json` 的 `slide_count` / `num_slides` / `page_count`）
> 由 `validate_plan.py --case case.json` 核对：**多页硬错；少页 warning**，由
> `build_deck.py --case ... --plan-out ...` 在构建时自动补 section 页并写回；
> `plan_assist.py --case` 也会把 `slide_count` 读作目标页数。

## slides[]

公共字段：`id`（唯一）、`type`、`kicker`、`title`、`claim`、`notes`、`evidence`。

### 模板对齐字段（**用模板时必须写**）

| 字段 | 类型 | 说明 |
|---|---|---|
| `layout` | str | **模板里真实存在的版式名**，必须逐字抄 `template_map.json` 的 `numbers.layout_names`。自己发明的名字会被 `validate_plan` 判硬错 |
| `placeholders` | dict | `{"<idx>": "<文本>"}`，idx 必须是**该版式真实拥有的**占位符（见 `template_map.json` 的 `layouts[].placeholders[].idx`）。填不存在的 idx 会被判硬错 |

示例：

```json
{
  "id": "s2", "type": "bullets", "layout": "Title and Content",
  "title": "方法：加速老化与表征",
  "placeholders": {"0": "方法：加速老化与表征"},
  "bullets": [{"text": "85°C / 85% RH 连续 1000 h", "level": 0}],
  "claim": "方法可复现", "notes": "强调取样密度",
  "evidence": [{"page": 3, "kind": "section", "label": "Methods", "quote": "aging"}]
}
```

**要点别自己加项目符号。** 模板的正文占位符通常自带 `buChar`；
若在 `placeholders` 或 `bullets[].text` 里再写一个行首 `•`，渲染出来是 `• •`。
构建器会检测继承来的项目符号并自动剥掉手工符号（`change_log` 里标
`bullets_stripped`），但**最好一开始就别写**。

> 这套字段必须先有 `template_map.json`（`template_autopsy.py` 产出）才能校验：
> `validate_plan.py plan.json --template-map work/template_map.json`。
> 不传地图时这两条核对**做不了**，报告里会说"模板套用无法逐页核对" ——
> 那是**未核**，不是通过。

- `claim`：本页主张，一句陈述句。`figure/table/comparison` 页未给 `subtitle` 时，claim 会显示为副标题。
- `notes`：40–120 字，讲稿。不复述要点，写过渡、强调与追问预案。
- `evidence`：`[{page:int, kind:"figure|table|section|text|equation", label:str, quote:str}]`。

### type = title

| 字段 | 说明 |
|---|---|
| `title` | 论文标题（原文，不求翻译） |
| `subtitle` | 一句中文副标题：方法名 + 做了什么 |
| `authors` / `venue` | 作者、期刊会议与年份 |
| `takeaway` | 一句话结论，≤ 30 字 |

### type = bullets

| 字段 | 说明 |
|---|---|
| `bullets` | `[{text, level}]`，3–5 条，level 0/1 |
| `side` | 可选 `{title, text}`，右侧主张卡片，text ≤ 60 字 |

### type = figure

| 字段 | 说明 |
|---|---|
| `figure` | `{path, label:"Figure 1", caption, clip?, page_size?}` |
| `bullets` | 可选 2–4 条读图要点，显示在右侧 |
| `subtitle` | 可选；**若与标题末尾重复建议留空**（构建器会自动去重，避免双行标题压住副标题） |

`path` 用 `paper.json` 中 `figures[].image`；表格渲染图（`tab_*.png`）也走这里，`label` 写 `"Table 2"`。
`clip`（`{x0,y0,x1,y1}`，PDF 坐标）与 `page_size`（`[width,height]`）来自 `paper.json`，构建时按比例裁掉图注与邻栏；缺省则整图等比缩放。

### type = table

| 字段 | 说明 |
|---|---|
| `table` | `{rows: [[...]], header: true, label, caption}` |

仅当单元格解析可信时使用；多级表头、跨列合并常被解析错，改用表格渲染图。

### type = comparison

| 字段 | 说明 |
|---|---|
| `columns` | `[{title, items:[{text}]}]`，2–3 栏，每栏 3–4 条 |

适合"本文 vs 基线""编码器 vs 解码器""优点 vs 局限"。

### type = section

| 字段 | 说明 |
|---|---|
| `number` | 章节号，如 "02" |

### type = closing

| 字段 | 说明 |
|---|---|
| `title` | 常用"谢谢，欢迎讨论" |
| `claim` | 一句话总结 |
| `footer` | 材料来源（作者、会议、arXiv 号） |

## 完整示例

见 `examples/example_plan.json`。校验命令：

```bash
# 用模板时（推荐）；有 case.json 时加 --case 核精确 slide_count
python scripts/validate_plan.py plan.json --case case.json --template-map work/template_map.json
# 从 PDF 起手时
python scripts/validate_plan.py plan.json --paper paper.json --case case.json
```

常见错误：缺 `claim`、`evidence.page` 不是整数、`figure.path` 不存在、页数超 `max_slides`、
计划页数与 case 的 `slide_count` 不相等、**`layout` 不在模板里**、**`placeholders` 的 idx 该版式没有**。
