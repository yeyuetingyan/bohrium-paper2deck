---
name: dehedge-discussion
description: 清理学术讨论稿里的冗余防御性表达（无据疑虑、空泛退让、先立强主张再否认），同时保住数据、比较对象、阴性结果、设计边界与材料明确报告的限制。当任务要求"去防御性写作""删掉多余的谨慎表述""让讨论更清楚但别删掉必要限定"时使用。
---

# dehedge-discussion

## 两条硬规矩（先读）

1. **删的是"没有材料支撑的疑虑"，不是"所有谨慎"**。
   材料/设计本身给出的限定（非随机设计、单中心、样本量、阴性结果、已报告的限制、作者的后续建议）**必须原样保住内容** —— 删掉它们等于改坏论文。
2. **任何改动都要能说出"为什么"**。每处结构性改动写进 `edits.json`（before / after / reason），脚本会核对"改动数 vs 声明数"。

## 何时触发

- 讨论/结论段落里出现「可能存在其他未测量的因素」「尚不清楚其作用大小」「需要谨慎解读」「未来需要更多研究」这类**空泛退让**
- 出现「该方法适用于所有情况，但……」这种**先立强主张再否认**的写法
- 作者要求"把多余的谨慎删掉，但别把真正的限制删了"

## 输入

- `/input/case.json`：案例定义（稿件正文 + 研究记录 / 编辑要求；不同案例键名可能不同）
- `/input/materials/`：随案例提供的材料文本（研究记录、提纲、编辑要求）

## 流程（三步，第一与第三步是确定性的）

### 第 1 步：`scripts/dehedge_prep.py`（不调用模型）

```bash
python scripts/dehedge_prep.py --case /input/case.json --out /app/work
```

产出 `work/plan.json`：逐句切分，标出

- `candidates`：可疑防御（`ungrounded_hedge` / `overclaim_then_deny`）
- `protected`：**必须保住内容**的句子，带 `kind`（design_boundary / reported_scope / reported_limit / negative_result / future_suggestion / reported_data）与 `anchors`（判断"内容还在不在"的关键锚点）

### 第 2 步：Agent 改写

读 `plan.json` 与 `work/draft.md`，把改写结果写成两件东西：

- `work/revised.md`：完整修订稿（全文，不是片段；按题面要求的文体与范围）
- `work/edits.json`：`[{"before": "…", "after": "…", "reason": "…"}]`

改写规则：

| 该删 | 该留 |
|---|---|
| 「可能存在其他未测量的因素」「尚不清楚」「需要更多研究」——材料没报告的东西 | 材料明确报告的限制、阴性结果、样本量与设计类型 |
| 「适用于所有情况，但……」——先立强主张再自我否认 | 观测值与其单位、比较对象、批次与条件 |
| 「可能受到多种因素影响」这类不指向具体机制的空话 | 作者的后续建议（改写成陈述句可以，但不能删） |

- 不要新增材料里没有的缺陷、指标或因果解释。
- 不要为了"显得简洁"把两句合成一句而丢掉锚点（数字、设计类型、否定词）。
- 保持原文语言（中文稿就交中文）。

### 第 3 步：`scripts/dehedge_assemble.py`（确定性核验 + 交付）

```bash
python scripts/dehedge_assemble.py --case /input/case.json --work /app/work --out /app/output
```

产出 `/app/output/result.json`（`case_id` / `result.text` / `evidence` / `status` / `uncertainties`）与 `verification.json`。

## Validation（八项，脚本实际执行并逐条写 pass/fail）

| 检查 | 判据 | 失败后果 |
|---|---|---|
| `revised_present` | 找到 `work/revised.md` 或 result 里的正文 | 硬伤 → blocked |
| `text_complete` | 修订稿保留 ≥55% 原稿内容 | 硬伤 |
| `no_invented_numbers` | 修订稿里的数字都必须出现在稿件或材料里 | 硬伤（虚构数据） |
| `protected_preserved` | 每个 protected 句子的锚点至少命中 2 个 | 硬伤（删掉了必要限定） |
| `numbers_preserved` | 原稿每个数值都还在 | 硬伤 |
| `defensive_reduced` | 防御线索词数量下降，且强主张不再与否认同句 | 软伤 → partial |
| `overclaim_addressed` | 不再出现"强主张 + 但是/然而"同句残留 | 软伤 |
| `edits_declared` | 删改较多时 `edits.json` 的理由要够 | 软伤 |

## 两个状态怎么读

- `status = ok`：八项全过（可以交付）
- `status = partial`：硬伤没有，但有软伤（例如防御表达没减少够）→ 看 `failed_soft` 与 `uncertainties` 再补一轮
- `status = blocked` + 退出码 2：出现硬伤（伪造数字 / 删掉必要限定 / 正文缺失）→ **不要交付**，按 `failed_hard` 修正后重跑

## Failure modes

| 症状 | 动作 |
|---|---|
| 稿件没找到（`reason=no_draft`，退出码 2） | 检查 `case.json` 的键名与 `materials/`，把稿件字段抄进 `case.json` 的 `draft` |
| 正文被删太多（`text_complete` 失败） | 不要整段重写；只删真正的防御句，保留原有段落顺序 |
| 锚点丢（`protected_preserved` 失败） | 把该句改小而不是删：去掉疑虑部分，保留设计/限制/数据 |
| 出现材料外数字 | 用原稿数字，或删掉该数字表述；不要"估算" |
| 防御线索没降 | 看 `plan.json` 的 `candidates` 逐条处置，尤其 `overclaim_then_deny` |

## 自检

```bash
python tests/selftest.py --json tests/selftest-report.json
```

23 项断言真跑「预处理 → 改写 → 核验」，包含 6 组"故意改坏"的反例（删设计边界、删阴性结果、伪造数字、抹掉数值、一字未改、无改动说明）与 3 条降级路径。

## 预算与边界

- 单案例用不着 64 次模型请求：预处理是确定性脚本，Agent 只做一遍改写；建议先出 `partial`，再按 `uncertainties` 补一轮。
- 本 Skill 只处理**讨论/结论层的防御性表达**，不改数据、不重写结果、不做文献检索。
- 不做语义级"这句论断是否成立"的判断 —— 那需要领域知识；本 Skill 保证的是"没有把材料里的东西改坏"。
