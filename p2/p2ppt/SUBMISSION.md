# 论文转学术 PPT：把"每页一句话"钉回论文的图表与句子

## 好任务

### 解决什么真实问题

一篇论文是可以来回翻页的连续叙述；一场汇报是**页级的离散表达**：一页一个主张，
主张背后得挂着某张图、某张表或某句结论，还要在给定模板里排得下、讲得通、打开就能放映。
现有工具最常见的失败不是"生成不出幻灯片"，而是生成一份**进不了真实科研流程**的产物：
把摘要和段落按顺序贴进页面，主线丢了；图表编号与正文引用错位，讲到第三页时引用的是
一张不存在的图；示意图被当实验数据展示；数值与单位在搬运中被改写；长句塞进窄文本框后
溢出或被自动缩放成看不清的字号；模板的标题/页脚/配色被覆盖；讲解备注缺失或把页面文字
重复一遍；导出 PDF 或换机器打开后字体被替换、版面崩坏。

这条链路上真正缺的不是"排版能力"，而是**可核验性**：谁来保证第 6 页那个 23.4% 确实
来自表 1，而不是上一版稿子里别处的数字？本作品把这件事做成机器可判的：**页级证据映射
是一份独立交付物，五道 hard 闸门可执行、可被负向注入推翻**，而 soft 发现只记账不降档。

### 适用对象与场景

- 课题组组会/开题/答辩的汇报准备：听众是同方向但没读过本文的人；
- 需要把他人论文快速转成本组可讲的 slides（综述、journal club）；
- 需要**按单位/会议模板**交付、且事后要能核对的正式汇报。

### 典型输入与期望产出

| 输入 | 产出 |
|---|---|
| 论文 PDF（或带页码栏的纯文本）、给定模板 pptx、可选起始稿件/工单、`case.json`（含 `case_id` / `output_contract` / 页数 / 受众 / 模板名） | 可编辑 `presentation.pptx` + 真实导出 `presentation.pdf` + 逐页 PNG + **`evidence_map.json`（页级证据映射）** + 五道 hard 闸门的判定 + `check.json` 版面体检 + `rerun.json` 复跑记录 + `result.json` |

### 明确不处理的情况

- 不生成论文精读结论（主线必须来自论文自己的贡献句，脚本只提供定位与判据）；
- 不做科研绘图本身的图形设计与美化；
- 不做学术写作润色；
- 扫描件需先 OCR（本 Skill 不内置 OCR；无文本层时报告 `pdf_no_text_layer` 并停止，
  **不凭领域标签补造正文**）；
- 不提交预制答案，也不假装跑过平台对照。

### 为什么值得做

学术汇报的代价落在**信任**上：听众信的是"这句话有图 2 撑着"。本作品把这句话变成一条
可以跑、可以红、可以复跑的检查，并且**把红过的地方写进文档**（哪条判据被哪种负向注入
推翻、改成什么样），所以它交付的不只是一份 PPT，而是一套**可被同行复核的转换流程**。

### 与同族另两件作品的区别（重要）

| 作品 | 谁是主人 | 核心产物 | 不问的问题 |
|---|---|---|---|
| `710fbc72` 学术 PPT 模板与格式适配 | **模板**是主人：解剖母版/版式/占位符，证明母版血缘真实发生 | `template_map.json` + `slot_plan.json` + 继承证据 | 内容从哪来、是否可回溯 |
| `6ad93034` 学术 PPT 生成与编辑 | **起始稿件**是主人：在给定稿件上就地编辑、整册一致 | 就地编辑的 pptx + 变更日志 | 论文主线是否成立 |
| **本题 c7b80f0d（本包）** | **论文的证据面**是主人：先建可核验的证据映射，再让页面服从它 | **`evidence_map.json`（每条要点 → 图/表/章节 + 页码 + 原文引用）** | 版式血缘（模板只作约束，不作论断） |

三者的工具链有重叠（都要读模板、写 pptx、量溢出），但**判断依据不同**：

1. 另两件可以从"给定大纲/起始稿件"出发；本包**必须先抽取论文面**
   （章节 id、图号、图注、表体单元格、句级定位），因为页级引用与数值溯源都要落在它上面；
2. 本包的闸门是**内容真实性**闸门（编号存在、引文落地、数字溯源、单位按列比对、
   示意图守卫），另两件是**版面与继承**闸门（占位符、血缘、溢出、一致性）；
3. 本包的复跑记录比"同一版式"更进一步：`layout_fingerprint` 只比版式，
   挡不住"数字被改过"——所以 `rerun.json` 记录的是**输入哈希 + 版式指纹 + 产物哈希**三元组。

一句话：**另两件回答"排得对不对"，本题回答"说的对不对、能不能指回原文"。**

---

## 好作品

### 入口与分工

```
SKILL.md                    入口：Workflow 步骤 / Validation 十四条 / Failure modes
scripts/
  paper_extract.py          论文 → paper_model.json（章节/图表编号/图注/表体/句子/数字/页码）
  plan_assist.py            从论文模型生成确定性计划骨架（引文逐字落地，过两道闸门）
  validate_plan.py          页计划结构闸门（一页一主张、要点预算≤56 软限、主线四拍、备注重叠）
  evidence_check.py         ★ 证据闸门 + 生成 evidence_map.json（本题核心产物）
  coverage_gate.py          覆盖闸门：requirements/workorder/spine/角色 → slide+证据 → pass/fail
  build_deck.py             计划 → 可编辑 pptx（真实字体度量定字号，禁用 auto-fit；支持起始稿件就地编辑）
  check_deck.py             从保存后的 pptx 实测：溢出/字号/备注重叠/定位可见性/模板保留
  render_deck.py            导出 PDF + PNG，并实测字体是否嵌入
  record_rerun.py           命令序列 + 输入哈希 + 产物哈希 + layout_fingerprint（record/verify）
  make_result.py            组装 result.json（含契约字段防呆；soft 只记账、hard 才 partial）
  run_all.py                一条命令跑完九步（默认闸门失败仍构建并记账；可选 workorder 步）
  workorder_run.py          工单分类（executable/refused/needs_human…）+ 逐条依据
  common.py                 模板/起始稿件/workorder 自动发现、JSON/文本/数字工具
  layout_metrics.py         真实字体度量（拟合字号、文本高度）
references/                 计划 schema、证据规则、主线判据、评分对照
templates/                  result-slides.template.json（结果模板）
examples/                   自备中文论文样例 + 示意计划 + 示意 case.json（全部文本）
tests/selftest.py           102 条自检（含 8 处负向注入、起始稿件/工单/软失败/覆盖闸门与未核/备注锚点与兜底/复跑/包体）
```

### 关键流程与判断规则

1. **抽取**：PDF 用文本层逐页读；章节按编号标题与常见节名识别；图注只在**行首**成立
   （正文里的"如图 3 所示"绝不当图注）；表格把 PDF 折行的宽表**接回**再解析单元格；
   逐图判定 `data` / `schematic`，**图注优先于上下文关键词**。
2. **写计划**：先找论文自己的贡献句（摘要末句 / 引言贡献列表 / 结论首句），排四拍
   问题→做法→证据→结论+限制；一页一主张，标题是**主张句**不是标签；要点是短语 + 出处。
3. **五道真实 hard 闸门**（`references/evidence-rules.md`）：
   - `citation_exists`：页面与备注里所有 `图N/表N/式N` 必须真实存在，**点名页码与编号**；
   - `quote_grounded`：引用必须逐字落在论文文本里（含中文折行兼容），过短引用判无效；
   - `number_provenance`：页面每个数字必须在本页某条引用里，或在本页引用的**表体某行**里；
   - `unit_integrity`：引文侧比"数字后紧跟的单位令牌"；表格侧**按列**取表头单位
     （整行子串比对会在 `A ⊂ mA/cm2` 上假通过）；
   - `schematic_not_shown_as_data`：带数字的要点挂在示意图上即失败。
4. **构建**：字号用**真实字体度量**拟合（正文 14–24pt），显式关闭 auto-fit；
   有出处的要点带可见定位标记（`〔图2〕` / `〔§引言〕`）；证据卡片给编号 + 页码 +
   图注/引文，缺图时标注"图未提供"，**不伪造图**。
5. **体检**：全部从**保存后的 pptx** 量：所需高度 vs 框高、最小字号、备注重叠率、
   定位是否可见、模板主题与版式是否还在。
6. **导出**：真实渲染器优先（LibreOffice → WPS COM → PowerPoint COM），都没有才几何重放，
   并标 `render_status=degraded_model_render`；**字体嵌入是实测的**（逐个字体看字体程序）。
7. **复跑**：pptx 字节不可复现（OOXML 带时间戳），所以记录**版式指纹**：
   逐页文本 + 几何 + 字号 + 备注的哈希；`--mode verify` 可对新册子比对，
   并附 `build_parameters.json` 说明用了哪些参数。
8. **覆盖**：`coverage_gate.py` 只读 plan / workorder_report / evidence_map，把 plan 的
   `requirements`、工单条目、`spine` 主线点与必需角色逐条判成
   `requirement → slide/page → evidence → pass/fail/unknown`（`coverage_report.json`）。
   硬缺口 rc=1（`hard_gaps` 点名），soft 缺口只 `warn`、不降档；**evidence_map 缺失/不可读
   或工单报告不可读 → `unknown / soft`（逐条 `verification=not_verified`，绝不记 pass；
   根层 `verification_note="覆盖未核（soft）"`，rc=0）**；`run_all.py` 已接入并把结果写进
   `result.json` 根层 `coverage_report` 与 `uncertainty`。

### 怎么复用到新案例

```bash
python scripts/paper_extract.py /input/paper.pdf --out work/paper_model.json   # 先读一遍
# 照着 references/plan-schema.md 写 work/deck_plan.json（章节 id/图号从上面抄）
python scripts/run_all.py --plan work/deck_plan.json --paper /input/paper.pdf \
    --case /input/case.json --template /input/template.pptx --work work --out out
```

页数、受众、模板、起始稿件、工单、契约字段**全部从 `case.json` / 计划自动发现**
（候选键名探测，读不到就说没读到），不硬编码；模板缺失走内置 16:9 并在 `exceptions`
写明，**不自称套用**。`--template` 可省：依次找 `--template` → `plan.deck.template` →
`case.json` → 案例目录 `template.pptx` → `/input/target-template.pptx`；`build.json` 记
`template_used` / `template_source`。

**起始稿件**（`--starting-deck` / case / plan / `/input/starting-deck.pptx` 可选）：
在组织者给的壳子上**就地填占位符**，不改页数、不改版式名，已有图/表保留，新图/表放进
PICTURE/TABLE 占位符或正文下方；页数不等记 `deck:starting_deck_page_mismatch`（hard →
`partial`），打不开回退普通构建并记 `starting_deck_open`。`build.json` 记录逐页
before/after，`result.json` 的 `change_log` 给出逐页映射。

**工单**（`--workorder` / case 键 / `artifacts/slide-workorder.json` 可选）：
`workorder_run.py` 把每条要求分类为 `executable / planned / needs_human / refused_by_policy /
unreadable / not_applicable`；可执行文字覆盖在闸门前应用到有效计划副本
（`work/workorder_report.json` 记 before/after），被拒/不可读是 hard（`partial`），其余
未执行项逐条进 `exceptions`，不静默丢项。

---

## 好效果

### 实际做过的验证（数字来自本机实跑）

`tests/selftest.py`：**102/102 通过，rc=0**。它现场合成中文论文 PDF、带自定义主题色
（accent1=`C00000`）的模板、`case.json`，跑完整链、8 处负向注入，以及模板自动发现、
起始稿件就地编辑、workorder 分类/应用、覆盖闸门（真实需求对得上 / 缺失需求硬缺口 /
soft 不降档 / 工单条目落点 / **缺 evidence_map 与工单报告不可读逐条 unknown/not_verified、
根层写“覆盖未核（soft）”且不降档**）、soft-only 不降档与缺失 PDF/降级渲染降档。

**正常路径**（样例论文，9 页）：
- 9 页 / 18 条要点 / **18 条证据条目**（要点与证据 1:1，无空洞）；
- 定位覆盖 `图1–图4`、`表1`、`§引言/§方法/§表征/§光学与电学性质/§结论/§局限`，引用页 `p.1,3,4,5,6`；
- 版面：**44 个文本框，溢出 0**，最小字号 10pt（无 auto-fit 缩放）；
- 备注：最大与页面文字重叠 **0.083**（阈值 0.45），8 页内容页全部有备注；
  `plan_assist` 骨架的 9 页备注全部引用真实 locator + 页码（实测最大重叠 0.016）；
  从样例计划删掉 4 页 notes 后，`build_deck` 逐页补锚点兜底，9 页全部有备注、
  最大重叠 0.075，`plan/check` 的 `notes_present` 均为 soft 且 `result.status=ok`；
- 导出：WPS COM 真实渲染 9 页 PDF（147,652 B），**4 个字体全部嵌入**
  （`SimHei` + `ArialMT/Italic/Bold`，均带子集前缀，证明是嵌入子集）；
- 结果：`result.json` `status=ok`，41 条 `compliance_checks`，`exceptions=[]`，
  `change_log` 给模板/逐页映射；`build.json` 记 `template_used/template_source`。

**负向注入（每条都真的变红并点名）**：

| 注入 | 闸门 | 实际输出 |
|---|---|---|
| 第 4 页写"（图 9）"并挂 `图9` | `citation_exists` | `slide 4 → 图9`，并列出论文实际编号 |
| 第 6 页把 23.4% 改成 31.7% | `number_provenance` | `slide 6 value=31.7`：本页无任何引用含它 |
| 第 6 页把 1.16 V 改成 1.16 **A** | `unit_integrity` | 引文侧：`unit_on_slide=A` vs 引文 `V` |
| 同上但只挂表 1 | `unit_integrity` | 按列：`unit_on_slide=A` vs 表头列单位 `V` |
| 用 23.4% 挂 `图1`（示意图） | `schematic_not_shown_as_data` | `slide 3 图1 ← 界面钝化后效率达到 23.4%` |
| 12 条超长要点塞一页 | `text_fits_its_box` | ≥1 个文本框溢出且 `overflow_in>0`，**正文仍保持 14pt**（没有被缩放藏掉） |
| 备注改成页面文字的两倍复制 | `notes_do_not_repeat_slide_text` | 该页重叠率 >0.45 被点名 |
| 用 20pt 重建 vs 记录的 24pt | `layout_fingerprint` verify | `match=false`，列出逐页差异行 |

**降级与诚实性**（也在自检里）：
- 论文路径不存在 → `run_all` `status=failed` 并说明"没有内容可落地"；
- 模板损坏（写成文本）→ `template_used=false` + `exceptions[template_open]`，
  **不声称套用**；模板可从 `plan.deck.template` / `case.json` / `/input` 默认位自动发现；
- 字体文件缺失 → `fonts.found=missing`、`metric_source=estimate_no_font`，
  溢出判定降为"未核"（`severity=soft` + `declared_font_present` fail），**不是通过**；
- 无 LibreOffice 时依次试 WPS/PowerPoint COM，都失败才几何重放并标
  `degraded_model_render`，`render:native_export` hard → `partial`；
- 无 PDF（`--skip-render` 或导出失败）→ `render:pdf_exported` hard → `partial`；
- 软失败（长要点 >56 加权字符、宽表截行）→ 只进 `compliance_checks` / `exceptions`，
  `status` 仍为 `ok`；
- 起始稿件：就地填占位符、页数/版式名保留；页数不等 → `deck:starting_deck_page_mismatch`
  hard → `partial`；打不开 → `starting_deck_open` + 回退普通构建；
- workorder：executable 项应用并记 before/after；`refused_by_policy` / `unreadable`
  → `workorder:items_resolved` hard → `partial`，其余未执行项逐条进 `exceptions`。

### 对比

**没有做平台对照，因此不写对照数字。** 题面写明白板与对照由平台生成，
本包不含也不假造基准分数。本包提供的可核验材料是：
可复跑的 102 条自检、8 处会变红的注入、以及一次完整运行的产物与哈希。

### 仍会失败的情况与限制

1. **扫描件（无文本层）**：报 `pdf_no_text_layer` 并停止，需先 OCR；本包不内置 OCR。
2. **公式是图片 / 多栏复杂排版**：章节切分可能偏粗，中间产物需人工核对；
   公式只有编号被索引，符号含义不在模型内。
3. **图注不规范的论文**：抽不到图注时退到章节/页码定位，并在 `warnings` 明示；
   此时"引用了不存在的图"仍能拦住，但"图注是否被改写"无从判断。
4. **示意图判定靠图注词表**：图注不写"示意"、也无线索的图会判 `unknown`，
   此时示意图守卫**不生效**（宁可不判也不误判），需人工确认。
5. **数值溯源是字符串级**：论文用"二十三点四"这类中文数字时匹配不到，会判"无出处"。
6. **几何重放渲染**（无任何 Office 渲染器时）只复现文字换行与字体嵌入，
   **不复现主题渲染**；像素级版面必须用真实渲染器的那一份 PDF 核对。
7. **模板占位符不足**（模板没有正文占位符时）本包用自定义文本框排布，
   仍然保留主题与版式名单，但**不声称"填满了模板的占位符"**。
8. `layout_fingerprint` 对**同一参数同一输入**稳定；换正文号/模板/页数会变，
   这是设计而不是缺陷（见 `build_parameters.json`）。
9. **起始稿件模式**只填现有占位符/在正文下方补图表：若起始稿件没有图片/表格占位符，
   图表不会覆盖原有装饰元素；已有文字若不在占位符里也不会被自动改写。
10. **workorder** 只执行可判定的文字覆盖（标题/副标题/备注/页脚）与已匹配的页数声明；
    语义模糊、需要重排或没有执行器的条目会如实归为 `needs_human` 并列入 `exceptions`。
11. **plan_assist** 生成的是可过闸门的确定性骨架（claim/bullets 多取自原文句子），
    不是最终叙事；仍需模型按 `assist_report.json` 的 `next_steps` 改写。
