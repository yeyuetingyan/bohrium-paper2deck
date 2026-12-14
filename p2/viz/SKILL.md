---
name: research-figure-forge
description: 把一份科研数据表做成**可直接进报告/投稿的图件**，并同时交付可复跑的绘图代码、图注与逐元素核验证据。流程：读 /input 的 case.json、task.md 与 CSV/TSV/JSON/SQLite 材料 → 数据口径体检（缺失/重复/常数列/类别过多/单位证据） → 按「数据类型 × 分析目的」规则表选图型并写出被拒备选的理由 → 出图（bar/box/violin/hist/line/scatter/heatmap）→ 三层核验：①柱高·误差线·箱统计·直方箱计数·散点坐标·相关矩阵与源数据逐元素复算 ②像素与几何层（字体缺字形、标签重叠、文字出界、最小字号、绘图区真有墨、系列色真的画了出来、色盲与灰度可分辨） ③导出层（PDF 字体是否嵌入、PNG 分辨率与物理尺寸、SVG 文字是否被转成路径）→ result.json 镜像 output_contract 全部字段并带 case_id。当任务要求「把数据做成科研图」「画图/出图/可视化」「复现某图型」「统一图表样式·配色·字号」「发表级导出（300 dpi / 矢量 / 字体嵌入）」「核对图上元素与源数据是否一致」时使用。
---

# research-figure-forge

## 四条硬规矩（先读）

1. **每个视觉元素都要能回读、能复算**。柱高、误差线半长、箱体中位数与四分位、直方箱计数、
   散点每个坐标、相关矩阵每一格，全部从 matplotlib 的 artist 上读回来写进 `work/drawn.json`，
   再由核验脚本用 `work/data.json` **独立重算**一遍对账（差 > 1e-6 即硬伤）。
   不靠"我画的时候是这么想的"。
2. **画不出就说画不出**。字体缺字形、类别太多挤不下、只有 1 行、没有数值列、折线落在无序分类上 ——
   一律给出具体原因并拒绝，不做"看着还行"的兜底，也不静默换图型。
3. **单位与来源不许脑补**。轴上的物理单位必须能在来源里找到证据（列名括号里写着，或登记表里有）；
   来源没声明量纲就只写变量名。列名像某个公开数据集但**行数对不上**时，不借那个数据集的量纲登记。
4. **只产出一份图注**。图注由 `viz_render.py` 生成一次，写进 `drawn.json` 与 `figure_caption.md`；
   组装脚本只搬运、不重写。图注里每个数字都能追到"数据算出来的量"或"生成图注的那处自己声明写进去的量"。

## 何时触发 / 不该用

**该用**：给一份表要一张能进报告或投稿的图；任务里点了图型要求复现；要求统一配色/字号/栏宽；
要求 300 dpi 或矢量导出、字体嵌入；要求交代「图上元素与源数据是否一一对应」；图注要能独立读懂。

**不该用**：只要文字结论不要图（用统计分析类工具）；只做数据清洗不做图；
要求双纵轴组合图、堆叠柱、饼图、横向柱、地图/网络图（本包**不支持**，见「边界」）。

## 输入

- `/input/case.json`：可为空对象。识别这些键（同义名都支持）：
  - 内嵌数据：`rows` / `data` / `records` / `items` / `table`
  - 数据文件：`data_file` / `csv` / `path` / `file` / `dataset` / `db` / `sqlite` / `database`
  - 角色指定：`x_key` / `y_key` / `group_key`（也给 `x_index` 位置解析的退化路径）
  - 图型强制：`chart` / `chart_type`（**强制覆盖时仍要写 `chart.override_reason`，否则硬伤**）
  - `output_contract` / `contract` / `output_spec`：列出的字段必须出现在 `result.json` 根层
- `/input/task.md`（同义名 `task.txt` / `requirement.md` / `requirements.md` / `instructions.md`）：
  读不到就如实记录"找过哪里"，不假装读过。
- 数据文件：`.csv` / `.tsv` / `.txt` / `.data` / `.json`（对象数组、数组的数组、`{列:[...]}`）/ `.db` / `.sqlite`。
  搜索顺序：`case.json` 内嵌 → `case.json` 指路径 → `case.json` 同目录 → `materials/` → `data/`。
- 分隔符与表头：嗅探 `, ; tab | 空白`，**平手时取解析更宽的**（防止含逗号的 CSV 被当成单列）；
  表头按"首行是否为数值格"判定，不猜。

## 流程（四步，第一/三/四步确定性）

```bash
python scripts/viz_prep.py    --input /input --out /app/work
#  ↓ 需要覆盖规则提议时：写 /app/work/spec.json（字段见下），不需要就跳过
python scripts/viz_render.py  --work /app/work --out /app/output
python scripts/viz_check.py   --work /app/work --out /app/output
python scripts/viz_assemble.py --case /input/case.json --work /app/work --out /app/output
```

| 步骤 | 产出 | 说明 |
|---|---|---|
| prep | `work/plan.json`、`work/data.json`、`work/issues.md` | 剖面、角色、单位证据、质量体检、图型提议（含被拒备选与 forbidden 清单） |
| render | `out/figure.svg|pdf|png`、`out/figure_caption.md`、`work/drawn.json`、`work/render.json` | 真画 + 元素回读 + 导出；`drawn.json` 是核验的唯一依据 |
| check | `out/verification.json` | 45 条检查（38 条硬），**每条都带 measured 实测值** |
| assemble | `out/result.json`、`out/report.md`、`out/figure_code.py` | 合同字段镜像到根层、`case_id`、状态与不确定性 |

## 图型与编码（规则表 `scripts/chart_rules.json`）

按 **分析目的 × 列角色** 选图，提议与理由都落进 `plan.chart_proposal`；Agent 可以改，
但必须写 `chart.override_reason`，且**不能选进 forbidden 清单**的图型。

| 目的 | 首选 | 次选 | 被禁（写进 forbidden） |
|---|---|---|---|
| compare（分类间比大小） | `bar`（x 为连续列时**先声明分箱**） | `box` / `violin` | `pie`、`line`、`stacked_bar`、`dual_axis` |
| distribution（分布） | `hist`（单变量）/ `box`（分组） | `violin` | — |
| correlation（多列关联） | `heatmap`（≥3 个数值列） | `scatter`（两列） | `dual_axis` |
| trend（时间/有序趋势） | `line` | `scatter` | `bar`、`dual_axis` |
| relationship（两连续量关系） | `scatter` | `line` | `dual_axis` |

硬约束（违反即硬伤或直接拒绝）：

- **折线的 x 必须有内在顺序**（time / ordinal / numeric）。无序分类列画折线 → 渲染器拒绝，报 `line_requires_ordered_x`。
- **连续 x 画柱必须先声明分箱** → 否则拒绝，报 `bar_on_continuous_x_needs_bin`。
- **柱图基线不许截断**：y 轴下界 ≠ 0 且没有 `encoding.y.truncate_baseline.reason` → 硬伤 `baseline_not_truncated`；
  写了理由就放行（**不是"一截断就死"**）。
- **log 轴**要么不用，要么用且数据全为正 → 否则 `log_scale_declared` 硬伤。

`work/spec.json` 的最小写法（照抄改数即可）：

```json
{
  "chart": {"type": "bar", "reason": "分类间比大小，位置与长度最准",
            "override_reason": "仅当与规则提议不同才需要"},
  "encoding": {
    "x": {"column": "process", "bin": null, "level_order": null},
    "y": {"column": "strength", "aggregate": "mean"},
    "group": {"column": "batch"},
    "errorbar": {"kind": "sd"},
    "scale_x": "linear", "scale_y": "linear",
    "sort": "none"
  },
  "labels": {"xlabel": "process", "ylabel": "Mean strength (MPa)",
             "unit_x": null, "unit_y": "MPa", "title": null, "caption": null},
  "annotation": {"significance": []},
  "export": {"formats": ["svg", "pdf", "png"], "png_dpi": 300,
             "width_in": 3.4, "height_in": 2.6, "min_font_pt": 6.0, "file_stem": "figure"},
  "style": {"palette": "cvd_gray_verified", "grid": "y"}
}
```

- `errorbar.kind` ∈ `sd | sem | ci95 | none`。`ci95` 用 **t 分布双侧 95% 临界值**（不完全 Beta 二分求根，
  容差 1e-7），核验用同一算法复算。
- `annotation.significance` 每条必须有 `{test, p}`，否则硬伤 `significance_declared`。
  **包内不复算 p 值**，这一点会写进 `uncertainty` —— 不声称验证过。
- `labels.caption` 留 `null` 就用自动图注；自己写也行，但里面的数字必须能追到来源，
  否则软伤 `caption_numbers_traceable`。

## Validation（45 条，脚本执行并逐条落盘）

硬伤（38 条，出现即 `blocked` + rc 2，不要交）：

| 组 | 检查 | 判据 |
|---|---|---|
| 材料 | `input_read` | 数据/剖面产物读到了，且记下 kind/path/sha256 |
| 材料 | `task_recorded` | task.md 读到就记路径+sha256+正文；没读到就记"找过哪里" |
| 材料 | `columns_resolved` | spec 用到的列都在数据里，且数值列真的能解析成数 |
| 材料 | `units_scope_honest` | 轴上的单位 ⇔ 来源有证据（双向核：没证据不许标、有证据不该漏） |
| 图型 | `chart_type_allowed` | 图型在支持集合内 |
| 图型 | `chart_avoid_respected` | 没选 forbidden 里的图型（forbidden 由规则表按目标/角色触发） |
| 图型 | `chart_choice_reasoned` | `chart.reason` 非空 |
| 图型 | `chart_override_reasoned` | 与规则提议不一致时必须有 `override_reason` |
| 图型 | `line_on_ordered_x` | 折线 x 有顺序（不适用则 skip 并记入 uncertainty） |
| 图型 | `log_scale_declared` | log 轴已声明且数据全正 |
| 元素 | `drawn_rows_accounted` | 总行 = 保留 + 声明丢弃（丢了几行、哪些列缺，都要写） |
| 元素 | `points_drawn_equals_rows` | 散点/折线点数 = 保留行数 |
| 元素 | `scatter_coords_recompute` | **逐点坐标**与数据一致 |
| 元素 | `bar_heights_recompute` | 每根柱高 = 数据复算的 mean/median/sum |
| 元素 | `errorbar_lengths_recompute` | 每根误差线半长 = 复算的 sd/sem/ci95，且中心 = 均值 |
| 元素 | `hist_counts_recompute` | 每箱计数 = 复算 |
| 元素 | `box_stats_recompute` | 中位数/四分位/须 = 复算（须 = 1.5×IQR 内最远实测值，不插值） |
| 元素 | `violin_extent_matches` | 每个小提琴的纵向范围覆盖该组极值 |
| 元素 | `heatmap_matrix_recompute` | 相关矩阵逐格 = 复算（逐对完整案例 Pearson） |
| 元素 | `axis_limits_contain_data` | 所有数据点在轴范围内 |
| 元素 | `baseline_not_truncated` | 柱图 y 下界 = 0，或已声明截断理由 |
| 元素 | `series_count_matches` | 画的系列数 = 数据里的组数 |
| 元素 | `legend_matches_series` | 图例文字集合 = 组名集合 |
| 标注 | `axis_labels_present` | x/y 轴标目非空（热图除外） |
| 标注 | `errorbar_definition_stated` | 有误差线 → 图注必须写明 SD/SEM/CI 口径 |
| 标注 | `n_and_method_in_caption` | 图注含 n 与统计口径词 |
| 标注 | `caption_present` | 图注非空 |
| 标注 | `caption_consistent` | drawn / md / render / result 四处逐字一致 |
| 文本 | `text_sanity` | 无 U+FFFD、无连写标点（`••` 类）、无 None/nan 占位串 |
| 可读性 | `font_glyph_coverage` | **逐字符查字形**，任何要画的字缺字形即失败（报缺哪几个字） |
| 可读性 | `no_label_overlap` | 文本包围盒两两重叠率 ≤ 30% |
| 可读性 | `text_inside_canvas` | 所有文本在画布内（不被裁掉） |
| 可读性 | `min_font_size` | 最小字号 ≥ `export.min_font_pt` |
| 可读性 | `ink_in_axes` | 在**真实 PNG 像素**上，绘图区非背景占比 ≥ 0.3% |
| 可读性 | `series_colors_present` | 每个系列色（热图为色标数据端点）在 PNG 上的像素数 ≥ 5 |
| 可读性 | `colourblind_distinct` | 系列色两两：三型色觉障碍模拟 ΔE76 ≥ 8 **且**灰度 |ΔL*| ≥ 6 |
| 导出 | `export_formats_present` | 声明的格式都存在且字节 > 0 |
| 导出 | `png_resolution` | PNG 像素 = 物理尺寸 × dpi（±1），且头部 dpi ≥ 声明值 |
| 导出 | `pdf_fonts_embedded` | PDF 里有 `/FontFile*`（字体真的嵌入了） |
| 诚实性 | `checks_have_measurements` | 每条 pass/fail 都有 measured（防"恒 pass 的空断言"） |

软伤（只降 `partial`，不判死）：`caption_numbers_traceable`（图注数字追不到来源）、
`significance_declared`（显著性标记缺检验名或 p）、`palette_declared`（调色板未记录/发生回退）、
`pdf_no_fullpage_raster`（PDF 含位图对象；热图由 `imshow` 生成时如实标注，不声称纯矢量）、
`svg_text_preserved`（SVG 里 `<text>` 数为 0，即文字被转成路径）。

## 三个状态怎么读

- `status = ok`：无硬伤无软伤 → 可以交。
- `status = partial`：无硬伤、有软伤（典型：图注里的数字追不到来源、显著性缺 p）→ 可交但要读 `uncertainty`。
- `status = blocked` + 退出码 2：出现硬伤 → **不要交**，按 `verification.json` 的 `failed_hard` 逐条修。

## Failure modes

| 症状 | 动作 |
|---|---|
| `reason=no_data`（rc2） | 没有可用数据源；`detail` 里列了找过哪里、扫过哪些目录 |
| `reason=no_numeric_column`（rc2） | 没有任何可用作测量轴的数值列；输出里带 `columns_state`（每列为什么不可用） |
| `reason=no_chart_rule`（rc2） | 按目标+角色没有可推荐的图型；补 `case.json` 的 `chart` 或在 `chart_rules.json` 加规则 |
| `reason=line_requires_ordered_x`（rc2） | 无序分类 x 画折线；改 `bar`/`box`，或在 `encoding.x.level_order` 给真实顺序 |
| `reason=bar_on_continuous_x_needs_bin`（rc2） | 连续 x 画柱必须先给 `encoding.x.bin` |
| `reason=render_failed`（rc2） | 见 detail：`no_complete_rows` / `no_aggregatable_groups` / `heatmap_needs_2plus_columns` / `unsupported_chart:*` |
| `reason=missing_data`（rc2） | 没先跑 prep |
| `bar_heights_recompute` 失败 | 图不是从这份数据画的，或聚合口径写错 |
| `units_scope_honest` 失败 | 轴上的单位没有来源证据，或来源有单位但轴上没写 |
| `no_label_overlap` 失败 | 类别太多或标签太长：改旋转/换 box/减少类别，不要靠缩字号糊过去 |
| `font_glyph_coverage` 失败 | 环境没有覆盖这些字符的字体；报出的缺字要么换字体，要么改文本 |
| `colourblind_distinct` 失败 | 换调色板：`python scripts/palette_select.py --n <组数>` 现算一组 |

## 边界（明确不做的事）

- **不做**双纵轴、堆叠柱、饼图、横向柱、地图、网络图、3D 图 —— 不在支持集合内，请求会明确拒绝。
- **不复算显著性检验的 p 值**：`annotation.significance` 里的 p 由调用方给出，包内只核"有检验名与合法 p"，
  并在 `uncertainty` 里写明未复算。
- **不做数据清洗**：只做 complete-case 丢弃并如实记账（丢了几行、哪几列缺），不插补、不去重、
  不改写原值、不剔除离群点。缺失率 > 50% 的列会被排除出可用列并说明。
- **不做 PDF/图片里的数据提取**：输入是表格或 SQLite，不是扫描件。
- **不判领域对错**：不说"这个指标该不该测"；只保证图上元素与源数据一一对应、单位有据、导出可核。

## 自检

```bash
python tests/selftest.py --json tests/selftest-report.json     # 73 条断言，rc=0 即全过
python tests/check_skill_md.py                                # 11 条：SKILL.md 的断言与代码对齐
```

> **自检报告不留在包里**：`--json` 若指向包内路径，脚本会自动改写到系统临时目录 ——
> 题面明令不许交正式测试输出。

覆盖 A 预处理（12）/ B 正常路径（12）/ C 元素级负向注入（10，含把柱高、误差线、箱统计、
直方箱计数、相关矩阵、散点坐标、系列配色、图注分别改坏，证明核验会真的失败）/
D spec 负向注入（13，含饼图、截断基线、假单位、编造 n；**以及"截断但写了理由必须放行"的反向断言**）/
E 降级路径（9）/ F 字形·配色·几何的原语真值（含 4 个常见配色被判不合格的反证）/ G 诚实性（7）。
负向注入失败的期望是 `rc=2` 且**指名的那条检查**出现在 `failed_hard`（或软伤）里 —— 不是"随便报点错"。

## 预算与边界

- 四步里三步是纯脚本；Agent 只需要写一次 `work/spec.json`（或不写，用规则提议），
  3 个案例远用不满 64 次模型请求。
- 依赖：Python 标准库 + numpy + matplotlib（Agg 后端）+ Pillow。**不需要 pandas / scipy**。
- 资源上限：纯文本包，≤50 个文件、单文件 ≤500 KB、总计 ≤2 MB、无软链接、无二进制。
