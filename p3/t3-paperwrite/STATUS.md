# STATUS · t3-paperwrite

- 更新日期：2026-12-22
- 状态：**作者自检 + 独立盲验（R1/R2/R3/R4 最终结论：通过）+ 包体预检均已完成；未提交（任何情况下不得由本包作者提交）**。
- 任务：`bohrium\status\TASK-T3-paperwrite-2026-12-22.md` / TASK-P3-INDEX T3。

## 已完成

1. 包体：`bohrium\p3\t3-paperwrite\`
   - `SKILL.md`（合法 YAML `name: evidence-anchored-paper-writing` + 单行 `description`、编号 `## Workflow`、7 条 `## Validation`、`## Failure modes`）
   - 脚本：`scripts/common.py`、`pw_prep.py`、`pw_draft.py`、`pw_check.py`、`pw_assemble.py`
   - 测试：`tests/selftest.py`
   - 说明：`README.md`、`SUBMISSION.md`、`references/plan-schema.md`
   - 示例：`examples/demo/`（合成输入 + plan + 示意输出说明；明确标注不是正式案例）
   - `GITHUB_URL.txt`：指向计划发布路径 `.../p3/t3-paperwrite`（需 lead 发布后生效；作者未动 `repo-sync\`）
2. 自检：`tests/selftest.py` → **27/27 checks passed，rc=0**。
   - 夹具 7 条 claims：C1 supported；C2 数字缺失的未支持 claim（`number_not_in_materials`，`severity=red`，点名）；C3 缺页（`not_verified` / `missing_page`）；C4 缺数据（`not_verified` / `data_missing`）；C5 编造引用（`fabricated_citation`，红色点名）；C6 弱支持（`weak_support`，红色点名）；C7 方括号内数字 `[90%]` 保留并被数字核对抓红（`number_not_in_materials`）。
   - 断言：`unsupported_claims` 含 C2/C5/C6 且均 `severity=red`；`report.md` 含 `RED C2`/`RED C5`；`not_verified` 同时含输入缺口（M2/M3）与 claim 级记录；C1 带 locator；`manuscript.md` 可编辑；契约镜像；伪造 plan quote 与错误 citation page probe 均红；inline 引用页码不算正文数字。
   - 负向注入：C2 `verified=true` → `pw_check` 非零点名 `verified_flags_match_checks` + C2。
   - 变异测试：临时把 `SUPPORT_THRESHOLD=0.35` 改为 0 → C6 从红色翻成 supported（C2 因数字缺失仍红）；R2 独立复验另证明关闭 page/quote 检查会让 probe 翻白，证明断言非永绿。
3. 盲验修复记录（`bohrium\status\BLIND-T3-paperwrite-2026-12-22.md`，含 R1 五节 + R2 复验）：
   - R1 P0 已修：plan 自带伪造 `citations[].quote` 不再当证据（与输入源 quote 比对，`quote_mismatch` 红）；错误 citation page 不再绕过（`citation_page_mismatch` 红）；`pw_check` 不再把 plan quote 当源文。
   - R1 P1 已修：inline 引用页码 `[S1, p. 9]` 不再进入正文数字；`numbers_with_units` 不再把 `Ni-Co-3 still` 抽成 `3 s`；report 的 not_verified 可读显示 item/reason/evidence_id/claim_id；fallback 不再把 Markdown 标题和 references.json 当材料。
   - R2 P0 回归已修：`strip_citations` 只移除引用形态的方括号（`[S1]`/`[S1, p. 2]`/`[1,2]`），不再吞掉 `[90%]` 等普通方括号数字；C7 自检回归验证。
   - R2 低项：not_verified 在 claim 内与 citation 级重复项已去重（input gap 与 claim 级保留各自语义）、missing material 添加 locator、report 显示 missing_id/path、`draft_has_claims` 硬检查（0 claim 不再 pass）、fallback 标题同块剥离。
   - R3 残余已修：`strip_citations` 只剥含字母的引用形态方括号，`[95, 96, 97]` 等多数字方括号不再被吞；支持 `[S1, pp. 2-3]` 页码/范围；`pw_check` 的数字 token 取正文重抽与 draft 的并集（清空/缩小 draft.number_tokens 不能藏数字）；citation 级 not_verified 不再与 claim 级重复。R3 独立复验确认 R2 的 `[90%]` 回归、no_plan rc=1、report input_gap、fallback 标题剥离和全部 P0 均保持修复。
4. 包体预检（作者计数，最终）：**18 文件，总 99,111 B，最大单文件 17,040 B（tests/selftest.py）**；无二进制扩展名、无 `__pycache__`、无符号链接；≤50 文件 / ≤500 KB 单文件 / ≤2 MB 总量 / 纯文本全部通过。
5. 示例端到端：`examples/demo` prep 2 materials/1 citation/1 missing；2 claims：C1 supported、C2 not_verified（missing_page）；`status=partial`。

## 待办 / 未完成

- [x] R4 快速复验已完成：独立盲验最终结论 **通过**（`bohrium\status\BLIND-T3-paperwrite-2026-12-22.md` R4 节；27/27 rc=0、包体与当时 STATUS 一致；多数字方括号、页码范围、number_tokens 并集、biblio-only 去重均复验；R4 后仅 STATUS 文案变化，代码未变）。
- [ ] Lead 复核 + 包体预检确认；GitHub 发布与链接生效由 lead 在 `repo-sync\` 处理（作者未触碰 `repo-sync\`）。
- [ ] 提交：按用户指示 **一次都不要提交**；仅 lead 可通过 `tools\submit-locked.py` 操作。

## 已知边界

- 支持度是保守词面 token 重叠 + 数字出现性检查；同义改写、跨段推理、领域语义需人工复核。
- 不联网核验作者/年份/期刊/DOI 元数据，不补造缺失页/数据/全文；缺失项保留 `not_verified`。
- 输出可编辑 Markdown 与结构化 JSON，不做 Word/PDF 排版或图表渲染。
