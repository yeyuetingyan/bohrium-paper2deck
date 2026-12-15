# 版式规则：字号搜索、换行、对齐、双语

全部实现在 `scripts/textkit.py`，规则如下（都是实测出来的，不是审美偏好）。

## 1. 起始字号 = 原标签的"native 尺寸"

`_native_size()` 用二分法找一个字号，使**这段话渲染出来的墨迹高度**等于原标签墨迹框的高度。
所以替换后的标签与图上其它文字**看起来是同一号字**，而不是随便挑一个 size。

## 2. 字号**向下搜索**，且以"真实渲染结果"为准

```
size = start
while size >= min:
    换行 → 量块高块宽 → 塞得下就接受，否则 size -= 1
```

关键点：`fit_block(measure_render=True)` 判定"塞得下"用的是**真的渲染出来再裁剪后的图块尺寸**，
不是字体自报的 bbox。PIL 的 `font.getbbox()` 对某些字体偏乐观 2px，而 2px 的乐观就足以让新标签
吃掉旁边的框线（开发中确实踩到过，`C2` 注入用例现在守着这条）。

搜索历史全量记进 `labels_check.json` 的 `size_search.history`（只保留最后 8 步）与
`tried_px`，所以"为什么最后是 21px"是可查的。

## 3. 地板与降级

- 硬地板 `HARD_MIN_PX = 7`：低于这个字号人不该再缩，**宁可溢出并报告**。
- `font_rules.json` 若给了 `min_font_size_pt`（且 PNG 头里有 DPI），取两者较大的一个。
- 实在塞不下：`fit_block` 返回 `ok=false` 且 `reason ∈ {min_size_overflow_height, min_size_overflow_width}`，
  照常出图但在 `labels_check.size_search.reason` 与 `warnings` 里写明。**不假装成功。**

## 4. 换行

- 拉丁文按空格断，单个词超宽才按字符硬断（记 `hard_break_inside_token`）。
- 中文按字断。
- 规则：`，。、；：？！）】》""',.;:?!)]}` 不出现在行首；`（【《""'([{` 不出现在行末。
  行首禁排标点会"黏"在上一行末尾。
- **单语言标签默认 1 行**：悄悄把 `Carrier density 10 cm` 折成三行，比不改还糟。
  只有"一行确实塞不下"时才退两行，并在 `warnings` 记
  `wrapped_to_two_lines:single_line_did_not_fit`。
- 双语固定两行（`zh` 段落 + `en` 段落），每段可各自再折。

## 5. 对齐与落点

- 水平：在**允许框**里居中 → 新标签就落在原标签的位置上，不会因为变短而漂移。
- 垂直：以**擦除框（原标签）的垂直中心**对齐 → 双语两行时是整体居中，不是把第二行挤到下面。
- 贴图只写不透明像素（`alpha ≥ 1`），透明区域**不碰**canvas。

## 6. 双语行距

`gap = max(1, round(0.18 × 字号))`，可用 `--gap-ratio` 调。
核验时要求 `gap ≥ 0.08 × 字号`，否则 `language_version_respected` 硬失败。

## 7. 旋转

`rotation = 90 / -90` 时，允许框的宽高对调用于排版，渲染色块整体旋转后再居中贴回。
检测侧会把竖排标签的碎片合并成一个候选并给 `rotation_hint = 90`。

## 8. 颜色

新文字默认沿用**原标签的墨色**：取擦除框内"离背景最远、亮度最低的那 35% 像素"的众数。
普通众数会被穿过文字背后的网格线带偏（网格线像素通常比笔画还多），所以刻意取了暗端分位。
也可用 `text_color` 显式指定。
