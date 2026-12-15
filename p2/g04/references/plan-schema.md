# plan.json 模式与定位优先级

`work/plan.json` 是"模型/人"与"像素脚本"之间唯一的接口。脚本（`redraw.py`）只认这个文件，
它不含任何需要再解释的自然语言。

## 顶层字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `case_id` | 是 | 原样抄 `/input/case.json` 的 `case_id`；会进 `result.json` |
| `language` | 是 | `zh` / `en` / `bilingual`，来自 `task.md` 或 `capability_scope.json`，**不要**按题面语言猜 |
| `figure` | 否 | 输出文件名，默认 `figure.png` |
| `reviewed` | 否 | `true` 表示"已看过 `work/candidates_annotated.png` 并确认了每个框"。弱匹配未经确认会被 `verify.py` 拦下 |
| `labels` | 是 | 标签数组，见下 |
| `unresolved` | 否 | 没配上框的条目。`plan_auto.py` 会写；留着会在 `result.json.uncertainty` 里如实出现 |

## 每个 label

| 字段 | 说明 |
|---|---|
| `id` | 自定义标签名，出现在 `labels_check.json` 的 `label_id` |
| `action` | `replace`（默认）/ `remove`（只擦不写）/ `keep` |
| `old_text` | 图上原有的文字（用于核对与 `text_matches_input` 比对） |
| `new_text` | 单语言版本的新文字（`zh`/`en` 案例用） |
| `new_text_zh` / `new_text_en` | 双语案例的两侧，**都从输入照抄**，不自行翻译 |
| `candidate_id` | 来自 `work/candidates.json` 的编号（最可靠） |
| `bbox` | `[x0,y0,x1,y1]`，x1/y1 为开区间；脚本会收紧到实际墨迹 |
| `region` | 松框，脚本用"按字形尺寸过滤连通域"收紧；穿过该区域的坐标轴/边框会被自动排除 |
| `draw_box` | 自己指定允许落笔区域（默认由擦除框贴边扩张得出） |
| `font_family` | 覆盖 `font_rules.json` 的字体族 |
| `font_size` | 覆盖起始字号（脚本仍会向下搜索） |
| `min_font_size` | 字号地板，**不得低于 7px** |
| `max_lines` | 允许的行数（单语言默认 1，双语默认 2） |
| `text_color` | 覆盖文字颜色（默认从原图标定最深的墨色） |
| `rotation` | `0` / `90` / `-90`（竖排标签） |
| `erase_pad` | 擦除框相对墨迹的外扩像素，默认 2 |

## 定位优先级

`redraw.py` 按此顺序取第一个可用的：

1. `candidate_id` —— 直接用检测到的块 bbox；
2. `bbox` —— 收紧到框内墨迹；
3. `region` —— 用 `text_bbox_in_region()` 收紧（会丢弃框内的框线/实心块）；
4. 都没有 → 该标签记为 `unlocated`，`verify.py` 的 `labels_located` 硬失败。

**为什么不让模型直接给坐标**：模型对像素坐标的判断不可靠，而坐标错一点就会擦掉别的笔画。
让像素先给出候选框、模型只回答"哪个编号"，错误面小得多，而且可复核。

## 允许框是怎么长出来的（`_place_box`）

优先级：**保真 > 行数 > 宽度**。

1. 以擦除框为起点，向四边生长，**碰到"受保护的原有墨迹"或"已经画过的其它标签"就停**；
2. 如果是双语（需要第二行），先尝试向下多要一点空间；
3. 如果新文字比原标签宽，再尝试向左右要空间。

生长上限为 `min(max(3×标签高, 60), 0.45×画布宽)`。**不会**为了塞下文字而覆盖图形 ——
宁可让字号变小，也不让新字压到框线或数据。
