# 评分维度 → 本包的具体检查

题面列了四个评分维度。下表把每个维度落到可执行的检查上，并指出证据文件里的哪个字段。

| 评分维度（题面原文） | 本包的检查 | 证据字段 | 自检里的守护断言 |
|---|---|---|---|
| **文字、数字和符号是否准确** | `text_matches_input`（与 `task.md`/`terms.json` 给定文字逐字比对，忽略换行与 `/`）、`rendered_text_equals_plan`（渲染写入的 == `labels_check` 记录的） | `labels_check[].new_text` / `lines`、`verification.json.checks[].measured.diverged` | `B4/B16/B18`、`C4` |
| **语言版本是否符合要求** | `language_version_respected`：`en` 版不得出现汉字；`zh` 版不得只剩拉丁文；`bilingual` 必须 ≥2 行、中文在前、行距 ≥ 0.08×字号。语言本身的来源是 `language_resolved` | `labels_check[].language` / `line_count` / `line_gap_px`、`verification.json.checks[].measured.issues` | `B5/B9/B10/B11/B17`、`C5/C6` |
| **文字排版是否清楚易读** | `no_label_overflow`（实测墨迹框必须落在允许框与画布内）、`font_size_readable`（≥7px 地板）、`no_overlap_with_graphics`、`recorded_bbox_matches_measurement` | `labels_check[].measured_ink_bbox` / `overflowed` / `clipped` / `size_search.{start_px,accepted_px,reason,tried_px}` / `warnings` | `B12/B20/B21/B22`、`A5/A7` |
| **不该改的图形和关系是否保持原样** | `non_target_pixels_unchanged`（框外改动必须为 **0**）、`graphics_not_consumed`（擦除框之外原有墨迹被改写必须为 **0**）、`canvas_size_preserved`、`erase_box_looks_like_a_label`、`removal_actually_cleared_the_old_ink` | `verification.json.summary.{changed_pixels,changed_pixels_outside_allowed,graphics_pixels_destroyed}`、`result.json.pixel_invariance` | `B2/B3/B14/B18/B23/B27`、`C1/C2/C8` |

## 为什么第四维是本题的胜负手

前三维都能靠"改得好看"蒙混，只有第四维需要**自证**：模型看不到的地方有没有被动过。
本包把这一维做成一条构造性保证 —— 写入只发生在（擦除框 ∪ 贴图框）内，然后

1. 输出图与原图逐像素差分，落在允许区之外的改动数记为
   `changed_pixels_outside_allowed`，**硬要求 = 0**；
2. 再单独统计"擦除框（含 2px 反锯齿外圈）之外、原本有墨迹的像素被改写"的数量
   `graphics_pixels_destroyed`，**硬要求 = 0**；

这两条不是"看起来没问题"，而是每次运行都重新算一遍的整数。任何新写的代码只要越界一个像素，
`verify.py` 就 rc=2。

## 关于"删除类"任务

题面提到过"阈值剔除"这类要求。删除与替换在像素层面等价（都是"把这段墨迹换掉，只是不写新的"），
所以 `action: remove` 走同一条流水线，只是最后不贴字。核验额外要求：
在**输出图**上，原标签所在区域的深色墨迹像素数必须降到原来的 5% 以下
（`old_ink_removed.cleared`），并在 `removal_actually_cleared_the_old_ink` 里硬性要求为真。
