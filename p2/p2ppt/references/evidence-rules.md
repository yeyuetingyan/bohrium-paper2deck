# 证据规则：页级映射、引用完整性、数值溯源

这本题面点名的头号失败是「讲到第三页时引用的其实是不存在的图」。
所以证据不是"生成的副产物"，而是**先建、后核、再上页**的独立交付物：
`evidence_map.json`（每页每条要点的定位 + 原文引用 + 落地方式）。

```bash
python scripts/evidence_check.py deck_plan.json --paper-model work/paper_model.json \
    --out out/evidence_map.json --json out/evidence_report.json
```

`evidence_map.json` 里每条 `evidence` 条目：

| 字段 | 含义 |
|---|---|
| `kind` | `figure` / `table` / `section` / `equation` / `data` |
| `label` | 规范化编号：`图2` `表1` `式3`，章节用 `S3` |
| `page` | 该图/表/节在论文中的页（来自 PDF 文本层，不是猜的） |
| `caption` | 图注/表题/章节标题原文 |
| `figure_kind` | `data` / `schematic` / `unknown`（示意图守卫用） |
| `quote` | 支撑这句话的**原文片段** |
| `quote_grounded` / `grounding` | 是否真的能在论文里找到，以及用哪种匹配方式找到 |
| `sid` | 命中的句子 id（可回到"哪一句"） |

## 五道闸门

### 1. `citation_exists` —— 编号必须真实存在（hard）

扫描**页面文字 + 备注**里所有 `图N / 表N / 式N / Fig.N / Table.N`，
逐个核对抽取出的论文面（figure/table/equation 清单）。引用不存在的编号：

```json
{"slide": 4, "citation": "图9", "exists": false,
 "available": ["图1", "图2", "图3", "图4"]}
```

报错**点名页码与编号，并列出论文实际有的编号**，方便立刻改。

### 2. `quote_grounded` —— 引文必须落在论文文本里（hard）

引用片段要与论文文本逐字对上（空白归一化后为子串）。
中文 PDF 会把一句话折行，折行读出来的空格会让"逐字"看起来不成立，
所以第二级用**去空白形式**再比对一次；除此之外不放松任何东西
（字符必须相同且顺序相同）。少于 8 个权重字符的"引用"判为
`quote_too_short_to_pin_anything`——一段 3 个字的引文钉不住任何主张。

### 3. `number_provenance` —— 页面数字必须能回到原文（hard）

页面（主张 + 要点，剔除 `图N/表N` 这类编号后）出现的每个数字，必须满足其一：

- 出现在**本页某条证据引用**里；或
- 出现在**本页引用的某张表**的表体单元格里（记 `table_row`，带行号）

找不到 → `no_quote_on_this_slide_contains_it`，点名 `slide` + `value` + `unit`。
`0..5` 这类小整数在无出处时按"平凡计数"放行，并在指标里计数。
数字匹配排除 ASCII 词内数字（`SnO2` 里的 `2` 不算一个数值），避免把化学式误当数据。

### 4. `unit_integrity` —— 单位不许被改写（hard）

- 引文路径：取数字**紧跟其后**的单位词，与页面单位做规范化比较
  （`％`→`%`、`纳米`→`nm`、`摄氏度`→`°C`、`毫伏`→`mV`…）。
  用"跟随令牌"而不是整段尾部比较——否则 `由 320 纳米增至 410 纳米`
  这类正确文本会被误判。
- 表格路径：单位属于**列**，从表头逐列读出再按列比对。
  用"整行表头做子串"会在 `A ⊂ mA/cm2` 上假通过，所以逐列。

不一致 → `unit_differs_from_table_column` / 引文侧的单位差异，全部点名。

### 5. `schematic_not_shown_as_data` —— 示意图不得当实验数据（hard）

图注含 `示意/流程/方案/机理/原理图/schematic/scheme/workflow` 等词判为
`schematic`。**图注优先于上下文关键词**：否则相邻图的"衍射/谱/统计"
会把一张示意图改成"数据"（第一版真的这么错过）。判据：

- 带数字的要点，其证据落在 `schematic` 图上 → 直接失败；
- 卡片上对示意图会显式标注「示意图（非实验数据）」，防止听众误读。

## 还有一条 soft 闸门

`notes_numbers_exist_in_paper`：备注里说的数字也必须在论文里出现
（"60 秒"不能变成"90 秒"）。备注是口语，所以判 soft——差异会出现在
`evidence_report.json` 与 `result.json` 的 `compliance_checks`/`exceptions` 里，
但**不单独把 `status` 降为 `partial`**；hard 失败才降档。

## 位置口径

- PDF：`page` 是 1 起的 PDF 页序（文本层）。
- 纯文本：只认文件里的显式页栏 `<!-- page: N -->`；没有就**不假装有页码**，
  退到 `section` 定位，并在 `locator_scheme` 里说明。
- 章节：`S0` 是文首（题名/摘要），后续按检出顺序编号；标题会随抽取变化，
  **引用章节前先读一次 `paper_model.json`**，别照抄示例里的编号。
