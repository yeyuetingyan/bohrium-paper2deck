# STATUS · t2-citecheck（返修版）

- 更新日期：2026-12-22
- 状态：**返修任务书七项已实施；本轮独立子代理盲验通过（返修轮最终结论：通过，公开链接内容需 lead 同步 repo-sync）；未提交（任何情况下不得由本包作者提交）**。
- 任务：`bohrium\status\TASK-P3-REVISION-2026-12-22.md`（优先级最高；历史得分 74.33，余 3 笔）。

## 本轮新增 / 修改

1. 官方清单/六类问题对齐：
   - finding 增 `location`、`original_text`、`verdict`、`severity`、`suggestion`、`category`/`categories`、`citation_exists`、`citation_supports`、`support_level`、`verbatim_quote`；`citation_exists=false` 与 `citation_supports=false` 分开（编造引用不伪造 locator）。
   - 六类问题固定键 `fact_check / citation_support / method_design / statistical_reporting / argument_chain / academic_norms`，`summary.categories` 与 `summary.category_counts` 全量输出；显式 `category/categories` 优先，否则问题类型+关键词规则；`report.md` 表头改为位置/原文/类别/判定/严重度/引用存在/引用支持/修改建议，并加六类计数。
   - `result.json` 增 `itemized_checklist`、`categories`、`category_counts`、`citation_exists_vs_supports`。
   - `cite_check.py` 强化官方字段、六类键与 categories 合法性检查；`cite_verify.py`/`cite_prep.py` 支持显式 claim 分类与六类夹具。
2. 新增 `EVIDENCE-GAIN.md` 与 `evidence-gain/`（`t2-gain.json` / `t2-base.json` / `t2-skill.json`）；新增 `scripts/gain_compare.py`（确定性无 Skill 基线，非平台分数）。
3. 新增 `examples/minimal/`（`README.md`、`case.json`、`task.md`、`manuscript.md`、`sources.json`、`sample_output.md`，显式标注 **示例，非正式案例结果**）。
4. 新增 `RUNBOOK.md`（完整调用/输入输出/关键方法/适用条件/限制/失败处理/自查/脚本资源表）。
5. `SKILL.md` 新增 `## 适用条件`、`## 异常处理`，Validation 计数更新为 30/30；`SUBMISSION.md` 补齐官方清单/六类/增益/交付材料与“评审无需登录即可打开”链接；`README.md` 补返修版说明。
6. 自检：`tests/selftest.py` → **30/30 checks passed，rc=0**（新增官方字段/`citation_exists` vs `citation_supports`/六类全部可判断言）。
7. 增益对照结果（净变化）：问题召回 **+100.0 pp**、定位召回 **+100.0 pp**、误判支持 **−2**、概念混淆 **−2**、官方字段完成度 **+90.0 pp**；人工返工 **−34 条**、重跑轮次 **−1**；墙钟 **+0.6163 s**。详见 `EVIDENCE-GAIN.md` 与 `evidence-gain/t2-gain.json`。
8. 包体预检（作者计数，最终）：**28 文件，总 161,512 B，最大单文件 23,650 B（scripts/cite_verify.py）**；无二进制扩展名、无 `__pycache__`、无符号链接，均 ≤ 上限。

## 已有盲验与三关

- 此前 R1/R2/R3 盲验已通过：`bohrium\status\BLIND-T2-citecheck-2026-12-22.md`（详见 R3 节）。
- 本轮返修后独立子代理盲验已通过（`## 返修轮盲验（2026-12-22）`，最终结论：通过；30/30 rc=0、盲验时点包体 28/161,271/23,650 与当时 STATUS 一致；官方清单/六类/citation_exists-vs-supports 经独立夹具与 3 个代码变异复验）。公开链接可未登录打开但内容仍是旧版，需 lead 发布 `repo-sync\p3\t2-citecheck` 同步。
- 包体：≤50 文件 / 单文件 ≤500KB / 总 ≤2MB / 纯文本 / 无 `__pycache__` 全部通过。

## 已知边界

- 支持度仍为保守词面相似度 + 逐字引文匹配；语义蕴含、同义改写、跨段综合需人工复核；六类分类为确定性规则+显式标注。
- 不联网核对 DOI/撤稿/期刊元数据；仅题录/无全文来源保持 `not_verified`。
- `gain_compare.py` 的 base 是本地确定性基线（非 LLM/平台分数）；Skill 墙钟明确慢于单函数基线。
- 未触碰 `repo-sync\`、`bohrium\p2\`；未执行任何提交。
