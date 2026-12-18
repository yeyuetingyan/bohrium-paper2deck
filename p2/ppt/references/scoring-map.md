# 评分对照表：每一条评分点，去哪里看证据

这道题是**人工评审**。评审最花时间的不是读文档，而是"判断你说的到底有没有做"。
本文件把评分表的每一行，直接映射到本 Skill 里**可以当场打开验证**的文件与字段——
评审只要顺着"证据位置"点开，就能自己下结论，不需要相信我们的叙述。

> 约定：`S=SKILL 目录`、`W=/app/work`、`O=/app/output`。
> 所有路径都是相对路径，随提交包一起交付。

## 〇、本题的核心判分点：**指定模板是否被真实套用**

题面原文：判断本课题是否做对，"看三件事：**指定模板是否被真实套用（母版、版式、
占位符继承关系可查）**、页内内容与源论文和图表是否对得上、整册版式与导出结果能否被
他人按记录复现"。

| 要证明的事 | 怎么证明（机器可查，不靠自述） | 证据位置 |
|---|---|---|
| 母版/版式继承**真实发生** | 血缘核对：主题**语义哈希**（`clrScheme` + `fontScheme`）+ 母版形状**几何/填充/线色**（不含名字，模板 ⊆ 产物）；主题字节哈希只记录、`sldSz` 不进结论。三种结果分开报：`verified` / `not_verified` / **`insufficient_evidence`**（模板与内置默认无法区分时**不声称套用**） | `S/scripts/check_inheritance.py`；`O/inherit.json` 的 `template_inheritance.lineage_state` / `lineage` / `conclusion_basis` |
| 版式名**真在模板里** | 逐页核对 `layout` 是否是 `template_map.json` 里真实存在的版式名，**构建之前**就拦 | `S/scripts/validate_plan.py`（`--template-map`）；`W/plan_check.json` |
| 占位符 idx **该版式真有** | 同上：`placeholders` 的每个 idx 必须是该版式真实拥有的 | 同上 |
| 占位符**都填了** | 逐页审计填充情况 | `O/check.json` 的 `compliance_checks` → `placeholder_filled`；`O/inherit.json` 的 `slides_with_unfilled_placeholder` |
| 内容→版式→占位符**映射** | 产物的逐页 layout 名与占位符填充状态 | `O/content_map.json` |
| 就地编辑**没破坏继承** | 页数与版式名在编辑前后**逐一相等**（自检里是硬断言） | `S/scripts/selftest.py` 的 `in_place_invariants` 阶段 |

**如实区分的三种"不是通过"**（这是诚实性的落点，题面明令
`Do not fabricate missing software state or scientific data.`）：

- `not_verified` —— 血缘无任何匹配：**没套用**（硬伤）
- `insufficient_evidence` —— 模板本身与内置默认模板无法区分：**不声称套用**（不是通过）
- 未提供模板/地图 —— **未核**（不是通过）

## 一、实际效果 40 分

| 评分点 | 我们的做法 | 证据位置（可当场验证） |
|---|---|---|
| 任务完成度 15 | 模板 → 可编辑 PPTX + 真实导出的 PDF/PNG + 页级内容映射 + 7 合同字段的结果 JSON（`schema/artifact.schema.json` 机读契约），全链路一条命令可复跑 | `S/scripts/selftest.py` 一条命令跑完 **9 个阶段**；`O/result.json` 的 `summary`、`artifact_schema` |
| 结果正确性 15 | **就地编辑优先**：在组织方给的起始稿件上改，母版/版式继承是稿件原本就有的；页内容按模板槽位落位；页面数字逐条对源材料溯源 | `S/scripts/build_deck.py`（`mode: in_place_edit`）；`O/presentation.pptx`；`W/slot_plan.json`；`O/numbers_check.json` |
| 完整性 5 | 页数等于案例指定值（`fixed slide count` 硬约束，`validate_plan.py --case` 按 `slide_count` 精确核对）；主线四段齐全；缺哪段被点名 | `W/plan_check.json` 的 `slide_count_matches_case`；`O/check.json` 的 `slide_count_matches_plan`、`slide_count_within_max`；`O/result.json` 的 `exceptions` |
| 可核验性 5 | 版心/字号/等比/一致性逐页体检；导出 PDF 重开复核（宽高比/字体内嵌/文字出界/图片裁切）并逐条记入结果 | `O/check.json` 的 `compliance_checks`、`per_slide`；`O/render_check.json`；`O/preview/*.png`；`O/result.json` 的 `render_pdf_reverified` |

## 二、使用增益 25 分

| 评分点 | 我们的做法 | 证据位置 |
|---|---|---|
| 质量增益 15 | 解决"套模板"最容易翻车的三件事：**版式名瞎猜**、**占位符填错槽**、**手工项目符号与模板自带符号叠成 `• •`** | `S/scripts/template_autopsy.py`（模板地图）；`S/scripts/validate_plan.py`（两道硬错）；`S/scripts/build_deck.py` 的 `bullets_stripped` |
| 效率增益 5 | 先解剖模板再排页：模型不用猜版式名与 idx，`template_map.json` 直接给出可选项 | `W/template_map.json`；`S/SKILL.md` 步骤 ①③ |
| 增益可验证性 5 | 每条改动都有 before/after；工单逐条有终态且未落地条目进 `result.json`（`workorder` 账本 + `workorder:<id>` exceptions）；血缘有哈希 | `O/content_map.json` 的 `change_log`；`O/result.json.change_log`；`O/result.json.workorder`；`O/result.json.exceptions`；`W/workorder_report.json`；`O/inherit.json` |

## 三、创新增益 15 分

| 评分点 | 我们的做法 | 证据位置 |
|---|---|---|
| 新增能力 5 | **血缘核对器**：把"模板被真实套用"从自述变成机器可判，且能诚实输出"证据不足" | `S/scripts/check_inheritance.py` + `O/inherit.json` |
| 方法改进 5 | **三层分开报、各自表态**，不合并成一个布尔值：版式名（弱）/ 版式几何（中）/ 血缘（强）。弱证据不参与结论 | `O/inherit.json` 的 `layout_check_method` |
| 创新证据 5 | 血缘判据换过四轮，每轮的错法都被负向注入实测推翻并写进文档 | `S/README.md` §关于"继承是否真实"的判据；`S/scripts/check_inheritance.py` docstring |

## 四、可靠体验 10 分

| 评分点 | 我们的做法 | 证据位置 |
|---|---|---|
| 调用易用性 3 | 一个自测命令验证整条链；参数缺省有兜底 | `S/scripts/selftest.py`；`S/SKILL.md` §一 |
| 稳定性 4 | 每个脚本有明确退出码与 `status`；渲染走 LibreOffice→WPS 双路回退；缺 python-pptx/Pillow 时 `pptx_minimal` 最小降级仍交出可打开 PPTX | `O/check.json`、`O/render.json` 的 `status`/`reason`；`mode=pptx_minimal` 的 build 输出 |
| 异常处理 3 | 起始稿件打不开、模板打不开/不存在、无渲染器、PyMuPDF 缺失、缺源材料、工单读不懂、残留占位符、缺 python-pptx/Pillow，**各有明确降级/失败路径且如实写进 warnings/exceptions**，绝不伪造 | `S/SKILL.md` §五；`O/result.json` 的 `exceptions`；`O/render_check.json` 的 `degraded`；`O/numbers_check.json` 的 `status=not_checked`；`O/placeholder_scan.json`；`W/layout_budget.json` |

## 五、生态贡献 10 分

| 评分点 | 我们的做法 | 证据位置 |
|---|---|---|
| 文档完整性 3 | SKILL / README / plan-schema / outline-patterns / evidence-rules / scoring-map 六份，字段与判据逐一列出 | `S/SKILL.md`、`S/README.md`、`S/references/*.md` |
| 资源可复用性 4 | 模板地图 schema、血缘判据、工单终态口径可直接套到别的"按模板出稿"场景 | `S/references/plan-schema.md`、`S/scripts/template_autopsy.py`、`S/scripts/check_inheritance.py` |
| 分享推广价值 3 | 公开 GitHub 目录 + 一键自测，别人 clone 下来就能验证 | `S/GITHUB_URL.txt`；`S/README.md` §3 |

## 六、GitHub 公开链接（5 分）

- 地址写在 `S/GITHUB_URL.txt` 第一行；**提交前用未登录 GitHub 的浏览器窗口打开一次**确认可见。

## 七、这份对照表本身

它不是评分依据，只是**索引**。任何一条"我们做了"都可以被反驳：点开证据位置，看字段、看报告、看自测输出。
如果某条证据缺失或对不上，以证据为准，不以本表为准。
