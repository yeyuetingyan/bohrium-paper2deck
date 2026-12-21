# 评分点 → 文件 / 字段 对照

本题（学术 PPT 生成与编辑）评分维度：**实际效果 40 / 使用增益 25 / 创新增益 15 / 可靠体验 10 /
生态贡献 10**，另 GitHub 公开链接最高 +5。下表只把"评审能看到什么证据"落到具体文件与字段，
**不写自评分数**（题面：文字自述不能替代实际运行证据）。

## 实际效果 40

| 评分点 | 证据在哪 | 怎么复核 |
|---|---|---|
| 任务完成度 15：页数/页序/叙事角色/讲稿/导出件齐备 | `presentation.pptx` + `result.json.content_map[].role` + `narrative_check.json.role_map` + `render.json` | 打开 pptx 逐页对 `content_map`；`check_deck` 的 `slide_count_matches_plan` 必须 pass |
| 结果正确性 15：数字/图注/引用编号与原文一致，无编造或取整 | `numbers_check.json.by_number`（每条带 `state`/`pages`/`detail`）+ `evidence_check.json.checks` | 抽一条 `numeric_verified` 回原文页核；抽一条 `numeric_rounding` 看是否被判 high |
| 结果完整性 5：主线/页结构/图表引用/讲解逻辑/模板约束/导出渲染六类要素 | `narrative_check.json.mainline_covered`、`plan_check.json`、`inherit.json`、`render_check.json` | 六份报告各自有 `status`，缺一份就等于缺一类 |
| 结果可核验性 5：源文件/页级映射/导出件/逐页 diff/日志/版本 | `content_map.json` 与 `content_map.change_log`（`build_deck` 输出）、`result.json.change_log`（`make_result --content-map` 并入）、`result.json.version_record` 与同目录 `version_record.json`（交付/输入 sha256、rollback）、`result.json.artifacts`（含 sha256/bytes） | `result.json` 的 `editable_source.sha256` 与产物对得上；`change_log` 里每页有 `before`/`after`；`version_record.delivery.sha256 == editable_source.sha256` |

## 使用增益 25

| 评分点 | 证据在哪 | 怎么复核 |
|---|---|---|
| 质量增益 15：同输入下页面质量高于基础 Agent | `SUBMISSION.md` 的"好效果"段 + 本包判据清单 | 评审可用同一份材料跑「不加载 Skill」对照，看六类要素是否齐、数字是否可溯源 |
| 效率增益 5：减少返工页数/重排次数/导出复查轮次 | `tests/e2e.py` 的阶段表（16 步一次跑完、每步有 rc） | 数一下没有本包时要人工做的检查项 |
| 增益可验证性 5：公平对照 | `tests/selftest.py` 的成对断言（好产物 pass / 坏产物 fail） | 看报告里每条断言的 `baseline` 与 `injected` 两列 |

## 创新增益 15

| 评分点 | 证据在哪 | 说明 |
|---|---|---|
| 新增能力 5 | `audit_numbers.py`（数字三级归类 + 反向核验）、`check_render.py`（重开 PDF 核字体/包围盒/裁切） | 基础 Agent 通常只"看一眼图"，这两项是**从产物反读**的判据 |
| 方法改进 5 | `validate_narrative.py`（role→主线要素显式映射 + 页序不变量）、`check_inheritance.py`（主题语义哈希 + 模板 ⊆ 产物） | 都带"为什么不用更简单的判据"的注释（更简单的判据都被负向注入推翻过） |
| 创新证据 5 | `tests/selftest.py` 的 88 条成对断言 + `references/*.md` 的边界说明 | 每条断言都有一个"把产物改坏"的反例 |

## 可靠体验 10

| 评分点 | 证据在哪 | 怎么复核 |
|---|---|---|
| 调用与易用性 3 | `SKILL.md` 的 Workflow（9 步命令可直接抄，含工单步骤与 `/input` 探针） | 照 SKILL.md 只读着跑一遍 |
| 运行稳定性 4 | 全部脚本 `allow_abbrev=False`、`PYTHONDONTWRITEBYTECODE=1`、无外部网络依赖；`tests/e2e.py` 16 步 rc=0 | 重复跑 `tests/e2e.py` 两次结果一致 |
| 异常处理 3 | `no_renderer` / `not_checked` / `insufficient_evidence` / `needs_human` / `refused_by_policy` 五类降级口径 | 只在缺件时才能看到这些值；**不许把"没核"写成"通过"** |

## 生态贡献 10

| 评分点 | 证据在哪 |
|---|---|
| 文档完整性 3 | `SKILL.md`（Workflow/Validation/Failure modes）+ `README.md` + `REQUIREMENTS.md` + `references/` 4 篇 |
| 资源可复用性 4 | `scripts/` 14 个脚本各自可单跑（都有 `--json` 与退出码约定）+ `schema/plan.schema.json` + `examples/` |
| 分享推广价值 3 | `tests/fixtures.py` 现造合成案例（无需真实论文即可复跑）+ `tests/e2e.py` 一键复现 |

## 对照"现有 Agent 的典型失败"

| 题面点名的失败 | 本包的挡板 | 红在哪 |
|---|---|---|
| 摘要整段塞进文本框 | `validate_narrative.py` 的字数密度 | `slide_overdense` |
| 关键数字抄错 / 按印象取整 | `audit_numbers.py` | `numeric_rounding` / `numeric_not_found` / `numeric_scale` |
| 图注与图上标注对不上 | `validate_narrative.py` | `figure_caption_label_mismatch` |
| 图表位置放占位图 / 凭空画曲线 | `validate_plan.py` 的二选一 + `check_deck` 等比 | `figure_*` / `image_aspect` |
| 模板字体配色页脚被覆盖 | `check_inheritance.py` 血缘 + `check_render.py` 字体内嵌 | `lineage_state` / `render_fonts_embedded` |
| 改一页改坏母版和后面所有页 | 就地编辑只动文本 + `surplus_deck_pages` / 页数不变量 | `slide_count_matches_plan` |
| 导出后字体替换/溢出/裁切 | `check_render.py` 重开 PDF | `render_fonts_*` / `render_text_within_page` / `render_images_not_clipped` |
| 多轮迭代说不清哪版是交付版 | `build_deck` 的 `change_log`（每页 before/after）+ `result.json` 的 sha256 | 版本可比对 |
