---
name: editable-relationship-schematic
description: 从科研材料生成或编辑**可编辑的关系示意图/机制图/流程图**，并交付源文件与合规导出件。用于需要「实体—关系—方向—图例—数据映射」逐项可追溯到来源材料、且改动数据后能按同一管线重绘的科研绘图任务；也可用于把已有的示意图按同一套核验规则做编辑与合规检查。
---

# editable-relationship-schematic

科研示意图的失败形态高度集中：把机制图画成插画；实体画错（抑制画成激活、上下游颠倒、包含画成并列）；图里出现材料中并不存在的基因名、浓度、时间点；图例与数据表对不上；只有位图、文字不可选；导出件不合期刊要求。

本 Skill 的做法很简单：**模型负责画，脚本负责对不对**。所有图面元素必须带来源锚点，交付前逐条回材料核验，核验不过就 `blocked`。

## Workflow

1. **读真材料（不要相信标签）**
   `python scripts/schematic_prep.py --input /input --work /app/work`
   产出 `<work>/workplan.json`：材料清单（含 sha256 与可读性）、实体候选、关系候选、数值候选。
   读不到/无文字层/格式不支持都会如实记成 `degraded` 并以退出码 2 结束 —— 此时不要硬画。

2. **做科学裁决，产出 `<work>/figure.json`**
   从候选里挑选真正要画的实体与关系；**不许新增候选之外的实体**（新增必须有材料锚点，否则核验会判硬伤）。
   每条元素都要有 `claim`（它代表什么）与 `source`（`材料id | 原文引文`）。
   关系必须用受控词表里的类型：`activates` / `inhibits` / `binds` / `contains` / `upstream_of` / `transforms` / `parallel_with`。

3. **装配与核验（决定能不能交货）**
   `python scripts/schematic_assemble.py --work /app/work --output /app/output [--patch patch.json]`
   产出 `figure.svg`（分层、可选文字）、`figure.png`、`figure.pdf`，以及 `figure_manifest.json` / `verification.json` / `export_check.json` / `result.json`。
   退出码：`0` = ok，`1` = partial（仅软伤），`2` = blocked（有硬伤，**不许当成交付**）。

4. **验证「改数据会重绘」（题目明确看这一点）**
   `--patch examples/patch_example.json` 会跑第二遍并把差异写进 `sync_report.json`：
   改了哪些数据、哪些图面元素随之变化、结论是"已按同一管线重绘"还是"数据没有真正驱动渲染"。

5. **交付前自查**
   `python tests/selftest.py` —— 26 条断言，含 9 组反例注入。

## Validation

交付前必须逐条确认（全部由脚本核验，不靠自述）：

- **V02 无编造实体**：图上每个实体名都能在材料原文里找到。
- **V03 可追溯**：每个实体/关系都带 `claim` + 可逐字复核的来源引文；引文对不上判硬伤。
- **V04 受控词表**：关系类型只能取词表内的值。
- **V05 方向正确**：定向关系的证据里出现反向线索（如 `activates` 的依据句里有 `inhibits`）判硬伤。
- **V05c 否定语境不画关系**：材料明确说"没有/未报告"的关系，画出来判硬伤。
- **V07 无编造数值**：图面上出现的数值与单位必须能在材料里找到。
- **V08 图例一致**：图例项、计数、颜色与实体类别逐项对得上。
- **V11/V12 导出合规**：PNG 分辨率达标且色彩空间正确；PDF 保留可提取文字层（不是截图）。
- **V13b 版面**：实体框与连线走线都在画布内（含回边绕行）。

## Failure modes

| 症状 | 处置 |
|---|---|
| `schematic_prep` 退出码 2，`degraded_reasons: ["no_material"]` | 材料目录没找到。检查 `/input` 下的实际路径；不要凭标签假设材料存在 |
| `degraded_reasons: ["unreadable_material"]` | 材料存在但读不出（如 PDF 无文字层）。如实上报，必要时改用 OCR 或请对方补材料 |
| `V02_no_invented_entities` | 图里出现了材料中没有的名字。删掉，或补上材料锚点后重跑 |
| `V05_relation_direction_matches_evidence` | 方向疑似画反。回到 `workplan.json` 看该关系的引文是 `activates` 还是 `inhibits` |
| `V05c_no_relation_from_negated_sentence` | 该关系的依据句是"材料未报告/不存在"。**不画**，写进 `withheld` 并说明理由 |
| `V07_no_invented_numbers` | 图里出现了材料中没有的数值。删掉，或把该数值写进材料锚点 |
| `V08_legend_matches_categories` 报 `legend_color` | 图例颜色与类别配色不一致。改用 `categories[].color` 驱动图例 |
| `V11_png_export_conforms` 分辨率不达标 | 提高 `--dpi`（默认 300）；期刊要求 600 时显式指定 |
| 同一对实体出现两种互斥关系（例如 `activates` 与 `inhibits`） | 这是材料本身有歧义。**不要猜**：写进 `withheld` 交人工裁决 |
| 导出失败（字体缺失等） | 脚本会如实报 `export_check.json` 中的 error；不要谎报成功，改为在 `uncertainty` 里说明 |

## 输入 / 输出

**输入**：`/input/case.json`、`/input/task.md`，以及题面指定的科研材料（文本/PDF）。
**输出**（`/app/output`）：

| 文件 | 内容 |
|---|---|
| `figure.svg` | 分层可编辑源文件（文字可选、按 layer 分组，每个元素带 `data-claim`/`data-source`） |
| `figure.png` / `figure.pdf` | 导出件（默认 300 dpi） |
| `figure_manifest.json` | 每个图面元素的来源、几何、配色与改动手册 |
| `verification.json` | 19 项核验结果（硬伤/软伤分开） |
| `export_check.json` | 导出参数实测（像素、实测 dpi、色彩空间、PDF 文本层） |
| `sync_report.json` | 数据改动后的重绘同步证据（用了 `--patch` 才有） |
| `result.json` | 结构化结果：`case_id` / `status` / `artifacts` / `sources` / `uncertainty` / 合同字段 |

## 边界（不做什么）

- 不做统计图表的数值计算与统计方法选择；
- 不做版式设计、艺术插画与图像美化；
- 不替代人工确认：实体命名、定向关系的最终解释权仍在作者；
- 材料缺失或矛盾时**不编造**，一律如实降级并在 `uncertainty` 中说明。
