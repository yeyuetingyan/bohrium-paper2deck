---
name: biological-mechanism-figure
description: 从科研材料生成或编辑**生物机制图 / 通路图**，并交付可编辑源文件与合规导出件。用于需要「生物实体—相互作用类型—通路方向—亚细胞区室—图例数据编码」逐项可追溯到来源材料、且必需基因/蛋白命名规范、箭头语义可区分、区室拓扑正确的科研绘图任务；也可用于对已有机制图按同一套规则做核验与编辑。
---

# biological-mechanism-figure

生物机制图不是装饰性插图，而是一份**可以被逐条质疑的机制陈述**：图上的每一个箭头、每一处定位都带语义，画错一处就等于给出一个错误论断。

常见失败形态：把输入句里的名词平铺成节点随意连线，不区分激活与抑制；通路上下游颠倒，跨膜受体画在膜内，区室错位；图例缺失或与实际配色不符；只输出位图截图；图中数值找不到来源。

本 Skill 的做法：**模型负责画，脚本负责对不对**。实体、相互作用、数值必须带来源锚点；相互作用方向与命名规范逐条核验；核验不过就 `blocked`。

## Workflow

1. **读真材料（不要相信标签）**
   `python scripts/bio_prep.py --input /input --work /app/work`
   产出 `<work>/bioplan.json`：材料清单（sha256 + 可读性）、生物实体候选（含命名分类与**区室推断**）、
   相互作用候选（含方向线索、否定语境标记、同句多类型的 alternatives）。
   读不到/无文字层 → `degraded` 并以退出码 2 结束，**不要硬画**。

2. **做机制裁决，产出 `<work>/mechanism.json`**
   - 实体：`id / label / kind(gene|protein|complex) / compartment / claim / source`
     区室取 `extracellular|membrane|cytoplasm|organelle|nucleus`；推断不出必须显式声明，不要留空。
   - 相互作用：`id / subject / object / type / claim / source`
     `type` 必须来自受控词表（见 `references/interactions.md`），**箭头端点样式由类型决定**。
   - **不许新增候选之外的实体**（权威命名库里的符号需给 `authoritative_source`）。

3. **装配与核验（决定能不能交货）**
   `python scripts/bio_assemble.py --work /app/work --output /app/output [--patch patch.json]`
   产出 `figure.svg`（分层 + 可选文字）、`figure.png`、`figure.pdf`，
   以及 `entities.json` / `edges.json` / `legend.json` / `figure_manifest.json` /
   `verification.json` / `export_check.json` / `result.json`。
   退出码：`0` = ok，`1` = partial（仅软伤），`2` = blocked（有硬伤，**不许当成交付**）。

4. **验证「改数据会重绘」**
   `--patch examples/patch_example.json` 跑第二遍，把差异写进 `sync_report.json`：
   改了哪些数据 → 哪些图面元素随之变化 → 结论是"按同一管线重绘"还是"数据没真正驱动渲染"。

5. **交付前自查**
   `python tests/selftest.py` —— 26 条断言，含 10 组反例注入。

## Validation

交付前必须逐条确认（全部由脚本核验，不靠自述）：

- **B02 实体可追溯**：每个图面实体都能在材料或权威命名来源中找到。
- **B03 命名规范**：基因/蛋白书写区分、同义名归一，无"同名不同写法"。
- **B04 可追溯**：每个实体与每条边都带 `claim` + 可逐字复核的来源引文。
- **B05 受控词表**：相互作用类型只能取词表内的值。
- **B06 方向正确**：定向关系的证据句里出现反向线索（按 `activates` 画、证据写 `inhibits`）判硬伤。
- **B06c 否定语境不画关系**：材料明确说"没有该相互作用"的，画出来判硬伤。
- **B07 区室拓扑**：跨度 > 1 层的关系必须是转运或修饰类；「结合」不能跨两层。
- **B08 膜拓扑**：跨膜/受体类实体必须落在「细胞膜」层。
- **B12 无编造数值**：图面出现的数值与单位必须能在材料里找到。
- **B16 端点语义**：不同相互作用类型不得共用同一种端点样式。
- **B18/B19 导出合规**：PNG 分辨率与色彩空间达标；PDF 必须保留可提取文字层（不是截图）。

## Failure modes

| 症状 | 处置 |
|---|---|
| `bio_prep` 退出码 2，`degraded_reasons: ["no_material"]` | 材料目录没找到。查 `/input` 实际路径，不要凭标签假设 |
| `degraded_reasons: ["unreadable_material"]` | 材料读不出（如 PDF 无文字层）。如实上报，或改用 OCR |
| `B02_entities_traceable` | 图里出现了材料中没有的名字。删掉，或给 `authoritative_source` |
| `B03_naming_conventions` | 基因写成小写、或蛋白与基因写法混用。按 `references/interactions.md` 的命名表修正 |
| `B06_direction_matches_evidence` | 方向疑似画反。回到 `bioplan.json` 看该条引文里的线索词 |
| `B06c_no_edge_from_negated_sentence` | 依据句是"材料未报告/不存在"。**不画**，写进 `withheld` 附理由 |
| `B07_compartment_topology` | 跨度不被类型支持。改用 `transports` 并说明机制，或修正区室归属 |
| `B08_membrane_entities_placed_correctly` | 跨膜实体被放错层。归到 `membrane` |
| `B16_endpoint_styles_distinguish_types` | 两类相互作用共用了同一种端点。把类型拆开（见词表端点分配） |
| 同一对实体出现两种互斥作用（`activates` 与 `inhibits` 并存） | 材料本身有歧义。**不要猜**：写进 `withheld` 交人工裁决 |
| 导出失败（字体缺失等） | 脚本会如实写进 `export_check.json` 的 error；不要谎报成功 |

## 输入 / 输出

**输入**：`/input/case.json`、`/input/task.md`，以及题面指定的机制材料（文本 / PDF）。
**输出**（`/app/output`）：

| 文件 | 内容 |
|---|---|
| `figure.svg` | 分层可编辑源文件（按区室分区、文字可选、每个元素带 `data-claim`/`data-source`） |
| `figure.png` / `figure.pdf` | 导出件（默认 300 dpi；PDF 保留文字层） |
| `entities.json` | 实体表：符号、类型、归一符号、区室、来源 |
| `edges.json` | 边表：主体/客体、类型、端点样式、线型、来源 |
| `legend.json` | 图例表：相互作用类型 → 颜色与端点样式 |
| `figure_manifest.json` | 每个图面元素的来源、几何、配色与改动手册 |
| `verification.json` | 21 项核验结果（硬伤 / 软伤分开） |
| `export_check.json` | 导出参数实测（像素、实测 dpi、色彩空间、PDF 文本层） |
| `sync_report.json` | 数据改动后的重绘同步证据（用了 `--patch` 才有） |
| `result.json` | 结构化结果：`case_id` / `status` / `artifacts` / `sources` / `uncertainty` / 合同字段 |

## 边界（不做什么）

- 不做数值统计与统计分析结论；
- 不做实验方案设计与实验逻辑；
- 不做论文写作与版式美化；
- 不替代人工确认：基因/蛋白的最终书写、定向关系的最终解释权仍在作者；
- 材料缺失或矛盾时**不编造**，一律如实降级并在 `uncertainty` 中说明。
