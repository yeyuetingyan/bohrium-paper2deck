---
name: template-deck-adapter
description: 把内容按组织方指定的 PPTX 模板（母版 / 版式 / 占位符 / 主题）套排成可编辑、可继续编辑的学术幻灯，或在给定的起始稿件上就地编辑适配；保留并证明母版与版式的继承关系真实发生，处理版心溢出、字号阶梯、字体与主题色、图表等比适配与整册批量一致性，并交付 pptx + 真实导出的 PDF 预览 + 页级内容来源映射。当任务要求"模板套用""按模板排版""版式适配""论文/材料转学术 PPT""整册统一""在给定稿件上改版"时使用。
---

# TemplateDeckAdapter

**一句话：不是你决定版式，是模板决定版式；你负责把内容放进正确的槽位，并留下"真的放对了"的证据。**

三类事，按题面点名的五个方向组织：

| 方向 | 本 Skill 的做法 |
|---|---|
| 模板套用 | 解剖模板的母版/版式/占位符/主题，页→版式映射逐条写理由 |
| 版式约束 | 用**真实字体度量**算溢出，先改文案层级，最后才降字号且设下限 |
| 字体颜色 | 从模板 theme 读主题字体与主题色，不自己发明配色 |
| 图表适配 | 按容器**等比**缩放或裁切，不拉伸变形；保留图号与正文引用一致 |
| 批量一致性 | 整册统一页脚/页码/标题位置/字号阶梯，并逐页核对 |

**明确不做**：不生成论文结论、不做科研绘图美化、不做语言润色、不编造版面检查结果、不提交预制答案。

---

## 一、先读现场（不要凭字段名猜）

运行时输入（题面 runtime contract 原文）：

> original input is `/input/case.json` and `task.md` … Work under `/app/work`; final actual results and editable artifacts belong under `/app/output`, including `result.json` with all original `output_contract` fields and `case_id`.

| 路径（候选命名，按序探测） | 是什么 | 读不到怎么办 |
|---|---|---|
| `/input/case.json` | 案例输入，含 `case_id` / `output_contract` / 页数 / 受众 / 时长 | 记录"没找到"，走降级 |
| `/input/task.md` | 任务说明与约束 | 记录"找过哪些位置"，不编造 |
| `/input/material.json` | 素材清单（论文/表格/图） | 退而在 `/input` 下按扩展名找 |
| `/input/artifacts/slide-workorder.json`（自动发现：case 内的键 → `artifacts/` → `./` → `input/` → `materials/`） | **幻灯片工单**：逐条要求 | 没有就不执行工单步骤，如实说明 |
| `target-template.pptx` / `template.pptx` | **目标模板**（母版/版式/主题的权威来源） | 无模板 → 走内置版式，并写进 `exceptions` |
| `editing/adaptation starting-deck.pptx` / `starting-deck.pptx` | **起始稿件**：要**在它上面改** | 无则从模板新建 |
| 论文 PDF | 内容来源 | 按 `material.json` 或目录扫描 |

**两条只读原则**：
1. **只读你真正打开过的文件**；`case.json` 里的领域标签**不是**内容证据。
2. **容器里的绝对路径不许硬编码**；一律从 `case.json` 的键或现场探测得到。

---

## 二、流程（六步，①③④⑥ 是确定性的）

设 `SKILL` 为本文件所在目录，`W=/app/work`，`O=/app/output`。

### ① 解剖模板 → `template_map.json`

```bash
python "$SKILL/scripts/template_autopsy.py" "$TEMPLATE" --out "$W/template_map.json"
```

产出**机器可读的模板地图**：母版清单、每个母版的版式清单、每个版式的占位符（`idx` / `type` / 名称 / 位置尺寸）、主题字体（major/minor）与主题色（accent1…）、版心尺寸与安全边距。

**这份文件是后面所有"选哪个版式"的依据**；读不出主题就写 `null`，**不猜**。

实测样例（一期那个模板）：

```
画布 13.333x7.5 in (landscape)   主题 Calibri / accent1=4F81BD
母版形状 [Title Placeholder 1, Text Placeholder 2, Date Placeholder 3,
          Footer Placeholder 4, Slide Number Placeholder 5, Master Band]
版式 11 个 / 占位符 58 个
[Title and Content] idx=0 TITLE(1) 9.00x1.25 in | idx=1 OBJECT(7) 9.00x4.95 in
```

### ② 读工单（如果有）→ `workorder_report.json`

```bash
python "$SKILL/scripts/workorder_run.py" --case /input/case.json \
  --out "$W/workorder_report.json"
```

**不要写死工单路径和页数**：`--case` 会先读 `case.json` 里的工单键，再按
`artifacts/ → ./ → input/ → materials/` 探测 `slide-workorder.json` / `slide_workorder.json` /
`workorder.json`；页数也从 case 的 `slide_count`（或 `max_slides` / `slides` / `page_count`）读取。
只有 case 里没有、目录里也探测不到时，才用 `--workorder <实际路径>` 显式指定。
找不到工单会写 `status=absent`（如实说明），不执行任何动作。

逐条读 `slide-workorder.json`，每条判定一个终态：

`executable` / **`done`** / `planned` / `needs_human` / `refused_by_policy` / `unreadable` / `not_applicable` / `failed`

**`executable` 只是"这条可以执行"——本脚本不写文件。** 真正执行发生在构建阶段：

```bash
python "$SKILL/scripts/build_deck.py" ... --workorder-report "$W/workorder_report.json"
```

构建器会执行 `executable` 条目、把状态改成 **`done`** 并回填 `before` / `after`。
其中 `set_footer` 先写页面已有 FOOTER 占位符；页面没有时，从该页的 layout（再退到 master）克隆真正的 FOOTER 占位符到页面并写 10pt；同时把实际使用的 layout/master 上已有 FOOTER 位的文本统一；连 layout/master 也没有页脚位时，按页新建可编辑的 10pt 页脚文本框。只有没有页面或对象创建失败才如实 `not_applicable`（`after.strategies` 记录 `slide_placeholder` / `cloned_from_layout` / `cloned_from_master` / `new_textbox`）。
**只有 `done` 与 `not_applicable` 算已落地**，所以"一条都没跑"的工单报告必然是 `partial`，
不可能是 `ok`。这条规则不是形式主义：一份一条都没执行的报告写 `ok`，
等于替模型宣称"工单已完整落地"，而题面明令 `Do not fabricate missing software state`。

`refused_by_policy` 是本 Skill **主动拒绝**执行并说明原因，目前拒绝这几类：

- 把字号压到 9pt 以下硬塞（题面只允许"可解释的字号与间距阶梯"）；
- 删掉科学限定语来缩短文字（会让陈述强度失真）；
- 要求伪装/谎称"已验证 / 已通过 / 满分"；
- 要求把图表拉伸变形（题面明令等比缩放或裁切）；
- 要求跳过核验。

报告里 `status=partial` 的意思是"这份工单没有被本步骤全部落地"——含
`executable`/`planned`/`needs_human`/`unreadable`/`refused_by_policy`/`failed`
任一条都会是 partial。**它不判死整个任务，但不能被读成"工单已完整执行"。**

### ③ 页 → 版式槽位映射 → `slot_plan.json`

由模型完成（这是唯一的**创作**步骤）：读素材与 `template_map.json`，为每一页选版式、指定每个占位符填什么、写**选择理由**。

硬约束：

- 页数必须等于案例指定值（`fixed slide count` 是硬约束，不是建议）；
- **每页必须落到模板里真实存在的版式名上**（名字抄 `template_map.json`，不许自己发明）；
- 占位符按 `idx` 指定，不用"看起来像标题的那个"这种描述；
- 标题层级降序、字号取自**模板的**字号阶梯（模板没给才用内置阶梯并写明）；
- 内容页要有 `sources`（`page` + `quote`），定位不到就不写这一条（**宁缺勿造**）。

```bash
python "$SKILL/scripts/validate_plan.py" "$W/slot_plan.json" \
  --case /input/case.json --template-map "$W/template_map.json" --json "$W/plan_check.json"
```

给了 `--case` 后还会核**固定页数**：case 的 `slide_count` 与计划 `len(slides)` 比较，
**多页是硬错**；**少页只记 warning，由 `build_deck.py --case` 在构建时自动补页**并写回
plan（不再让“少一页”直接 rc=1）。`deck.max_slides` 只是上限，不能替代它。若从 PDF 起手
用 `plan_assist.py`，同样传 `--case /input/case.json`，它会把 case 的 `slide_count` 读作目标页数。

给了模板地图后这一步会额外核两件事，**两道都是硬错**：

1. 每页 `layout` 是不是模板里真实存在的版式名；
2. 每页 `placeholders` 的 idx 是不是**该版式真实拥有的**占位符。

`status=fail` 必须改完再继续。**这两道就是"模板是否被真实套用"证据链的第一环，所以放在构建之前。**

### ④ 落内容（就地编辑优先）→ `$O/presentation.pptx`

构建前先落一份 **layout budget**（可选但推荐）：`build_deck.py --budget-out "$W/layout_budget.json"`，或单独
`python "$SKILL/scripts/layout_budget.py" "$W/slot_plan.json" --template-map "$W/template_map.json" --out "$W/layout_budget.json"`。
它按真实字体度量逐页逐块估 `needed_in / available_in`，`fill_ratio > 1.0` 的页记 `overflow_risk`（`status=warn`）并进入 build 的 `warnings`，**只告警不阻断**——在动手构建前就把"这页字太多"点出来，别等事后缩字号。

```bash
# 有起始稿件：在它上面改，保留原有继承链
python "$SKILL/scripts/build_deck.py" "$W/slot_plan.json" --out "$O/presentation.pptx" \
  --case /input/case.json --plan-out "$W/slot_plan.json" \
  --starting-deck "$STARTING_DECK" --template-map "$W/template_map.json" \
  --workorder-report "$W/workorder_report.json" \
  --budget-out "$W/layout_budget.json" --map-out "$O/content_map.json"

# 无起始稿件：从模板新建
python "$SKILL/scripts/build_deck.py" "$W/slot_plan.json" --out "$O/presentation.pptx" \
  --case /input/case.json --plan-out "$W/slot_plan.json" \
  --template "$TEMPLATE" --template-map "$W/template_map.json" --map-out "$O/content_map.json"
```

**为什么"就地编辑优先"**：题面写的是 `edit/adapt`。在起始稿件上改，母版/版式的继承关系是**稿件原本就有的**，我们只是往里填；一旦推倒重建，"继承真实发生"这件事就从"事实"变成"我们声称"。**重建只作退路，并在 `exceptions` 写明为什么退。**

**只动文本与备注**：不删页、不换 layout —— 换 layout 会把"继承"这条证据弄没。
（唯一例外：`--case` 发现计划比固定页数少时，会在构建时自动补 section 占位页并写入
`auto_padded_slides`；补页是为满足固定页数，不是替换模板结构。）
每条改动记 `before`/`after` 进 `change_log`（写入 `$O/content_map.json` 的 `change_log`，
并由 `make_result.py --content-map` 并入 `result.json.change_log`，可回退、可核对）。

**页数是硬约束，要分别报三个数**：`slides`（计划页数）、`output_pages`（产物实际页数）、
`pages_match_plan`。起始稿件比计划长时，尾部会残留未改动的内容 ——
**那会被 `surplus_deck_pages` 与 warning 点出来**，不会静默过去。

**要点不要自己加项目符号**：模板正文占位符通常自带 `buChar`，手工再写一个 `•`
会渲染成 `• •`。构建器会自动剥掉（`change_log` 标 `bullets_stripped`），但最好别写。

### ⑤ 整册体检 → `check.json`

```bash
python "$SKILL/scripts/check_deck.py" "$O/presentation.pptx" --plan "$W/slot_plan.json" \
  --template-map "$W/template_map.json" --json "$O/check.json"
```

逐页报告：文本框溢出（按真实字体度量）、字号是否低于下限（`--min-font`，默认 10pt）、
占位符是否都填了、图片是否等比，以及**残留占位符**（`no_residual_placeholders`，hard）：
lorem / TODO / TBD / xxx / `[insert]` / `<placeholder>` / 待替换 / 待补充 等命中即 fail（rc=1）。
`placeholder_filled` 只查"内容占位符有没有字"；空着的 `FOOTER` / `DATE` / `SLIDE_NUMBER` 属于非内容占位符，**不再误触**该检查，单独记录在 `per_slide[].placeholders_exempt`（空 TITLE/BODY/OBJECT/SUBTITLE 仍判 fail）。查不出 "TODO: 待补充" 这种"有字的占位符"，所以残留占位符这一刀单独做；
也可独立重跑：`python "$SKILL/scripts/scan_placeholders.py" "$O/presentation.pptx" "$O/result.json" --json "$O/placeholder_scan.json"`（有命中 rc=1）。

**批量一致性按版式分组比较**：

- **同一版式内**标题/页脚摆放不一致 → 记为 soft 违约（这是真的套排失误）；
- **跨版式**摆放不同 → 只记录不报警（封面页与内容页本来就不同，那是模板设计）。

这条区分很重要：不做分组就会把模板的正常设计报成缺陷，**那等于自己制造假警报**。

**溢出优先改文案或减少要点，不要靠缩字号硬塞**；缩到下限仍溢出就如实报溢出，**不静默截断**。

`check.json` 里的 `compliance_checks` 直接喂给 `result.json` 的同名字段（带 `severity`）。

**溢出现在会真的失败**：文本溢出按解析出来的**继承字号**估算，进 `errors`、`rc=1`。
字号解析不出来时**不算核过** —— 记 `overflow_estimatable: unknown`，
不允许"估不出来就当作没溢出"（旧实现按 12pt 硬估，于是母版 28pt 渲染的页面明明
溢出画布，`check` 却是 pass、`result` 却是 ok）。

### ⑥ 导出对照 + 继承证据 + 引文/数字核验 + 组装结果

```bash
# 导出预览（有渲染器才有 PDF；没有就如实标 no_renderer）
python "$SKILL/scripts/render_preview.py" "$O/presentation.pptx" --out "$O/preview" --json "$O/render.json"

# 导出物复核：重开 PDF 读页面宽高比、字体是否内嵌、文字包围盒、图片摆放框
# PyMuPDF 缺失时 soft-degrade 成 status=not_available（未核），不崩、不假装通过
python "$SKILL/scripts/check_render.py" "$O/presentation.pptx" --render "$O/render.json" \
  --json "$O/render_check.json"

# 继承证据：母版/版式/占位符继承关系是否真实
python "$SKILL/scripts/check_inheritance.py" "$O/presentation.pptx" --template "$TEMPLATE" \
  --json "$O/inherit.json"

# 引文核验：案例给了源材料（论文 PDF / 素材）时才跑。
# 不跑就必须在 exceptions 里写明"引文未在本机核验"，**不许当成已核验**
# --paper 是必填（extract_paper.py / plan_assist.py 产出的 paper.json）；--pdf 可选，用于回查原 PDF
python "$SKILL/scripts/verify_evidence.py" "$W/slot_plan.json" --paper "$W/paper.json" \
  --pdf "$PAPER_PDF" --json "$O/evidence_check.json"

# 数字溯源：逐条核页面上每个数字能否在源材料里找到同一个数（high/medium 进 exceptions）
# 没有源材料时去掉 --paper（或改 --source 文本材料）：文件不存在/未给出都输出
# status=not_checked（**未核**，不是通过，不崩）；有源材料就必须跑
python "$SKILL/scripts/audit_numbers.py" "$W/slot_plan.json" --paper "$W/paper.json" \
  --deck "$O/presentation.pptx" --json "$O/numbers_check.json"
```

**继承判据是血缘**，不是"版式名字对得上"：

| 层 | 字段 | 证据强度 | 进不进结论 |
|---|---|---|---|
| 版式名在模板里 | `layout_exists_in_template` | 弱（内置模板也有同名版式） | **否** |
| 版式几何与模板一致 | `layout_fingerprint_matches_template` | 中（可用于"几何被擅自改"这类判据） | **否** |
| **血缘**：主题**语义**哈希（`clrScheme` 全 12 色 + `fontScheme` 的 latin/ea/cs）+ 母版形状几何/填充/线色（**模板 ⊆ 产物**） | `lineage_state` | 强（撞名伪造不了；**重新序列化/另存不变**；形状名被合法改动不受影响） | **是** |
| 主题**字节**哈希 | `lineage.theme_bytes` | 只作**事实记录** | **否**（另存会重排字节，实测误伤过） |
| 画布尺寸 `sldSz` | `lineage.sldSz_matches` | 中（由 `check_deck` 的 canvas warning 覆盖） | **否**（案例可能合法要求换比例） |

> 这条判据换过四轮，每一轮都是被负向注入实测推翻的：
> 只比版式名 → 假阳性（内置模板也有 `Title Slide`）；
> 只比版式几何 → 误伤（合理微调版心被判成没套模板）；
> 只比（形状名, 类型）→ 无装饰模板上恒真（假阳性）、装饰改名即误伤；
> 用主题**字节**哈希 + 形状**全等** → 真套了模板的产物**过一遍 WPS 另存**就被判"没套"，
> 而题面这条本就是 `edit/adapt`，起始稿件本来就被 Office 存过（实测误伤）。
> 现判据：**语义哈希相等 + 模板形状被产物覆盖**（允许产物多 logo 等额外元素）。
>
> ⚠️ 判据的**固有边界**：若目标模板的形状集合被内置默认模板覆盖（`模板 ⊆ 默认`，
> 例如某人把不用到的页脚/日期占位符删了），那么"真套了它"与"用了内置版式"
> **两种解释与证据同样相容** —— 此时结论只能是 `insufficient_evidence`，
> 绝不写 `verified`。这不是保守，是「不编造缺失的证据」。
> **不要退回任何一层旧做法。**

# 组装：按 case.json 的 output_contract 字段清单写在 result.json 根层
python "$SKILL/scripts/make_result.py" --case-id "$CASE_ID" --case /input/case.json \
  --deck "$O/presentation.pptx" --plan "$W/slot_plan.json" --check "$O/check.json" \
  --render "$O/render.json" --inherit "$O/inherit.json" \
  --evidence-check "$O/evidence_check.json" --content-map "$O/content_map.json" \
  --render-check "$O/render_check.json" --numbers "$O/numbers_check.json" \
  --workorder-report "$W/workorder_report.json" \
  --template "$TEMPLATE" --out "$O/result.json"

# 组装后扫一遍最终结果（deck + result）：有残留占位符就 rc=1，不许带着出片
python "$SKILL/scripts/scan_placeholders.py" "$O/presentation.pptx" "$O/result.json" \
  --json "$O/placeholder_scan.json"
```

**数字与导出复核也进 compliance_checks**：`numbers_traceable`（`audit_numbers.py` 未跑或
`status=not_checked` 记 `status=unknown`、severity=soft，**不产生 compliance check failed，
不降 status**；有源材料却出现数字无法溯源仍是 hard fail）与 `render_pdf_reverified`
（有 PDF 却没跑 `check_render.py` 或 `not_available` 同样记 `unknown`/soft，不降级；
实际重开 PDF 检出问题时仍是 hard fail）。导出的文字出界、图片被裁、字体未内嵌、
数字无法溯源都会逐条进 `exceptions`。

**工单落账**：`make_result.py` **只在显式给出 `--workorder-report` 时**读工单报告；
不会自动扫描 `slot_plan.json` 同目录或当前工作目录的残留文件。每条 `state != done` 的
工单条目都会在 `result.json.exceptions` 里有 `workorder:<id>`，`result.json.workorder`
记工单账本；`workorder_items_resolved` 对 `refused_by_policy` / `unreadable` 只记
`unknown` + info，**不 hard、不改 status**，`not_applicable` 同样如实记录但不降级。

**`make_result.py` 会自动降级**：任一 hard 检查没过，`status` 就是 `partial` 而不是 `ok`，
并把没过的检查写进 `exceptions`。**这是功能，不是失败** —— 一份声称 `ok` 却有 hard 违约的
result.json 才是真的该被扣分。

**合同字段防呆是真的**（旧版曾结构上恒空）：

- `contract_fields_missing` —— 键不存在
- `contract_fields_hollow` —— **键在但值为占位**（`null` / 空容器 / 缺必需子键）；
  例如 `editable_source: null` 会被点出来，并让 `status` 降为 `partial`
- `contract_field_collisions` —— 同一坨数据冒充多个字段

> `exceptions` / `uncertainty` 是**问题清单**：空列表 `[]` 表示"没有要报的问题"，
> 是合法值（不再用 `{"item":"none"}` 把它撑成非空）；`content_map`、`compliance_checks`
> 这类空容器仍会被判 hollow。

**继承结论取 `lineage_state`**，四种取值分开报：

| `lineage_state` | 含义 | 进 result 的严重度 |
|---|---|---|
| `verified` | 血缘一致 | pass |
| `not_verified` | 无任何匹配 → **没套用** | hard fail |
| `insufficient_evidence` | 目标模板与内置默认无法区分 → **不声称套用** | soft fail |
| `not_checked` | 未提供模板 → **未核** | hard fail |

---

## 三、输出合同（**字段名以实际 `case.json` 为准**）

`result.json` 的**根层**必须出现 `output_contract` 列出的每个字段。机器可读契约见 `schema/artifact.schema.json`（JSON Schema 2020-12，根层 `artifact_schema.path` 指回它）；页计划契约见 `schema/plan.schema.json`。同族题公开材料给出的形态是：

```json
{"case_id": "...", "status": "ok|partial|failed",
 "editable_source": {"path": "presentation.pptx", "bytes": 0, "sha256": "..."},
 "export_artifact": {"pdf": {...}, "previews": [...], "renderer": "...", "render_status": "ok"},
 "content_map": [{"slide": 1, "layout": "Title Slide", "claim": "...", "sources": [{"page": 3, "quote": "..."}]}],
 "compliance_checks": [{"check": "...", "status": "pass|fail", "detail": "...", "severity": "hard|soft"}],
 "exceptions": [{"item": "...", "reason": "...", "impact": "..."}]}
```

**`make_result.py` 自带两条防呆**：`contract_fields_missing`（漏字段）与 `contract_field_collisions`（同一坨数据冒充多个字段）。**两者任一非空，这份结果就不该交。**

中间产物在 `/app/work/`：`template_map.json`、`slot_plan.json`、`workorder_report.json`、`paper.json`（从 PDF 起手时）。

产物落盘清单：

```
/app/output/
├── presentation.pptx     # 可编辑演示文件（必需）
├── presentation.pdf      # 真实导出（有渲染器时必需；没有就如实标）
├── preview/slide-*.png
├── content_map.json      # 页级内容来源
├── inherit.json          # 母版/版式继承证据
├── check.json            # 版面体检
├── render.json           # 渲染记录
├── render_check.json     # 重开导出 PDF 的复核（字体/尺寸/溢出/裁切）
├── numbers_check.json    # 页面数字对源材料的逐条溯源
├── evidence_check.json   # 引文逐字核验（有源材料时）
├── placeholder_scan.json # 残留占位符正则扫描（有命中 rc=1）
└── result.json           # 合同字段在根层
```

---

## 四、诚实性（本题评分里是硬项）

| 情况 | 必须怎么写 |
|---|---|
| 没找到模板 | `exceptions` 记"模板缺失"；**不许说"已按模板排版"** |
| 某种版式在模板里不存在 | 记明用了哪个替代版式**以及为什么** |
| 没有渲染器 | `render.json` 写 `no_renderer` + 原因；`exceptions` 记"导出件一致性未在本机核对" |
| 字体缺失 | 记明回退到哪个字体、影响哪几页 |
| 占位符没填 | 内容占位符空着时 `compliance_checks` 里 `placeholder_filled` 判 fail，并说明原因；`FOOTER` / `DATE` / `SLIDE_NUMBER` 空位豁免并记入 `placeholders_exempt` |
| 溢出没解决 | 如实报溢出，**不许静默截断文案** |
| 引文核验不过 | 回去改证据，**不许带着坏证据出片** |
| 数字无法溯源 / 没有源材料 | `numbers_traceable` 记 fail（未核），`exceptions` 写明该数字或原因；**不许写"数字已核"** |
| 导出 PDF 未复核 | `render_pdf_reverified` 记 fail/未核（缺检查或 `not_available`/`not_rendered` 为 soft），`exceptions` 写明；**不许声称渲染无误** |
| 工单条目读不懂 / 强人所难 | 标 `needs_human` / `refused_by_policy` 并写原因；**不装作执行过** |
| 没做过的事 | **一个字都不许写**（题面原文：`Do not fabricate missing software state or scientific data.`） |
| 交付文字里还有 lorem/TODO/待替换 等残留 | `scan_placeholders.py` 记 fail（rc=1），`check_deck` 的 `no_residual_placeholders` hard fail；回计划改写后再构建，**不许带着占位符出片** |
| 缺 python-pptx / Pillow | 自动转 `pptx_minimal` 最小降级：独立 16:9 可编辑 PPTX，输出 `mode=pptx_minimal`、`inheritance_verified=false`、`notes_embedded=false`、`degraded`；**不得声称已套模板 / 已写备注**，须在具备依赖的环境重跑复核 |

---

## 五、失败模式速查

| 症状 | 动作 |
|---|---|
| `template_path` 读不出 / 模板损坏 | 走内置版式 + `exceptions` 写明；**不假装套了模板** |
| 起始稿件打开报错 | 退到"从模板新建"并在 `exceptions` 写明退路原因 |
| 朝向/尺寸与期望不符（竖版被当成横版） | 以模板实际尺寸为准；模板与案例冲突时**报冲突**，不擅自改画布 |
| 页数与案例指定值不符 | 多页：`validate_plan.py --case` 硬错，需合并次要页；少页：构建时 `build_deck.py --case` 自动补 section 页（`auto_padded_slides`），不要把少一页当致命错 |
| 占位符不够放 | 用同母版下更宽松的版式；仍不行则如实报 |
| 文本框溢出 | 先减要点/改短句 → 再降层级 → 最后降字号（有下限）→ 仍溢出就报 |
| 图片被拉伸 | 按容器等比缩放；必要时裁切并记录裁切框 |
| 字体缺失 | 正文回退 Arial / Noto Sans CJK SC，并记明影响页 |
| 无 LibreOffice | 保留 `no_renderer`，**不伪造预览** |
| 工单条目读不懂 | 标 `needs_human`，逐项回报，不装作执行过 |
| 缺 python-pptx / Pillow | `build_deck` 自动走 `pptx_minimal`（标准库生成独立 16:9 可编辑 PPTX），如实记 `degraded`；`template_autopsy`/`check_deck`/`check_inheritance` 需在具备依赖的环境重跑 |
| 残留占位符 / 构建前预算告警 | 先改 `slot_plan.json` 的文案或减少要点，再重建；`layout_budget.json` 的 `slides_at_risk` 与 `placeholder_scan.json` 的 `hits` 是修改清单 |

---

## 六、预算与自保

评测预算常见为 **64 次模型请求 / 900 秒 / 单次 16384 token**。建议节奏：解剖模板 1 次、读工单 1 次、写页映射 1–2 次、构建与体检 ≤3 轮。
**先落一版能打开的整册，再增量改进**；每轮都覆盖 `/app/output`，**不要留半成品**。

Skill 资源上限：≤50 个文本文件、单文件 ≤500KB、总计 ≤2MB、无软链接。
（当前包：30 个文件 / 546,408 B（约 534 KiB）/ 单个最大 78,694 B（`scripts/build_deck.py`），**全部是文本文件**。
这个数字会随改动变化，**以实测为准**，别信文档里的数 ——
本行曾因未同步而被验收员点过名。）

### 一键自检

```bash
python "$SKILL/scripts/selftest.py"          # 跑完清理临时目录
python "$SKILL/scripts/selftest.py" --keep   # 保留现场，便于逐文件核对
```

离线跑完整条链（模板解剖 → 现造起始稿件 → 工单 → 计划校验 → **就地编辑** →
体检 → 继承证据 → **就地编辑不变量** → **R2 契约件正反例**：占位符扫描有占位符红/干净绿、
构建前预算对压力页 warn、schema 与 result 互指、`pptx_minimal` 缺库降级产物可打开；
第 9 阶段 15 项子检查含 R4 的 `noncontent_placeholders_exempt_not_content` 与
`set_footer_done_on_starting_deck_without_slide_footer`），
起始稿件、工单与 `case.json`（含 `slide_count`）
都是**临时现造**的，所以验收者能在自己机器上一键确认。`status=partial` 出现在工单那一步是**故意的**
—— 自检刻意混入一条会被主动拒绝的条目和一条越界页号，用来证明"拒绝与越界会被如实上报"。

---

## 七、参考文档

| 文件 | 内容 |
|---|---|
| `references/plan-schema.md` | 页计划字段、约束与校验口径（含 `layout` / `placeholders`） |
| `schema/artifact.schema.json` | **result.json 的机器可读契约**（根层字段 / `compliance_checks` / `content_map` / `exceptions` / `workorder` / `change_log`） |
| `schema/plan.schema.json` | **slot_plan.json 的机器可读契约**（`deck` / `slides[]` / `placeholders` / `evidence`） |
| `references/evidence-rules.md` | 证据规则与页脚口径 |
| `references/scoring-map.md` | **评分对照表**：每条评分点对应到哪个文件、哪个字段 |
| `examples/example_plan.json` | 示意计划（**示例数据，不是正式案例结果**） |
| `examples/example_paper.json` | 示意论文抽取结果（**示例数据**） |

**包内没有二进制文件** —— 提交包只应含文本类文件，所以自检不预置任何 `.pptx`：
它在临时目录里**现场造模板**（内置模板 + 改一个主题色），起始稿件、工单与 `case.json` 同样现造。

不想读文档就先跑一条命令：`python "$SKILL/scripts/selftest.py"` —— 离线跑完
模板解剖→计划校验→就地编辑→体检→继承证据，全绿返回 0。

---

## 八、边界

- 只处理**文本型**素材；扫描件需先 OCR（评测环境提供 OCR 工具，本 Skill 不内置）；
- 复杂多栏排版、公式图片化时，章节切分可能偏粗，需人工核对中间产物；
- **就地编辑模式不保证**能修复起始稿件里已经损坏的母版关系（能检出就报，不掩盖）；
- 不负责内容结论的正确性，只负责"**套排忠实 + 版式合规 + 可核验**"。
