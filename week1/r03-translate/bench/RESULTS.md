# 对照矩阵结果：本 Skill vs「照抄原文」基线

**结论：`gain_verified`** —— 同一份现场生成的样例论文、同一版脚本、同一批判据：

| 臂 | 交付 | 核验 | 锁定术语 | 不变量守恒 |
|---|---|---|---|---|
| A 本 Skill（真翻译 + 锁定术语表） | `complete` | **10/10** | 9 | 1.0 |
| B 朴素基线（原文照抄 + 草稿术语表） | `incomplete` | 8/10 | 0 | 0.5556 |

B 不是随手凑的对手：它就是**不翻译、不锁术语**时会发生的事——覆盖率照样 100%，但术语一个没锁、
原文里的数字与引用被当成"译文"照搬进不变量检查里。下表由 `python bench/run_matrix.py` 复算。

## 一、指标对照（取自 `check.json.metrics`）

| 指标 | A 本 Skill | B 基线 | Δ | 方向 |
|---|---|---|---|---|
| `terms_locked` | 9 | 0 | **+9** | 越高越好 |
| `invariant_pass_rate` | 1.0 | 0.5556 | **+0.4444** | 越高越好 |
| `term_consistency_rate` | 1.0 | `null`（无锁定术语） | — | 越高越好 |
| `coverage_rate` | 1.0 | 1.0 | 0 | 越高越好 |
| `negation_kept_rate` | 1.0 | 1.0 | 0 | 越高越好 |
| `missing_translations` | 0 | 0 | 0 | 越低越好 |
| `unknown_seg_ids_in_translations` | 0 | 0 | 0 | 越低越好 |

覆盖率一样高，正说明**只看覆盖率会看不出差别**——差别在术语锁定与不变量守恒。

## 二、判定

按 `docs/BASELINE_PROTOCOL.md` 登记的口径：A `complete` 而 B `incomplete`，且主指标有严格更高的项
→ **增益成立**。判定不给"看起来更好"留空间：没有真值时 `compare_baseline.py` 拒绝自证增益。

## 三、复算

```bash
python bench/run_matrix.py --json bench/result.json
python scripts/compare_baseline.py bench/runs/A bench/runs/B --truth examples/example_case.json
```

`bench/runs/` 是**跑出来的**，不进提交包（省文件数）：上面的命令会重新生成两臂产物。

## 四、这一轮改了什么

- 交付层 `scripts/answer_contract.py`：合同字段交**内容**（逐段双语对照、术语字典、指标、段级表），
  10 项独立核验（含 `glossary_locked` 与 `number_kept`），双状态 `translation_status` / `case_status`；
- `tests/selftest.py` 扩到 **24 项**，含对照矩阵与 `compare_baseline.py` 的现场断言（B10–B13）；
- 本目录把"翻译 vs 照抄"变成可复算的对照，并预先登记判定口径。
