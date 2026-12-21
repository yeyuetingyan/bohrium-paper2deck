# SUBMISSION — 学术 PPT 生成与编辑（`ppt-6ad93034`）

作品：**AcademicDeckEvidenceMapper**（`SKILL.md` + 17 个脚本 + 4 篇 reference + 4 个示例（含 `examples/minimal/` 可跑最小输出）+ 5 个测试/自查）
题目要求：组织页面，**也保留证据映射**。本包的方向选的是题面第 5 项
**「模板约束与导出渲染」**，并把第 1 项的"页级主张与讲解顺序"做成可执行判据一起交付。

---

## 好任务

科研人员每隔一段时间就要把同一份材料翻译成幻灯片：组会、开题、中期、答辩、评审。
这一步的难点不在复制段落，在**取舍与重排**：哪些结果值得单独一页、方法压到几条、
图 3 和图 4 谁先出现、一页几个要点听众才跟得上。

而现有工具/AI 在这件事上的失败非常集中，且**几乎都是"看不见"的失败**：

- 关键数字从正文抄错或按印象取整（`22.4%` 写成 `约 22%`）——引文那句还是对的，所以整句引文核验照样通过；
- 图表位放一张占位图或凭空画一条曲线，页面上看不出，图注还写着"图 1"；
- 改一页时顺手改坏母版/后面所有页，界面上看不出来；
- 导出 PDF 之后字体被替换、文字溢出边界、图片被裁掉 —— **不重开 PDF 就永远不知道**；
- 多轮迭代后说不清哪一版是交付版。

这些失败的共同点是：**产物"看起来"是对的**。所以值得做的不是"再生成一版 PPT"，
而是给每一步配上**能从产物反读、且能真的红**的判据 —— 这正是本包做的事。

---

## 好作品

### 怎么用

`SKILL.md` 里是 9 步可照抄的命令；一句话版本（设 `SKILL` 为本目录）：

```bash
# 0 输入自动发现（没显式给路径时找模板/起始稿件/paper/工单；同级多候选判 ambiguous 不猜）
python "$SKILL/scripts/discover.py" --root /input --out work/discovery.json
# 1 抽材料 → 2 起草 → 3 解剖模板 → 4 读工单 → 5 校验计划 → 6 校验叙事
python "$SKILL/scripts/extract_paper.py" paper.pdf --out work/paper.json --figdir work/figures
python "$SKILL/scripts/plan_assist.py"   work/paper.json --case /input/case.json --out work/plan_draft.json
python "$SKILL/scripts/template_autopsy.py" template.pptx --out work/template_map.json
python "$SKILL/scripts/workorder_run.py" --case /input/case.json --out work/workorder_report.json
python "$SKILL/scripts/validate_plan.py" work/plan.json --template-map work/template_map.json \
  --case /input/case.json --json work/plan_check.json
python "$SKILL/scripts/validate_narrative.py" work/plan.json --json work/narrative_check.json
# 7 落内容（有起始稿件就就地编辑；两个分支都传 --workorder-report）
python "$SKILL/scripts/build_deck.py" work/plan.json --out out/presentation.pptx \
  --starting-deck starting-deck.pptx --template-map work/template_map.json \
  --workorder-report work/workorder_report.json --map-out out/content_map.json
# 8 六道核验
python "$SKILL/scripts/check_deck.py"     out/presentation.pptx --plan work/plan.json --json out/check.json
python "$SKILL/scripts/audit_numbers.py"  work/plan.json --paper work/paper.json --deck out/presentation.pptx --json out/numbers_check.json
python "$SKILL/scripts/verify_evidence.py" work/plan.json --paper work/paper.json --json out/evidence_check.json
python "$SKILL/scripts/check_inheritance.py" out/presentation.pptx --template template.pptx --json out/inherit.json
python "$SKILL/scripts/render_preview.py" out/presentation.pptx --out out/preview --json out/render.json
python "$SKILL/scripts/check_render.py"   out/presentation.pptx --render out/render.json --json out/render_check.json
python "$SKILL/scripts/scan_placeholders.py" --deck out/presentation.pptx --plan work/plan.json \
  --result out/result.json --json out/placeholder_scan.json
# 9 组装（合同字段按 case.json 对齐；content_map.change_log 并入；任一 hard 没过 → partial）
python "$SKILL/scripts/make_result.py" --case-id "$CASE" --case /input/case.json \
  --deck out/presentation.pptx --plan work/plan.json \
  --check out/check.json --numbers out/numbers_check.json --narrative work/narrative_check.json \
  --evidence-check out/evidence_check.json --inherit out/inherit.json --render out/render.json \
  --render-check out/render_check.json --workorder-report work/workorder_report.json \
  --content-map out/content_map.json --out out/result.json
```

> `--workorder-report` 不给也不会漏：`make_result.py` 会按「当前目录 → 计划文件所在目录」找
> `workorder_report.json` 并标 `report_source=auto-discovered`（评测台的 recipe 就不传这个参数）。
> `make_result.py --case` 未给且 `/input/case.json` 存在时也会自动读取合同字段清单。

### 输入 / 输出

| | 内容 |
|---|---|
| 输入 | `case.json`（固定页数 `slide_count` / 受众 / 时长 / `output_contract`）、论文 PDF 或纯文本材料（`/input/material.json` 若含 `page_text`/`sections`/`figures` 可直接当 `paper.json`）、目标模板或起始稿件、可选工单 |
| 中间产物 | `paper.json`、`slot_plan.json`、`template_map.json`、`workorder_report.json` |
| 输出 | `presentation.pptx`（可编辑）、真实导出的 `presentation.pdf` + 逐页 PNG、`content_map.json`（页级主张+来源+`change_log`）、七份检查报告（含 `placeholder_scan.json`）、`result.json`（按 `case.json` 的 `output_contract` 对齐的合同字段在根层 + `change_log` + `version_record`）与 `version_record.json` |

### 关键流程（每步都能独立跑、都带退出码）

六道核验各自回答一个**别人打不穿的问题**：

| 判据 | 它回答的问题 | 为什么不用更简单的办法 |
|---|---|---|
| `validate_plan` | 版式名/占位符 idx 真的在模板里吗；页数是否等于 case 固定页数 | 抄错名字在 pptx 里可能仍能打开，只有对表才看得出来；`--case` 按 `slide_count` 精确相等核对，不只看 `max_slides` 上限 |
| `validate_narrative` | 主线四要素齐吗、顺序对吗、讲稿讲得完吗 | 页序与叙事角色是**判断**，只能靠显式词表 + 不变量 |
| `audit_numbers` | 页面上每个数字都能回原文找到吗 | 整句引文核验抓不到"引文对、数字改" |
| `verify_evidence` | 引文真在那页吗、图表标签真存在吗 | 不重开 PDF 就只能信计划的自述 |
| `check_inheritance` | 母版血缘是真的吗 | 只比版式名会假阳性（内置模板也有同名版式）；只比主题**字节**哈希会被"另存一次"误伤 |
| `check_render` | 导出物到底是什么样 | 它是**从磁盘重开 PDF** 读字体表/包围盒/图片框，不看"我们打算导成什么" |
| `make_result` | 合同字段齐吗、改动可回退吗 | 合同清单取自 `case.json.output_contract`（缺的写 `null` 并降 `partial`）；`content_map.change_log` 逐页 `before`/`after` 并入 `result.change_log` |

### 适用 / 不适用

- 适用：文本型材料（PDF 有文字层）+ 既定模板或起始稿件；10 分钟内能讲完的学术汇报。
- 不适用：扫描件（需先 OCR）；纯数据可视化算法设计；语言润色；PPT 软件本身开发。
- 缺件时的口径：没有渲染器 → `no_renderer` + `not_rendered`；没有源材料 → 数字与引文 `not_checked`；
  模板与内置默认无法区分 → `insufficient_evidence`。**这三种都不是"通过"。**

---

## 好效果

### 端到端实测（一条命令可复跑）

```bash
python tests/e2e.py --out tmp/demo          # 从合成论文 PDF 走到 result.json，17 步
python tests/selftest.py                    # 88 条成对断言（好产物 pass / 坏产物 fail）
python examples/minimal/run_example.py --out tmp/minimal   # 最小示例：4 步全 rc=0
```

`tests/e2e.py` 实测（2026-12-20 本机复跑，Windows + WPS COM 14.0 渲染，PyMuPDF 2.1 / python-pptx 1.0.2 / Pillow 12.3.0）：

| 段 | 指标 | 实测值 |
|---|---|---|
| A 从 PDF 出发 | `extract_paper` 抽出章节 / 图 / 页 | 4 / 1 / 4 |
| | `plan_assist` 骨架页数 / 用图 / 回查过的引文 | 7 / 1 / 5 |
| | `plan_assist` 读取 case 后 | `deck.minutes=4`、`audience=组会（同行）`、封面副标题 `组会（同行） · 4 分钟`、`roles=7`、`mainline=true`（R3） |
| B 成稿与核验 | `validate_plan` / `validate_narrative` | pass / pass |
| | 数字可溯源 | 38 个数字里 **31 个逐字命中 + 1 条声明例外 + 3 个化学式下标（`SnO2`）+ 3 个定位符**；`numbers_unchecked=0`（**每个数字都有归类，没有"不判"的漏网**）；**high=0 / medium=0 / low=0** |
| | 产物页数 / 与计划一致 | 7 / `pages_match_plan=true`，`surplus_deck_pages=0` |
| | 工单账本 | 5 条：**2 条 `done`**（W01 `set_subtitle_from_case` 确认已有受众+时长、`kept_existing=true`；W02 `set_title`）、2 条 `not_applicable`（无页脚占位符 / 指向第 99 页）、1 条 `refused_by_policy`（压字号违规要求）—— **3 条未落地全部进 `exceptions`** |
| | `check_deck` | pass，**errors=0** |
| | 引文核验 | pass，7 条证据全部落在所声明的页上 |
| | 母版血缘 | `lineage_state=verified` |
| | 渲染 | `wps-com`，7 页 |
| | 重开 PDF 实测 | 页面 720×540 pt，宽高比 1.3333 == 画布；字体 `SimSun`/`Calibri`/`ArialMT` **全部已内嵌**；**文字出界 0 处、图片被裁 0 张** |
| | `result.json` | **`status=partial`**，32 条 `compliance_checks`，hard 失败 **1**（`workorder_items_resolved`），`exceptions` **3** 条 —— **全部是工单条目，条目数 == 工单未落地数** |
| | 可核验性 / 版本 | `change_log` 31 条（含 7 条 `evidence_note`：页级来源写入讲稿备注）；`version_record` 交付件 sha256 与 `editable_source.sha256` 一致，`version_record.json` 同目录落盘，`rollback.available=true` |
| | 产物体积 | pptx 57,213 B；PDF 120,628 B；result.json 34,727 B |

> 为什么端到端是 `partial` 而不是 `ok`：这份自检工单里**故意**放了 1 条违规要求（把字号压到 9pt 以下），
> 本就是"不该执行"的条目 —— 如实拒绝，`status` 就该是 `partial`。
> `ok` 的语义是"**所有能做的都做了、能核的都核了**"，不是"我没发现问题"。

> 三个 0 不是"没测出东西"的 0：`tests/selftest.py` 里对应的三条注入
> （PPT 里放一段未内嵌的 base-14 文字 / 往页面右下角贴一行越界文字 / 放一张超出页面的图）
> 都让同一个计数器变成 1 并使断言失败。**先证明它会红，才敢报它 0。**

### 与基础 Agent 的对照（同输入同模板）

本包不是"更会写文案"，差别在于**同一批退化有没有人拦**。下表是 88 条成对断言里的代表项：
左列是注入的坏产物，右列是**检查器实测输出的**判定（`tests/selftest.py` 报告里的原文截取）。

| 注入的坏产物 | 判据 / 实测输出 |
|---|---|
| 把摘要整段塞进一页（720 字） | `slide_overdense`：可见文字 > 上限 520 |
| `91.2%` 写成 `91%` | `numeric_rounding`："源材料为 91.2（相对差 0.22%）—— 疑似按印象取整" |
| `78.5%` 换成 `47.9%` | `numeric_not_found` |
| `1000 h` 写成 `10000 h` | `numeric_scale` |
| 片子上塞一个计划里没有的 `99.9%` | `deck_numbers_not_in_plan`：`[{"slide": 2, "token": "99.9"}]` |
| 图注写"图 2"而 label 是 Figure 1 | `figure_caption_label_mismatch` |
| 计划说 figure 页但既没图也没说明 | `figure 页既没有真实图片 path，也没有 unavailable_reason` |
| 标题写 90 字长句 | `no_text_overflow`："第 [1] 页有文本溢出" |
| 就地编辑多出一页 | `slide_count_matches_plan`："产物实际 8 页 != 计划 7 页" |
| 起始稿件 9 页 vs 计划 7 页 | `surplus_deck_pages=2`，`pages_match_plan=false`（不静默删页） |
| 图与正文叠在同一处（文字压在柱状图上） | `no_shape_overlap`："1 处形状重叠（文字压在图上/字压在字上，这一页基本废了）" |
| 图片横向拉宽 1.6 倍 | `图片 'Picture 3' 被拉伸（原始比例 1.778，实际 2.844）` |
| 导出 PDF 少一页 / 页面被拉高 | `render_page_count_matches_deck` / `render_page_size_matches_canvas` |
| 导出后右下角文字越界 | `render_text_within_page`："1 处文字超出页面" |
| PDF 里塞一段 base-14 未内嵌字体 | `render_fonts_embedded`："1 个字体未内嵌，换台机器打开会被替换" |
| 图片摆放框超出页面 | `render_images_not_clipped`："有图片摆放框超出页面（被裁掉）" |
| 把 PDF 里 Calibri 改名 | `render_font_substituted`（soft，写明替代字体） |
| 引文换成原文没有的句子 | `quote_not_found`（high）；而标签写法不同只判 `warn`，**不升格为 fail**（防假警报） |
| 拿另一个主题的模板核血缘 | `lineage_state=not_verified`；与内置默认无法区分时 `insufficient_evidence`（**绝不写 verified**） |
| 带 hard 违约的 check 交给组装 | `result.status=partial`（不是 ok） |
| 数字判 high 的产物交给组装 | `status=partial` 且点名 `numbers_traceable` |
| 产物路径不存在 | `status=failed`（不可交付就是 failed） |
| **产物 0 字节**（路径还在） | `status=failed`，`hard_failed=[artifact_openable, artifact_not_empty, deck_pages_match_evidence]`，`openable=False`（旧版只看路径在不在 → 报 `ok`） |
| **产物换成垃圾字节** | `status=failed`：`可编辑产物**打不开**` |
| **产物换成 2 页合法 pptx**（check.json 说 7 页） | `status=partial` + `exceptions`：`产物实际 2 页，与 check.json 记录 7 页 / 计划 7 页 不符 —— 交付的不是被检查过的那个文件` |
| **`钝化组初始 PCE99.9%`**（前面贴着字母的编造数字） | `numeric_mismatch`：`源材料附近为 91.2（相对差 9.5%）` —— 不再被"化学式豁免"吞掉 |
| **`PCE42.2%`** | `numeric_not_found` |
| **正文改成竖直居中、图放进中段带** | `no_shape_overlap` 报 3 处重叠（旧版按顶对齐算高度，看不到中间那段，会判"无重叠"） |
| **把 `bodyPr@anchor` 改成非法值** | `no_shape_overlap` 报"锚点判不出来，重叠**未核**"（**unknown 不许判 pass**） |
| **7 页全清空、页数一个不动** | `deck_content_matches_plan` 判 fail 并点名空页；`status=partial` —— 页数对不等于内容在 |
| **`numbers` 报告保留了 `formula_tokens=3` 却删掉豁免清单** | `numbers_traceable` 判 fail：「豁免的数字不可见，等于拿「是化学式」当免检牌」 |
| **容器里没有 `PyMuPDF`**（用同名 stub 提前劫持 import） | `check_render` → `status=not_available`、rc=3、`degraded=['pymupdf']`（不崩在 import 行）；接到 `make_result` 后 `status=partial` + `degraded` 进 `uncertainty`/`exceptions` |
| **容器里没有 `python-pptx`** | `build_deck` / `check_deck` / `template_autopsy` / `check_inheritance` 全部 `status=not_available` + rc=3 + `degraded` 点名，**不产出一个"看起来成功"的空结果** |
| **工单里有 `refused_by_policy` / `unreadable` / `not_applicable`** | `result.json` 的 `exceptions` 逐条出现 `workorder:W01/W03/W04/W05`，**条目数 == 未落地数**；`status=partial`（被拒/读不懂） |
| **所有未落地条目都是 `not_applicable`** | 如实记 5 条 exception，但 `status` 仍是 `ok` —— 正当不适用不许被当成缺陷降级 |
| **调用方没传 `--workorder-report`** | 自动就地找到 `work/workorder_report.json`（`report_source=auto-discovered`），未落地条目照样进 `exceptions` |

### 这一轮里被判据（和眼睛）逼出来的一个真缺陷

第一版产物在「结果页」把两条要点**画在柱状图上面**，而当时六道检查全绿 ——
没有一条判据看"形状之间有没有重叠"：文字在版心内、图等比、字体已内嵌，逐条都合法。
是**打开渲染出来的 PNG 看**才发现的（这也是为什么本包坚持"导出后要有 PNG 可看"）。
随后修了三处：

1. `build_deck.py` 就地编辑：正文非空时**图只放正文下方**，预留高度 = 正文实际高度 + 0.12 in；
   排不下就不放图并如实报（宁可少一张图，不要一页废纸）；图文并排请改走新建页的 `layout_figure` 分栏。
2. `check_deck.py` 新增 hard 判据 `no_shape_overlap`：交集面积 / 较小形状面积 > 2% 即失败；
   比的是**文字实际占用的高度**（与溢出判据同一套度量），否则"图放在占位符下半部"这种
   合法排版会被误报 —— 这条假警报在实现过程中真出现过一次，已修。
3. `tests/mutate.py` 加了对应注入（`overlap_textbox`），让这条判据也有"坏产物会红"的证明。

记在这里是因为它正好是本题点名的失败类型：**页面已经废了，而所有自动判据都通过。**

### 独立盲审打穿的三处（都已改，并各自配了负向注入）

交付前有一轮独立盲审，故意用"报告说没问题、产物其实坏了"的三个探针打这个包，打穿了三处：

1. **组装器只看路径存不存在**：产物删掉会 `failed`（✔），但 0 字节 / 垃圾字节 / 换成 2 页的合法 pptx
   全都照报 `status=ok`、`exceptions` 里还写"未发现缺件"。
   现在 `make_result.py` 会**打开产物**（pptx 数页、PDF 数页），页数与 `check.json` 记录、计划页数三方比对；
   打不开 / 0 字节 / 页数不符 → 至少 `partial`，且**删掉了 `{"item":"none","reason":"未发现缺件…"}` 这类自证清白条目**。
2. **"前面是字母"被当成化学式豁免**：`PCE99.9%` 这种贴着字母的编造数字既不判过也不判错，整链逃逸；
   而我自己产物里 3 个真测量值（`PCE22.4%`）正是这样被放过的。
   现在豁免收窄到真下标形态，且每个被豁免的数字都在报告里单独可见；`numbers_unchecked` 必须为 0。
3. **重叠判据隐含假设"正文顶对齐"** —— 只有两种页会掉进去，但恰好都能掉：
   母版实测（`prs.slide_masters[0].placeholders` 逐个读 `bodyPr@anchor`）是
   **标题位 `ctr` / 正文位 `None`（规范默认 `t`，顶对齐）**；`Section Header` 与 `Comparison` 两个版式的正文位是 `b`，
   `Content with Caption` / `Picture with Caption` 的标题位也是 `b`；而 deck 可以在形状上**显式**写 `ctr`。
   所以旧判据真错的是两处更窄的口子：**① 正文被显式设成居中 ② 用了 `b` 的版式**（不是"母版正文居中"）。
   盲验把正文设成居中后（图没动），两条要点被柱状图切穿，而 `check_deck` 与 `check_render` 双双 pass。
   现在 `text_extent()` 读 `vertical_anchor` 按 `t/ctr/b/just/dist` 算真实占用，读不到锚点记 `unknown`，
   **unknown 一律不许判 pass**；`build_deck.py` 放图也按文字真实底边算可用高度。

### 第二轮盲审又打穿三处（都已改，并各自配了注入）

1. **页数对、内容全空 → `status=ok`**（盲验说"仍开着的一维"）：`make_result.py` 只核"可打开 + 页数一致"，
   于是把 7 页文字全清空、图全删的产物照样交出 `content_map` 里 7 条页级主张。
   现在 `deck_content()` 从磁盘**逐页反读**标题/字数/图片/表格，与计划逐页比：
   空页、正文近乎为空、计划有图而页面无图 → `deck_content_matches_plan` 判 hard fail 并点名页号。
2. **豁免不可见**：`numbers_traceable` 的说明以前只有 total/verified，读者看不出被豁免的数字去哪了；
   现在 `formula_subscripts` 逐条列出（`SnO2(2，化学式下标（Sn+O）)` 这种），
   而且**计数与清单不符**（`formula_tokens=3` 但清单空）直接判 fail —— 豁免不是免检牌。
3. **顶层裸 import**：`python-pptx` / `PyMuPDF` / `Pillow` 原来都是模块顶层 `import`，容器里缺任何一个
   都会让脚本崩在 import 行，连"我做不到"都说不出来。现在统一走 `scripts/_deps.py` 软导入：
   缺库 → `status=not_available` + rc=3 + `degraded:[{library,reason,impact}]`，
   `make_result.py` 汇总进 `result.json.degraded` / `uncertainty` / `exceptions`；
   有 PDF 却读不了（缺 PyMuPDF）时 `render_pdf_reverified` 判 **hard**。
   顺带修掉两个"import 期求值"的地雷：`add_box(shape=MSO_SHAPE.RECTANGLE)` 与
   `add_text(align=PP_ALIGN.LEFT)` 的默认参数会在缺库时把 `import build_deck` 直接炸掉
   （而 `check_deck` 借了它的 `wrap_count`，会被连坐）—— 默认值改到函数体里取。

### 第三处（评测台点的）：工单未执行的条目只活在中间产物里

评测台原话：工单里 3 条没执行/被拒的条目（`unreadable` 1、`refused_by_policy` 1、页脚 `not_applicable` 1）
**只活在 `work/workorder_report.json`**，而 `result.json` 里 `exceptions=[]`、关键词 0 命中 ——
**`status=ok` 读起来像"工单全做了"**。

这与上面三条是同一个病根：真实情况在中间产物里，而对外交付的那份报告读起来"全好"。修法：

1. `make_result.py` 新增 `--workorder-report`，并且**没给就自己找**
   （当前目录 → 计划文件目录的 `workorder_report.json`，标 `report_source=auto-discovered`）；
2. 每条 `state != done` 的条目都落一条 exception：`{"item":"workorder:W04","reason":"refused_by_policy: …","detail":"<原要求原文>","action":"未执行（按策略拒绝）…"}`；
3. 新增判据 `workorder_items_resolved`（hard）与 `workorder_items_not_applicable`（info）；
   `result.json` 多一个 `workorder` 账本（条目总数 / 未落地数 / blocking / not_applicable / by_state）；
4. **口径收窄**：只有 `refused_by_policy` / `unreadable` 让 status 降 `partial`；
   `not_applicable` 如实记但**不降级**（过度降级和漏报一样是报告不实）；
5. 顺手把"未核即 ok"的洞一并堵上：`numbers_traceable` 的 `not_checked` 与"审计未运行"、
   `narrative_chain_valid` 的"叙事校验未运行"都从 soft 改成 **hard** ——
   `ok` 的语义是"所有能做的都做了、能核的都核了"，不是"我没发现问题"。

### 第四处（round-1）：合同字段 / 改动记录 / 固定页数 / 工单步骤的四个缺口

对照公开契约（`/input/case.json`、`material.json`、`artifacts/slide-workorder.json`、
`target-template.pptx`、`editing/starting-deck.pptx`）补齐的四处低风险缺口：

1. **合同字段按 `case.json` 对齐**：`make_result.py` 新增 `--case`（未给且 `/input/case.json`
   存在时自动读取），读 `output_contract` 的多种形态（list / dict / `fields` / `required`）得到字段清单；
   根层缺的字段显式写 `null`，由合同自检记 `contract_fields_hollow` 并把 `status` 降为 `partial`；
   `summary.contract_fields_source` 记来源（`case.json:output_contract` / `builtin_default`）。
2. **`content_map.change_log` 并入 `result.json`**：`build_deck.py --map-out` 写出的
   `content_map.json` 现在带 `change_log`（逐页逐占位符 `before`/`after`）；
   `make_result.py --content-map` 把它展开进 `result.change_log`（给了但无 `change_log` 记 exception）。
3. **固定页数精确核对**：`validate_plan.py --case` 按 `case.json` 的 `slide_count` 要求计划页数
   **精确相等**（`deck.slide_count` 若声明也精确核对）；`plan_assist.py` 读 `slide_count` 写进
   `deck.slide_count` 与页数预算，SKILL 不再硬编码 `--max-slides 10`。
4. **工单步骤进 Workflow**：`SKILL.md` 新增「读工单」一步（`workorder_run.py --case /input/case.json
   --out "$W/workorder_report.json"`，自动发现工单与 `slide_count`），并在就地编辑与从模板新建
   **两个分支**都把 `--workorder-report` 传给 `build_deck.py`；未落地条目照旧逐条进
   `result.json.exceptions`（`workorder:<id>`），`result.workorder` 账本与 `content_map.change_log`
   的 `workorder_applied` 一起可核。
   另加 `/input` 公开路径探针与 `material.json` 回退说明（含 `page_text`/`sections`/`figures` 时可直接当
   `paper.json`），并删除 `GITHUB_URL.txt` 第二行非文件路径的相对路径。

以上每项都有成对断言钉住（selftest 63 → 67 条：case 固定页数不等、`plan_assist` 读 `slide_count`、
自定义合同多字段→`null`+`partial`、`content_map` 无 `change_log` 记 exception）。

### 第五处（R2）：残留占位符 / 输入自动发现 / 最小示例

对照调研点名的三个缺口（不重写既有六道核验）：

1. **`scripts/scan_placeholders.py`（残留占位符扫描）**：纯 stdlib 读 pptx 的 zip + XML
   （不依赖 python-pptx，缺库照样能查），扫最终 deck 的页文本 + 讲稿、计划的页面字段、
   `result.content_map[].claim`；模式覆盖 lorem ipsum / TODO / TBD / TBC / FIXME / PLACEHOLDER /
   xxx / `[insert …]` / `<placeholder>` / `{{…}}` / 待填写·待补充·待替换。命中 → `status=fail`（rc=1）
   并记录 `source / slide / field / pattern / match`；输入打不开 → rc=2、`status=error`（**不是通过**）。
   `make_result.py` 新增 `--placeholder-scan`，未给时按「cwd/计划目录找 `placeholder_scan.json` →
   就地扫 deck+plan」回退；结果里新增 hard 检查 `placeholder_residue` 与 `placeholder_scan` 账本，
   残留 → `status=partial` 并逐条进 `exceptions`。
2. **`scripts/discover.py`（输入自动发现）**：没显式给路径时按「显式参数 > case/workorder 内路径引用 >
   目录扫描」找模板 / 起始稿件 / paper / 工单；同级多候选判 `ambiguous`（`path=null`，不猜）、
   找不到判 `not_found` 并写明**如实降级**的 `next_action`；显式路径不存在时**不拿目录里别的文件顶替**；
   产物目录（`output/`、`work/`、`tmp/`、`preview/`）与 `*_report.json` 不当输入；未知 pptx 不猜角色。
3. **`examples/minimal/`（最小可跑示例）**：`plan.json`（6 页纯文本计划）+ `run_example.py`
   （`validate_narrative → build_deck → check_deck → scan_placeholders` 一键跑）+
   `sample_output.json`（本机实跑示意输出：4 步 rc=0、6 页、55 段文本、0 命中、44019 B）。
   另有 `examples/minimal/README.md` 说明"能证明/不能证明什么"。

**实测（2026-12-20 本机，R3 后）**：`tests/selftest.py` **88/88、rc=0**（R3 新增 7 条：
`plan_assist_case_metadata` / `plan_assist_material_shapes` / `workorder_subtitle_derived` /
`version_record_fingerprint` / `evidence_notes_in_delivery` /
`evidence_locator_not_false_green` / `evidence_log_not_false_green`，全部成对）；P6 的 81 条基础断言
（占位符 6、discover 7、最小示例 1 等）全部保留且仍过；P6：显式 `placeholder_scan` 报 `status=error`（无法运行）→
`placeholder_residue=unknown/soft`、`status=ok`、无 `compliance check failed`，真扫到残留仍 fail/hard；
`tests/e2e.py` **17 步全 rc=0**（`B14.scan_placeholders`，干净产物 0 命中）；注入 7 种占位符到 deck
第 3 页 → 7 处命中、`placeholder_residue=fail`。

### R3（2026-12-20）：可核验性、计划输入边界与工单派生

1. **`plan_assist.py` 读全 case 约束 + 归一化 material.json 形态**：
   - `minutes` 兼容 `duration_min` / `duration` / `time_limit` / 中文 `时长`（旧代码只认
     `duration_min`，对公开夹具的 `minutes=4` 会静默默认成 12 分钟）；`audience` 兼容中文/对象/列表；
     写入 `deck.minutes`、`deck.audience`，仅当两者都是 case 事实时才生成封面副标题
     `受众 · N 分钟`（缺任一留空，不编造）。
   - `material.json` 的 `page_text`（list / dict / `{page,text}` 记录）、`sections`（list 或 dict，
     `heading/content` 等别名）、`figures/tables`（list 或 dict，`image/path/file` 等别名，相对图路径
     按文件目录解析）统一归一化成 `paper.json`；缺 `sections` 时按页文本合成章节并记
     `sections_from_pages=true`（原样保留文本，不合成科学结论）。
   - 四类章节齐全时从原文派生 `deck.mainline` 与每页 `role`，并给内容页生成草稿 claim/notes；
     缺章节仍留 warning 让模型补，叙事校验不会假绿。
2. **工单派生副标题 `set_subtitle_from_case`**：`封面副标题写明受众与时长` 不再落
   `unreadable`，而是从 plan/case 的 audience/minutes 确定性派生；已有副标题已满足时保留并记
   `kept_existing=true`，缺 case 事实时 `needs_human` 不编造；显式 `封面副标题改为 X` 仍走普通
   `set_subtitle` 原样取值（自检有正反例钉住）。
3. **页级来源写入讲稿备注 + 空页脚占位符**：就地编辑/新建两条路径都把 `evidence` 的
   `来源：…` 追加到 notes（已有则不重复），并填入存在且为空的模板 `FOOTER` 占位符（不覆盖模板
   固定页脚）；`content_map.change_log` 记 `kind=evidence_note` / `evidence_footer` before/after。
4. **版本记录**：`make_result.py` 在 `result.json` 增 `version_record`（交付 pptx/pdf 的
   sha256/bytes/pages、case/plan/template/content_map/各检查报告输入指纹、change_log 条数与
   revised_slides、`rollback.available` 与策略）并同目录写 `version_record.json`；不替代合同字段。
5. **假绿防线（R3 盲验整改）**：`make_result.py` 反读最终 deck 的 notes/页面，逐页核对计划有
   `evidence` 的页是否真有 `来源：…`（`evidence_locator_present` hard），并核对 in-place
   `change_log` 是否真有 `evidence_note` 记录；任一缺失/仅删台账都会写 exception 并降
   `partial`，不再出现“删掉备注/页脚或删掉 evidence 记录仍 status=ok”；`content_map` 给了但缺
   `change_log` 也以 `change_log_present` hard 降级。缺 audience/minutes 的 case 不再写
   默认 12 分钟/默认受众（留空，工单派生遇缺字段落 `needs_human` 不编造）。二轮盲验整改：
   `sections` dict 的 `heading/content` 真正映射为 title/text；只删 `evidence_footer` 台账、
   单删 notes 来源或把来源改成 `被篡改 p.99` 都会被 `evidence_locator_present` 抓到
   （来源行按计划 evidence 精确比对）；工单改写进 `change_log.workorder_changes` 并可回退；
   工单还要求汇报人/日期/单位等未覆盖字段时落 `needs_human` 不假装整条落地；空页脚来源行
   10pt 不再触发字体下限告警。三轮盲验整改：`verify_evidence` 支持 `figures/tables` dict 与
   page_text dict record；`make_result` 采用 `check_deck.placeholder_filled` 的逐页 hard 结果
   （正文/标题/副标题任一为空即 partial，页脚/日期/页码 chrome 不计）；页脚来源行与 notes 一样
   按计划 evidence 精确比对（清空/篡改都抓）；`find_quote` 修复 `is not` 身份比较丢含空白短句；
   `new_from_template` 图页移除空 body 占位符、closing 填/删空 subtitle、来源行统一 10pt；
   `needs_human`/未执行工单计入 `workorder_items_resolved` hard 降级。

**R3 实测（2026-12-20 本机）**：`tests/selftest.py` **88/88、rc=0**（新增 7 条断言：
`plan.plan_assist_case_metadata`、`plan.plan_assist_material_shapes`、
`workorder.subtitle_from_case_derived`、`result.version_record_fingerprint`、
`result.evidence_notes_written`、`result.evidence_locator_not_false_green`、
`result.evidence_log_not_false_green`，全部成对：基线 pass / 注入 fail）；`tests/e2e.py` 17 步全 rc=0，
正常工艺样本 before→after：`plan_draft` 从 `minutes` 缺失/0 role/no mainline/空副标题变为
`minutes=4`/7 role/mainline/副标题 `组会（同行） · 4 分钟`；工单 W01 `unreadable→done`
（exceptions 4→3）；deck notes_chars 248→333（+7 条 evidence_note）；`result.json` 新增
`version_record` 且 delivery sha256 == editable_source sha256（`version_record.json` 同步落盘）；
workorder 执行也记入 `change_log`（含 W01/W02 的 before/after，共 33 条）；
deck 57,044→57,213 B，PDF 120,628 B（16:9 7 页，渲染 0 出界/0 裁切/字体内嵌不变），
`result.status` 仍 `partial`（仅因故意保留的 W04 违规拒绝）。R3 同时吸收独立盲验发现：
缺 audience/minutes 的 case 不再写默认 12 分钟/默认受众；`封面副标题改为 写明受众与时长`
仍按字面值而非派生；删掉最终 deck 的来源或删掉 change_log 的 evidence_note 后
make_result 会以 `evidence_locator_present=fail` + exception 降 `partial`，不再假绿。

### 已知短板（如实列，不藏）

1. **`plan_assist.py` 能派生但仍不是成稿**：它给页序、回查过的证据锚点、case 的
   audience/minutes、从真实章节派生的 role/mainline 与草稿 notes，但不替模型按模板选
   `layout`/`placeholders`，也不保证每篇论文都能识别出四类章节；缺章节时
   `validate_narrative.py` 仍会如实 fail，模型必须补写并打磨文案/讲稿。
2. **数字审计只比数字本身**：同一页有两个相近的数时，它只能证明"这个数在源材料里出现过"，
   不能证明"引用它的语境正确"。这类需要人看一眼（报告里 `numeric_mismatch` 就是给这一步留的）。
3. **化学式下标按形态判，不是按"前面有字母"判**：`SnO2` 的 2 记 `formula_subscript` 并**逐条列出式样与理由**
   （三条同时成立才算：纯整数、紧邻字母串能切成合法元素块、数字后不是 `. % 数字`）；
   带小数点的测量值（`PCE22.4%`）一律照常溯源，不再有"前面有字母就放过"的缺口。
   盲区仍在：形如 `TiO2` 的**真化学式里写错的数字**与合法下标无法区分，只能靠 `formula_subscript` 逐条可见 
   让人一眼扫过。
4. **字体替换只到"名字对不对"**：未内嵌判 hard；CJK 回退（主题 Calibri → 实际 SimSun）判 soft 并记明，
   因为这在中文环境里不可避免 —— 换机器是否变样，只能靠 soft 记录提醒。
5. **`--paper` 必须是能抽文字的材料**：扫描件不 OCR 就会全判 not_found，那是 OCR 问题不是页面问题，
   报告里会这么写，但不会替你去 OCR。
6. **内容核验看的是"有没有"不是"对不对"**：`deck_content_matches_plan` 只能确认每页有标题/正文/图、
   且计划要图的页真有图；它**不能**判断页面文字是否等于 `claim`（那是叙事语义，属模型判断）。
7. **缺库时如实降级，但能力确实没了**：容器里没有 `python-pptx` 就没有建稿/体检/血缘，
   没有 `PyMuPDF` 就没有数字反核与导出件核验 —— 本包只会把它们标成 `not_available` / `degraded`，
   不会自己实现一个 pptx 读写器。这类案例需要平台镜像里补齐依赖，或接受 `partial`。
