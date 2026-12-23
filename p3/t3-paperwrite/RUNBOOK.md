# RUNBOOK · evidence-anchored-paper-writing（T3）

- 适用任务：`challenge-308a6fdc` 学术论文写作
- 包目录：`bohrium\p3\t3-paperwrite\`
- 版本：2026-12-23 W4 版（自检 32/32；包体检查通过；新增评分契约、执行轨迹与失败恢复）
- 目标：从材料/结果出发产出**可继续修改的章节稿**（保留章节层级、图注/表注编号、引用格式）+ **事实一致性对照表**（每个数值/单位/样本量/DOI 的来源落点）+ **材料索引**（支撑关系、冗余、冲突、缺失显式标注）。

## 1. 适用条件

- 输入为材料文本/CSV/JSON 或已整理的 `materials.json`/`evidence.json`（含可用/缺失/页码/引用/DOI）；Agent 依据材料写 `work/plan.json`（章节 → 段落 → claims + evidence_ids + citations + numbers）。
- 支持章节层级（`level`）、图注/表注（plan `figures`/`tables` 的 label+caption）、引用标记 `[S1]`/`[S1, p. 2]`/`[S1, pp. 2-3]` 保留原样。
- 不适用：不联网查文献元数据/DOI、不做 Word/PDF 排版、不做领域语义同行评审；无材料依据的句子必须接受红色/not_verified 检查。

## 2. 完整调用步骤

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
# 1) 建材料索引（含 missing_inputs、引用元数据）
python -B scripts\pw_prep.py --input /input --work /app/work
# 2) Agent 读材料后写 work/plan.json（可先看 work/plan_template.json 与 references/plan-schema.md）
python -B scripts\pw_draft.py --work /app/work
# 3) 证据/数字/引用核验（非零硬失败必须修复）
python -B scripts\pw_check.py --work /app/work
# 4) 组装
python -B scripts\pw_assemble.py --input /input --work /app/work --out /app/output
```

- 最小示例（**示例，非正式案例结果**）见 `examples/minimal/README.md`。
- 没有 plan 时 `pw_draft.py` 生成空模板并标 `partial`；`pw_check.py` 因 `draft_has_claims` 硬失败退出 1，不能空稿过关。

## 3. 输入输出解释

### 输入

| 文件 | 说明 |
|---|---|
| `case.json` | `case_id`、`output_contract`、可选 `sections/outline`、`missing_inputs`、`citation_format` |
| `materials.json` | `{materials:[{id,title,path,page,available,text,missing_reason,doi,locator,conflict,redundant_with}], citations:[{key,title,doi,page,quote,full_text_available}], missing:[...], conflicts:[...]}` |
| `plan.json` | `title`、`sections:[{heading,level,paragraphs:[{paragraph_id,text,claims:[{claim_id,text,evidence_ids,citations,numbers,verified?}]}]}]`、可选 `citation_format`、`figures:[{label,caption,section?}]`、`tables:[{label,caption,section?}]` |

### 输出（`/app/output/`）

| 文件 | 内容 |
|---|---|
| `manuscript.md` | 可编辑章节稿：标题 `#`、章节按 level 渲染 `##`/`###`/...、图注/表注 `**Figure 1.** ...` / `**Table 1.** ...`、行内引用标记保留原格式 |
| `result.json` | `case_id`、`status`、`manuscript_markdown`、`sections`、`paragraphs`、`claims`、`evidence_claims`、`unsupported_claims`、`not_verified`、`fact_consistency`、`material_index`、`figures`、`tables`、`citation_format`、`uncertainty`、`checks` |
| `report.md` | 可编辑稿件说明、论断—证据映射表、红色未支持论断、not_verified、**事实一致性对照表**、**材料索引（支撑/冗余/冲突/缺失）**、边界 |

关键字段：

- `claims[]`：`claim_id/paragraph_id/section/status(supported|unsupported|not_verified)/severity(none|red|amber)/reasons[]/missing_numbers[]/support_score/evidence_ids/citations[]/locators[]/facts[]/suggestion`。
- `fact_consistency[]`：`claim_id, fact_type(sample_size|statistical|measurement|value|doi), token, value, unit, status(verified|not_supported|not_verified), source_id, source_kind, source_locator{path,page,paragraph/line,source_id,quote,sha256?}, reason`；DOI 标注 `verification_level=input_metadata_only`（仅输入元数据，不联网）。
- `material_index`：`{materials:[{id,title,path,page,available,missing,missing_reason,supports[],supports_sections[],supports_claim_ids[],redundancy[],conflict[],locator,numbers,doi}], conflicts:[...], summary:{...}}`；`redundancy` 为显式声明或文本相似度≥0.9 的近似重复；`conflict` 为材料/全局 `conflicts` 中涉及该材料的声明；每行都显式含 `supports/redundancy/conflict/missing`。

## 4. 关键方法

1. 证据/数字核验：`evidence_ids` 必须在材料库存在且可用；数字 token（正文重抽 ∪ draft 声明）必须出现在可用证据或引用 quote 中（`number_present`）；词面支持度阈值 `SUPPORT_THRESHOLD=0.35`。
2. 引用核验：输入 citation 条目是页码/quote 的权威；plan 里的 quote 不能替代输入 quote（伪造会被 `quote_mismatch` 抓）；错误 citation page、编造 key 均红。
3. `verified=true` 只允许用于检查判定为 supported 的 claim，否则硬失败 `verified_flags_match_checks`。
4. 三态：`supported`（有证据/数字/引用支持）、`unsupported`（红：数字缺失/弱支持/编造引用/无锚点等）、`not_verified`（缺页/缺数据/缺全文/缺 quote，保留缺口不猜）。
5. 事实一致性表：正文每个数字/单位/样本量映射到首个包含它的材料/引文片段及定位；未找到则 `not_supported`/`not_verified`；DOI 来自输入 citation/material 元数据。
6. 材料索引：`supports` 由 claim 的 evidence_ids 反查；`redundancy` 显式 + 可用材料文本近似重复；`conflict` 显式声明；`missing` 由 `available=false` 标出并带 `missing_reason`。

## 5. 适用场景与限制

- 适用：Results/Discussion 初稿、审稿回复中的证据整理、课题组的“每句有出处”写作流程；需要在稿件中保留章节层级/图注编号/引用格式并继续编辑。
- 限制：词面重叠不是语义蕴含；同义改写/跨段推理需人工复核；不联网验证作者/年份/期刊/DOI；不做 Word/PDF/图表排版；材料冲突/冗余只识别显式声明与文本近似重复，不能自动判断领域矛盾；事实表对数值 token 的出现性核对不等同于统计正确性。

## 6. 失败处理

| 症状 / 退出 | 处理 |
|---|---|
| `pw_assemble: missing materials/draft` 或 `missing checks.json` | 按顺序重跑 prep → draft → check → assemble |
| `pw_check` 非零 `draft_has_claims :: claims=0` | 还没写 `work/plan.json` 或没有 claims；按 `plan_template.json` 补计划 |
| `verified_flags_match_checks` | plan/claim 把未支持项标 `verified=true`；去掉或修正该标记，不得改脚本 |
| `number_not_in_materials`（红） | 正文数字/单位/样本量不在证据/引文；改回材料真实值或删去 |
| `weak_support`（红） | 证据与论断词面支持不足；收窄论断或补直接证据 |
| `fabricated_citation` / `citation_page_mismatch` / `quote_mismatch`（红） | 删除编造引用、改正页码、以输入 quote 为准 |
| `missing_evidence` / `missing_page` / `data_missing` / `citation_*_missing`（amber） | 保留 `not_verified`，在稿件明确标缺口，不补页/不造数 |
| 空材料或仅有题录 | 输出不能 `ok`；维持 `partial/blocked` 与 uncertainty 说明 |
| 图注/章节层级丢失 | 检查 plan `sections[].level`、`figures`/`tables` 的 `label/caption/section`，重跑 `pw_draft.py` |

## 7. 自查方法

```powershell
D:\Python\python.exe -B tests\selftest.py          # 必须 32/32 checks passed, rc=0
D:\Python\python.exe -B scripts\gain_compare.py --out-dir evidence-gain   # 复跑增益对照
```

任意真实输入检查：`result.json.status` 与 `unsupported_claims/not_verified` 一致；每条 red claim 在 `report.md` 有 `RED <id>`；`fact_consistency` 每个数值/DOI 有 `source_locator` 或明确原因；`material_index.materials[]` 每行含 `supports/redundancy/conflict/missing`；`manuscript.md` 的标题、图注、引用格式可继续编辑且未被改写。

## 8. 脚本资源表

| 资源 | 版本 | 安装方式 | 路径 | 来源 | 使用条件 |
|---|---|---|---|---|---|
| `scripts/common.py` | 2026-12-22 | 包内文本，无需安装 | `scripts/common.py` | 本包原创 | Python 3.10+（实测 3.14.6）；标准库 |
| `scripts/pw_prep.py` | 2026-12-22 | 同上 | `scripts/pw_prep.py` | 本包原创 | 标准库；读取输入材料/Markdown/CSV/JSON |
| `scripts/pw_draft.py` | 2026-12-22 | 同上 | `scripts/pw_draft.py` | 本包原创 | 标准库；需 `materials.json` + `plan.json` |
| `scripts/pw_check.py` | 2026-12-22 | 同上 | `scripts/pw_check.py` | 本包原创 | 标准库；需 `materials.json` + `draft.json` |
| `scripts/pw_assemble.py` | 2026-12-22 | 同上 | `scripts/pw_assemble.py` | 本包原创 | 标准库；需 prep/draft/check，输出事实表/材料索引 |
| `scripts/gain_compare.py` | 2026-12-22 | 同上 | `scripts/gain_compare.py` | 本包原创（基线内嵌） | 标准库；读取 `examples/minimal`，临时目录运行，不联网 |
| `tests/selftest.py` | 2026-12-22 | 同上 | `tests/selftest.py` | 本包原创 | 标准库；临时夹具，无二进制入包 |
| `examples/minimal/` | 2026-12-22 | 文本示例 | `examples/minimal/` | 本包原创（示例，非正式案例结果） | 仅文本输入 |
| `references/plan-schema.md` | 2026-12-22 | 文本参考 | `references/plan-schema.md` | 本包原创 | 仅阅读 |
| 可选第三方 | — | — | — | — | 本包不需要 Pillow/PyMuPDF；无外部安装依赖 |
