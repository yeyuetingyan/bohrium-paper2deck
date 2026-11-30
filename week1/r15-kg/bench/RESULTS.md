# 对照矩阵结果（可复算）

- 语料：`examples/make_sample_corpus.py` 生成的 `corpus/case.json`（两篇材料，`synth-damp-heat-2papers`）
- 脚本：`bench/run_matrix.py`（两臂同输入、同版本、同判据）
- 判定：**`gain_verified`** —— A 交付 `complete`、B 为 `incomplete`，主指标严格更高的项数 5

## 两臂指标

| 指标 | A `skill` | B `baseline` | 方向 |
|---|---|---|---|
| `relation_vocab_rate` | **1.0** | 0.0 | 越高越好 |
| `evidence_verified_rate` | **1.0** | 0.0 | 越高越好 |
| `conditions_kept_rate` | **0.3333** | 0.0 | 越高越好 |
| `merge_addressed` | 12 | 12 | 越高越好（同） |
| `queries_with_results` | **7** | 6 | 越高越好 |
| `queries_with_evidence` | **6** | 5 | 越高越好 |
| `issues_high` | **0** | 226 | 越低越好 |
| `issues_medium` | **0** | 25 | 越低越好 |
| 核验通过 | **10/10** | 6/10 | — |
| `case_status` | `complete` | `incomplete` | — |

B 侧未通过的核验：`entity_types_in_vocab`、`relations_in_vocab`、`evidence_quote_verbatim`、`case_status`。

## 两臂差别（只有这三件事）

| | A `skill` | B `baseline` |
|---|---|---|
| 关系名 | 取自 `references/relation_vocab.json` 的受控词表 | 一律写词表外的 `related_to` |
| 证据 | `quote` 逐字来自材料，可回原文查找 | `quote` 掏空 |
| 条件 | 关系条件照实记录 | `conditions` 一律为空 |

**实体与合并裁决两臂共用同一份**——所以这个对照只证明"受控关系 + 逐字证据 + 条件保留"这三条是承重的，不冒充别的结论。

值得注意的一点：**B 侧的实体条数（43）与关系条数（113）都比 A 多**。条数不是主指标，能回查才是。

## 复算

```bash
python bench/run_matrix.py --out bench/runs --json bench/result.json
python scripts/compare_baseline.py bench/runs/A bench/runs/B \
       --json bench/compare.json --truth examples/example_case.json
```

第二条命令**不带 `--truth` 会拒绝自证增益**（退出码 1），这是刻意的：自评不算证据。
`bench/runs/` 与 `bench/compare.json` 都是可再生成的产物，删掉不丢证据。

> 包内只保留两臂的 check.json / erification.json / esult.json（其余产物如 graph.json、graph.md 由上面两条命令一次跑出，不入包以省文件数）。

