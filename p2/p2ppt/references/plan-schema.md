# 页计划（deck_plan.json）字段与闸门

计划是整条链里**唯一需要判断**的产物：选哪些主张、按什么顺序讲、每条挂哪张图。
其余步骤都是确定性的，所以计划必须先过结构闸门，再进构建。

```bash
python scripts/validate_plan.py deck_plan.json \
    --paper-model work/paper_model.json --case /input/case.json \
    --json work/plan_check.json

# 可选：从 paper_model.json 生成确定性骨架（引文全部逐字落地），再人工改写
python scripts/plan_assist.py work/paper_model.json --case /input/case.json \
    --out work/deck_plan.json --json work/assist_report.json
```

## 顶层

| 字段 | 必需 | 说明 |
|---|---|---|
| `case_id` | 是 | 与 `case.json` 的 `case_id`（或 `id`）一致；不一致是 hard fail |
| `deck` | 建议 | `title` / `footer` / `audience` / `duration_min` / `slide_count` / `language`；可选 `template` / `starting_deck`（自动发现用） |
| `spine` | **是** | 主线：`problem` / `approach` / `evidence[]` / `conclusion` / `limitations[]` |
| `slides[]` | **是** | 页序；第 1 页应为 `role: "title"` |

`deck.slide_count` 若给出，必须与实际页数相等；`case.json` 里若有页数（`slide_count` /
`slides` / `num_slides` / `page_count`），**案例值优先**——页数上限是硬约束，不是建议。

## spine（主线，不是目录）

每项形如 `{"text": "...", "source": {"kind": "...", "label": "...", "quote": "..."}}`。

- `problem`：论文要解决的问题（不是"引言讲了什么"）
- `approach`：核心做法
- `evidence[]`：关键证据分支，一条一句
- `conclusion`：论文自己的结论
- `limitations[]`：论文承认的限制；**若论文确实没写**，写
  `{"not_reported_by_paper": true, "reason": "..."}` 而不是留空

闸门：`spine_core_present`（problem/approach/conclusion 非空）、
`spine_has_evidence_branch`、`spine_limits_declared`（soft）。
缺 problem 的"主线"通常是按节顺序搬运的伪装。

## slides[]

| 字段 | 说明 |
|---|---|
| `n` | 页码，1 起 |
| `role` | `title` `background` `problem` `method` `evidence` `result` `conclusion` `limitation` `outlook` |
| `claim` | **一页一个主张**，陈述句；权重长度 ≤64（CJK 计 1、ASCII 计 0.5） |
| `support_level` | `main`（主线承重）/ `supporting`（支撑细节）；至少一页 `main` |
| `bullets[]` | 2–5 条；每条建议 ≤56 加权字符（**软限**，超过只记 soft 警告）；每条**必须**带 `evidence` |
| `notes` | 讲解备注；与页面文字的重叠率 ≤0.45（硬阈值） |
| `layout` | 版式意图（`title` / `title_bullets` / `title_table`）；模板里选不到同名版式时**报替代**，不自称套用 |

`bullets[].evidence` 可以是对象或数组，每条：

```json
{"kind": "figure|table|section|equation|data",
 "label": "图2|表1|S3",
 "quote": "原文片段（必须能在论文文本里逐字找到）"}
```

## 闸门清单（`plan_check.json`）

| 检查 | 严重度 | 不过怎么办 |
|---|---|---|
| `plan_schema` | hard | 每页要有 `n` 与 `claim` |
| `case_id_present` / `case_id_matches_case` | hard | 计划要有 `case_id`，且与 `case.json` 一致；不一致就确认读的是同一案例 |
| `slide_count_matches_case` / `slide_count_matches_declaration` | hard | 合并次要页（背景并入问题），保 four-beat 主线；案例页数优先 |
| `slide_count_declared` | soft | 案例与计划都没写页数时只记警告；建议在计划或 case 里声明页数预算 |
| `one_claim_per_slide` | hard | 拆页；一句里有多个句号/分号=多主张 |
| `claim_is_a_phrase_not_a_paragraph` | hard | 删限定词前先想清楚：**不许**为了变短牺牲陈述强度 |
| `bullet_budget` | hard | 每页 ≤5 条，超了先删支撑细节、再拆页 |
| `bullet_is_a_phrase` | **soft** | 建议 ≤56 加权字符；超了只记 soft，不阻断构建（`result.status` 仍 `ok`），但会在 `compliance_checks`/`exceptions` 里点名 |
| `every_bullet_has_evidence` | hard | 没出处的要点不上页 |
| `spine_*` | hard/soft | 见上 |
| `required_roles_covered` | hard | 缺 title/problem/method/evidence/conclusion 任意一个都讲不成立 |
| `title_first` | hard | 第 1 页必须是 `role: "title"` |
| `narrative_order` | hard | 结论/限制是同级收尾（两种顺序都接受），其余顺序倒置要调 |
| `support_hierarchy_declared` / `support_level_values` | hard | 标 `main`/`supporting`（至少一页 `main`），否则没有骨架；值只用白名单 |
| `notes_present` / `notes_substantive` | **soft**/soft | 备注写给"讲的人"，不是给读的人；计划漏写由 `build_deck` 按真实 locator + 页码补兜底，成品层仍会实测并点名 |
| `notes_do_not_repeat_slide_text` | hard | 重写为过渡、语气、被追问时的证据 |
| `evidence_locators_exist` | hard | 引用了论文里不存在的编号 → 先在计划层拦下 |
| `evidence_kind_vocabulary` | hard | kind 只用白名单值 |

> 计划层单独跑 `validate_plan.py` 时，hard fail 返回非零，应先改计划再继续。
> 但 `run_all.py` 默认**不因计划/证据闸门失败而停**：它照样构建，把违规逐条写进
> `result.json` 的 `compliance_checks` 与 `exceptions`，并降级 `partial`；
> 只有显式加 `--stop-on-gate-failure` 才恢复"见红就停"的旧语义。
