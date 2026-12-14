# 样式单规范（`style_spec.json` / `work/style.json`）

样式单是本包的**核心配置**：所有图稿由它驱动同一个确定性渲染函数画出来。
所以它的字段就是"这套系列图长什么样"的完整定义。改这里，整套图一起变。

字段都给了默认值（见 `scripts/svg_writer.py` 的 `DEFAULT_STYLE`），
案例只声明一部分也是合法的 —— 没声明的走"从参考图量出来的共识"，再没有才用默认。
每一项最终来自哪一级，写在 `style.json:provenance` 里（`declared` / `observed` / `default`）。

## 顶层

| 键 | 类型 | 说明 |
|---|---|---|
| `style_spec_version` | string | 现在只有 `"1.0"` |
| `name` | string | 系列名，写进 SVG 的 `data-style-spec` |
| `palette` | object | 见下 |
| `typography` | object | 见下 |
| `stroke` | object | 线宽档位与连接方式 |
| `object` | object | 对象盒子的几何与画法 |
| `canvas` | object | 画布尺寸与底色 |
| `roles` | object | 语义色名 → 颜色（`ink` / `muted` / `rule` / `panel` / `grid`） |
| `link` | object | 连接线的画法 |
| `icons` | object | 图标形状库：`name -> {paths/circles/rects/raw_svg, viewBox}` |
| `asset_icons` | object | **素材映射**：素材文件名（或去扩展名的 stem）→ 图标名 |
| `object_type_colors` | object | 可选：把某对象类型钉到某个色槽或颜色 |
| `consistent` | array | 声明"哪些维度必须跨图一致"的清单，供人读 |
| `provenance` | object | 每个字段的来源（脚本写，人不用手填） |
| `usage` | object | 复用说明（脚本写） |

## `palette`

```json
{"id": "verified8",
 "colors": ["#468916", "#9e20c8", "#41514e", "#582e0e",
            "#f954a7", "#b8af7d", "#22262b", "#f1bcbc"],
 "background": "#ffffff"}
```

- `colors` 是**类别色池**。对象通过 `series:<i>` 引用第 i 槽，或直接写颜色字面量。
- 只给 `id` 不给 `colors` 时，按内置预设解析：`verified8` / `verified4` /
  `blue_red` / `grayscale`。
- `background` 是画布底色，不参与类别色比较。

> `verified8` 不是随手挑的：它的 8 个色槽明度钉在 CIELAB `L*` = 15/24/33/42/51/61/71/81
> 的等距梯级上，色相刻意拉开。实测最差一对 **ΔE76 = 18.24、灰度 |ΔL*| = 18.09**，
> 都高于本包阈值（8 / 6）。现算一组用
> `python scripts/palette_select.py --n <类数>`。

## `typography`

```json
{"family": "DejaVu Sans",
 "levels": {"figure_title": 15, "panel_label": 13, "node_label": 11,
            "annotation": 9.5, "legend": 9.5, "caption": 9},
 "weight": {"figure_title": "bold", "panel_label": "bold"}}
```

`levels` 是**字号层级**：画图时只允许出现这里列出的字号（渲染器只按层级取字号，
不写裸数字）。所以"各图字号集合一致"是构造出来的。

## `stroke` / `object` / `link` / `canvas`

```json
{"stroke": {"width": 1.4, "thin": 0.9, "thick": 2.0,
            "join": "round", "cap": "round", "dash": null},
 "object": {"box_width": 132, "box_height": 84, "radius": 12,
            "gap_x": 44, "gap_y": 70, "margin": 34,
            "fill": "panel", "stroke": "ink", "stroke_width": 1.4,
            "icon_size_ratio": 0.44, "icon_cy_ratio": 0.40,
            "label_size_level": "node_label", "label_baseline_ratio": 0.82,
            "label_max_lines": 2, "label_line_gap": 1.22},
 "link": {"color": "muted", "width": 1.4, "dash": null, "arrow": true},
 "canvas": {"width": 760, "height": 420, "padding": 34, "background": "#ffffff"}}
```

- 长度单位一律是 **SVG 用户单位**（等同 px），字号是同一坐标系下的 `font-size`。
- 对象按声明顺序填入网格，行优先；显式给 `col`/`row` 或 `x`/`y` 时以显式值为准。
- 画布排不下时**按内容扩高**，绝不裁掉对象。

## `icons` 与 `asset_icons`

两种图标来源，可同时存在：

```json
{"icons": {
   "tube":     {"paths": [{"d": "M10 3 L10 15 Q10 15 ...", "role": "stroke"}]},
   "incubator": {"raw_svg": "<rect .../><circle .../>",
                 "viewBox": [0, 0, 24, 24],
                 "source": "asset:incubator.svg",
                 "source_sha256": "..."}},
 "asset_icons": {"sample_tube.svg": "tube", "sample_tube": "tube",
                 "incubator": "incubator"}}
```

- **规范形状**：`role` 只许 `fill` / `stroke`。出现别的 role 记硬问题 ——
  图标允许的笔法就两种，"同类对象画法一致"才守得住。
- **素材直通**（`raw_svg`）：由给定素材 SVG 原样转写，几何一个字节没改，
  只把 paint 换成 `currentColor`。图里画的就是给定素材本身，所以"用了哪个素材"
  是可证的。

`asset_icons` 的键同时接受"文件名"与"去扩展名的 stem"两种写法；检查时
把这两种拼法视为同一个素材。

## 复用它

```python
import json, sys
sys.path.insert(0, "scripts")
import svg_writer as W

spec = json.load(open("style_spec.json"))
style = W.resolve_style(spec)
scene = W.Scene({"figure_id": "series_d", "panel": "D",
                 "title": "Newly added figure",
                 "objects": [{"node_id": "o1", "object_type": "sample",
                              "label": "Sample A", "asset": "sample_tube"}]})
svg = W.render_scene(scene, style)["svg"]
```

新图的配色、字号、线宽、图标会与本系列**完全一致**，因为读的是同一份配置。

## 不合规的写法（会被检查抓到）

| 写法 | 为什么不行 |
|---|---|
| 在单张 SVG 里手写 `fill="#abc"` 而不改样式单 | 跨图配色集合比对会红，且该色不在样式单里 |
| 直接给元素写 `font-size="16"` | 字号集合跨图比对会红（16 不在层级里） |
| 给某张图单独设 `viewBox` | 画布一致性会红 |
| 对象指定了素材但映射表里没有 | `asset_not_mapped` 硬伤，拒绝用别的图标顶替 |
