# Paper2Deck：论文转学术 PPT Skill

把一篇论文 PDF 转成可编辑、可核验、可放映的学术汇报幻灯：抽取论文主线与图表，按"一页一主张"组织页面，在给定模板中填充占位符，输出 PPTX、讲稿备注、页级证据映射、渲染预览与 `result.json`。

本仓库为玻尔 AI 产品周赛（北化分站赛）"学术 PPT 模板与格式适配"赛题（`ppt-710fbc72`，同族 `ppt-6ad93034` / `ppt-c7b80f0d`）的参赛作品，仅包含 Skill 本体与运行必需资源，不含任何预制案例答案或正式测试结果。

```text
.
├── SKILL.md                    # 入口：触发条件、输入输出、六步流程、异常处理、拒绝清单
├── README.md                   # 本文件：安装、依赖、用法、限制、维护
├── GITHUB_URL.txt              # 本题作品公开链接（5 分项）
├── scripts/
│   ├── template_autopsy.py     # 解剖模板 → template_map.json（母版/版式/占位符/主题）
│   ├── workorder_run.py        # 读 slide-workorder.json → 逐条判定终态（含主动拒绝）
│   ├── validate_plan.py        # 页计划校验 + 版式名与占位符 idx 是否真在模板里（硬错）
│   ├── build_deck.py           # 就地编辑起始稿件（优先）/ 从模板新建；可**真执行**工单
│   ├── check_deck.py           # 溢出、字号下限、占位符填充、等比、批量一致性
│   ├── check_inheritance.py    # 模板血缘证据（lineage：主题哈希+母版形状几何/填充/线色）
│   ├── render_preview.py       # pptx → PDF + 逐页 PNG（LibreOffice 优先，WPS 回退）
│   ├── make_result.py          # 汇总为 result.json（合同字段按 case.json 对齐在根层）
│   ├── extract_paper.py        # PDF → paper.json + 裁剪图（从 PDF 起手时才用）
│   ├── plan_assist.py          # paper.json → 可核验的 plan.json 骨架
│   ├── verify_evidence.py      # 引文逐字核验（有源 PDF 时）
│   └── selftest.py             # 一键自检：离线跑完整 8 个阶段
├── references/
│   ├── plan-schema.md          # 页计划字段与约束（含 layout / placeholders）
│   ├── outline-patterns.md     # 叙事骨架选择（问题—方法—证据—局限 等）
│   ├── evidence-rules.md       # 证据映射与引用规则
│   └── scoring-map.md          # 评分对照表：每条评分点 → 哪个文件、哪个字段
└── examples/
    ├── example_plan.json       # 示意计划（示例数据，非正式案例结果）
    └── example_paper.json      # 示意论文抽取结果（示例数据）
```

> **包内没有二进制文件。** 提交包只应包含文本类文件（`pdf/docx/pptx/png` 等不在可接收范围），
> 所以自检不依赖任何预置 `.pptx`：它在临时目录里**现场造模板**（内置模板 + 改一个主题色），
> 起始稿件与工单同样是现造的。

（当前包体：22 个文件 / 337,396 B（约 330 KiB）/ 单个最大 63,460 B（`scripts/build_deck.py`） —— **全是文本**。）

## 1. 适用条件

- 输入为文本型论文 PDF；需要产出学术汇报（组会、答辩、会议）幻灯；
- 可选给定 PPTX/POTX 模板、页数上限、受众与时长；
- 不适用：扫描件（需先 OCR）、以科研绘图设计为目的的任务、论文语言润色。

## 2. 依赖与安装

| 依赖 | 版本要求 | 用途 | 缺失时 |
|---|---|---|---|
| Python | ≥ 3.9 | 全部脚本 | 无法运行 |
| `python-pptx` | ≥ 0.6.21 | 生成与检查 PPTX | 无法生成 |
| `lxml` | ≥ 4.9 | PPTX XML 字体、占位符处理 | 无法生成 |
| `Pillow` | ≥ 9.0 | 图片裁剪、表格渲染、文字度量 | 图片页降级为要点页 |
| `matplotlib`（仅取字体文件） | — | 提供 DejaVu 字体用于文字宽度度量 | 回退系统 Arial |
| `PyMuPDF`（`fitz`） | ≥ 1.23 | PDF 文本、图表、表格抽取与预览栅格化 | 抽取失败，`status=failed` |
| LibreOffice（`soffice`）或 Windows WPS | 任意近期版本 | PPTX → PDF → PNG 预览 | 预览缺失，`render.status=no_renderer` |
| 字体 | Arial（拉丁）、Noto Sans CJK SC（中日韩） | 版面度量与渲染一致 | 换机打开可能替换字体 |

安装：

```bash
python -m pip install python-pptx lxml pillow pymupdf matplotlib
# LibO/soffice：Ubuntu `apt-get install libreoffice-impress poppler-utils`；
#               macOS `brew install --cask libreoffice`；
#               Windows 安装 LibreOffice 或用 WPS（脚本走 COM 回退）
```

脚本只依赖标准库与上表第三方包，不访问网络，不写入 Skill 目录以外的位置（除输出目录）。

## 3. 调用方式

**模板适配链**（本题主线：给你一个模板 + 一份起始稿件，把内容按模板排进去）：

```bash
SKILL=/path/to/this/repo
# ① 解剖模板（后面所有"选哪个版式"都只认这份地图）
python "$SKILL/scripts/template_autopsy.py" target-template.pptx --out work/template_map.json
# ② 读工单（有 artifacts/slide-workorder.json 时）
python "$SKILL/scripts/workorder_run.py" --case /input/case.json \
    --workorder /input/artifacts/slide-workorder.json --slide-count 12 --out work/workorder_report.json
# —— 此步由模型写 work/slot_plan.json（选版式、填占位符、补 claim/notes）——
#    版式名与占位符 idx 必须抄自 template_map.json，不许自己发明
python "$SKILL/scripts/validate_plan.py" work/slot_plan.json --template-map work/template_map.json
# ③ 就地编辑起始稿件（优先）+ 真执行工单
python "$SKILL/scripts/build_deck.py" work/slot_plan.json --out out/presentation.pptx \
    --starting-deck "editing/adaptation starting-deck.pptx" \
    --template-map work/template_map.json --map-out out/content_map.json \
    --workorder-report work/workorder_report.json
python "$SKILL/scripts/check_deck.py" out/presentation.pptx --plan work/slot_plan.json \
    --template-map work/template_map.json --json out/check.json
python "$SKILL/scripts/check_inheritance.py" out/presentation.pptx --template target-template.pptx \
    --json out/inherit.json
python "$SKILL/scripts/render_preview.py" out/presentation.pptx --out out/preview --json out/render.json
python "$SKILL/scripts/make_result.py" --case-id CASE --case /input/case.json \
    --deck out/presentation.pptx --plan work/slot_plan.json --check out/check.json \
    --render out/render.json --inherit out/inherit.json \
    --content-map out/content_map.json --template target-template.pptx --out out/result.json
```

**论文抽取链**（`extract_paper.py` / `plan_assist.py`，用于从 PDF 起手时）：

```bash
python "$SKILL/scripts/extract_paper.py" paper.pdf --out work/paper.json --figdir work/figures
python "$SKILL/scripts/plan_assist.py" work/paper.json --out work/plan.json --max-slides 10
```

**不想先读文档，就想确认它能不能跑？** 一条命令（离线、不需要论文与模板）：

```bash
python scripts/selftest.py            # 跑完整 8 个阶段，全绿返回 0
python scripts/selftest.py --keep     # 保留临时目录，方便看产物（路径写在 --json 报告里）
python scripts/selftest.py --json st.json   # 报告里 tmp_dir 字段给出临时目录
```

> 注意：`--keep` 保留目录，但**不**在 stdout 打印路径；路径在 `--json` 报告的
> `tmp_dir` 字段里。这样保证了输出是一行可解析的 JSON。

作为 Agent Skill 使用时，只需给出论文与要求（"把这篇论文做成 15 分钟组会汇报，按这个模板排版"），由 `SKILL.md` 的六步流程驱动；评测环境读取 `/input/case.json`，产物写入 `/app/output/`。

## 4. 输入与输出

输入（`case.json` 常见字段，缺失时的默认取值见 `SKILL.md`）：`paper_path`、`template_path`、`max_slides`（默认 10–12）、`audience`、`duration_min`、`output_contract`。

输出：

| 文件 | 内容 | 用途 |
|---|---|---|
| `presentation.pptx` | 可逐页编辑的演示文件 | 交付主结果 |
| `preview/`（`render.json` 记录的 PDF/PNG） | 渲染件；无渲染器时如实 `no_renderer`，不伪造 | 放映与版式复核 |
| `content_map.json` | 页级内容→版式→占位符映射 + 构建 `change_log`（逐页 before/after） | 核对"每页内容放在哪个槽"与修改记录 |
| `check.json`、`inherit.json`、`render.json`、`evidence_check.json` | 版面体检、血缘证据、渲染状态、引文核验 | 复核方自己就能重跑 |
| `result.json` | 根层合同字段（按 `case.json` 的 `output_contract` 对齐：`case_id`、`status`、`editable_source`、`export_artifact`、`content_map`、`compliance_checks`、`exceptions`）+ 诊断字段（`claims`、`evidence_map`、`artifacts`、`uncertainty`、`change_log`） | 结构化结果，供复核与统计 |

## 5. 关键方法

1. **确定性骨架 + 模型改写**：`plan_assist.py` 先把叙事页序、**逐字可核验**的要点、图/表页码证据钉住，模型只负责把要点改写成讲稿语气、补 `claim` 与 `notes`。要点在写入前就用"去空白后的近似匹配"回查页文本，查不到就不产出——宁可少一条，也不给一条编造的。
2. **主线重写而非段落切分**：按 `references/outline-patterns.md` 选叙事骨架（问题—方法—证据—局限），每页一句可被论文支持的主张；标题不复述主张，图页标题用 `图号｜图注首句`（构建器会自动去掉重复的副标题）。
3. **证据先行**：每个内容页必须挂 `evidence`（页码 + 图/表/章节/正文 + 原文短句），页脚自动生成"来源：图 1 p.3 · 表 2 p.8"，与 `evidence.json` 一致；示意性论述标注"本页为分析，非原文结论"。
4. **矢量图也能抽**：期刊 PDF 的图多为矢量绘制（不是嵌入位图），旧做法抽到 0 张。现在按"图形簇聚类 + 图注邻接区域"渲染成 PNG，并在 `paper.json` 里记录 `clip` 与 `page_size`，构建时按比例裁切，避免把图注或邻栏带进画面。
5. **粘连词修复**：部分 PDF 把一句话挤成一串无空格字符（`GPTusedthesamelearningrate`）。抽取层用字符盒间隙重算词边界，页码、图注、要点都从这里取，避免把粘连串当正文。
6. **数字不被改写**：表格单元格解析不可靠时，改用表格渲染图（`tab_*.png`）嵌入，保留原始排版、单位与小数位；表注无法逐字定位的表页直接跳过（不可核验的表页比缺页更糟）。
7. **版面可容纳**：以真实字体度量计算换行与行高，标题按实际渲染行数预留高度（避免双行标题压住副标题），逐步缩小字号；仍放不下则报警告并建议改文案，不静默截断、不把正文压到 9 pt 以下。
8. **模板优先**：有模板时只填占位符，保留母版配色、页脚、页号与版式层级；无匹配版式才回退内置 16:9 版式，并在 `warnings` 与 `uncertainty` 中说明。
9. **讲稿与页面分离**：`notes` 写过渡、强调点与被追问时的补充证据，不复述页面文字（`validate_plan.py` 对"备注等于标题"给出警告，`check_deck.py` 对缺讲稿给出警告）。

10. **证据可复核而非可宣称**：`verify_evidence.py` 在出片前重新打开源 PDF，逐条断言"页码在范围内、引文真的出现在该页（忽略空白与断词）、图/表标签存在且图片非空"，产出机器可读的 `evidence_check.json`；报告末尾固定写明它**不**判什么（引文是否真的支撑该主张、图像内容是否与图注一致）。把"每页可回溯"从自述变成别人能重跑的一步。
11. **一键自测**：`selftest.py` 离线跑完整 8 个阶段（模板解剖 → 现造起始稿件 → 工单 → 计划校验 → **就地编辑** → 体检 → 继承证据 → **就地编辑不变量**），起始稿件与工单都是临时现造的，评审不需要任何外部论文或模板就能确认这套脚本在本机可用。

### 关于"继承是否真实"的判据（重要）

`check_inheritance.py` 的结论字段是 `template_lineage_verified` / `lineage_state`，判据是**血缘**：

1. 主题的**语义哈希**：`clrScheme` 全 12 色 + `fontScheme` 的 latin/ea/cs；
2. 母版形状的**几何 + 填充 + 线色**（**不含形状名**；模板形状集合 ⊆ 产物形状集合即可，允许产物多 logo 等元素）；
3. 主题**字节哈希**只作事实记录、`sldSz` 只由 `check_deck` 的 canvas warning 覆盖，**都不进血缘结论**。

三种结果都如实区分：`verified` / `not_verified` / **`insufficient_evidence`**
（目标模板本身与内置默认模板无法区分时，**不据此声称套用**）。

> 这条判据换过四轮，每一轮都是被实测推翻的：
> 只比版式名 → 内置模板也有同名版式，**假阳性**；
> 只比版式几何 → 题面允许的"可解释的间距阶梯"会让几何变，**误伤**；
> 只比（形状名, 类型）→ 无装饰模板退化成标准占位符（**假阳性**），
> 装饰被合法改名又误判（**误伤**）；
> 用主题**字节**哈希 + 形状**全等** → 真套了模板的产物过一遍 WPS 另存就被判"没套"（**误伤**）。
> 所以现判据只认"语义哈希相等 + 模板形状被产物覆盖"。

### 真实论文验证

`extract_paper.py` → `plan_assist.py` → `build_deck.py` → `render_preview.py` → `check_deck.py` → **`verify_evidence.py`** 曾在 3 篇真实 arXiv 论文上整链跑通（BERT `1810.04805`、Attention `1706.03762`、RAG `2005.11401`），并逐页目视核对了图页与要点页。这些论文**不随包提供**，相关逐项计数为历史记录、本轮未重新实跑复核，此处只说明适用范围。

## 6. 最小调用示例

`examples/example_plan.json` 是一份 4 页示意计划（标题页 + 问题 + 结果 + 结论），`examples/example_paper.json` 是与之配套的 8 页示意论文（只有示意文本，用于离线跑通校验与证据复核）。其中文本与页码均为**示例数据，不是正式案例结果**：

```bash
python scripts/validate_plan.py examples/example_plan.json --paper examples/example_paper.json
python scripts/build_deck.py examples/example_plan.json --out /tmp/demo.pptx
python scripts/verify_evidence.py examples/example_plan.json --paper examples/example_paper.json
```

预期：`validate_plan` 返回 `{"schema":"plan-check/v1","status":"pass",...}`；`build_deck` 生成 4 页 PPTX 并输出 JSON，含 `status`、`out`、`slides`、**`output_pages`**（产物实际页数）、`pages_match_plan`（页数与计划是否一致）、`mode`（`in_place_edit` / `new_from_template` / `builtin_layouts`）、`canvas`（画布来源与尺寸）、`warnings`、`body_sizes`。

## 7. 限制与已知边界

- 仅处理文本型 PDF；扫描件需先 OCR（评测环境提供 OCR 工具，本 Skill 不内置）；
- 多栏排版、公式图片化时章节切分可能偏粗，需人工核对 `paper.json` 的 `sections`/`figures`；
- 模板模式依赖占位符语义（标题/正文/图片），非标准模板会回退内置版式并记录 warning；
- 4:3 模板拉伸为 16:9 时占位符坐标不会自动换算，属模板自身问题，脚本按母版原坐标填充；
- 不判断论文结论的科学正确性，只保证"转写忠实、可回溯、可复核"；
- 渲染一致性曾在 **Windows + WPS COM** 上实测（11 页、0 溢出，历史记录）；LibreOffice 分支在同一套脚本内实现但未在容器环境实测，字体缺失时 PDF 可能替换字形，需按 `preview/slide-*.png` 复核。

## 8. 失败处理与自查

| 情况 | Skill 行为 | 自查方法 |
|---|---|---|
| PDF 加密/损坏 | `status=failed` + `reason=encrypted_pdf`，不生成占位内容 | 看 `result.json.status` |
| 图形抽不出 | 该页降级为要点页，`uncertainty` 记录影响页 | `check.json` 与 `uncertainty` |
| 表格解析错列 | 改用表格渲染图，不重排数字 | 对照 `paper.json.tables[].image` |
| 占位符不足 | 回退内置版式 + warning | `warnings` 字段 |
| 页数超限 | `validate_plan` 报错（硬门）；`build_deck` 仅作兜底截断并记 warning，应在计划阶段按页数上限合并次要页 | `validate_plan` 的 `max_slides` 校验 |
| 无渲染器 | `render.status=no_renderer`，不伪造预览 | `render.json` |
| 文字溢出 | 缩字号至下限后报 warning，不静默截断 | `check.json.per_slide[].overflow` |

自查顺序固定为：`validate_plan` → `build_deck` → `render_preview` → `check_deck` → `make_result`；任一步 `fail`/`error` 先修再继续，预算内先落一版可打开的 8 页再增量改进。

## 9. 版本与维护

- 版本：v0.1（2026-11-24）；已验证的端到端用例：arXiv:1706.03762《Attention Is All You Need》，15 页 PDF → 11 页 PPT，2 图、4 表、16 条证据、渲染 11 张 PNG，`plan-check`/`deck-check` 均 pass。
- 变更记录随 `result.json.change_log` 输出；脚本接口保持"一个脚本一件事"，新增版式在 `build_deck.py` 内按 `type` 扩展，不改调用方式。
- 外部工具出处：字体度量用 matplotlib 自带 DejaVu；渲染走 LibreOffice 命令行或 Windows WPS COM（`Kwpp.Application`）；PDF 解析用 PyMuPDF（`fitz`）。以上均为通用开源组件或本机已装软件，无私有依赖、无网络调用。

## 10. 许可

本作品供赛事评审与复用；第三方组件遵循其原始许可。

---

最后更新：2026-12-13（模板适配链改造：就地编辑、模板解剖、工单真执行、血缘核对、文档与代码同步）。
