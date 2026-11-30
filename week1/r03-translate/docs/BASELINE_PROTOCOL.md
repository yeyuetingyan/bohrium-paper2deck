# 基线对照口径：什么时候能说"翻得比基线好"

增益与生态那几栏考的不是"跑通了"，而是**有没有可复核的对照**。这份文档先把口径登记下来，
再跑对照；事后按登记的口径算，不允许为了让数字好看而改判据。

## 一、三硬约束

| 约束 | 要求 | 违反的后果 |
|---|---|---|
| 同输入 | 两臂用**同一份**论文（`examples/make_sample_paper.py` 现场生成）与同一份 `case.json` | 不是对照，是两次不同任务 |
| 同版本 | 同一版 `translate_prep.py` / `translate_assemble.py` / `answer_contract.py` | 差异可能来自代码而非译法 |
| 同判据 | 两臂都跑 `translate_assemble.py` + `answer_contract.py`，取同一批指标 | 拿不可比的数字下结论 |

## 二、两臂

| 臂 | 译文 | 术语表 |
|---|---|---|
| A 本 Skill | `examples/example_translations.json`（真正翻译，锁定术语全部落到译名） | `examples/example_glossary.txt`（已锁定 9 条） |
| B 朴素基线 | 原文照抄（等于没翻） | `glossary_draft.tsv` 的**草稿**（只留 term 列，zh 留空，等于没锁术语） |

B 不是随手凑的对手：它就是**不翻译、不锁术语**时会发生的事。

## 三、指标（取自产物，不取自述）

| 指标 | 来源 | 方向 |
|---|---|---|
| `coverage_rate` | `check.json.metrics` | 越高越好 |
| `invariant_pass_rate` | 同上（数字/公式/引用在译文里是否守恒） | 越高越好 |
| `term_consistency_rate` | 同上（锁定术语在全篇是否统一） | 越高越好 |
| `negation_kept_rate` | 同上（否定未被翻反） | 越高越好 |
| `terms_locked` | 同上（实际锁定的术语条数） | 越高越好 |
| `missing_translations` / `unknown_seg_ids_in_translations` | 同上 | 越低越好 |
| 核验结论 | `verification.json` 的 `case_status` 与逐条 `checks` | `complete` 优于 `incomplete` |

## 四、判定

- **增益成立**：A `case_status=complete` 而 B 不是 `complete`，且至少一项主指标严格更高；或至少 3 项主指标严格更高；
- **打平**：两臂结论相同且没有严格更高的项；
- **判负**：任一主指标变差（变差即判负，不看别的项）。

判负也要写进报告——只报赢的对照不算对照。

## 五、复算

```bash
python bench/run_matrix.py --json bench/result.json
python scripts/compare_baseline.py bench/runs/A bench/runs/B --truth examples/example_case.json
```

`compare_baseline.py` 没有 `--truth` 时**拒绝**自证增益（退出码 1，理由写明"未提供 --truth"）。

## 六、记录

- 每轮结果写 `bench/RESULTS.md`：案例、两臂指标、判定、这一轮改了什么；
- 单轮产物留在 `bench/runs/{A,B}/`（只留文本产物，PDF/中间文件不进仓库）。
