# plan.json 规范（v2）

`build_deck.py` 的输入，也是 `validate_plan.py` / `validate_narrative.py` /
`audit_numbers.py` 的共同坐标系。字段大小写敏感；所有路径**相对 `plan.json` 所在目录**。

> 可以先跑 `plan_assist.py <paper.json> --case case.json --out plan_draft.json` 出一份**骨架**
> （页序 + 从原文回查过的证据锚点；`--case` 会读固定页数 `slide_count` 写进 `deck.slide_count`，
> 读 `audience/minutes` 写进 `deck.audience/minutes` 并（仅当两者都在时）生成封面副标题；
> 四类章节齐全时从原文派生 `deck.mainline` 与每页 `role`，并给内容页生成草稿 `claim` + `notes`）。
> 仍要按模板补 `layout`/`placeholders` 并改写文案与讲稿；缺 case 事实时不得编造受众/时长。

## deck

| 字段 | 类型 | 说明 |
|---|---|---|
| `short_title` | str | 页脚左侧文字（建议 ≤26 字符） |
| `kicker` | str | 标题页顶部小字，如 `组会汇报` |
| `max_slides` | int | 页数上限。**题面的 `fixed slide count` 是硬约束**，核的是"产物页数 == 计划页数" |
| `slide_count` | int | 固定页数（`plan_assist --case` 从 `case.json` 的 `slide_count` 写入）；`validate_plan.py --case` 按 case 的固定页数**精确相等**核对，声明了 `deck.slide_count` 也精确核对 |
| `minutes` | number | 汇报时长（分钟）—— 讲稿总量与它比 |
| `audience` | str | 受众（导师/评审/同行）；换受众时先改这里再改文案 |
| `language` | `zh\|en` | 决定语速口径（zh 240 字/分，en 150 词/分） |
| `mainline` | obj | **主线四要素**，见下 |
| `number_exceptions` | list | 声明式数字例外，见下 |
| `density_limit` | number | 单页可见字数上限（默认 520，可用 `--density-limit` 覆盖） |
| `template` / `starting_deck` | str/null | 命令行参数优先 |

### deck.mainline（题面第 1 项交付）

```json
"mainline": {
  "question":  "湿热环境下钙钛矿电池效率衰减快，能否不牺牲初始效率提高保持率",
  "method":    "SnO2 界面钝化 + 85 °C / 85% RH / 1000 h 加速老化对照",
  "results":   "初始 PCE 22.4% vs 20.1%；1000 h 保持率 91.2% vs 78.5%",
  "limitations": "0.09 cm2 小面积、加速条件不等价户外 25 年、钝化层化学稳定性未表征"
}
```

四个键**缺一个**就 `narrative_mainline_missing`（hard）。写一句话即可，但必须是这一句，
不是"本文研究了一种……"这种空话。

### deck.number_exceptions

```json
"number_exceptions": [
  {"token": "2026", "reason": "模板页脚年份，不是研究数据"},
  {"token": "4", "slides": ["s1"], "reason": "汇报时长（case 约束 minutes=4）"}
]
```

`reason` 少于 4 字判无效；可选 `slides` 限定作用页（不加则对整个 deck 生效）。

## slides[]

公共字段：`id`（唯一）、`type`、`role`、`title`、`claim`、`notes`、`evidence`、
以及使用模板时必填的 `layout` / `placeholders`。

### role（题面第 2 项交付：每页承担的叙事角色）

词表（`validate_narrative.py` 的 `ROLE_FAMILY`，**显式映射，不做语义猜测**）：

| role | 归入主线要素 | 典型页 |
|---|---|---|
| `cover` | cover | 封面（必须在第 1 页） |
| `question` / `gap` / `motivation` | question | 研究问题、缺口 |
| `method` / `design` / `setup` | method | 方法、装置、数据 |
| `result` / `figure` / `table` / `comparison` / `evidence` | result | 结果、对比、图表页 |
| `limitation` / `threat` | limitation | 局限、效度威胁 |
| `outlook` | outlook | 展望（不顶替 limitation） |
| `closing` / `thanks` | closing | 结语（末尾两页内） |

硬规则：四要素**各有页面承担**；首次出现顺序必须是 问题 → 方法 → 结果 → 局限；
封面在首、结语在末尾两页内。**`outlook` 不能拿来充当 `limitation`**（这条被打穿过）。

### 模板对齐字段（用模板时必填）

| 字段 | 说明 |
|---|---|
| `layout` | **模板里真实存在的版式名**，逐字抄 `template_map.json` 的 `numbers.layout_names` |
| `placeholders` | `{"<idx>": "<文本>"}`，idx 必须是**该版式真实拥有**的占位符 |

不建议在 `placeholders` 或 `bullets[].text` 里手写项目符号：模板正文占位符通常自带
`buChar`，再写一个 `•` 会渲染成 `• •`。构建器会剥掉（`change_log` 标 `bullets_stripped`）。

### type = title / closing

| 字段 | 说明 |
|---|---|
| `title` | 封面标题（原文，不求翻译） |
| `subtitle` | 一句副标题：受众 + 时长（例：`组会汇报（4 分钟）`） |
| `placeholders` | `{"0": title, "1": subtitle}` |

### type = bullets

| 字段 | 说明 |
|---|---|
| `bullets` | `[{text, level}]`，3–5 条，level 只用 0/1；单条 ≤72 字（超过易折两行） |
| `claim` | 一句话主张（≤60 字），**不是段落** |
| `notes` | 讲稿，40–120 字；写过渡/强调/追问预案，不重复页面文字 |

### type = figure

| 字段 | 说明 |
|---|---|
| `figure.path` | 真实图片文件；与 `unavailable_reason` **二选一** |
| `figure.label` | `Figure 1`（用于 `verify_evidence` 与图注编号比对） |
| `figure.caption` | `图 1 ……`，编号必须与 `label` 一致 |
| `figure.redrawn` | 重绘时必须 `true`，且必须给 `data_source` |
| `figure.unavailable_reason` | 拿不到原图时写明原因（页面上如实标"未还原"） |

### type = table / comparison

| 字段 | 说明 |
|---|---|
| `table.rows` | 二维数组；单元格数值同样受 `audit_numbers.py` 约束 |
| `columns` | comparison 页的两列 `[{title, items}]` |

### evidence（每页都要，封面页除外）

```json
"evidence": [{"page": 3, "kind": "figure", "label": "Figure 1",
              "quote": "1000 h 老化后，钝化组效率保持初始值的 91.2%"}]
```

- `page`：PDF **物理页序**（与 `paper.json` 的 `page` 一致）；
- `kind`：`figure|table|section|text|equation`；
- `quote`：10–40 词原文，不改写、不拼接两处不相邻的句子。

`build_deck.py` 会把 evidence 压成页脚一行来源（`来源：图 1 p.3 · §Results p.3`），
同时追加进该页讲稿备注（`kind=evidence_note`）并填入存在且为空的模板 `FOOTER` 占位符；
`content_map.change_log` 会留下对应 before/after 记录。

## 阈值汇总（都可从命令行改，改过的值会写进报告）

| 判据 | 默认 | 出处 |
|---|---|---|
| 单页可见字数 | 520 | `validate_narrative.py --density-limit` |
| 页级主张长度 | 60 字 | `--claim-limit` |
| 讲稿语速 | 240 字/分（zh）/ 150 词/分（en） | `--rate` / `--lang` |
| 讲稿总量上限 | `minutes × 语速 × 2.5` | `--over-ratio` |
| 正文最小字号 | 10 pt | `check_deck.py --min-font` |
| 溢出余量倍数 | 1.02 | `check_deck.py --overflow-tolerance` |
| 图片变形容差 | 2% | `check_deck.py`（固定） |
| PDF 页面宽高比容差 | 0.5% | `check_render.py`（固定） |
| 文字包围盒容差 | 1 pt | `check_render.py`（固定） |
