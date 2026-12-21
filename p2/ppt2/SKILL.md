---
name: academic-deck-evidence-mapper
description: 把论文或研究材料组织成**可编辑、证据可追溯**的学术汇报：先定主线（问题/方法/结果/局限），再定每页主张、图表引用与讲解顺序，按模板（或组织方给的起始稿件）落成 pptx 与讲稿，最后逐条核页面上的数字、核母版血缘、**重开导出的 PDF** 核字体/尺寸/溢出/裁切，输出带页级证据映射与不确定性的 result.json。当任务要求"论文转学术 PPT""组会/答辩/评审汇报""按模板成稿并留证据映射""导出后自查版式"时使用。
---

# AcademicDeckEvidenceMapper

**一句话：每一页先说一句主张，主张的每个数字都能指回原文的某一页；说不到的就不写，做不到的就说做不到。**

覆盖题面的四件事，各有对应的可执行判据：

| 题面要求 | 本 Skill 落在哪 |
|---|---|
| ① 研究问题/方法/结果/限制 → 主线 | `validate_narrative.py`：`deck.mainline` 四要素 + 页级 `role` 覆盖 |
| ② 页级主张、图表引用、讲解顺序 | `validate_narrative.py`：claim 长度与断言性、role 顺序、图注编号一致 |
| ③ 按模板生成可编辑文件 + 讲稿/备注 | `template_autopsy.py` → `workorder_run.py` → `validate_plan.py` → `build_deck.py` |
| ④ 每页保留材料定位 + 检查导出渲染 | `verify_evidence.py` / `audit_numbers.py` / `check_render.py` |

**明确不做**：不做论文精读与文献综述，不做科研绘图的数据可视化算法，不做语言润色，不做 PPT 软件本身。
也不**假装**做过任何一步 —— 没跑就写 `not_checked`，没图就写 `unavailable_reason`。

---

## 一、先读现场（不要凭字段名猜）

| 路径（按序探测，以实际探针结果为准） | 是什么 | 读不到怎么办 |
|---|---|---|
| `/input/case.json` | `case_id` / `output_contract` / 固定页数 `slide_count` / 受众 / 时长 | 记"没找到"，页数与时长进 `exceptions`，不编 |
| `/input/task.md` | 任务说明与约束 | 记"找过哪些位置" |
| `/input/material.json` | 素材清单（可能已含 `page_text` / `sections` / `figures`，可直接当 `paper.json`） | 退而在 `/input` 下按扩展名找 |
| `/input/artifacts/slide-workorder.json` | 逐条修改要求（工单） | 没有就跳过工单步骤，如实说明 |
| `/input/target-template.pptx`（或 `template.pptx`） | 母版/版式/主题的权威来源 | 无模板 → 内置版式 + `exceptions` 写明 |
| `/input/editing/starting-deck.pptx`（或 `starting-deck.pptx`） | **要在它上面改**的起始稿件 | 无则从模板新建 |
| 论文 PDF / 纯文本材料 | 内容与数字的唯一事实来源 | 没有源材料 → 数字与引文**一律 `not_checked`** |

**先跑自动发现探针（`scripts/discover.py`）** —— 没显式给路径时，它按
「显式参数 > case/workorder 里的路径引用 > 目录扫描」找模板、起始稿件、paper、工单：

```bash
python "$SKILL/scripts/discover.py" --root /input --out "$W/discovery.json"
```

- `results.<role>.status`：`found`（唯一命中）/ `ambiguous`（同级多候选，**不猜**，按 `next_action`
  用 `--template` / `--starting-deck` / `--paper` / `--workorder` 显式指定）/
  `not_found`（按 `next_action` 如实降级，不编）。
- 显式路径不存在时判 `not_found(source=explicit)`，**不拿目录里别的文件顶替**；
  产物目录（`output/`、`work/`、`tmp/`、`preview/`）与 `*_report.json` 不是输入，不扫。
- 只有 `found` 才直接用；下面的人工探针保留作交叉核对。

先跑一次探针，把 `/input` 的公开路径实际列出来（找不到的不要假装在）：

```bash
python - <<'PY'
import json, os
paths = ["/input/case.json", "/input/task.md", "/input/material.json",
         "/input/artifacts/slide-workorder.json",
         "/input/target-template.pptx", "/input/template.pptx",
         "/input/editing/starting-deck.pptx", "/input/starting-deck.pptx"]
for p in paths:
    print(("FOUND   " if os.path.exists(p) else "missing ") + p)
for d in ("/input", "/input/artifacts", "/input/editing"):
    if os.path.isdir(d):
        print(d, "->", sorted(os.listdir(d))[:30])
if os.path.exists("/input/material.json"):
    try:
        m = json.load(open("/input/material.json", encoding="utf-8"))
    except Exception as e:
        m = None
        print("material.json unreadable:", e)
    if isinstance(m, dict):
        print("material.json keys:", sorted(m.keys())[:24])
        if any(k in m for k in ("page_text", "sections", "figures")):
            print("HINT: material.json 已含 page_text/sections/figures —— 可直接当 paper.json 用")
PY
```

**`/input/material.json` 回退（仅当简单可用时）**：若探针显示它含 `page_text` / `sections` / `figures`
（至少要有可引用的页文本或章节正文），直接把它当 `paper.json`（复制到 `$W/paper.json` 或直接传给后续脚本），
跳过第 1 步的 PDF 抽取；缺 `meta.pages` / `figures[].image` 等字段时按实际缺什么记什么，**不编**。
若 `page_text` 是 list，按页序转成 `{"1": "...", "2": "..."}` 再用（`extract_paper.py` 的 dict 形态）。
若只有 `sections` 没有 `page_text`，先用 `sections[].text` 判断能否支撑引文，不够就走 PDF 抽取；
没有 PDF 也没有可用的 `material.json` 时，数字与引文一律 `not_checked`。

两条只读原则：**只读你真正打开过的文件**；`case.json` 里的领域标签**不是**内容证据。

---

## Workflow

设 `SKILL` 为本文件目录，`W=/app/work`，`O=/app/output`。命令里的 `$SKILL` 换成实际路径即可。

### 1. 抽材料 → `paper.json`

```bash
python "$SKILL/scripts/extract_paper.py" "$PAPER_PDF" --out "$W/paper.json" --figdir "$W/figures"
```

产出逐页 `page_text`、图表清单（标签 / 页码 / 图片文件）。**这是后面所有"证据"的坐标系**：
页码一律是 PDF 物理页序。源材料是纯文本时，用换页符 `\f` 分页即可直接给 `audit_numbers.py --source`。
若上面探针发现 `/input/material.json` 已含 `page_text` / `sections` / `figures`，**直接把它当 `paper.json`**，跳过本步。
`plan_assist.py` 会自动归一化常见形态：`page_text` 为 list / dict / `{"page": n, "text": ...}`，`sections` 为 list 或 dict（`title/heading`、`text/content/body`），`figures/tables` 为 list 或 dict（`image/path/file`、`caption/text`），并把相对图片路径按 `material.json` 所在目录解析；缺 `sections` 时按页文本合成章节并在报告中记 `sections_from_pages=true`（只保留原文，不编造内容）。

### 2. 起草页计划 → `slot_plan.json`

```bash
python "$SKILL/scripts/plan_assist.py" "$W/paper.json" --case /input/case.json \
  --out "$W/plan_draft.json"
```

`--case` 会读取固定页数（`slide_count` 等）并写进 `deck.slide_count` / 页数预算；**不要硬编码
`--max-slides 10`**。确实要临时覆盖才加 `--max-slides N`（`validate_plan --case` 仍按 case 页数精确核对）。
同时读取 `audience` 与 `minutes`（兼容 `duration_min` / `duration` / `time_limit` / 中文 `时长` 等字段），
写入 `deck.audience` / `deck.minutes`（并保留 `duration_min`）以及封面副标题（仅当两个事实都在时才自动拼
`受众 · N 分钟`，缺任一则留空，不编造固定受众或时长）。

`plan_assist` 出的是**可直接继续编辑的骨架**（页序 + 回查过的证据锚点 + 从真实章节派生的
`role` / `mainline`，若四类章节齐全），不是成稿；模型仍需按模板补 `layout` / `placeholders`
并打磨页面文字。叙事链三样缺一样就是断的：

- `deck.mainline`：`question` / `method` / `results` / `limitations` 四项逐条写（骨架从论文章节原句派生，可改不可删）；
- 每页 `role`：词表见 `references/plan-schema.md`（`cover/question/method/result/figure/limitation/closing/...`）；
- 每页 `claim`（一句话主张）+ `notes`（给嘴用的讲稿，不是页面文字的复读）。骨架已生成草稿与来源提示，仍需改写成口语稿。

### 3. 解剖模板 → `template_map.json`

```bash
python "$SKILL/scripts/template_autopsy.py" "$TEMPLATE" --out "$W/template_map.json"
```

得到母版/版式/占位符（`idx` + 几何）/主题字体与主题色/画布尺寸。**后面选版式只认这份文件里的名字。**

### 4. 读工单 → `workorder_report.json`

```bash
python "$SKILL/scripts/workorder_run.py" --case /input/case.json \
  --out "$W/workorder_report.json"
```

`--case` 会自己找工单（`/input/artifacts/slide-workorder.json` 等候选位置）并读固定页数
（`case.slide_count`），不用手传 `--workorder` / `--slide-count`。找不到工单时写 `status=absent`
并列出搜过的路径，**不假装执行过**。报告里 `executable` 的条目要在第 7 步构建时由
`build_deck.py --workorder-report` **真正执行**并回填 `before`/`after`；未落地条目由第 9 步
`make_result.py` 逐条写进 `result.json.exceptions`（`workorder:<id>`）。
`封面副标题写明受众与时长` 这类没有可直接照抄文本值、但可由 `case` 的 `audience/minutes`
确定性派生的要求，分类为 `set_subtitle_from_case` 并在构建时写入/确认封面副标题（已满足则保留并
记 `kept_existing=true`）；显式的 `封面副标题改为 X` 仍按普通 `set_subtitle` 原样取 X。

### 5. 校验计划（构建之前，三类硬错）

```bash
python "$SKILL/scripts/validate_plan.py" "$W/slot_plan.json" \
  --template-map "$W/template_map.json" --case /input/case.json \
  --json "$W/plan_check.json"
```

硬错三类：`layout` 不在模板里；`placeholders` 的 idx 不在该版式里；**固定页数**——
给了 `--case` 时计划页数必须与 case 的 `slide_count` **精确相等**（`deck.slide_count` 若声明也精确核对，
`max_slides` 仍是上限）。
另有图表诚实性硬错：figure 页必须**二选一** —— 有真实图片 `path`，或写明 `unavailable_reason`；
声称 `redrawn` 必须给 `data_source`。`status=fail` 必须改完再往下走。

### 6. 校验叙事链 → `narrative_check.json`

```bash
python "$SKILL/scripts/validate_narrative.py" "$W/slot_plan.json" --json "$W/narrative_check.json"
```

查主线四要素是否各有页面承担、问题→方法→结果→局限的顺序、单页字数密度、页级主张长度、
讲稿是否缺失/过短/只是在念稿、备注总量与"固定时长"是否匹配、图注编号与 `figure.label` 是否一致。

### 7. 落内容 → `$O/presentation.pptx`

```bash
# 有起始稿件：就地编辑（优先）
python "$SKILL/scripts/build_deck.py" "$W/slot_plan.json" --out "$O/presentation.pptx" \
  --starting-deck "$STARTING_DECK" --template-map "$W/template_map.json" \
  --workorder-report "$W/workorder_report.json" --map-out "$O/content_map.json"

# 无起始稿件：从模板新建
python "$SKILL/scripts/build_deck.py" "$W/slot_plan.json" --out "$O/presentation.pptx" \
  --template "$TEMPLATE" --template-map "$W/template_map.json" \
  --workorder-report "$W/workorder_report.json" --map-out "$O/content_map.json"
```

**两个分支都要传 `--workorder-report "$W/workorder_report.json"`**（工单在构建阶段真执行，
`executable → done` 并回填 `before`/`after`）。
`--map-out` 写出的 `content_map.json` 含 `change_log`（就地编辑逐页逐占位符 `before`/`after`；
新建模式记 `mode` / `output_pages` / `planned_pages`），第 9 步由 `make_result.py --content-map` 并入
`result.json.change_log`。
就地编辑只动文本与备注：不删页、不加页、不换 layout，每条改动记 `before`/`after` 进 `change_log`。
每页 `evidence` 还会压成 `来源：…` 追加进讲稿备注（`kind=evidence_note`），并在存在且为空的模板
`FOOTER` 占位符里填入同一来源行；不覆盖模板已有固定页脚，也不新增页面元素改变版式。
版本可回退性由 `result.json.version_record` 与同目录 `version_record.json` 记录：交付 pptx/pdf 的
sha256/bytes、case/plan/template/各检查报告的输入指纹、修改条数与 `rollback.available`。
页数不变量分别报 `slides` / `output_pages` / `pages_match_plan`；起始稿件比计划长时尾部残留会被
`surplus_deck_pages` 点名，**不静默删页**。

### 8. 六道核验（顺序无关，但一条都不能跳过）

```bash
python "$SKILL/scripts/check_deck.py"        "$O/presentation.pptx" --plan "$W/slot_plan.json" \
  --template-map "$W/template_map.json" --json "$O/check.json"
python "$SKILL/scripts/audit_numbers.py"     "$W/slot_plan.json" --paper "$W/paper.json" \
  --deck "$O/presentation.pptx" --json "$O/numbers_check.json"
python "$SKILL/scripts/verify_evidence.py"   "$W/slot_plan.json" --paper "$W/paper.json" \
  --json "$O/evidence_check.json"
python "$SKILL/scripts/check_inheritance.py" "$O/presentation.pptx" --template "$TEMPLATE" \
  --json "$O/inherit.json"
python "$SKILL/scripts/render_preview.py"    "$O/presentation.pptx" --out "$O/preview" \
  --json "$O/render.json"
python "$SKILL/scripts/check_render.py"      "$O/presentation.pptx" --render "$O/render.json" \
  --json "$O/render_check.json"
# 残留占位符（lorem / TODO / TBD / xxx / [insert] / <placeholder> / 待填写 …）
python "$SKILL/scripts/scan_placeholders.py" --deck "$O/presentation.pptx" \
  --plan "$W/slot_plan.json" --result "$O/result.json" --json "$O/placeholder_scan.json"
```

### 9. 组装结果 → `result.json`

```bash
python "$SKILL/scripts/make_result.py" --case-id "$CASE_ID" --case /input/case.json \
  --deck "$O/presentation.pptx" --plan "$W/slot_plan.json" \
  --check "$O/check.json" --numbers "$O/numbers_check.json" \
  --narrative "$W/narrative_check.json" --evidence-check "$O/evidence_check.json" \
  --inherit "$O/inherit.json" --render "$O/render.json" --render-check "$O/render_check.json" \
  --workorder-report "$W/workorder_report.json" --content-map "$O/content_map.json" \
  --template "$TEMPLATE" --out "$O/result.json"
```

- `--case /input/case.json`：按 `output_contract` 的字段清单对齐 `result.json` 根层字段；
  缺的字段显式写 `null`，由合同自检记入 `summary.contract_fields_missing` / `contract_fields_hollow`
  并把 `status` 降为 `partial`（`summary.contract_fields_source` 记来源；未给 `--case` 但
  `/input/case.json` 存在时自动读取，都读不到才退回内置 7 字段）。
- `--content-map "$O/content_map.json"`：把 `content_map.json.change_log` 的逐页 `before`/`after`
  并入 `result.json.change_log`；给了 `--content-map` 但其中没有 `change_log` 会记一条 exception，不静默。
- `placeholder_residue`：`make_result.py` 会读 `--placeholder-scan`（未给则找
  `placeholder_scan.json`，再没有就**就地扫**最终 deck + 计划）。命中
  lorem / TODO / TBD / xxx / `[insert]` / `<placeholder>` / 待填写 等 → hard fail、
  `status=partial`，逐条进 `exceptions` 与 `placeholder_scan.hits`；
  **扫描未运行/无法运行（报告 status=error 或产物不可读且无法就地扫）→
  `unknown`/`soft`，不 hard、不降 `status`（P6 审核整改：未核 ≠ 失败）。**

任一 hard 检查没过，`status` 自动降为 `partial` 并写进 `exceptions`。**这是功能，不是失败**：
一份声称 `ok` 却带 hard 违约的 result.json 才是真的该被扣分。

**工单条目必须进 `result.json`**：每条 `state != done` 的工单条目都会落一条
`{"item":"workorder:<id>","reason":"<state>: <原因>","detail":"<原要求原文>","action":"<做了什么/明确没做>"}`，
条目数与工单未落地数**相等**（`tests/selftest.py` 有断言钉死）。
`not_applicable` 如实记但**不降 status**；`refused_by_policy` / `unreadable` /
`needs_human` / 未执行的 `executable|planned|failed` 都让 status 降 `partial`。
`--workorder-report` 没给时 make_result 会就地找 `workorder_report.json` —— 别让"工单没落地"
只活在中间产物里，而对外报告读起来"全好"。

---

## Validation

七条，都能真跑。每条写清"查什么 / 怎么查 / 不过怎么办"。

### V1 计划能不能落地（`validate_plan.py`）

- **查**：`layout` 是否真在模板里；`placeholders` 的 `idx` 是否属于该版式；figure 页有没有诚实声明；
  `--case` 的固定 `slide_count` 与计划页数是否**精确相等**（`deck.slide_count` 若声明也精确核对，
  `max_slides` 仍是上限）；claim/evidence/notes 字段是否齐。
- **怎么查**：把页计划与 `template_map.json` 对表，只认模板里出现过的版式名与 idx；
  页数与 `case.json` 的固定页数逐数比对，不等即 `status=fail`。
- **不过怎么办**：改计划，不改模板。版式名抄错就抄回模板里的名字；idx 不对就换成该版式真实拥有的
  槽位；拿不到图就写 `unavailable_reason`；页数不等就加页/并页到 case 要求的页数。
  `status=fail` 不许带进构建。

### V2 叙事链成不成立（`validate_narrative.py`）

- **查**：`deck.mainline` 四要素；每页 `role` 是否在词表里；四要素是否各有页面承担；
  首次出现顺序是否 问题→方法→结果→局限；封面是否在首、结语是否在末尾两页；
  单页可见字数（默认 ≤520 字）与页级主张长度（默认 ≤60 字）；讲稿是否缺失/过短/重合页面文字；
  备注总量与 `deck.minutes × 语速` 的比值（默认语速 240 字/分）；图注"图 N"与 `figure.label` 编号。
- **怎么查**：按 `ROLE_FAMILY` 显式映射到主线要素后比页序；字数按去空白字符数；讲稿重合度用 4-gram。
- **不过怎么办**：缺哪个要素就加页或把某页的 `role` 改对（改 role 前先确认这页真的在讲那件事）；
  顺序错就调页序；密度超了就删要点，**不缩字号硬塞**；备注超时就删讲稿或拆页。

### V3 页面上的数字能不能溯源（`audit_numbers.py`）

- **查**：把每页**可见**文本（标题/主张/要点/表格/图注）里的每个数字 token 抽出来，
  回到源材料找同一个数：找到记 `numeric_verified`；找不到按三级判
  `numeric_not_found`（源材料没有）/ `numeric_rounding`（源材料有相近值，疑似按印象取整）/
  `numeric_scale`（10/100/1000 倍，单位或小数点搬错）；再同量级但不同数记 `numeric_mismatch`。
  另加反向核对：`--deck` 时**片子上出现、计划里没有**的数字会被点出来（未经来源映射）。
- **怎么查**：两侧都去空白、全角转半角、千分位归一；数值相等的写法差异算通过。
  `SnO2`/`C60` 这类**化学式里的数字**记 `formula_token`（既不判过也不判错，单独计数）；
  `图 3`/`p.12` 这类**定位符**记 `reference_number`（交给 V4 核）。
- **不过怎么办**：回原文改数字；源材料确实没有就删掉这句；确实要看一个不在正文里的数字
  （模板页脚年份、汇报时长），用 `deck.number_exceptions` 逐条声明 `token` + `reason`（可加 `slides`
  作用域）。**`reason` 为空直接判错** —— 例外清单不是静默吞问题的后门。
  没给源材料时本步返回 `not_checked`，**绝不返回 pass**。

### V4 引文与图表标签对不对（`verify_evidence.py`）

- **查**：每条 `evidence` 的页号是否存在、`quote` 是否真出现在所声明的页上（去空白/去软连字符，
  容忍 PDF 断行与前缀截断）；figure 页的标签是否在 `paper.json` 里、图片文件是否非空。
- **怎么查**：重开 PDF/`paper.json` 取页文本再比对，不信任计划里的自述。
- **不过怎么办**：`page_out_of_range` / `quote_not_found` 是 high，回去改证据；
  `label_unknown` 只是 medium（图标签写法不同不值得判死），报告里是 `warn`，**不升格为 fail**。

### V5 版式有没有被改坏（`check_deck.py`）

- **查**：页数与 `max_slides`/计划是否一致（`fixed slide count` 是硬约束）；每页版式是否在模板里；
  占位符是否都填了；文本按**解析出的继承字号与行距**估算是否溢出；有效最小字号是否低于下限（默认 10pt）；
  图片是否被非等比拉伸；**同页形状是否互相重叠**（文字压字 / 文字压图）；同版式内页脚/标题摆放是否一致
  （跨版式差异是模板设计，不报警）。
- **怎么查**：字号解析不出来时记 `overflow_estimatable=unknown` —— **估不出来不等于没溢出**。
  重叠判据比的是**文字实际占用的高度**（`para_need` 按继承字号算），不是占位符框：
  否则"图放在正文占位符下半部"这种合法排版会被误报。
- **不过怎么办**：溢出先删要点/改短句 → 再降层级 → 最后降字号（有下限）→ 仍溢出就如实报，
  **不静默截断文案**。页数不对就回去改计划或起始稿件，不许偷偷删页。
  图文同页重叠 → **文字在上、图置底**并留间隙；排不下就**不放图**并如实报，
  或改用新建页的图文分栏（`layout_figure`）—— 就地叠图会让整页白做。

### V6 母版血缘是不是真的（`check_inheritance.py`）

- **查**：主题**语义**哈希（`clrScheme` 12 色 + `fontScheme` 的 latin/ea/cs）+ 母版形状几何/填充/线色
  （模板 ⊆ 产物）。判据是**血缘**，不是"版式名字对得上"。
- **怎么查**：`lineage_state` 四态分开报：`verified` / `not_verified`（没套用）/ `insufficient_evidence`
  （目标模板与内置默认无法区分，**不声称套用**）/ `not_checked`（没给模板）。
- **不过怎么办**：`not_verified` → 产物换回按目标模板生成；`insufficient_evidence` → 如实写进
  `exceptions`，**不许写成 verified**。

### V7 导出件到底成了什么样（`render_preview.py` + `check_render.py`）

- **查**（`check_render.py` **从磁盘重开 PDF**，不看"我们打算导成什么"）：
  页数是否等于幻灯片数；页面宽高比是否等于画布宽高比（±0.5%）；每个文字 span 的包围盒是否都在页面内；
  是否每页都有文字（空白页 = 导出失败）；每个字体是否**已内嵌**（未内嵌 = 换机器会被替换）；
  每张图片的摆放框是否在页面内（被裁）；声明的字体在渲染结果里有没有对应（CJK 回退记 soft 并写明替代字体）。
- **怎么查**：PyMuPDF 读 `page.rect` / `get_fonts(full=True)`（第 2 项 `n/a` = 未内嵌）/
  `get_text("dict")` 的 span bbox / `get_image_info()` 的 bbox，和 pptx 的 `sldSz`、页数、图片数比。
- **不过怎么办**：没有渲染器 → `render.json` 写 `no_renderer`、`check_render` 写 `not_rendered`，
  并在 `exceptions` 记"导出件一致性未在本机核对"，**不许假装渲染无误**；
  文字出界就减字或调版心；图被裁就等比缩小；字体未内嵌就换通用字体或嵌入字体。

> **缺库 ≠ 失败，但缺库必须留痕**：所有可选依赖（`python-pptx` / `PyMuPDF` / `Pillow` / WPS COM）
> 都走 `scripts/_deps.py` 的软导入。缺库时脚本打印 `status=not_available` + `degraded:[{library,reason,impact}]`
> 并以 **3** 退出，**不崩在 import 行**；`make_result.py` 会把这些 `degraded` 汇总进
> `result.json.degraded` / `uncertainty` / `exceptions`。有 PDF 却读不了（缺 PyMuPDF）时
> `render_pdf_reverified` 判 **hard 失败** —— "没验过"不许写成"通过"。

### V8 成品里还有没有残留占位符（`scan_placeholders.py`）

- **查**：最终 deck 的每页文本 + 讲稿（`a:t` 段落，跨 run 拼回）、计划的页标题/主张/要点/
  `placeholders`/notes/图注/表格、`result.json` 的 `content_map[].claim`，是否命中
  lorem ipsum / TODO / TBD / TBC / FIXME / PLACEHOLDER / xxx / `[insert …]` /
  `<placeholder>` / `{{…}}` / 待填写·待补充·待替换 等占位模式。
- **怎么查**：纯 stdlib 读 pptx 的 zip + XML（**不依赖 python-pptx**，缺库时照样能查），
  只看会出现在交付物里的文本（**不扫**母版/版式的 `Click to edit …` 引导语，
  **不扫** `evidence.quote` 原文引用）；命中记录 `source / slide / field / pattern / match`。
  退出码 0 = 无残留，1 = 有残留，2 = 输入打不开（status=error，**不是通过**）。
- **不过怎么办**：把占位符替换成真实内容或删除后重跑；**不交付带占位符的半成品**。
  若命中确实属于原文引用，改写/注明后再重跑。`make_result.py` 的 `placeholder_residue`
  是同一套模式的 hard 判据（真扫到残留时 fail/hard；扫描未运行/无法运行记 unknown/soft），
  结果里会留 `placeholder_scan` 账本。

### V0 这个包自己还能不能跑（`tests/selftest.py`）

```bash
python "$SKILL/tests/selftest.py"          # rc=0 全绿
python "$SKILL/tests/selftest.py" --keep   # 保留现场
```

现造模板/起始稿件/合成材料/计划，跑完整条链，然后**对每条判据把好产物改坏一份**，
断言它红、且红的原因就是注入的那个。只跑正向证明"路能走通"，成对断言才证明"检查有用"。

---

## Failure modes

| 症状 | 动作 |
|---|---|
| 找不到模板 / 模板打不开 | 走内置版式 + `exceptions` 写明；**不假装套了模板** |
| 起始稿件打不开 | 退到"从模板新建"并写明退路原因 |
| 起始稿件比计划长（尾部残留） | 报 `surplus_deck_pages`，回计划或换稿件；**不擅自删页** |
| 计划页数 > 起始稿件页数 | 报 `unmatched_plan_slides`；合并次要页（背景→方法）保主线 |
| case.json 要求固定 N 页，计划/产物不是 N 页 | `validate_plan --case` 报 `case slide_count`；`check_deck`/`make_result` 报页数不符；加页或并页到 N，**不偷偷删页** |
| 模板里没有合适的版式 | 用同母版下更宽松的版式，并在 `exceptions` 写明替代关系与理由 |
| 占位符不够放 | 换版式；仍不行如实报 `placeholder_filled` fail |
| 成稿/计划残留占位符（lorem/TODO/TBD/xxx/[insert]/<placeholder>/待填） | `scan_placeholders.py` / `make_result` 的 `placeholder_residue` 判 hard fail；替换或删除后重跑，**不交付半成品** |
| 没显式给模板/起始稿/paper 路径 | 先跑 `discover.py`：只对 `found` 直接用；`ambiguous` 不猜、显式指定；`not_found` 按 next_action 如实降级（模板→内置版式+exceptions；起始稿→新建；paper→`not_checked`） |
| 文本框溢出 | 删要点/改短句 → 降层级 → 降字号（有下限）→ 仍溢出就报 |
| 字号解析不出（继承链断） | `overflow_estimatable=unknown`，**不得判为通过** |
| 图片被拉伸 | 等比缩放或裁切并记录裁切框 |
| 图文同页叠在一起（截图才看得出） | 正文在上、图置底并留间隙；排不下就不放图；要并排改走新建页分栏。**判据 `no_shape_overlap`** |
| 图表拿不到真实数据 | `figure.unavailable_reason` 写明，页面上如实标"未还原"；**绝不画一条凭空曲线** |
| 数字在源材料里找不到 | 回原文改；确实要看正文外数字 → `number_exceptions` 带 reason |
| 源材料是扫描件（无文字层） | 先 OCR；没 OCR 就记 `not_checked`，**不按印象补数** |
| 没有渲染器（无 LibreOffice/WPS） | `no_renderer` + `exceptions`；**不伪造预览** |
| 容器里没有 python-pptx / PyMuPDF / Pillow | 脚本 `status=not_available` + `degraded` 点名缺哪个库；`make_result` 汇总进 `result.json`；**不假装验过** |
| 页数对但内容全空（被清过的 pptx） | `deck_content_matches_plan` 判 fail 并点名空页/缺图页；**页数对不等于内容在** |
| 化学式下标被豁免却看不见 | `numbers_traceable` 要求 `formula_subscripts` 逐条列出；计数与清单不符即判 fail |
| 导出后字体被替换 | 记 `font_substitutions`，说明替代字体与影响页；换通用字体或嵌入 |
| 导出后文字出界 / 图片被裁 | 改版心或缩图后重新导出，再跑一次 V7 |
| 工单条目读不懂 / 强人所难 | 标 `needs_human` / `refused_by_policy` 并写原因，**不装作执行过** |
| 工单有未执行/被拒条目 | 逐条进 `result.json` 的 `exceptions`（`workorder:<id>`），条目数 == 未落地数；被拒/读不懂/`needs_human`/未执行降 `partial`，不适用不降 |
| 预算不够（64 请求 / 900 秒） | **先落一版能打开的整册**，再增量改进；不留半成品 |

---

## 五、输出合同

`result.json` 根层必须有 `output_contract` 列出的每个字段（实际键名以 `case.json` 为准；
`make_result.py --case /input/case.json` 按该清单逐字段核对，没产出的字段显式写 `null`）：

```json
{"case_id": "...", "status": "ok|partial|failed",
 "editable_source": {"path": "presentation.pptx", "bytes": 0, "sha256": "..."},
 "export_artifact": {"pdf": {...}, "previews": [...], "renderer": "wps-com", "render_status": "ok"},
 "content_map": [{"slide": 1, "role": "question", "layout": "Title and Content",
                  "claim": "...", "sources": [{"page": 3, "kind": "figure",
                                               "label": "Figure 1", "quote": "..."}]}],
 "compliance_checks": [{"check": "numbers_traceable", "status": "pass|fail",
                        "detail": "...", "severity": "hard|soft"}],
 "exceptions": [{"item": "...", "reason": "...", "impact": "..."}]}
```

产物清单：

```
/app/output/
├── presentation.pptx   # 可编辑演示文件（必需）
├── presentation.pdf    # 真实导出（有渲染器时必需；没有就如实标）
├── preview/slide-*.png
├── content_map.json    # 页级主张 + 来源 + change_log（逐页 before/after）
├── check.json          # 版面体检
├── numbers_check.json  # 数字溯源
├── narrative_check.json# 主线/页序/讲稿
├── evidence_check.json # 引文与图表标签
├── inherit.json        # 母版血缘
├── render.json         # 渲染记录
├── render_check.json   # 重开 PDF 的核对
├── version_record.json # 交付/输入 sha256、修改条数、rollback（与 result.version_record 同源）
└── result.json         # 合同字段在根层 + change_log（含 content_map 的逐页 before/after）+ version_record
```
`result.json.version_record` 与 `version_record.json` 记录交付 pptx/pdf 的 sha256/bytes/pages、输入文件指纹、`rollback.available` 与策略，用于回答"哪一版是交付版、基于什么输入、改坏后怎么回退"；它不替代根层合同字段。

`make_result.py` 自带两条防呆：`summary.contract_fields_missing`（键不存在）与
`summary.contract_fields_hollow`（键在但值为 `null`/空容器/缺子键）；合同字段清单来自
`case.json`（`summary.contract_fields_source` 记来源）。任一非空或字段撞车，`status` 自动降为
`partial`，这份结果就不该声称 `ok`。

---

## 六、诚实性（本题评分里是硬项）

| 情况 | 必须怎么写 |
|---|---|
| 没找到模板 | 记"模板缺失"；**不许说"已按模板排版"** |
| 没有源材料 | 数字与引文 `not_checked`；**不许返回 pass** |
| 数字对不上 | 回去改；**不许把 `≈92%` 写成 `92%` 蒙过去** |
| 图表拿不到 | `unavailable_reason`；**不许放占位图冒充"还原"** |
| 没有渲染器 | `no_renderer` + `exceptions` |
| 字体缺失/被替换 | 记明替代字体与影响页 |
| 溢出没解决 | 如实报溢出，**不许静默截断** |
| 工单做不到 | `refused_by_policy` / `needs_human` + 原因 |
| 没做过的事 | **一个字都不许写**（题面原文：`Do not fabricate missing software state or scientific data.`） |

---

## 七、预算与自保

评测预算常见 **64 次模型请求 / 900 秒 / 单次 16384 token**。建议节奏：
抽材料 1 次、解剖模板 1 次、读工单 1 次、写页计划 1–2 次、构建与体检 ≤3 轮。
**先落一版能打开的整册，再增量改进**；每轮覆盖 `/app/output`，不留半成品。

资源上限：≤50 个 UTF-8 文本文件、单文件 ≤500KB、总计 ≤2MB、无软链接。
（当前包的文件数/体积**以实测为准**，本行不给数字 —— 文档里的数最容易过期。）

---

## 八、参考文档与边界

| 文件 | 内容 |
|---|---|
| `references/plan-schema.md` | 页计划字段、role 词表、阈值与校验口径 |
| `references/evidence-rules.md` | 证据/数字/图表的溯源规则与口径 |
| `references/scoring-map.md` | 评分点 → 文件/字段 对照表 |
| `references/outline-patterns.md` | 页序骨架与每页叙事角色的常见组合 |
| `examples/` | 示例计划 / 材料抽取 / case（**示例数据，不是任何固定案例的答案**）；`examples/minimal/` 是**可一键跑的最小示例**（输入→调用→示意输出 `sample_output.json`，非正式结果） |
| `schema/` | plan 与 result 的 JSON Schema |

边界：只处理**文本型**素材（扫描件需先 OCR）；复杂多栏/公式图片化时章节切分可能偏粗，需人核对中间产物；
就地编辑不保证修复起始稿件里已经损坏的母版关系（能检出就报）；不负责内容结论的正确性，
只负责"**内容取舍可核 + 套排忠实 + 版式合规 + 导出可查**"。
