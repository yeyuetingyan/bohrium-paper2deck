# lead 复核 · 多步Agent（`agent-6aefb2fd`）R2b · 2026-12-21

**结论：四步复核通过，允许提交（本题最后 1 笔）。**
作者报告 `bohrium\status\mda-R2b-2026-12-21.md`；盲验报告 `bohrium\status\BLIND-mda-2026-12-21.md`。

## 1. 我复跑出来的读数（与作者一致）

| 项 | 我的读数 |
|---|---|
| 自检 | `tests/selftest.py --report …` ⇒ **rc=0 / 共 62 项：通过 62，失败 0，跳过 0 / 43.9s** |
| 包体 | **41 文件 / 522,813 B** / 最大 `tests/selftest.py` **69,029 B**；D4：无 `__pycache__`、无非文本 |
| repo 一致 | 41/41、逐文件 sha256 差异 **0** |
| 关键断言 | **B1 图表落盘：10 张图，SVG 10 / PNG 10，缺失 []**（基线为 SVG 10 / PNG 7）· **E38**（把 `labels=` 改回去 → B1 变红）· **E39**（模拟 PNG 不可用 → status 仍 `ok`、无新硬门、`png_note` 落盘、anomaly 为 `informational`）—— 这三条都在**我自己那次自检里跑到并通过** |

## 2. 我读的改动（diff 级）

- `scripts/mda_viz.py`：`ax.boxplot(..., tick_labels=levels)`，`except TypeError` 回退 `labels=levels`（含注释说明新版关键字与旧容器兼容）✅
- `scripts/run_analysis.py`：`png_note` 落进 `result.json.figures[]`，并生成 `chart_png_unavailable`（**informational**）anomaly 与 uncertainty limitation —— **未新增硬门** ✅
- `references/environment.md` 包体行更新为 41 / 约 510.6 KB / 最大 67.4 KB ✅

## 3. 我**没**独立复现的部分（如实列出）

- **`report.md` 逐字节不变**：作者明示**不成立**（每案 8 行 unified diff / 4 行文本，原因是报告如实列出新增的 PNG 文件名）。
  **lead 判定：接受。** 我在规格里写的"逐字节不变"本意是防止改统计口径；`statistics.json` 与 `cleaned.csv` 四套夹具**逐字节不变**（作者实测），
  而报告多列一个真实交付的新文件属于**如实**，不是欺骗。**这条验收口径由我修正为**：`statistics` / `cleaned.csv` 字节不变 + 报告差异必须可解释。
- **本机没装旧版 matplotlib**：回退分支只有代码保留，未在真实旧环境验证（作者也这么写）。
- **平台会不会因为这 3 张 PNG 加分**：不可知（隐藏评分器不可见，且没有真实提交验证）。按现读数，这属于"题面明写要 PNG 预览"的缺口修补 —— 期望值为正，但**必须靠抽签**。
- 三张箱线图我未用外部查看器逐张人工看（作者同）。

## 4. 允许提交的依据

三关全过（自检 rc=0 / 贴近真实结构的夹具里"每图 PNG+SVG 成对"由 B1 在本机跑到 / 包体预检通过）；
"比 83.0 那版强在哪且可被评分"的回答明确：**题面 Runtime contract 点名的"每张图应有真实 PNG 预览"从 10/7 补到 10/10，且失败不再静默（`png_note` 落盘）**。
按 20:23 测得**判分随机（方差 ≥10 分）**，谁也无法保证这一笔的读数；但改的是题面点名面 + 榜取最高兜底 ⇒ 打是纯上行。
