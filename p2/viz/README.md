# research-figure-forge —— 科研数据可视化 Skill

把一份科研数据表做成**可直接进报告/投稿的图件**，并同时交付：可复跑的绘图代码、能独立读懂的图注、
以及**逐元素**的核验证据（图上的每个视觉元素都能用源数据复算出来）。

题目：玻尔 12 月赛「数据可视化」`challenge-9562cc8d`。

## 30 秒上手

```bash
# 输入：/input/case.json（可空）+ /input/task.md + 数据文件（csv/tsv/json/sqlite）
python scripts/viz_prep.py     --input /input --out /app/work
python scripts/viz_render.py   --work /app/work --out /app/output
python scripts/viz_check.py    --work /app/work --out /app/output
python scripts/viz_assemble.py --case /input/case.json --work /app/work --out /app/output
```

产物在 `out/`：`figure.svg` `figure.pdf` `figure.png` `figure_caption.md` `figure_code.py`
`result.json`（合同字段镜像到根层、带 `case_id`）`verification.json` `report.md`。

看它能不能跑：`python tests/selftest.py` —— **73 条断言，rc=0 即全过**。

## 目录

```
SKILL.md                        入口（触发条件 / 四步流程 / 45 条核验判据 / 边界）
SUBMISSION.md                   提交说明（好任务 / 好作品 / 好效果）
GITHUB_URL.txt                  公开作品链接
scripts/
  viz_prep.py                   第 1 步：读材料 → 剖面 → 单位证据 → 图型提议
  viz_render.py                 第 2 步：出图（7 种）+ 元素回读 + 导出
  viz_check.py                  第 3 步：45 条核验（38 硬），读像素/PDF/SVG 字节
  viz_assemble.py               第 4 步：result.json + report.md + figure_code.py
  viz_kit.py                    共用原语（字形覆盖 / ΔE / 色觉模拟 / 几何 / 文本体检）
  palette_select.py             分类调色板选择器（带反证实测）
  chart_rules.json              图型规则表（改这里适配新任务）
  unit-scope.json               单位证据登记表
references/
  chart-selection.md            图型规则与角色判定的口径
  encoding-and-annotation.md    误差线/分箱/相关/图注/单位的算法口径
  readability-and-export.md     可辨性阈值、版式、像素层与导出规格
  honesty.md                    诚实性铁律与"不做/不声称"清单
examples/
  demo/                         合成示例 1（45 行 3 组，含缺失）
  wide/                         合成示例 2（60 行 7 列宽表）
  make_specs.py                 生成 6 个正例 + 4 个负例 spec
tests/
  selftest.py                   73 条断言（含逐元素负向注入与降级路径）
  check_skill_md.py             11 条断言：SKILL.md 点名的检查名必须在代码里真的存在
```

> 自检**不往包里写报告**：`--json` 传包内路径时会自动改写到临时目录，
> 因为题面明令「不许交正式测试输出」（`Do not submit prepared answers or formal test outputs`）。

## 三条设计要点

1. **元素级回读 + 独立复算**：柱高/误差线/箱统计/直方箱计数/散点坐标/相关矩阵从 artist 上读回来，
   核验脚本用**另写一遍**的统计函数拿原始数据复算对账（差 > 1e-6 即硬伤）。
2. **把"看不懂的图"变成可测量的量**：逐字符查字形（报缺哪几个字）、量真实文本包围盒的重叠、
   在 PNG 像素上数绘图区的墨与系列色的像素、用 Machado 2009 模拟算色觉障碍与灰度的可辨距离。
3. **拒绝比兜底多**：饼图 / 无序分类折线 / 连续 x 未分箱 / 截断基线无理由 / 凭空单位 /
   没有数值列 —— 一律带具体原因拒绝（rc=2），不静默改图型、不脑补、不编数字。

## 状态读法

| status | 退出码 | 含义 |
|---|---|---|
| `ok` | 0 | 无硬伤无软伤 |
| `partial` | 0 | 只有软伤（图注数字追不到来源、显著性缺 p 等），读 `uncertainty` |
| `blocked` | 2 | 有硬伤，**不要交** |

## 依赖与限制

仅需 Python 标准库 + numpy + matplotlib（Agg）+ Pillow（**不需要 pandas / scipy**）。
不支持的图型、p 值复算、真值逐值比对等已在 `SUBMISSION.md` 的"已知限制"与
`SKILL.md` 的"边界"里逐条写明。
