# 对照矩阵结果：本 Skill vs「只顾抽断言」基线

**结论：`gain_verified`** —— 同一份现场生成的样例论文、同一份抽取结果、同一版脚本、同一批判据：

| 臂 | 交付 | 核验 | 引文可回查 | 关系在词表内 | 数字可溯源 |
|---|---|---|---|---|---|
| A 本 Skill | `complete` | **8/8** | 1.0 | 1.0 | pass |
| B 朴素基线 | `incomplete` | 5/8 | 0.0 | 0.0 | fail（5 条数字不在证据里） |

B 不是随手凑的对手：它就是**只顾抽断言、证据掏空、关系随手写**时会发生的事。
下表由 `python bench/run_matrix.py` 复算。

## 一、指标对照（取自 `check.json.metrics`）

| 指标 | A 本 Skill | B 基线 | Δ | 方向 |
|---|---|---|---|---|
| `quote_verified_rate` | 1.0 | 0.0 | **+1.00** | 越高越好 |
| `relation_vocab_rate` | 1.0 | 0.0 | **+1.00** | 越高越好 |
| `assertion_count` | 20 | 20 | 0 | 越高越好 |
| `candidate_coverage` | 0.68 | 0.68 | 0 | 越高越好 |
| `minimal_evidence_rate` | 1.0 | 1.0 | 0 | 越高越好 |
| `provenance_complete_rate` | 1.0 | 1.0 | 0 | 越高越好 |
| `duplicate_rate` | 0.0 | 0.0 | 0 | 越低越好 |

两边断言条数一样多——**数量不能区分好坏，能回查才区分**：B 的 20 条引文一条都回查不到，
还有 5 条断言的数字根本不在证据里。

## 二、判定

按 `docs/BASELINE_PROTOCOL.md` 登记的口径：A `complete` 而 B `incomplete`，且主指标有严格更高的项
→ **增益成立**。判定不给"看起来更好"留空间：没有真值时 `compare_baseline.py` 拒绝自证增益。

## 三、复算

```bash
python bench/run_matrix.py --json bench/result.json
python scripts/compare_baseline.py bench/runs/A bench/runs/B --truth examples/example_case.json
```

`bench/runs/` 是跑出来的，不进提交包（省文件数）：上面的命令会重新生成两臂产物。

## 四、这一轮改了什么

- 交付层 `scripts/answer_contract.py`：合同字段交**内容**（20 条断言、纳米出版物、证据表、指标），
  8 项独立核验（含 `quote_verbatim` 与 `relation_in_vocab`），双状态 `extraction_status` / `case_status`；
- `tests/selftest.py` 含对照矩阵与 `compare_baseline.py` 的现场断言；
- 本目录把"提得好 vs 只顾抽"变成可复算的对照，并预先登记判定口径。
