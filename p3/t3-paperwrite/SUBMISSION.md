# SUBMISSION · evidence-anchored-paper-writing

## 好任务

学术论文写作最容易出的问题不是句子不通，而是**材料里没有的数字被写进结果、查不到的文献被写成“已有研究”、缺页的表被当成已读证据**。审稿人、导师和合作者需要的不只是“一份像论文的文本”，而是一份能逐条回到材料页码/段落/数字、能把未支持项红标出来、能继续在 Markdown 中编辑的初稿。本题要求围绕真实科研材料完成结构化写作并保留来源，这正是通用 Agent 最容易“写得顺但不可核”的地方。

## 好作品

本包把“材料 → 计划 → 可编辑稿件 → 证据核验 → 交付”做成一条可运行流水线：

- `pw_prep.py`：读取 `/input` 的 `case.json`、`task.md`、材料/文献，建立 `materials.json`：每条材料有 id、文本、页码/段落/行定位、数字 token 与 SHA-256；文献有 key/title/year/doi/page/quote；缺失页/缺数据显式进入 `missing_inputs`；无显式材料索引时把文本按段落切片，不假设内容。
- `pw_draft.py`：解析 Agent 按 `references/plan-schema.md` 写的 `work/plan.json`（章节→段落→claims + `evidence_ids` + `citations` + `numbers`），解析 inline `[S1]`/`[S1, p. 2]` 引用标记，渲染可编辑 `manuscript.md` 与 `draft.json`；没有计划时只给空骨架并标 `partial`，不伪造全文。
- `pw_check.py`：逐条 claim 核验：证据是否存在且可读、数字/单位/样本量是否出现在证据或引文文本、词面支持度是否过阈、引用键是否在文献库；`unsupported_claims` 以 `status=unsupported` + `severity=red` 点名 claim_id，缺页/缺数据/缺全文进入 `not_verified`；若草稿预填 `verified=true` 与检查冲突，硬失败退出 1。
- `pw_assemble.py`：输出 `result.json`（镜像 `case.json.output_contract`）、`manuscript.md`、`report.md`：章节层级（`level`）、图注/表注编号（`figures/tables`）与引用格式继续保留；`fact_consistency` 表登记每个数值/单位/样本量/DOI 的来源落点；`material_index` 每条材料显式列出支撑 claims、冗余、冲突与缺失；报告保留红色未支持论断与 not_verified 清单。

适用条件：输入为可读文本/CSV/JSON 材料与显式/半显式文献条目；缺失页/数据/全文不补造；输出为可继续编辑的 Markdown（不声称是 Word/PDF 排版成品）。

## 好效果

- 自检 `tests/selftest.py`：28/28 通过、rc=0。夹具同时包含：1 条 supported（C1）、1 条**数字缺失的未支持 claim**（C2，红）、1 条**缺页**（C3，not_verified `missing_page`）、1 条**缺数据**（C4，not_verified `data_missing`）、1 条**编造引用**（C5，红 `fabricated_citation`）、1 条弱支持（C6，红 `weak_support`）、1 条方括号内数字 `[90%]` 不得逃过核验的 C7（红 `number_not_in_materials`）；并含伪造 plan quote、错误 citation page、inline 引用页码不算正文数字三个回归 probe；另断言 `fact_consistency`（样本量/统计量/DOI 来源落点）、`material_index`（supports/redundancy/conflict/missing）与 `###` 子标题/Figure 1/Table 1/引用格式保留。
- 使用增益对照（`EVIDENCE-GAIN.md`，可复跑 `scripts/gain_compare.py`，原始输出 `evidence-gain/t3-*.json`）：同输入下红色召回 +100.0 pp、not_verified 召回 +100.0 pp、误绿 −3、官方能力完成度 +100.0 pp；事实表 +6 行、材料索引 +2 行；人工返工 −12 条、重跑轮次 −1，墙钟 +0.4519 s（base 为确定性无 Skill 基线，非平台分数）。
- 结果断言：`unsupported_claims` 点名 C2/C5/C6 且 `severity=red`；`report.md` 含 `RED C2`、`RED C5`；`not_verified` 同时含输入缺口与 claim 级原因；C1 带材料/引文定位；伪造 quote 与错误页码的 probe 均为红色 `quote_mismatch`/`citation_page_mismatch`。
- 负向注入：把 C2 的 `verified` 改成 `true`，`pw_check.py` 非零并点名 `verified_flags_match_checks` + `C2`；变异测试把支持阈值 0.35 改为 0 后，C6 从红色翻成 supported，而 C2 因数字仍缺失保持红色，证明断言不是永绿。
- 对使用者：可编辑 Markdown 可直接继续改；每个数字/引用/论断都能按 `result.json.evidence_claims[].locators` 回到材料页/段或文献页码；红项和 not_verified 留在流程里，降低“看似完整但无法回查”的返工。
- 边界透明：词面支持度是保守筛查，同义改写/跨段推论/领域语义需人工复核；不联网查文献元数据、不补造缺失页数据，均在 `uncertainty` 写明。
- 交付标准补齐：`RUNBOOK.md`（调用步骤/输入输出/关键方法/适用条件/限制/失败处理/自查/脚本资源表）、`examples/minimal/`（**示例，非正式案例结果**）。

## 公开作品链接

**评审无需登录即可打开：** https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t3-paperwrite

（若仓库尚未同步本返修版，以 lead 发布到 `repo-sync\p3\t3-paperwrite` 后的内容为准；本包作者未修改 `repo-sync\`。）
