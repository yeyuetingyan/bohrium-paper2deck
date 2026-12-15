# 字体决议：读 `font_rules.json`、查字形覆盖、替代要记名

字体要求是输入给的（`/input/font_rules.json`），**运行时才有**，字段形状随案例变化。
因此 `scripts/inspect_inputs.py` 用**通用键名扫描**抽取，任何人都不要把字体名写死进代码。

## 1. 抽取规则（`scan_font_rules`）

对 `font_rules.json` 做递归遍历，按叶子键名判断：

| 键名里含 | 收集为 |
|---|---|
| `font` / `family` / `typeface` / `face`（值为字符串，且不是 `auto`/`default`） | `required_families` |
| `min` + (`size`\|`pt`) | `min_size_pt` |
| `max` + (`size`\|`pt`) | `max_size_pt` |
| `spacing` / `leading` / `gap` | `line_spacing` |
| `note` / `rule` / `requirement` / `hint` | 原样记进 `notes` |

整份原文同时存进 `work/inputs.json` 的 `font_rules_raw`，供人工复核。

## 2. 候选字体从哪来

`textkit.discover_fonts()` 遍历常见字体根目录（`/usr/share/fonts`、`/usr/local/share/fonts`、
`~/.fonts`、`/system/fonts`、`/opt/conda/fonts`、`/app/fonts`、`/input/fonts`、`C:/Windows/Fonts`，
以及 matplotlib 自带字体目录），建立"路径 → 家族名（fontTools 读 name 表）→ 名字记号"索引。

## 3. 选字体的顺序（`pick_font`）

1. `prefer` 显式指定的路径；
2. 按家族名做记号匹配（`Noto Sans CJK SC` → `noto` `sans`，得分 = 命中比 + 子串加成）；
3. **脚本感知的兜底**：新文字含 CJK 时优先选 CJK 字体（`cjk`/`noto`/`msyh`/`simhei`/`hei`/
   `ming`/`song`/`yahei`/`wqy`/`droid`…），纯拉丁时优先 `dejavu`/`liberation`/`arial`/…；
4. 逐个检查字形覆盖，**返回第一个覆盖齐全的**；
5. 都不齐全时，返回缺字最少的那个，并置 `ok=false` + 列出缺哪些字符。

## 4. 字形覆盖怎么查

- 有 `fontTools`：读 `cmap` 表，精确判断每个字符是否有字形；**这是首选**。
- 没有：逐个字符渲染，与 U+E000（几乎必然是 .notdef）的位图比对，相同即判为缺字。
- 两条路径都覆盖在自检里（`C7_missing_glyph_reported`）。

## 5. 替代必须记名

`labels_check.json` 每个标签都带：

- `font_file`：实际用的字体文件名；
- `font_family`：该字体的真实家族名；
- `font_requested`：`font_rules.json` 要求的那一个；
- `coverage_ok`：字形是否齐全。

`verify.py` 的 `font_family_as_requested`（**软检查**）会在"要求的家族没找到、用了替代"时提示。
**替代是允许的，撒谎不允许** —— 用了 Arial 就不能写"用了 Noto"。

## 6. 缺字形怎么办

- 先换别的候选字体（最多试 60 个）；
- 仍然缺 → `font_glyph_coverage` **硬失败**，`measured.bad` 列出缺的字符，
  并且 `figure.png` 上不会出现豆腐块（因为一旦覆盖不全，`redraw.py` 把该标签记为
  `glyph_coverage_incomplete` 警告并在 `labels_check.warnings` 里留痕）。

绝不做的事：把缺字的字符悄悄删掉、换成同音字、或改用另一个语言的写法。
