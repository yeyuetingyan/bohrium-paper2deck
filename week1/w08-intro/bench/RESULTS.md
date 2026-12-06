# 对照矩阵结果：本 Skill vs 朴素基线

**结论：`gain_verified`** —— 同一案例、同一材料、同一版脚本、同一批判据，本 Skill 的交付
`complete`（13/13 核验通过），朴素基线 `incomplete`（5/13）。下表由
`python bench/run_matrix.py` 复算，原始产物在 `runs/A/` 与 `runs/B/`。

## 一、两臂设定

| | A：本 Skill | B：朴素基线 |
|---|---|---|
| 材料 | `examples/example_material.md`（同一份） | 同左 |
| 写手产出 | `examples/` 的成稿（论断带逐字证据、引用闭环、分组带维度） | 脚本生成的敷衍稿：论断无证据、引用表为空、分组缺 `dimension`/`compare_on`、正文大段照抄材料 |
| 装配与核验 | 同一版 `intro_assemble.py` + `answer_contract.py` | 同左 |
| 案例 | `examples/example_case.json` | 同左 |

## 二、指标对照（取自 `check.json.metrics`，不取自述）

| 指标 | A 本 Skill | B 基线 | Δ | 方向 |
|---|---|---|---|---|
| `claims_source_verified_rate` | 1.0 | 0.0 | **+1.00** | 越高越好 |
| `cited_grouped_rate` | 1.0 | 0.0 | **+1.00** | 越高越好 |
| `citation_map_entries` | 12 | 1 | **+11** | 越高越好 |
| `sections_present` | 4 | 2 | **+2** | 越高越好 |
| `contributions_with_anchor` | 3 | 3 | 0 | 越高越好 |
| `gaps` | 3 | 3 | 0 | 越高越好 |
| `references_uncited` | 0 | 48 | **−48** | 越低越好 |
| `issues_high` | 0 | 5 | **−5** | 越低越好 |
| `issues_medium` | 0 | 7 | **−7** | 越低越好 |
| `citations_unresolved` / `numbers_not_in_material` / `boilerplate_hits` | 0 | 0 | 0 | 越低越好 |

## 三、判定

按 `docs/BASELINE_PROTOCOL.md` 预先登记的口径：主指标（证据与引用可核验率）严格更高，
且高/中级问题条数显著更少 → **增益成立**。判定脚本不给"看起来更好"留空间：
没有真值时它拒绝自证增益（`gain_verified: false`，理由"未提供 --truth"）。

## 四、复算

```bash
python bench/run_matrix.py --json bench/result.json      # 打印同上表并写 JSON
python scripts/compare_baseline.py runs/A runs/B         # 只用产物目录复核一次
```

## 五、这一轮改了什么

- 交付层新增 `scripts/answer_contract.py`：合同字段交**内容**而不是文件名，13 项独立核验；
- 写作侧新增 `scripts/verify_intro.py`：装配前先自查四节 / 引用闭环 / 证据逐字 / 分组可比；
- 自检 `tests/selftest.py`（25 项，含 7 组故障注入）成为提交前必跑的一步。
