---
name: paper-to-deck-evidence
description: 把一篇论文（PDF 或文本）重写成页级可讲的学术演示，并为每一页的每条要点建立可回溯的证据映射：图/表/公式/章节编号必须真实存在、页面上的每个数字与单位必须回到原文引用、示意图不会被当成实验数据、讲解备注不重复页面文字、导出 PDF 后字体确实嵌入、他人可按记录复跑出同一版式。当任务要求"论文转 PPT""学术汇报""按论文做幻灯片并保留证据来源""页级引用核对""讲稿与页面分离"时使用。
---

# 论文明线 → 页级主张 → 可回溯证据的学术演示

**一句话：论文是连续的叙述，PPT 是页级的主张；转换不是切段落，而是重排主线，
并让每一页的每条要点都能指回论文里的某个图、表、章节或原句。**

本 Skill 只对"论文内容如何变成可讲、可核验、可编辑的学术 PPT"负责。
它**不生成**论文结论、**不做**科研绘图美化、**不做**学术写作润色。

| 六类要素 | 本 Skill 的落点 |
|---|---|
| 主线提取 | `spine`（问题 / 做法 / 证据 / 结论 / 限制）+ `role` 页序闸门 |
| 页结构与分层 | 一页一主张、要点 ≤56 加权字符（软限，只警告）、≤5 条、`support_level` 标主承重 |
| 图表引用与证据保留 | `evidence_map.json` 每条带 `{kind, label, page, caption, quote}` |
| 讲解逻辑与备注 | `notes` 与页面文字的重叠率实测（阈值 0.45），备注数字也要回原文 |
| 模板约束与版面适配 | 模板主题/版式保留实测；按真实字体度量定字号，**禁自动缩放** |
| 导出渲染与可编辑性 | PDF 导出 + 字体嵌入实测 + 可编辑 pptx + 复跑指纹 |

---

## Workflow

设 `SKILL` 为本文件所在目录，`W=/app/work`，`O=/app/output`。
**先跑 0 确认环境能跑，再进入 1。**

### 0. 零配置自检（先跑这条）

```bash
python "$SKILL/tests/selftest.py"          # 现场造样例，跑完整链 + 负向注入
python "$SKILL/tests/selftest.py" --keep   # 保留现场目录便于逐文件核对
```

全绿返回 0（当前 102 条）。它会自己合成一篇中文论文 PDF、一个带自定义主题色的模板、
一份 `case.json`，**包内不含任何二进制文件**。命令一律加 `PYTHONDONTWRITEBYTECODE=1`，
包目录里出现 `__pycache__` 会让平台预检失败。

### 1. 读现场（不要凭字段名猜）

| 路径（按序探测） | 是什么 | 读不到怎么办 |
|---|---|---|
| `/input/case.json` | `case_id` / `output_contract` / 页数 / 受众 / 模板与起始稿件名 / workorder | 记"没找到"，不再声称契约与页数已核 |
| `/input/task.md` | 任务说明 | 记下找过哪些位置 |
| 案例给的论文 PDF | **唯一内容来源** | `pdf_no_text_layer`（扫描件）→ 先 OCR，**绝不编造正文** |
| 模板 pptx / 起始稿件 | 主题、版式、占位符 | 无模板 → 内置 16:9 + `exceptions` 写明，**不自称套用** |

模板与起始稿件**不要求命令行显式传**：`run_all.py` / `build_deck.py` 会按
`--template` → `plan.deck.template` → `case.json` 的 `template/template_path` →
案例目录 `template.pptx` → `/input/target-template.pptx` 依次找模板（`--starting-deck`
同理，见 §6）；`build.json` 记 `template_used` / `template_source`，找不到或打不开就
如实记 `template_missing` / `template_open`，不假装套用。

### 2. 抽取论文面 → `$W/paper_model.json`

```bash
python "$SKILL/scripts/paper_extract.py" "$PAPER" --out "$W/paper_model.json"
```

得到章节、图/表/公式编号与图注、句子、数字、**表格逐行单元格**，
每张图的类型判定（`data` / `schematic`），以及**从 PDF 本体裁出来的那张图**：
`figures[].image`（文件名）、`clip`（页面上的裁切框，pt）、`width_px / height_px`、
`crop_status`（`cropped` / `no_graphic_region` / `caption_bbox_missing`）。
裁图走"矢量簇 + 图注邻接"：`page.get_drawings()` 的图形块按邻近合并成簇，
取与图注水平重叠、距离最近的那一簇渲染成 PNG —— 期刊 PDF 的矢量图也能出图。
裁不到就如实标 `crop_status`，由构建器在页面上写「图未提供」，**不拿别的图顶替**。
`--no-crop` 可关掉裁图只索引图注；`--figdir` 指定落盘目录（默认 `<out>/figures`）。

**这一步不再依赖"现场是否给了图片文件"**：只给一篇 PDF 也能出图页。
若现场另外给了导出好的图（`fig1.png` 这类），构建器的 `--figure-dir` 优先。

**先读一遍这份 JSON 再写计划**：章节 id（`S3`）和图号是后面所有定位的依据，
照抄示例里的编号一定会错位。PDF 的表格常把一行折成两行，脚本会把折行接回；
`图1` 若是示意图，`warnings` 里会有明示。

### 3. 写计划 → `$W/deck_plan.json`（唯一需要判断的一步）

读 `references/mainline-rules.md` 的判据：**先找论文自己的贡献句**（摘要末句 / 引言
贡献列表 / 结论首句），再排四拍。字段与闸门见 `references/plan-schema.md`。

不想从白纸开始：`python "$SKILL/scripts/plan_assist.py" "$W/paper_model.json" --case /input/case.json --out "$W/deck_plan.json"`
会从真实句子与图注生成一版确定性骨架（引文逐字落地、角色顺序与页数照 case），
再由模型按脚本报告里的 `next_steps` 改写 claim / bullets / notes。

铁律：
- 一页一个主张，标题是**主张句**不是标签（`性能表征` ✗ / `钝化不改变体相结构` ✓）；
- 要点是短语 + 出处，**每条都要有 `evidence`**，没出处的要点不上页；
- 页数上限是硬约束，不够就压每拍厚度，别砍"限制"那一拍；
- 备注写给讲的人：过渡、强调点、被追问时的补充证据——**不是把页面文字再说一遍**；`plan_assist` 生成的每页备注都带本页真实 locator 与页码，计划漏写备注时 `build_deck` 也会用该页的真实 locator + 页码补兜底备注（`build.json.per_slide[].notes_source=fallback_locator_page`）。

### 4. 计划闸门（不构建也要先跑）

```bash
python "$SKILL/scripts/validate_plan.py" "$W/deck_plan.json" \
    --paper-model "$W/paper_model.json" --case /input/case.json \
    --json "$W/plan_check.json"
```

`status=fail` 时单独跑会返回非零，建议改计划再继续；这一步会在计划层就拦下
"引用了不存在的图"。注意 `run_all.py` 默认**不因计划闸门失败而停**（见 §5），
会把违规逐条记账后照样构建并降级 `partial`。

### 5. 证据闸门 + 页级映射 → `$O/evidence_map.json`

```bash
python "$SKILL/scripts/evidence_check.py" "$W/deck_plan.json" \
    --paper-model "$W/paper_model.json" --out "$O/evidence_map.json" \
    --json "$O/evidence_report.json"
```

五道 hard 闸门：编号存在性、引文落地、数值溯源、单位一致、示意图不当数据。
口径与改法见 `references/evidence-rules.md`。

**闸门红不等于交白卷**：`run_all.py` 默认在计划/证据闸门见红时**照样构建**，把每一条
违规写进 `exceptions` 与 `compliance_checks`。状态口径是：

- 只有 **hard 失败**或**主产物缺失**才把 `result.json` 降为 `partial`（例如缺 PDF、渲染
  退化为 `degraded_model_render`、图/表没嵌上、起始稿件页数对不上、workorder 被拒/不可读）；
- **soft 失败不降档**：超 56 加权字符的要点、备注里存疑的数字、过宽表格截行等只进
  `compliance_checks`（`severity=soft`）与 `exceptions`，`status` 仍为 `ok`；
- 只有"论文读不出来"这类**根断了**的情况才停（`status=failed`）。

要旧的"闸门见红就停"语义（评测台做负向注入时才需要）加 `--stop-on-gate-failure`。
`--skip-render` 只用于调试：没有 PDF 会被 `render:pdf_exported` 正确降为 `partial`。

### 5b. 覆盖闸门：要求 → 页 → 证据

```bash
python "$SKILL/scripts/coverage_gate.py" --plan "$W/deck_plan.json" \
    --evidence-map "$O/evidence_map.json" [--workorder "$W/workorder_report.json"] \
    --out "$O/coverage_report.json"
```

只读 plan / workorder_report / evidence_map：把 plan 里的 `requirements` / `must_cover` /
`checklist`、工单条目、`spine` 主线点与必需角色**逐条**判成
`requirement → slide/page → evidence → pass/fail/unknown`，写进 `coverage_report.json`。
**硬缺口返回 1**（`status=fail`、`hard_gaps` 点名），**soft 缺口只记 `warn`、返回 0**，
不降档（工单 `refused_by_policy`/`unreadable`/`failed` 记 hard；`needs_human`/`planned`/
`executable` 如实记 soft，与 `result.json` 的降档口径一致）。
**evidence_map 缺失/不可读或工单报告不可读 → `unknown` / `soft`**：对应 requirement 的
`status=unknown`、`severity=soft`、`verification=not_verified`（**绝不记 pass**），列入
`not_verified_gaps`，`status=warn`、rc=0；根层 `verification_note="覆盖未核（soft）"`。
`run_all.py` 在证据闸门之后自动调用它：hard gap 让 pipeline 降 `partial` 并记
`coverage_gate`；未核记 `coverage_gate_unverified`（soft，不降档）；`result.json` 根层
`coverage_report` 同样如实写 `verification=not_verified` 与 `uncertainty`。soft gap 只记
`coverage_gate_soft`。要旧的"见红就停"语义同样加 `--stop-on-gate-failure`。

### 6. 构建 + 体检 + 导出 + 结果

```bash
python "$SKILL/scripts/build_deck.py" "$W/deck_plan.json" --out "$O/presentation.pptx" \
    --paper-model "$W/paper_model.json" --template "$TEMPLATE" \
    --figure-dir "$INPUT/figures" \
    --max-body 24 --json "$W/build.json"
# `--template` 可省：自动按 plan.deck.template → case.json → 案例目录 → /input/target-template.pptx 找
# 若现场给了起始稿件：加 --starting-deck <deck.pptx>（或在 case/plan 里写 starting_deck）
# 若现场给了工单：加 --workorder-report <work/workorder_report.json>（见下）

python "$SKILL/scripts/check_deck.py" "$O/presentation.pptx" --plan "$W/deck_plan.json" \
    --evidence-map "$O/evidence_map.json" --json "$O/check.json"

python "$SKILL/scripts/render_deck.py" "$O/presentation.pptx" --out "$O/preview" \
    --pdf "$O/presentation.pdf" --json "$O/render.json"

python "$SKILL/scripts/record_rerun.py" --mode record --out "$O/rerun.json" --deck "$O/presentation.pptx" \
    --case-id "$CASE_ID" --input paper="$PAPER" --input plan="$W/deck_plan.json" \
    --output deck="$O/presentation.pptx" --output pdf="$O/presentation.pdf"

python "$SKILL/scripts/make_result.py" --case-id "$CASE_ID" --case /input/case.json \
    --plan "$W/deck_plan.json" --paper-model "$W/paper_model.json" \
    --evidence-map "$O/evidence_map.json" --evidence-report "$O/evidence_report.json" \
    --plan-check "$W/plan_check.json" --deck "$O/presentation.pptx" \
    --check "$O/check.json" --render "$O/render.json" --build "$W/build.json" \
    --rerun "$O/rerun.json" --out "$O/result.json"
```

`--figure-dir` 是可选的：现场另外给了导出好的图就用它（**优先**），没有就用
`paper_extract.py` 从 PDF 本体裁出来的那张（`figures[].image`）。
**只要这一页挂着能贴出来的图/表，构建器就走 `figure` 版式**：整页大图 + 图注 +
页脚 `来源：图 2 · p.4`，要点退到右侧栏目；没有可贴的图才回到"要点 + 右栏证据卡"。
一张图都贴不上时，`result.json` 会记一条 `deck:figure_embedded` 的 exception 并降级
`partial` —— 页面上写着「图未提供」，JSON 里也必须承认。

**可选：起始稿件（in-place）**。给了起始稿件就**不新建页面**，而是打开它、把计划逐页
填进现有占位符（标题 / 正文 / 图片 / 表格），不改页数、不改版式名；`build.json` 的
`starting_deck` 记 `used / pages / plan_pages / mode / unmatched_plan_slides / edited`
（每页 before/after）。页数不等是 hard（`deck:starting_deck_page_mismatch` → `partial`），
打不开则回退普通构建并记 `starting_deck_open`，**绝不静默丢页**。起始稿件发现顺序：
`--starting-deck` → `plan.deck.starting_deck` → `case.json` 的 `starting_deck` →
案例目录 `starting-deck.pptx` → `/input/starting-deck.pptx`。

**可选：工单（workorder）**。`workorder_run.py` 会把工单里的每条要求分类成
`executable / planned / needs_human / refused_by_policy / unreadable / not_applicable`
并逐条给出依据（`workorder_report.json`）；可执行的文字覆盖（标题/备注/副标题/页脚）
在计划闸门**之前**写入 `$W/deck_plan.effective.json` 的有效副本（原计划文件不动），
再照常过两道闸门与构建，报告里记 before/after。`refused_by_policy` / `unreadable` 是 hard（`workorder:items_resolved`
→ `partial`）；其余未执行项逐条进 `exceptions`，**不静默丢项**。工单来源：
`--workorder` → `case.json` 的 `workorder/slide_workorder/...`（可为路径或内联对象）→
案例目录 `artifacts/slide-workorder.json` → `/input/artifacts/slide-workorder.json`。

上面六步可以一条命令跑完（`--template` 可省；`--starting-deck` / `--workorder` 也是可选的）：

```bash
python "$SKILL/scripts/run_all.py" --plan "$W/deck_plan.json" --paper "$PAPER" \
    --case /input/case.json --template "$TEMPLATE" \
    --work "$W" --out "$O" --json "$W/pipeline.json"
```

`run_all.py` **默认不会因为计划/证据/覆盖闸门失败而停下**：它照样构建，把违规逐条写进
`exceptions` 与 `compliance_checks`，让 `result.json` 如实降级 `partial`（见 §5）；
覆盖闸门的 hard gap 会让 pipeline 记 `coverage_gate` 并降 `partial`，soft gap 只记
`coverage_gate_soft`、不降档；未核（缺 evidence_map/工单报告不可读）只记
`coverage_gate_unverified`、不降档，且 `result.json` 根层 `coverage_report` 写
`verification=not_verified` 与 `uncertainty="覆盖未核（soft）…"`。只有加
`--stop-on-gate-failure` 才恢复旧的"见红就停"语义。
渲染器缺失时降级并如实说明（`degraded_model_render` → `partial`）。

---

## Validation

每条都真跑得起来；不过怎么办写在最后。

| # | 查什么 | 怎么查 | 不过怎么办 |
|---|---|---|---|
| 1 | **编号真的存在** | `evidence_check.py` 的 `citation_exists`；自检里有 `neg_citation` 注入（页面写"图 9"） | 报错点名 `slide` + 编号 + 论文实际编号清单；改计划，别改闸门 |
| 2 | **页面数字回到原文** | 同脚本 `number_provenance`：数字必须在本页某条引用里，或在本页引用的表的单元格里（自检 `neg_number` 注入 31.7%） | 回到原文取真实数字；数字没有出处就删掉这句话 |
| 3 | **单位没被改写** | `unit_integrity`：引文侧取数字后紧跟的单位令牌；表格侧**按列**取表头单位（自检 `neg_unit` 注入 `A`） | 照抄原文单位；`纳米` 与 `nm` 视为同一单位，但 `A` 与 `V` 不是 |
| 4 | **示意图没被当数据** | `schematic_not_shown_as_data`：带数字的要点若挂在 `schematic` 图上即失败（自检 `neg_schem`） | 换用真正的数据图/表；示意图只能挂在无数值的要点上 |
| 5 | **溢出被检出，不被缩放** | `check_deck.py` 用**真实字体度量**算文本框所需高度对比框高；且构建禁用 auto-fit（自检 `neg_overflow`：12 条超长要点 → `overflowing_boxes ≥ 1`） | 先减要点、再改短语、最后降层级；到 14pt 下限仍溢出就**如实报溢出** |
| 6 | **备注不重复页面文字** | `check_deck.py` 从**保存后的 pptx** 里量备注与页面文字的字形二元组重叠率，阈值 0.45（自检 `neg_notes`） | 重写成过渡/语气/追问补充；备注里提到的数字也要能在论文里找到 |
| 7 | **模板没被覆盖** | `check_deck.py --template`：主题 12 色槽 + 字体方案语义哈希与模板一致、模板版式名单仍在 | 不一致就报"未套用模板"，**不声称合规**；无模板时该项为 `not_applicable` |
| 8 | **字体确实嵌入** | `render_deck.py` 在导出的 PDF 上逐个字体 `extract_font` 看有没有字体程序（自检断言 `font_embedding_ok`） | 有未嵌入字体就报 `fonts_not_embedded` 并让 `result.json` 降级；别只说"导出成功" |
| 9 | **可复跑** | `record_rerun.py --mode verify --record rerun.json --deck <新册>` 比 `layout_fingerprint` | 不一致就核对 `build_parameters.json`（pptx 字节不可复现，版式可复现） |
| 10 | **契约字段不空** | `make_result.py` 的 `contract_report`：`contract_fields_missing` / `hollow` / `unmapped` | 任一非空 → `status=partial` 并写进 `exceptions` |
| 11 | **软失败只记账不降档** | `make_result.py`：soft fail 进 `compliance_checks`（`severity=soft`）与 `exceptions`，`status` 仍 `ok`（自检：长要点、截行表格）；缺 PDF / 降级渲染则 hard → `partial` | 先修 soft；修不完也如实列出，别把 soft 写成 hard 或硬报 `partial` |
| 12 | **起始稿件就地编辑** | `build_deck.py --starting-deck`：自检断言页数、版式名、标题、图表都保留；页数不等 → `deck:starting_deck_page_mismatch` | 页数不等如实 `partial` 并列出 `unmatched_plan_slides`；打不开记 `starting_deck_open` 回退普通构建 |
| 13 | **workorder 不静默丢项** | `workorder_run.py` → `build_deck.py --workorder-report` → `make_result.py --workorder-report`；自检覆盖 executable 应用与 refused 拒绝 | refused/unreadable 是 hard → `partial`；其余未执行项逐条进 `exceptions`，执行项有 before/after |
| 14 | **每条要求都有落点** | `coverage_gate.py`：只读 plan / workorder_report / evidence_map，逐条给 `requirement → slide/page → evidence → pass/fail/unknown`（自检 `R_EFF` pass、`R_MISSING` hard gap rc=1、soft gap 不降档、缺 map/工单不可读时逐条 unknown/not_verified） | 硬缺口改计划补页/补证据，或把该条如实改成 `severity=soft`；软缺口只记 `warn`，不写成 `fail`；未核不得当作 pass |

---

## Failure modes

| 症状 | 动作 |
|---|---|
| `pdf_no_text_layer`（扫描件） | 先 OCR 再抽取；**绝不凭领域标签补造正文** |
| `pdf_encrypted` / PDF 打不开 | 记明并停止；不要用摘要/网页版当"原文" |
| 抽不到图注 | `warnings` 会给 `no_figure_or_table_caption_found`：证据退到章节/页码，并在报告里说明 |
| 表格行是空的 | PDF 常把宽表折行；确认 `paper_extract.py` 已把折行接回，仍空则**不要**用表内数字 |
| 计划页数与案例冲突 | 压每拍厚度，保四拍；不要删"限制" |
| 计划/证据闸门 fail | **照常构建 + 降级 partial + 逐条记账**；能改就改，改不完也要交 |
| 需求没有落点（覆盖硬缺口） | `coverage_report.json` 的 `hard_gaps` 点名；补页/补证据，或确认它本就不属于本册后标 `severity=soft`（只 warn，不降档） |
| 版面溢出 | 减要点 → 改短语 → 降层级 → 降字号到 14pt 下限；仍溢出如实报，**不静默截断、不靠 auto-fit** |
| 模板损坏/打不开 | 走内置 16:9 + `exceptions` 写明；**不假装套了模板** |
| 模板里没有同名版式 | 用最接近的版式并报 `layout_match=fallback`，写明替代关系 |
| 起始稿件页数与计划不等 | 只填现有页，`starting_deck.unmatched_plan_slides` 列出被落下/多余的页，`deck:starting_deck_page_mismatch` 降 `partial`；**不悄悄加页也不悄悄删页** |
| 起始稿件打不开 | 记 `starting_deck_open`，回退普通构建（`starting_deck_used=false`）；不假装就地编辑过 |
| workorder 有 refused / unreadable | 不执行，`workorder:items_resolved` hard → `partial`，逐条点名；其余 needs_human 也进 `exceptions`，不静默丢 |
| 只有 soft 失败（超长要点/备注数字/表格截行） | `status` 保持 `ok`，soft 项在 `compliance_checks` 与 `exceptions` 里可查 |
| 字体缺失 | 回退 Arial/SimHei 并记 `found: missing`；此时溢出判定降为 `estimate_no_font`（**未核，不是通过**） |
| 无 LibreOffice | 依次试 WPS COM / PowerPoint COM；都不行则几何重放，标 `degraded_model_render`，写明"不是 Office 导出" |
| 现场没给图片文件 | 先用 `paper_extract.py` 从 PDF 本体裁；仍裁不到才标「图未提供」+ 记 exception；**不伪造图** |
| 复跑版式不一致 | 对照 `build_parameters.json`（正文号、模板、页数）；这些变了版式就该变 |

---

## 输出物

```
$O/presentation.pptx     可编辑演示（文字/备注/形状都能逐页改）
$O/presentation.pdf      导出件（真实渲染器；无则为几何重放的降级件，已标注）
$O/preview/slide-NN.png  逐页位图
$O/evidence_map.json     页级证据映射（本题的核心交付物）
$O/evidence_report.json  五道证据闸门的判定与违规点名
$O/coverage_report.json  覆盖闸门：每条 requirement 的 slide / evidence / pass-fail-unknown
$O/check.json            版面体检（溢出/字号/备注重叠/定位可见性）
$O/render.json           渲染记录 + 字体嵌入实测
$O/rerun.json            命令序列 + 输入哈希 + layout_fingerprint
$O/result.json           合同字段在根层 + compliance_checks + exceptions + change_log
$W/build_parameters.json 构建参数（模板、正文号、页数；复跑核对的依据）
$W/workorder_report.json 可选：工单分类、执行 before/after、未执行项
```
`build.json` 还记录 `template_used / template_source`、`starting_deck_used` 与
`starting_deck` 的逐页处置；`result.json` 的 `change_log` 给出 plan→build 的模板、
逐页映射与例外。

**包内没有任何二进制文件**：样例论文是 `.txt`，模板与 PDF 都在自检里现场合成。
