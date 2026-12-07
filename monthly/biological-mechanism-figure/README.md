# biological-mechanism-figure

从科研材料生成 / 编辑**可编辑的生物机制图（通路图、信号级联图）**，并交付源文件与合规导出件。

一句话定位：**模型负责画，脚本负责对不对。**
图上的每个实体、每条边、每个数值都必须能回到来源材料的那一句话；相互作用方向、命名规范、区室拓扑逐条核验，不过就 `blocked`。

## 它防的是什么

| 常见失败 | 本 Skill 的处置 |
|---|---|
| 把名词平铺成节点随意连线 | 每条边必须来自**同一句话**里的方向线索（`B06b`） |
| 抑制画成激活、上下游颠倒 | 依据句里出现反向线索即判硬伤（`B06`） |
| 材料说"没有该相互作用"却画了出来 | 否定/边界语境一律不画，写进 `withheld` 附理由（`B06c`） |
| 跨膜受体画在膜内、区室错位 | 区室拓扑逐层核验，跨膜实体必须落 `membrane`（`B07`/`B08`） |
| 基因与蛋白混用、同义名画成两个节点 | 命名规范核验：物种前缀归一、同名不同写法报警（`B03`） |
| 箭头都是一样的，语义不可区分 | 一种相互作用类型独占一种端点样式（`B16`） |
| 图例与实际配色不符、缺图例 | 图例项 / 颜色 / 端点与图面逐项对照（`B13`） |
| 只有位图，改一个标签要整张重画 | 分层 SVG + 区室分区，改数据按同一管线重绘（`sync_report.json`） |
| 导出件不合要求 | 实测 dpi / 色彩空间 / PDF 文本层（`B18`/`B19`） |

## 快速开始

```bash
# 1) 读机制材料，产出工作台账（实体/相互作用候选 + 区室推断 + 命名检查）
python scripts/bio_prep.py --input /input --work /app/work

# 2) 装配 + 核验 + 导出（退出码 0=ok / 1=partial / 2=blocked）
python scripts/bio_assemble.py --work /app/work --output /app/output

# 3) 验证「改数据会重绘」
python scripts/bio_assemble.py --work /app/work --output /app/output \
    --patch examples/patch_example.json

# 4) 自检（26 条断言，含 10 组反例注入）
python tests/selftest.py
```

第 2 步若不提供 `<work>/mechanism.json`，脚本会用候选里**最保守的部分**自动装配一张图
（只画方向线索自洽、不在否定语境、且同句主线的相互作用），并把保留意见写进产物 ——
这样在 Agent 尚未裁决时也能先交一份诚实的部分结果。

## 目录

```
SKILL.md                      本文件（Agent 触发的入口）
scripts/biokit.py             领域层：命名规范、相互作用词表、区室拓扑规则
scripts/bio_prep.py           确定性预处理：机制材料 → 带锚点的候选
scripts/bio_assemble.py       装配 + 核验 + 导出 + 重绘同步
scripts/schematic_kit.py      通用画布机制：文本度量、分层 SVG、确定性布局、导出原语
references/interactions.md    相互作用词表、端点语义、区室与命名规范
examples/example_case/        最小调用示例（非正式案例）
examples/patch_example.json   数据改动示例补丁
tests/selftest.py             端到端自检（含反例注入）
tests/selftest-report.json    最近一次运行结果
```

## 环境

- Python 3.10+，无第三方必需依赖；
- 生成 PNG/PDF 需要 `pymupdf`（或旧名 `fitz`）：`pip install pymupdf`
- 若 `pymupdf` 不可用：`figure.svg` 仍会产出，但 PNG/PDF 缺失会在 `export_check.json`
  与 `result.json.status` 中如实反映（`B18`/`B19` 判失败）。

## 边界

- 不做数值统计与统计分析结论、不做实验方案设计、不做论文写作与版式美化；
- 不替代人工确认：基因/蛋白的最终书写、定向关系的最终解释权仍归作者；
- 材料缺失或矛盾时不编造 —— 一律降级并在 `result.json.uncertainty` 中说明。
