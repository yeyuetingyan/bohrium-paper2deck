# 诚实性口径：在这套流水线里「不许说的话」

本包在比赛里吃过的学费，逐条写在这里。**每一句写在 SKILL.md 或产物里的断言，
都必须能在代码或产物里被指出验证方式**；写不出验证方式的断言就不写。

## 1. 五条铁律

| 编号 | 铁律 | 落实在哪 |
|---|---|---|
| H1 | **不假断言**：检查不许恒返回 pass，也不许"声称做了、实际没做" | 每条检查必须带 `measured` 实测值，由 `checks_have_measurements` 兜底；自检里每条核验都有**负向注入**证明它会失败 |
| H2 | **不静默降级**：出错时退路必须写进 `uncertainty` / `warning` | 不适用或未执行的检查记 `skip` 并写进 `result.uncertainty`；未知调色板回退会记 `palette_fallback` 警告；`palette_declared` 检查这一条 |
| H3 | **声称与事实一致**：产物里的结论必须有代码支持 | 图注里的数字受 `caption_numbers_traceable` 约束；单位受 `units_scope_honest` 约束；图型理由来自规则表原文 |
| H4 | **修 bug 不许顺手放松检测** | 阈值只在 `viz_kit.py` 定义一处；自检里保留**反向断言**（如"截断基线但写了理由必须放行"），防止把检查改成恒过 |
| H5 | **文本层全绿不等于图对**：必须看像素与几何 | `ink_in_axes` / `series_colors_present` 读真实 PNG；`font_glyph_coverage` 逐字符查字形；`no_label_overlap` 量真实包围盒 |

## 2. 明确"不做/不声称"的清单

- **不复算显著性检验的 p 值**。`annotation.significance` 的 p 由调用方给出，
  包内只核"有检验名、p 在 [0,1]"，并在 `uncertainty` 里写明未复算。
- **不做真值逐值比对**。包内不含任何真值副本，不声称"数值与原件逐值一致"；
  核对的只是结构层（列名 / 行数）与**元素↔输入数据**的一致性。
- **不声称在外部软件里验证过导出文件**。只读自己生成的字节。
- **不借来源信息**：列名像某个公开数据集但行数对不上时，不使用该数据集的量纲登记表；
  行数不一致这件事会写进 `provenance.row_count_match=false` 与 `uncertainty`。
- **不插补、不去重、不改写原值、不剔除离群点**。缺失只做 complete-case 丢弃并记账。
- **不把位图放大说成"恢复高分辨率"**，不改 PNG 头部 dpi 标签冒充分辨率：
  `png_resolution` 同时核 IHDR 像素尺寸与 pHYs。
- **不编造基准分数**。包内不写任何"比基线好 N 分"的数字。

## 3. 状态与退出码的约定

| status | 退出码 | 含义 | 该不该交 |
|---|---|---|---|
| `ok` | 0 | 无硬伤无软伤 | 交 |
| `partial` | 0 | 只有软伤（图注数字追不到来源、显著性缺 p、PDF 含位图但已标注等） | 交，但要读 `uncertainty` |
| `blocked` | 2 | 有硬伤 | **不要交**，按 `failed_hard` 逐条修 |

出硬伤时**照样把产物写完**（result.json 会写出来并说明状态），
不留一个"看不出崩过"的结果 —— 崩了要看得出来。

## 4. 自检里的负向注入清单（证明检查真的会失败）

| 注入 | 期望被抓的检查 |
|---|---|
| 柱高 +5 | `bar_heights_recompute` |
| 误差线半长 +1 | `errorbar_lengths_recompute` |
| 某个直方箱计数 +3 | `hist_counts_recompute` |
| 箱线中位数 +3 | `box_stats_recompute` |
| 相关矩阵某格 +0.5 | `heatmap_matrix_recompute` |
| 某散点 x 坐标 +100 | `scatter_coords_recompute` |
| 图注里的 n 改成 987654 | `caption_numbers_traceable`（软伤） |
| 单独改掉 `figure_caption.md` | `caption_consistent`（两个来源必须被发现） |
| 文本里塞 U+FFFD 与 `••` | `text_sanity` |
| 系列色改成红/绿 | `colourblind_distinct` |
| 选饼图 | 渲染器 `unsupported_chart:pie` 明确拒绝 |
| 截断基线不写理由 | `baseline_not_truncated` |
| 截断基线**写了理由** | **必须放行**（反向断言，防止检查被改成恒死） |
| 凭空写来源没声明的单位 | `units_scope_honest` |
| 无序分类 x 画折线 | 渲染器 `line_requires_ordered_x` 拒绝 |
| 塞入字体没有的字符 U+1F600 | `font_glyph_coverage` |
| 只给 1 行 / 没有数值列 / 输入目录为空 | 各自的 rc=2 与具体 reason |
