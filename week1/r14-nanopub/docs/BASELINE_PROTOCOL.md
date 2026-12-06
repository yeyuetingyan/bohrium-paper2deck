# 基线对照口径：什么时候能说"断言提得比基线好"

增益与生态那几栏考的不是"跑通了"，而是**有没有可复核的对照**。这份文档先把口径登记下来，
再跑对照；事后按登记的口径算，不允许为了让数字好看而改判据。

## 一、三硬约束

| 约束 | 要求 | 违反的后果 |
|---|---|---|
| 同输入 | 两臂用**同一份**论文（`examples/make_sample_paper.py` 现场生成）与同一份 `case.json`、同一份抽取结果 | 不是对照，是两次不同任务 |
| 同版本 | 同一版 `nanoextract.py` / `nanoassemble.py` / `answer_contract.py` | 差异可能来自代码而非提断言的质量 |
| 同判据 | 两臂都跑 `nanoassemble.py` + `answer_contract.py`，取同一批指标 | 拿不可比的数字下结论 |

## 二、两臂

| 臂 | 断言 | 证据 |
|---|---|---|
| A 本 Skill | `examples/example_assertions.json`（20 条：受控词表内关系、条件与量化词保留） | 逐字引文 + 字符区间，回原文可查 |
| B 朴素基线 | 脚本"敷衍"生成：关系换成词表外的 `related_to`、条件与量化词抹掉 | `quote` 掏空、字符区间删除 |

B 不是随手凑的对手：它就是**只顾抽断言、不管证据可回查**时会发生的事。

## 三、指标（取自产物，不取自述）

| 指标 | 来源 | 方向 |
|---|---|---|
| `assertion_count` | `check.json.metrics` | 越高越好（覆盖） |
| `candidate_coverage` | 同上（用掉了多少抽取出的候选） | 越高越好 |
| `quote_verified_rate` | 同上（引文能否逐字回查） | 越高越好 |
| `minimal_evidence_rate` | 同上（证据是否最小可用） | 越高越好 |
| `relation_vocab_rate` | 同上（关系是否在受控词表内） | 越高越好 |
| `provenance_complete_rate` | 同上（能否追到页/来源） | 越高越好 |
| `duplicate_rate` | 同上 | 越低越好 |
| 核验结论 | `verification.json` 的 `case_status` 与逐条 `checks` | `complete` 优于 `incomplete` |

## 四、判定

- **增益成立**：A `case_status=complete` 而 B 不是 `complete`，且至少一项主指标严格更高；或至少 3 项主指标严格更高；
- **打平**：两臂结论相同且没有严格更高的项；
- **判负**：任一主指标变差（变差即判负）。

判负也要写进报告——只报赢的对照不算对照。

## 五、复算

```bash
python bench/run_matrix.py --json bench/result.json
python scripts/compare_baseline.py bench/runs/A bench/runs/B --truth examples/example_case.json
```

`compare_baseline.py` 没有 `--truth` 时**拒绝**自证增益（退出码 1，理由写明"未提供 --truth"）。

## 六、记录

- 每轮结果写 `bench/RESULTS.md`：案例、两臂指标、判定、这一轮改了什么；
- 单轮产物留在 `bench/runs/{A,B}/`，只留文本产物（`*.json`），其它跑一次即重新生成。
