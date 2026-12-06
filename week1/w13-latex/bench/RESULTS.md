# 对照矩阵结果：修订稿 vs 原始工程

**结论：`gain_verified`** —— 同一份生成出来的 LaTeX 工程、同一引擎、同一批核验口径：

| 臂 | 交付 | 编译 | 高优先级问题 |
|---|---|---|---|
| A 本 Skill 修订稿 | `complete`（14/14 核验通过） | `ok`（4 轮，出 PDF） | 0 |
| B 原始工程直接交 | `incomplete` | `failed` | 9 |

B 就是"没改"的朴素做法：把原始主文件当修订稿、诊断与改动都为空。它编译不过，
也没有任何诊断或改动可追溯。下表由 `python bench/run_matrix.py` 复算。

## 一、指标对照

| 指标 | A 本 Skill | B 原始工程 | Δ | 方向 |
|---|---|---|---|---|
| `errors_diagnosed` | 11 | 0 | **+11** | 越高越好 |
| `changes_traceable` | 8 | 0 | **+8** | 越高越好 |
| `passes` | 4 | 1 | **+3** | 越高越好 |
| `source_map_items` | 14 | 14 | 0 | 越高越好 |
| `checklist_present` | 6 | 6 | 0 | 越高越好 |
| `issues_high` | 0 | 9 | **−9** | 越低越好 |

## 二、判定

按 `docs/BASELINE_PROTOCOL.md` 登记的口径：A 编译通过而 B 编译失败 → **增益成立**。
判定不给自己留后门：没有真值时 `compare_baseline.py` 拒绝自证增益。

## 三、产物说明

`bench/runs/` 是**跑出来的**，不进提交包（省文件数）：`python bench/run_matrix.py` 会重新生成
`runs/A` 与 `runs/B`，两边的 `check.json` / `compile.json` / `verification.json` 即可复核。
本目录保留 `result.json`（本次全部指标与判定）与 `compare.json`（复核算例）。

## 四、复算

```bash
python bench/run_matrix.py --json bench/result.json     # 需要本机有 LaTeX 引擎
python scripts/compare_baseline.py bench/runs/A bench/runs/B --truth examples/example_case.json
```

## 五、这一轮改了什么

- 新增 `scripts/answer_contract.py`：合同字段交**内容**（`revised` 带源码与编译结论、`diagnosis`
  带 `by_kind`/`unhandled_high`、`changes` 可追溯、`source_map` 按类回原文核），14 项独立核验；
- `tests/selftest.py`（23 项，含五类故障注入）成为提交前必跑的一步；
- 本目录的 `run_matrix.py` 把"修订稿 vs 原始工程"变成可复算的对照。
