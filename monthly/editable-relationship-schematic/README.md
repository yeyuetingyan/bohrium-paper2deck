# editable-relationship-schematic

从科研材料生成 / 编辑**可编辑的关系示意图（机制图、流程图、结构关系图）**，并交付源文件与合规导出件。

一句话定位：**模型负责画，脚本负责对不对。**
图里的每个实体、每条关系、每个数值都必须能回到来源材料的那一句话；核验不过就 `blocked`，不许当成交付。

## 它防的是什么

| 常见失败 | 本 Skill 的处置 |
|---|---|
| 把机制图当配图，实体画错 | 图面实体必须在材料原文里出现（`V02`），否则判硬伤 |
| 抑制画成激活、上下游颠倒 | 定向关系的依据句里出现反向线索即判硬伤（`V05`） |
| 材料说"没有该相互作用"却画了出来 | 否定/边界语境里的关系一律不画，写进 `withheld` 附理由（`V05c`） |
| 图里出现材料中不存在的基因名/浓度/时间点 | 图面数值与单位必须能在材料中找到（`V07`） |
| 图例与所依据的数据对不上 | 图例项、计数、颜色与实体类别逐项对照（`V08`） |
| 只有位图，改一个字要整张重画 | 输出分层 SVG（可选文字、按 layer 分组），改数据按同一管线重绘（`sync_report.json`） |
| 导出件不合要求 | 实测 dpi / 色彩空间 / PDF 文字层并逐条检查（`V11` / `V12`） |

## 快速开始

```bash
# 1) 读材料，产出工作台账（材料锚点 + 候选实体/关系/数值）
python scripts/schematic_prep.py --input /input --work /app/work

# 2) 装配 + 核验 + 导出（退出码 0=ok / 1=partial / 2=blocked）
python scripts/schematic_assemble.py --work /app/work --output /app/output

# 3) 验证「改数据会重绘」
python scripts/schematic_assemble.py --work /app/work --output /app/output \
    --patch examples/patch_example.json

# 4) 自检（26 条断言，含 9 组反例注入）
python tests/selftest.py
```

第 2 步若不提供 `<work>/figure.json`，脚本会用候选里**最保守的部分**自动装配一张图
（只画方向线索自洽、且不在否定语境里的关系），并把偏差与保留意见写进产物 ——
这样在 Agent 尚未裁决时也能先交一份诚实的部分结果。

## 目录

```
SKILL.md                     本文件（Agent 触发的入口）
scripts/schematic_kit.py     机制层：文本度量、SVG 画布、关系语法、布局、导出原语
scripts/schematic_prep.py    确定性预处理：材料 → 候选（带原文锚点）
scripts/schematic_assemble.py 装配 + 核验 + 导出 + 重绘同步
references/relations.md      受控关系词表与绘图语法
references/export.md         导出规范与检查口径
examples/example_case/       最小调用示例（非正式案例）
examples/patch_example.json  数据改动示例补丁
tests/selftest.py            端到端自检（含反例注入）
tests/selftest-report.json   最近一次运行结果
```

## 环境

- Python 3.10+，无第三方必需依赖；
- 生成 PNG/PDF 需要 `pymupdf`（或旧名 `fitz`）：
  `pip install pymupdf`
- 若 `pymupdf` 不可用：`figure.svg` 仍会产出（源文件可编辑性不受影响），
  但 `figure.png` / `figure.pdf` 缺失会在 `export_check.json` 与 `result.json.status` 中如实反映（`V11` / `V12` 判失败）。

## 边界

- 不做统计图表的数值计算与统计方法选择；
- 不做版式设计、艺术插画与图像美化；
- 不替代人工确认：实体命名与定向关系的最终解释权仍归作者，脚本只保证"可核对"。
