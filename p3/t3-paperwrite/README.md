# evidence-anchored-paper-writing

依据给定科研材料写**可编辑、可逐条回查**的章节稿：先建材料索引，再按章节骨架写段落，把每条事实性论断绑定到材料定位、引用页码和数字；不支持的论断标红点名，缺页/缺数据/缺全文标 `not_verified`，不补造数据或引用。

## 做什么 / 不做什么

- **做**：材料索引（材料/文献/缺口）、写作计划解析、可编辑 Markdown 渲染、claim 级证据核验（数字出现性、词面支持度、编造引用识别）、红色未支持清单、not_verified 清单、证据—论断映射表与 `result.json`（镜像 `output_contract`）。
- **不做**：不替用户编造未提供的实验、页码、表或文献；不联网查新或查 DOI 元数据；不做 Word/PDF 排版；不生成数据图。
- **硬边界**：没有 `evidence_ids`/`citations` 的事实 claim 为红色 `no_evidence_anchor`；证据文本没有的数字为红色 `number_not_in_materials`；找不到的引用键为红色 `fabricated_citation`；缺失页/数据为 `not_verified`；红项修复前不得当作确定结论。

## 怎么跑

```bash
# 1) 索引输入材料（默认 /input -> /app/work）
python scripts/pw_prep.py --input /input --work /app/work

# 2) 阅读 materials.json / plan_template.json 后写 /app/work/plan.json（schema 见 references/plan-schema.md）

# 3) 渲染可编辑草稿 manuscript.md / draft.json
python scripts/pw_draft.py --work /app/work

# 4) 逐条核验：红色 unsupported + not_verified
python scripts/pw_check.py --work /app/work

# 5) 组装 result.json / report.md
python scripts/pw_assemble.py --input /input --work /app/work --out /app/output
```

做一笔端到端示例（**示意夹具，不是正式案例**）：

```bash
python scripts/pw_prep.py --input examples/demo --work /tmp/paperwrite-work
# selftest 的输入/计划可直接作为最小示例；运行其测试即可看到完整流程
python tests/selftest.py
```

## 输入

- `/input/case.json`：支持 `case_id`、`sections/outline/section_template`、`output_contract`、`citations/references`、`missing/missing_inputs`。
- `/input/task.md`（或 `task.txt`）：章节、体裁、受众、格式要求；执行前先读。
- `/input/materials.json`（或 `evidence.json`/`material_index.json`）：推荐显式材料索引，结构如下：
  - `materials[]`：`id`、`title`、`path`、`page`、`available`、`text`、`locator`、`missing_reason`；
  - `citations[]`：`key`、`title`、`authors`、`year`、`journal`、`doi`、`page`、`quote`、`full_text_available`；
  - `missing[]`（可选）：明显缺口条目。
- 没有显式索引时，`pw_prep.py` 把 `.md/.txt` 按空行切段落、保留 `path`、`page`（若见 `[page N]`）、`paragraph` 定位；`.csv/.tsv` 作为表格材料，`.json` 作为结构化材料；`references.json`/`sources.json` 作为文献候选。缺失页/数据不会被猜测补齐。
- 若提供了 `plan.json`，`pw_prep.py` 也会把它列在文件清单，但写作计划在 `work/plan.json` 使用。

## 输出

- `result.json`：`case_id`、`status`、`title`、`summary`、`manuscript_markdown`、`sections`、`paragraphs`、`claims`、`evidence_claims`、`unsupported_claims`（`severity=red`）、`not_verified`、`evidence`、`citations`/`references`、`sources`、`uncertainty`、`checks`、`change_records`、`contract`。
- `manuscript.md`：可编辑 Markdown 章节稿（标题、各章节标题、段落）。
- `report.md`：可编辑稿件说明、论断—证据映射表、红色未支持论断清单、not_verified 清单、材料/文献索引、边界。
- `work/checks.json`：`claims[]` 逐条状态（`supported`/`unsupported`/`not_verified`）、reasons、missing_numbers、support_score、locators；`hard_failures` 用于结构/verified 标志矛盾。

## 判定与阈值

- `supported`：有可读 evidence 或 citation quote，所有数字 token 出现在证据/引文文本中，词面支持度 ≥ `0.35`（`SUPPORT_THRESHOLD`）；并带 locator。
- `unsupported`（`severity=red`）：`no_evidence_anchor`、`evidence_not_found`、`fabricated_citation`、`number_not_in_materials`、`weak_support` 等任一命中；必须点名 claim_id。
- `not_verified`（`severity=amber`）：材料 `available=false`（`missing_page`/`data_missing`）、文献缺页/缺全文/缺引文；不冒充 supported。
- 词面支持度：claim 去掉引用标记后，与证据/引文文本的 token 集合重叠系数（2*交集/(|A|+|B|)）；同义改写需人工复核。
- 数字核对：从 claim 文本与 `numbers` 字段抽取数字/单位/样本量/p 值 token，去掉空格/百分号后做包含匹配。

## 边界

- 本包输出结构化稿与证据检查，不保证文学质量或期刊排版；最终投稿仍需领域专家审阅。
- 输入材料是事实边界；材料没有的实验、数字、引用不能生成。材料内互相冲突的值需要人工确认并在 `uncertainty` 说明（当前不自动裁决冲突）。
- 只核验输入中提供的文献条目与引文；不联网查 DOI/作者/卷期；若只有题录没有全文，最多以题录存在与所供 quote 为证据，否则标 not_verified。
- `verified` 字段不应由使用者预填；若预填与检查结果冲突，`pw_check.py` 会硬失败。

## 返修版新增（2026-12-22）

- 官方输出对齐：可继续编辑的章节稿保留章节层级（`level`）、图注/表注编号（`figures/tables`）与引用格式；`fact_consistency` 登记每个数值/单位/样本量/DOI 的来源落点；`material_index` 每条材料显式列出 supports/redundancy/conflict/missing。
- `RUNBOOK.md`：完整调用/输入输出/关键方法/适用条件/限制/失败处理/自查/脚本资源表。
- `EVIDENCE-GAIN.md` + `evidence-gain/`：同输入 base vs Skill 可复跑对照与原始输出；`scripts/gain_compare.py`。
- `examples/minimal/`：最小调用示例（**示例，非正式案例结果**）。
