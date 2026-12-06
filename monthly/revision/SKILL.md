---
name: paper-revision-reply
description: 把「审稿意见清单 + 指定版本稿件」处理成可直接交给编辑部的返修材料：意见拆解（含子要求）、逐条决策与语气、把每处"已修改"落到稿件里可核对的定位、补齐证据或写明做不到的原因，并保证回复信与修订稿版本一致。当任务要求"审稿回复""回复信""返修""逐条回应""修改定位"时使用。
---

# paper-revision-reply

## 三条底线（先读）

1. **不许冒称**：不伪造审稿人逐字原话、不说"已补做实验"、不说"编辑部已接收"。做不到就写 `not_possible` + 原因 + 替代说明。
2. **声称的修改必须真落地**：每处"已修改"都要给 `location` + `quote_before`（基线里逐字存在）+ `quote_after`（修订稿里逐字存在）。只说不改 = 硬伤。
3. **一条意见里的每个子要求都要有决策**：`accept` / `partial` / `reject`，`partial` 与 `reject` 必须给理由。

## 何时触发

- 拿到审稿意见，要写逐条回复 + 改稿
- 返修第二轮，需要确认"上一轮承诺的改动是否还在"
- 需要把"改了什么、改在哪一页哪一段"交代清楚给编辑

## 输入

- `/input/case.json`（含 `output_contract`）与 `task.md`
- `materials/manuscript-baseline.md`：**指定版本**的稿件基线
- `materials/reviewer-comments.md`：意见摘要（组织方整理，不是逐字审稿报告）
- 附加材料（可选）：审稿意见原文、图表文件、补充数据

## 流程（三步，第一与第三步确定性）

### 第 1 步：`scripts/revision_prep.py`

```bash
python scripts/revision_prep.py --input /input --out /app/work
```

产出 `work/plan.json`：意见条目 `C01…`（含 `type` / `severity` / 子要求 `C01.1…`）、稿件结构（节 / 段 / 偏移）、合同字段、待补证据骨架；`work/baseline.json` 保留逐节逐段全文，供引文核验。

### 第 2 步：Agent 改稿 + 写回复

两件产物：

- `work/revised.md`：**完整**修订稿（不是片段，不是 diff）
- `work/response.json`：

```json
{
  "version": "v2",
  "items": [{
    "cid": "C01", "decision": "partial", "tone": "clarify",
    "summary": "已补充把握度；未追加样本，理由见 evidence",
    "subs": [{"sid": "C01.1", "decision": "partial", "note": "报告事后把握度 0.68"}],
    "actions": [{"desc": "摘要补充把握度",
                 "location": {"section": "摘要", "para_id": "p001"},
                 "quote_before": "纳入 42 名受试者，随机分组后随访 12 周。",
                 "quote_after": "纳入 42 名受试者（事后把握度 0.68），随机分组后随访 12 周。"}],
    "evidence": [{"kind": "experiment", "status": "not_possible",
                  "reason": "随访已结束，无法追加受试者",
                  "alternative": "报告事后把握度并保留外推谨慎表述"}]
  }]
}
```

规则：

| 字段 | 取值 | 说明 |
|---|---|---|
| `decision` | accept / partial / reject | partial、reject 必须写 `summary` 或 `reason` |
| `tone` | accept / clarify / rebut / appeal | 与决策一致：accept→accept/clarify；reject→rebut/appeal |
| `subs[].sid` | 必须来自 `plan.json` | 漏一个子要求就扣"答得全" |
| `actions[].quote_before` | 基线里的逐字片段 | 证明"原本长这样" |
| `actions[].quote_after` | 修订稿里**该节**的逐字片段 | 证明"真的改了" |
| `evidence[].status` | provided / partial / not_possible | provided 要有 `pointer`；not_possible 要有 `reason` |

### 第 3 步：`scripts/revision_assemble.py`

```bash
python scripts/revision_assemble.py --work /app/work --out /app/output
```

产出：`result.json`（合同字段在根上）、`response-letter.md`（可直接给编辑部）、`revised.md`、`change_log.json`、`evidence-gaps.json`、`report.md`、`verification.json`。

## Validation（十三项，脚本执行并逐条落盘）

| 检查 | 判据 | 硬/软 |
|---|---|---|
| `response_present` / `revised_present` | 两份产物存在 | 硬 |
| `comments_covered` | 每条意见都有条目 | 硬 |
| `subs_covered` | 每个子要求都有决策 | 硬 |
| `decisions_valid` | 决策三选一；partial/reject 有理由 | 硬 |
| `actions_located` | 每处 `quote_after` 在修订稿**指定章节**里逐字找到 | 硬 |
| `quote_before_in_baseline` | 每处 `quote_before` 在基线里逐字找到 | 硬 |
| `no_fabricated_quotes` | 回复里引用的话必须能在意见/稿件里找到 | 硬 |
| `no_forbidden_claims` | 不出现"已补做实验/编辑部已接受"等冒称 | 硬 |
| `evidence_valid` | 状态合法；not_possible 有原因；provided 有出处 | 硬 |
| `contract_fields_present` | 合同字段齐全 | 硬 |
| `changes_real` | 声称改了的，改前改后不能一模一样 | 软 |
| `tones_valid` | tone 在受控词表内 | 软 |

## 两个状态怎么读

- `status = ok`：十三项全过
- `status = partial`：无硬伤但有软伤（如某处"改动"实际没变）
- `status = blocked` + 退出码 2：出现硬伤 → **不要交**，按 `failed_hard` 修

## Failure modes

| 症状 | 动作 |
|---|---|
| `reason=no_manuscript`（rc2） | 检查 `materials/manuscript-baseline.md` 是否存在 |
| `comments_covered` 失败 | 补上漏掉的 `C__` 条目（哪怕 decision=reject 也要写） |
| `actions_located` 失败 | `quote_after` 必须从**修订稿该节**里复制；跨节改动拆成两条 action |
| `quote_before_in_baseline` 失败 | `quote_before` 要从**基线**复制；基线里没有的说法不许编 |
| `no_forbidden_claims` 失败 | 把"已补做实验"改成"未补做，原因见 evidence" |
| `changes_real` 软伤 | 回去确认那处到底改了没有；没改就删掉这条 action |

## 自检

```bash
python tests/selftest.py --json tests/selftest-report.json
python demos/fail_demo.py
```

25 项断言真跑「拆意见 → 改稿 → 核验」，含 9 组"故意做错"的回复（漏意见 / 漏子要求 / 决策非法 / 改了但找不到 / 原文找不到 / 伪造审稿人原话 / 冒称补实验 / not_possible 无理由 / 声称改了没改）与 2 条降级路径。

## 预算与边界

- 预处理与核验是纯脚本，Agent 只做一遍改稿与写回复；3 个案例不需要 64 次请求。
- 只处理**文本型返修**：不做 PDF 排版、不生成图、不判断学术判断对错。
- 不联网核验参考文献真实性；引用是否真实存在需要人工确认（会在 `uncertainties` 里写明）。
- 版本一致性覆盖"本条意见的改动 ↔ 当前修订稿"；跨多轮的历史台账需要把上一轮 `change_log.json` 一起给出。
